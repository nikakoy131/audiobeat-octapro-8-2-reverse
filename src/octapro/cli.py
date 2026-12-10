"""CLI entrypoint — `octaproctl` binary."""

import sys
from pathlib import Path
from typing import Annotated

import typer

from octapro import __version__

app = typer.Typer(
    name="octaproctl",
    help="USB HID CLI for the Audiobeat OctaPro 8.2 / SP601 Car DSP Amplifier — "
    "read live device state and write DSP parameters (dry-run by default).",
    no_args_is_help=True,
    rich_markup_mode="markdown",
)
read_app = typer.Typer(help="Read live device state.", no_args_is_help=True)
write_app = typer.Typer(
    help="Write DSP parameters. **Dry-run by default** — add `--commit` to apply.",
    no_args_is_help=True,
)
preset_app = typer.Typer(
    help="Manage presets — .dat files (show/import/export) and device slots M1-M6 (save/recall).",
    no_args_is_help=True,
)
ble_app = typer.Typer(
    help="Discover and connect to the device over Bluetooth LE.", no_args_is_help=True
)
config_app = typer.Typer(help="View/manage the saved transport config.", no_args_is_help=True)

app.add_typer(read_app, name="read")
app.add_typer(write_app, name="write")
app.add_typer(preset_app, name="preset")
app.add_typer(ble_app, name="ble")
app.add_typer(config_app, name="config")

# ---------------------------------------------------------------------------
# Shared option types
# ---------------------------------------------------------------------------

_Verbose = Annotated[bool, typer.Option("--verbose", "-v", help="Enable debug output.")]
_Quiet = Annotated[bool, typer.Option("--quiet", "-q", help="Suppress INFO messages.")]
_LogFile = Annotated[
    Path | None, typer.Option("--log-file", help="Research JSONL log path (appended).")
]
_NoKA = Annotated[
    bool, typer.Option("--no-keepalive", help="Skip keepalive thread (for quick one-shot reads).")
]
_Commit = Annotated[
    bool,
    typer.Option("--commit", help="Actually send — without this, only prints what would be sent."),
]


def _setup(verbose: bool, quiet: bool, log_file: Path | None) -> None:
    from octapro.logging import setup_logging
    setup_logging(verbose=verbose, quiet=quiet, log_file=log_file)


def _version_cb(value: bool) -> None:
    if value:
        typer.echo(f"octaproctl {__version__}")
        raise typer.Exit()


# ---------------------------------------------------------------------------
# Root callback (--version, --transport/--address override)
# ---------------------------------------------------------------------------

@app.callback()
def _root(
    _version: Annotated[
        bool | None,
        typer.Option(
            "--version", callback=_version_cb, is_eager=True, help="Show version and exit."
        ),
    ] = None,
    transport: Annotated[
        str | None,
        typer.Option(
            "--transport",
            help="Force the transport for this invocation only: usb, ble or hid "
            "(hid = Linux hidraw, used with the emulator) "
            "(overrides the saved config — see `octaproctl config show`).",
        ),
    ] = None,
    address: Annotated[
        str | None,
        typer.Option(
            "--address",
            help="BLE peripheral address/UUID to use with --transport ble "
            "(overrides the saved config).",
        ),
    ] = None,
) -> None:
    if transport is not None and transport not in ("usb", "ble", "hid", "fake"):
        typer.echo("--transport must be 'usb', 'ble' or 'hid'", err=True)
        raise typer.Exit(1)
    from octapro.transport import set_override
    set_override(transport, address)


# ---------------------------------------------------------------------------
# info
# ---------------------------------------------------------------------------

@app.command()
def info(
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
    no_keepalive: _NoKA = False,
) -> None:
    """Connect to the device and print firmware + device info."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.info import run_info
    sys.exit(run_info(no_keepalive=no_keepalive))


# ---------------------------------------------------------------------------
# decode-pcap
# ---------------------------------------------------------------------------

@app.command(name="decode-pcap")
def decode_pcap(
    pcapng: Annotated[Path, typer.Argument(help="Path to .pcapng capture file.")],
    out: Annotated[
        Path | None, typer.Option("--out", help="Write decoded events to a JSONL file.")
    ] = None,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Decode a USB capture offline — requires **tshark** in PATH."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.decode_pcap import run_decode_pcap
    sys.exit(run_decode_pcap(pcapng=pcapng, out=out))


# ---------------------------------------------------------------------------
# probe
# ---------------------------------------------------------------------------

@app.command()
def probe(
    hex_bytes: Annotated[
        str, typer.Argument(help="256-byte OUT packet as a hex string (spaces OK).")
    ],
    commit: _Commit = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Send a raw hand-crafted packet. Dry-run without `--commit`."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.probe import run_probe
    sys.exit(run_probe(hex_bytes=hex_bytes, commit=commit))


# ---------------------------------------------------------------------------
# monitor
# ---------------------------------------------------------------------------

@app.command()
def monitor(
    interval: Annotated[
        float, typer.Option("--interval", min=0.1, help="Poll interval in seconds.")
    ] = 0.5,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Live-poll all channels and highlight changes (Ctrl-C to stop)."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.monitor import run_monitor
    sys.exit(run_monitor(interval=interval))


# ---------------------------------------------------------------------------
# dump
# ---------------------------------------------------------------------------

@app.command(name="dump")
def dump(
    channel: Annotated[int, typer.Argument(min=1, max=10, help="Channel number 1-10.")],
    annotate: Annotated[
        bool, typer.Option("--annotate", help="Show per-byte field labels.")
    ] = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Hex-dump a raw channel block from the live device."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.dump import run_dump_channel
    sys.exit(run_dump_channel(channel=channel, annotate=annotate, no_keepalive=no_keepalive))


# ---------------------------------------------------------------------------
# read sub-app
# ---------------------------------------------------------------------------

@read_app.command(name="channel")
def read_channel(
    channel: Annotated[str, typer.Argument(help="Channel number 1-10 or 'all'.")],
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Read and decode one or all DSP channels."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.read import run_read_channel
    sys.exit(run_read_channel(channel=channel, no_keepalive=no_keepalive))


@read_app.command(name="master")
def read_master(
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Read the master (CH0) block."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.read import run_read_master
    sys.exit(run_read_master(no_keepalive=no_keepalive))


@read_app.command(name="knob-vol")
def read_knob_vol(
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Read the remote-knob volume (knob-vol, from the keepalive response).

    Not the software "Main" fader — that is the master (CH0), see `read master`.
    """
    _setup(verbose, quiet, log_file)
    from octapro.commands.read import run_read_knob_vol
    sys.exit(run_read_knob_vol(no_keepalive=no_keepalive))


# ---------------------------------------------------------------------------
# preset sub-app — .dat files (show/import/export) + device slots (save/recall)
# ---------------------------------------------------------------------------

@preset_app.command(name="show")
def preset_show(
    path: Annotated[Path, typer.Argument(help="Path to a .dat preset file (US002 format).")],
    channel: Annotated[
        int | None,
        typer.Option("--channel", "-c", min=1, max=10, help="Show only channel N (1-10)."),
    ] = None,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Parse and display a .dat preset file **offline** — no device required."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.dat import run_parse_dat
    sys.exit(run_parse_dat(path=path, channel=channel))


@preset_app.command(name="export")
def preset_export(
    path: Annotated[Path, typer.Argument(help="Output .dat path to write.")],
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Read all 10 channels from the device and write a US002 .dat preset."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.preset_io import run_export_dat
    sys.exit(run_export_dat(path=path, no_keepalive=no_keepalive))


@preset_app.command(name="import")
def preset_import(
    path: Annotated[Path, typer.Argument(help="Path to a .dat preset file (US002 format).")],
    channel: Annotated[
        int | None,
        typer.Option("--channel", "-c", min=1, max=10, help="Import only channel N (1-10)."),
    ] = None,
    skip_flat_eq: Annotated[
        bool, typer.Option("--skip-flat-eq", help="Skip EQ bands that are flat (0 dB, default Q).")
    ] = False,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Apply a .dat preset to the device (gain, delay, HPF/LPF, speaker type, EQ;
    routing excluded). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.preset_io import run_import_dat
    sys.exit(
        run_import_dat(
            path=path,
            commit=commit,
            channels=[channel] if channel else None,
            include_flat_eq=not skip_flat_eq,
            no_keepalive=no_keepalive,
        )
    )


@preset_app.command(name="save")
def preset_save(
    slot: Annotated[
        int, typer.Option("--slot", "-s", min=1, max=6, help="Preset slot M1-M6.")
    ],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Save current settings to a preset slot (M1-M6) — **overwrites it**.
    **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_preset
    sys.exit(run_write_preset(slot=slot, save=True, commit=commit, no_keepalive=no_keepalive))


@preset_app.command(name="recall")
def preset_recall(
    slot: Annotated[
        int, typer.Option("--slot", "-s", min=1, max=6, help="Preset slot M1-M6.")
    ],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Recall (load) a preset slot (M1-M6) onto the device. **Dry-run unless `--commit`.**

    Restores gain, delay, HPF/LPF, speaker type, EQ, and phase invert — **not**
    mute, EQ-pass, or routing, which are live-only state a recall never touches.
    A channel muted or EQ-bypassed before the recall stays that way after it,
    regardless of what the slot was saved with. Re-set those explicitly if
    the slot's channels need to come back unmuted/EQ-engaged."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_preset
    sys.exit(run_write_preset(slot=slot, save=False, commit=commit, no_keepalive=no_keepalive))


# ---------------------------------------------------------------------------
# write sub-app
# ---------------------------------------------------------------------------

def _write_crossover_cmd(
    kind: str, channel: int, freq: float, slope_db: int, filter_type: str,
    commit: bool, verbose: bool, quiet: bool, log_file: Path | None, no_keepalive: bool,
) -> None:
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_crossover
    sys.exit(run_write_crossover(
        kind=kind, channel=channel, freq=freq, slope_db=slope_db, filter_type=filter_type,
        commit=commit, no_keepalive=no_keepalive,
    ))


@write_app.command(name="hpf")
def write_hpf(
    channel: Annotated[int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")],
    freq: Annotated[float, typer.Option("--freq", help="Cutoff frequency in Hz.")],
    slope_db: Annotated[
        int, typer.Option("--slope-db", help="Slope in dB/oct (6, 12, 18, 24, 30, 36, 42, 48).")
    ] = 36,
    filter_type: Annotated[
        str, typer.Option("--type", help="Filter type: bessel, butterworth, or lr.")
    ] = "bessel",
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set a channel's high-pass filter (freq, slope, type). **Dry-run unless `--commit`.**"""
    _write_crossover_cmd(
        "hpf", channel, freq, slope_db, filter_type, commit, verbose, quiet, log_file, no_keepalive
    )


@write_app.command(name="lpf")
def write_lpf(
    channel: Annotated[int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")],
    freq: Annotated[float, typer.Option("--freq", help="Cutoff frequency in Hz.")],
    slope_db: Annotated[
        int, typer.Option("--slope-db", help="Slope in dB/oct (6, 12, 18, 24, 30, 36, 42, 48).")
    ] = 36,
    filter_type: Annotated[
        str, typer.Option("--type", help="Filter type: bessel, butterworth, or lr.")
    ] = "bessel",
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set a channel's low-pass filter (freq, slope, type). **Dry-run unless `--commit`.**"""
    _write_crossover_cmd(
        "lpf", channel, freq, slope_db, filter_type, commit, verbose, quiet, log_file, no_keepalive
    )


@write_app.command(name="gain")
def write_gain(
    channel: Annotated[
        int,
        typer.Option(
            "--channel", "-c", min=1, max=10,
            help="Channel 1-10 output fader. For the master fader use `write master`.",
        ),
    ],
    db: Annotated[float, typer.Option("--db", help="Fader level in dB (-60 = OFF .. 0).")],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set a channel's output fader/gain in dB (CMD 0x08). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_gain
    sys.exit(run_write_gain(channel=channel, db=db, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="master")
def write_master(
    db: Annotated[float, typer.Option("--db", help="Master volume in dB (+6..-60).")],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set master (Main) volume in dB. **Dry-run unless `--commit` is given.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_master
    sys.exit(run_write_master(db=db, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="mute")
def write_mute(
    channel: Annotated[
        int,
        typer.Option(
            "--channel", "-c", min=0, max=10,
            help="Channel 1-10, or 0 = master/Main (only master is live-verified).",
        ),
    ] = 0,
    on: Annotated[bool, typer.Option("--on/--off", help="Mute (--on) or unmute (--off).")] = True,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Mute or unmute a channel (master by default). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_mute
    sys.exit(run_write_mute(channel=channel, mute=on, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="solo")
def write_solo(
    channel: Annotated[
        int,
        typer.Option("--channel", "-c", min=1, max=10, help="Channel to solo (1-10)."),
    ],
    on: Annotated[
        bool, typer.Option("--on/--off", help="Solo (--on) or un-solo (--off).")
    ] = True,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Solo a channel by muting all others (client-side macro, like the vendor
    app — there is no device solo command). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_solo
    sys.exit(run_write_solo(channel=channel, solo=on, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="noise-gate")
def write_noise_gate(
    action: Annotated[
        str,
        typer.Argument(help="get | set | on | off  (get=measure, set needs --db)."),
    ],
    db: Annotated[
        float | None, typer.Option("--db", help="Threshold in dB (for `set`).")
    ] = None,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Noise gate get/set/on/off. **FACTORY-LOCKED — the manual says not to
    change it by hand.** **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    action = action.strip().lower()
    if action not in ("get", "set", "on", "off"):
        typer.echo("action must be one of: get, set, on, off", err=True)
        raise typer.Exit(1)
    from octapro.commands.write import run_write_noise_gate
    sys.exit(
        run_write_noise_gate(action=action, db=db, commit=commit, no_keepalive=no_keepalive)
    )


@write_app.command(name="routing")
def write_routing(
    output: Annotated[
        int, typer.Option("--output", "-o", min=1, max=10, help="Output channel 1-10.")
    ],
    set_: Annotated[
        list[str],
        typer.Option(
            "--set", "-s",
            help="INPUT=PERCENT, repeatable. Inputs: HL-1..HL-6 (high-level), "
            "LL-1..LL-6 (low-level/RCA), BT-L, BT-R, UDISK-L, UDISK-R, OPT-L, OPT-R, "
            "USB-L, USB-R. IN-1..IN-6 also accepted together with --bank.",
        ),
    ],
    bank: Annotated[
        str | None,
        typer.Option("--bank", help="Which bank IN-n means: high (speaker-level) or low (RCA)."),
    ] = None,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Change routing crosspoints of one output (CMD 0x20, read-modify-write).

    Reads the output's current row from the device (also in dry-run — read-only)
    and writes it back with only the given crosspoints changed, exactly like the
    vendor app. The app's IN-1..IN-6 columns edit the HL bank when the low source
    is High Level and the LL bank when it is Low Level. **Dry-run unless `--commit`.**
    """
    _setup(verbose, quiet, log_file)
    changes: dict[str, int] = {}
    for item in set_:
        name, sep, val = item.partition("=")
        name = name.strip().upper()
        if not sep:
            typer.echo(f"--set expects INPUT=PERCENT, got {item!r}", err=True)
            raise typer.Exit(1)
        if name.startswith("IN-"):
            if bank not in ("high", "low"):
                typer.echo(f"{name} is ambiguous: add --bank high or --bank low", err=True)
                raise typer.Exit(1)
            name = ("HL-" if bank == "high" else "LL-") + name[3:]
        try:
            changes[name] = int(val)
        except ValueError:
            typer.echo(f"bad percentage in {item!r}", err=True)
            raise typer.Exit(1) from None
    from octapro.commands.write import run_write_routing
    sys.exit(
        run_write_routing(
            output_ch=output, changes=changes, commit=commit, no_keepalive=no_keepalive
        )
    )


@write_app.command(name="link")
def write_link(
    group: Annotated[
        list[str] | None,
        typer.Option("--group", "-g", help="Comma-separated channels to link, e.g. 1,2 (repeat)."),
    ] = None,
    reset: Annotated[bool, typer.Option("--reset", help="Clear all channel links.")] = False,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Link channels (the app's Link>> boxes; CMD 0x1c sub 0x21). **Dry-run unless `--commit`.**

    Captured from the vendor app; the device-side effect is not yet live-verified.
    """
    _setup(verbose, quiet, log_file)
    if reset == bool(group):
        typer.echo("give one or more --group, or --reset", err=True)
        raise typer.Exit(1)
    try:
        groups = [[int(c) for c in g.split(",") if c.strip()] for g in (group or [])]
    except ValueError:
        typer.echo("--group must be comma-separated channel numbers", err=True)
        raise typer.Exit(1) from None
    from octapro.commands.write import run_write_link
    sys.exit(run_write_link(groups=groups, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="sensitivity")
def write_sensitivity(
    level: Annotated[str, typer.Argument(help="Input sensitivity: 6v, 20v or 36v.")],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set input sensitivity (Option > Sensitivity). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_sensitivity
    sys.exit(run_write_sensitivity(level=level, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="source")
def write_source(
    tier: Annotated[
        str, typer.Option("--tier", help="Source tier: high (auto-switch) or low (normal).")
    ],
    to: Annotated[
        str,
        typer.Option(
            "--to", "-t",
            help="Source name. --tier high: bt, usb-disk. "
            "--tier low: high-level, low-level, opt, usb-audio.",
        ),
    ],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Select an input source (CMD 0x05, two independent tiers). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    tier = tier.strip().lower()
    if tier not in ("high", "low"):
        typer.echo("--tier must be 'high' or 'low'", err=True)
        raise typer.Exit(1)
    from octapro.commands.write import run_write_source
    sys.exit(run_write_source(tier=tier, source=to, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="speaker-type")
def write_speaker_type(
    channel: Annotated[
        int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")
    ],
    speaker_type: Annotated[
        str,
        typer.Option(
            "--type", "-t", help="Speaker type: hf, mf, lf, mhf, mlf, or ff (menu order 1-6)."
        ),
    ],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set a channel's speaker type (HF/MF/LF/MHF/MLF/FF). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_speaker_type
    sys.exit(
        run_write_speaker_type(
            channel=channel, speaker_type=speaker_type, commit=commit, no_keepalive=no_keepalive
        )
    )


@write_app.command(name="eq")
def write_eq(
    channel: Annotated[int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")],
    band: Annotated[
        int, typer.Option("--band", "-b", min=1, max=31, help="EQ band 1-31 (1=20 Hz … 31=20 kHz).")
    ],
    db: Annotated[float, typer.Option("--db", help="Band gain in dB.")] = 0.0,
    q: Annotated[float, typer.Option("--q", help="Q factor (default 1.0).")] = 1.0,
    freq: Annotated[
        float | None,
        typer.Option("--freq", help="Center frequency in Hz (default = band's standard center)."),
    ] = None,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set a 31-band EQ band's gain, freq, and Q (CMD 0x0a — one atomic write).

    **All three are written together**; unspecified options use defaults, so
    to change one against a live device, pass the band's current values for
    the others. **Dry-run unless `--commit`.**
    """
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_eq
    sys.exit(
        run_write_eq(
            channel=channel, band=band, db=db, q=q, freq=freq,
            commit=commit, no_keepalive=no_keepalive,
        )
    )


@write_app.command(name="delay")
def write_delay(
    channel: Annotated[int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")],
    ms: Annotated[float, typer.Option("--ms", help="Time-alignment delay in milliseconds.")],
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set a channel's time-alignment delay in ms (CMD 0x08). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_delay
    sys.exit(run_write_delay(channel=channel, ms=ms, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="eq-pass")
def write_eq_pass(
    channel: Annotated[int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")],
    bypass: Annotated[
        bool, typer.Option("--on/--off", help="Bypass the channel EQ (--on) or engage it (--off).")
    ] = True,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Bypass/engage a channel's EQ (CMD 0x05 selector 0x07). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_eq_pass
    sys.exit(
        run_write_eq_pass(channel=channel, bypass=bypass, commit=commit, no_keepalive=no_keepalive)
    )


@write_app.command(name="eq-reset")
def write_eq_reset(
    channel: Annotated[
        int, typer.Option("--channel", "-c", min=0, max=10, help="Channel 1-10 (omit with --all).")
    ] = 0,
    all_channels: Annotated[
        bool, typer.Option("--all", help="Reset EQ on ALL channels (the RST 'All' option).")
    ] = False,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Reset (flatten) a channel's EQ, or all channels with --all (CMD 0x05, RST
    button). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_eq_reset
    from octapro.protocol.constants import EQ_RESET_ALL
    if all_channels:
        target = EQ_RESET_ALL
    elif 1 <= channel <= 10:
        target = channel
    else:
        typer.echo("specify --channel 1-10 or --all", err=True)
        raise typer.Exit(1)
    sys.exit(run_write_eq_reset(channel=target, commit=commit, no_keepalive=no_keepalive))


@write_app.command(name="phase")
def write_phase(
    channel: Annotated[int, typer.Option("--channel", "-c", min=1, max=10, help="Channel 1-10.")],
    invert: Annotated[
        bool, typer.Option("--invert/--normal", help="180° invert (--invert) or 0° (--normal).")
    ] = True,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Set channel phase (0° / 180°). **Dry-run unless `--commit` is given.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_phase
    sys.exit(
        run_write_phase(channel=channel, invert=invert, commit=commit, no_keepalive=no_keepalive)
    )


@write_app.command(name="bridge")
def write_bridge(
    on: Annotated[
        bool, typer.Option("--on/--off", help="Bridge CH7+CH8 (--on) or unbridge (--off).")
    ] = True,
    commit: _Commit = False,
    no_keepalive: _NoKA = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Bridge/unbridge CH7+CH8 (the only bridgeable pair). **Dry-run unless `--commit`.**"""
    _setup(verbose, quiet, log_file)
    from octapro.commands.write import run_write_bridge
    sys.exit(run_write_bridge(bridged=on, commit=commit, no_keepalive=no_keepalive))


# ---------------------------------------------------------------------------
# ble sub-app — discover + remember a BLE device (requires `uv sync --extra ble`)
# ---------------------------------------------------------------------------

@ble_app.command(name="scan")
def ble_scan(
    seconds: Annotated[float, typer.Option("--seconds", help="Scan duration.")] = 8.0,
    show_all: Annotated[
        bool, typer.Option("--all", help="List every BLE peripheral, not just the device.")
    ] = False,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Scan for the device's BLE peripheral (`AB OctaPro BLE`)."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.ble import run_ble_scan
    sys.exit(run_ble_scan(seconds=seconds, show_all=show_all))


@ble_app.command(name="connect")
def ble_connect(
    address: Annotated[
        str | None,
        typer.Argument(help="Peripheral address/UUID. Omit to scan and pick interactively."),
    ] = None,
    seconds: Annotated[
        float, typer.Option("--seconds", help="Scan duration when no address is given.")
    ] = 8.0,
    verbose: _Verbose = False,
    quiet: _Quiet = False,
    log_file: _LogFile = None,
) -> None:
    """Save a BLE device as the default transport (see `octaproctl config show`)."""
    _setup(verbose, quiet, log_file)
    from octapro.commands.ble import run_ble_connect
    sys.exit(run_ble_connect(address=address, seconds=seconds))


# ---------------------------------------------------------------------------
# config sub-app — inspect/manage the saved transport config
# ---------------------------------------------------------------------------

@config_app.command(name="show")
def config_show() -> None:
    """Print the effective transport selection and the config file path."""
    from octapro.commands.config_cmd import run_config_show
    sys.exit(run_config_show())


@config_app.command(name="path")
def config_show_path() -> None:
    """Print the config file path."""
    from octapro.commands.config_cmd import run_config_path
    sys.exit(run_config_path())


@config_app.command(name="set-transport")
def config_set_transport(
    transport: Annotated[str, typer.Argument(help="Default transport: usb, ble or hid.")],
) -> None:
    """Persist the default transport (usb, ble or hid) to the config file."""
    from octapro.commands.config_cmd import run_config_set_transport
    sys.exit(run_config_set_transport(transport=transport))
