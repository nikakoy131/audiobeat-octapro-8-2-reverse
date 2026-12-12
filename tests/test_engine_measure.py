"""app/engine/measure.py: size, start-to-first-reply and RSS measurements (Measurement records)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "engine"))
sys.path.insert(0, str(ROOT / "app" / "vm"))

import measure  # noqa: E402

ENGINE = [sys.executable, "-m", "octapro.engine"]

# measure.rss_kb reads /proc, which exists only on Linux (the measurements run in the Linux VM).
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs /proc")


def test_sizes(tmp_path):
    d = tmp_path / "dist"
    (d / "sub").mkdir(parents=True)
    (d / "a.bin").write_bytes(b"x" * 1000)
    (d / "sub" / "b.bin").write_bytes(b"y" * 500)
    assert measure.size_disk_bytes(d) == 1500
    tgz = measure.size_tgz_bytes(d)
    assert 0 < tgz < 1500  # compressible content


@linux_only
def test_first_reply_and_rss():
    ms = measure.first_reply_ms(ENGINE, runs=3)
    assert 0 < ms < 10_000
    rss = measure.rss_kb(ENGINE)
    assert rss > 1000


def test_median_of_odd_runs():
    assert measure.median([3.0, 1.0, 2.0]) == 2.0


@linux_only
def test_main_writes_measurement_records(tmp_path):
    d = tmp_path / "dist"
    d.mkdir()
    (d / "f").write_bytes(b"0" * 2048)
    out = tmp_path / "engine-linux.json"
    rc = measure.main(["--dir", str(d), "--out", str(out), "--runs", "3", "--engine", *ENGINE])
    assert rc == 0
    recs = json.loads(out.read_text())
    metrics = {r["metric"]: r for r in recs}
    assert set(metrics) == {"size_disk_bytes", "size_tgz_bytes", "first_reply_ms", "rss_kb"}
    assert metrics["size_disk_bytes"]["value"] == 2048
    assert all(r["target"] == "engine-linux" for r in recs)
    assert metrics["first_reply_ms"]["target_value"] == 1000
    assert {"environment", "date", "unit"} <= set(recs[0])
