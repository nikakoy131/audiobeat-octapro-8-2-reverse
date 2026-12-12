"""In-memory fake amplifier (`fake` transport; engine, tests and UI development only).

Serves the session-open ack, the keepalive echo and READ_BLOCK responses for CH0..CH10 from
a fixture generated from `docs/replay_table.json` (`scripts/gen_fake_device.py`). All state
logic lives in `octapro.transport.amp_state.AmpState` (shared with the uhid shim), so every
write the builders produce is reflected on the next read. Every received packet is recorded
in `.sent`; packets it does not serve get the generic `ee bb` ack. It is selectable only
through an explicit override and is never saved in the config.
"""

from octapro.protocol.packet import build_session_open
from octapro.transport.amp_state import AmpState, load_fixture
from octapro.transport.base import KeepaliveMixin


class FakeTransport(KeepaliveMixin):
    def __init__(self, device_index: int = 0) -> None:
        super().__init__()
        fx = load_fixture()
        self._ack = bytes.fromhex(fx["session_open_ack"])
        self._write_param = {k: bytes.fromhex(v) for k, v in fx["write_param"].items()}
        self.state = AmpState.from_fixture(fx)
        self._device_index = device_index
        self.device_count: int | None = None
        self.sent: list[bytes] = []
        self._open = False

    def open(self) -> None:
        self.device_count = 1
        self._open = True
        self.transact(bytes(build_session_open()))

    def close(self) -> None:
        self._stop_keepalive()
        self._open = False

    def __enter__(self) -> "FakeTransport":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------

    def transact(self, payload: bytes) -> bytes:
        assert len(payload) == 256, f"payload must be 256 bytes, got {len(payload)}"
        with self._lock:
            pkt = bytes(payload)
            self.sent.append(pkt)
            return self._respond(pkt)

    def _respond(self, pkt: bytes) -> bytes:
        served = self.state.serve(pkt)
        if served is not None:
            return served
        cmd, addr, sub = pkt[2], pkt[4] | (pkt[5] << 8), pkt[6] | (pkt[7] << 8)
        if cmd == 0x04 and addr == 0x00B0:
            known = self._write_param.get(f"{sub:04x}")
            return known if known is not None else self._ack
        self.state.apply(pkt)
        return self._ack
