"""Offline tests for the Linux hidraw backend (fake sysfs tree, injected os/ioctl calls)."""

import errno

import pytest

from octapro.errors import DeviceNotFound, TransportTimeout
from octapro.transport.oshid_linux import HIDIOCGINPUT, LinuxHidrawBackend

VENDOR_RD = bytes.fromhex("0600ff0901a101150026ff00")
MEDIA_RD = bytes.fromhex("050c0901a101")


def _node(sysfs, name, hid_id, rd):
    d = sysfs / name / "device"
    d.mkdir(parents=True)
    (d / "uevent").write_text(f"DRIVER=hid-generic\nHID_ID={hid_id}\nHID_NAME=x\n")
    (d / "report_descriptor").write_bytes(rd)


@pytest.fixture
def sysfs(tmp_path):
    root = tmp_path / "sys"
    _node(root, "hidraw0", "0003:00008888:00001234", MEDIA_RD)
    _node(root, "hidraw1", "0003:00008888:00001234", VENDOR_RD)
    _node(root, "hidraw2", "0003:0000046D:0000C52B", VENDOR_RD)
    _node(root, "hidraw3", "0003:00008888:00001234", VENDOR_RD)
    return root


def test_picks_only_vendor_interface_of_our_vid_pid(sysfs, tmp_path):
    be = LinuxHidrawBackend(sysfs_root=sysfs, dev_root=tmp_path / "dev")
    assert be.enumerate() == [str(tmp_path / "dev" / "hidraw1"), str(tmp_path / "dev" / "hidraw3")]


def test_missing_sysfs_gives_no_devices(tmp_path):
    be = LinuxHidrawBackend(sysfs_root=tmp_path / "nope", dev_root=tmp_path)
    assert be.enumerate() == []


def test_ioctl_number_is_hidiocginput_257():
    # _IOC(_IOC_READ|_IOC_WRITE, 'H', 0x0A, 257)
    assert HIDIOCGINPUT(257) == (3 << 30) | (257 << 16) | (ord("H") << 8) | 0x0A
    assert HIDIOCGINPUT(257) == 0xC101480A


def test_write_and_get_input_use_injected_callables():
    calls = {}

    def fake_open(path, flags):
        calls["open"] = (path, flags)
        return 42

    def fake_write(fd, data):
        calls["write"] = (fd, bytes(data))
        return len(data)

    def fake_ioctl(fd, req, buf, mutate=True):
        calls["ioctl"] = (fd, req, len(buf), buf[0])
        buf[1:5] = b"\xde\xad\xbe\xef"
        return 257

    closed = []
    be = LinuxHidrawBackend(os_open=fake_open, os_write=fake_write, ioctl=fake_ioctl,
                            os_close=closed.append)
    be.open("/dev/hidraw1")
    be.write_output(b"\x00" + b"\x01" * 256)
    got = be.get_input(257)
    assert calls["write"] == (42, b"\x00" + b"\x01" * 256)
    assert calls["ioctl"] == (42, HIDIOCGINPUT(257), 257, 0)
    assert len(got) == 257 and got[1:5] == b"\xde\xad\xbe\xef"
    be.close()
    assert closed == [42]


def test_get_input_without_report_id_prefix_is_shifted():
    """uhid (the emulator) returns the raw 256-byte payload at buf[0] (ret == 256); the usbhid
    driver keeps report ID 0 in buf[0] (ret == 257). Both must yield [id] + payload."""
    payload = bytes(range(256))

    def uhid_like(fd, req, buf, mutate=True):
        buf[0:256] = payload
        return 256

    be = LinuxHidrawBackend(os_open=lambda p, f: 3, os_write=lambda fd, d: len(d),
                            ioctl=uhid_like, os_close=lambda fd: None)
    be.open("/dev/hidraw1")
    got = be.get_input(257)
    assert got == b"\x00" + payload


@pytest.mark.parametrize("err", [errno.EIO, errno.ETIMEDOUT])
def test_ioctl_errors_become_timeout(err):
    def bad_ioctl(fd, req, buf, mutate=True):
        raise OSError(err, "boom")

    be = LinuxHidrawBackend(os_open=lambda p, f: 3, os_write=lambda fd, d: len(d),
                            ioctl=bad_ioctl, os_close=lambda fd: None)
    be.open("/dev/hidraw1")
    with pytest.raises(TransportTimeout):
        be.get_input(257)


def test_write_failure_is_timeout_and_open_failure_not_found():
    def bad_write(fd, d):
        raise OSError(errno.EIO, "x")

    be = LinuxHidrawBackend(os_open=lambda p, f: 3, os_write=bad_write, os_close=lambda fd: None)
    be.open("/dev/hidraw1")
    with pytest.raises(TransportTimeout):
        be.write_output(b"\x00" * 257)

    def bad_open(p, f):
        raise FileNotFoundError(p)

    with pytest.raises(DeviceNotFound):
        LinuxHidrawBackend(os_open=bad_open).open("/dev/hidraw9")
