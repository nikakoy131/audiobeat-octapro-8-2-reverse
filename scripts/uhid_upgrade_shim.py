#!/usr/bin/env python3
"""Fake HID device at UsagePage 0xFF00 / Usage 0xAA55 -- the vendor firmware
updater's "update mode" interface -- so we can record the exact handshake and
acknowledgement bytes the DSP_upgrade_tool sends, with no real hardware.

Runs inside an isolated QEMU VM (root there, not on the host). Logs every
SET_REPORT / OUTPUT payload and acknowledges everything with an all-0x55
status buffer, which it also streams continuously as INPUT reports (wine
serves HidD_GetInputReport from its cached last input report, not from a
GET_REPORT round-trip), so the tool walks through the entire sequence:
    cxxx + params  -> reply[0]/[1]==0x55 selects branch
    codedata / constdat + N*256-byte blocks -> status read after each block
    upinfo + ok/er

See docs/findings/FIRMWARE.md "Update protocol". Log path: $UPGRADE_SHIM_LOG
(default ./upgrade_shim.log).

Usage (as root inside the VM):  python3 scripts/uhid_upgrade_shim.py
"""
from __future__ import annotations

import ctypes
import os
import threading
import time
from pathlib import Path

UHID_DEV = "/dev/uhid"
LOG_PATH = Path(os.environ.get("UPGRADE_SHIM_LOG", "upgrade_shim.log"))

VID = 0x8888
PID = 0x1234
DEVICE_NAME = b"Car DSP AMP UPGRADE"
BUS_USB = 0x03

# UsagePage 0xFF00, Usage 0xAA55; 256-byte input/output, 256-byte feature.
REPORT_DESCRIPTOR = bytes([
    0x06, 0x00, 0xFF,        # Usage Page (Vendor 0xFF00)
    0x0A, 0x55, 0xAA,        # Usage (0xAA55)
    0xA1, 0x01,              # Collection (Application)
    0x15, 0x00,              #   Logical Min 0
    0x26, 0xFF, 0x00,        #   Logical Max 255
    0x75, 0x08,              #   Report Size 8
    0x96, 0x00, 0x01,        #   Report Count 256
    0x09, 0x01, 0x81, 0x02,  #   Input
    0x96, 0x00, 0x01,        #   Report Count 256
    0x09, 0x01, 0x91, 0x02,  #   Output
    0x96, 0x00, 0x01,        #   Report Count 256
    0x09, 0x01, 0xB1, 0x02,  #   Feature
    0xC0,                    # End Collection
])

HID_MAX_DESCRIPTOR_SIZE = 4096
UHID_DATA_MAX = 4096

(UHID_LEGACY_CREATE, UHID_DESTROY, UHID_START, UHID_STOP, UHID_OPEN,
 UHID_CLOSE, UHID_OUTPUT, UHID_LEGACY_OUTPUT_EV, UHID_LEGACY_INPUT,
 UHID_GET_REPORT, UHID_GET_REPORT_REPLY, UHID_CREATE2, UHID_INPUT2,
 UHID_SET_REPORT, UHID_SET_REPORT_REPLY) = range(15)


class uhid_create2_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("name", ctypes.c_uint8 * 128), ("phys", ctypes.c_uint8 * 64),
                ("uniq", ctypes.c_uint8 * 64), ("rd_size", ctypes.c_uint16),
                ("bus", ctypes.c_uint16), ("vendor", ctypes.c_uint32),
                ("product", ctypes.c_uint32), ("version", ctypes.c_uint32),
                ("country", ctypes.c_uint32),
                ("rd_data", ctypes.c_uint8 * HID_MAX_DESCRIPTOR_SIZE)]


class uhid_input2_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("size", ctypes.c_uint16), ("data", ctypes.c_uint8 * UHID_DATA_MAX)]


class uhid_output_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("data", ctypes.c_uint8 * UHID_DATA_MAX), ("size", ctypes.c_uint16),
                ("rtype", ctypes.c_uint8)]


class uhid_get_report_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("id", ctypes.c_uint32), ("rnum", ctypes.c_uint8), ("rtype", ctypes.c_uint8)]


class uhid_get_report_reply_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("id", ctypes.c_uint32), ("err", ctypes.c_uint16),
                ("size", ctypes.c_uint16), ("data", ctypes.c_uint8 * UHID_DATA_MAX)]


class uhid_set_report_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("id", ctypes.c_uint32), ("rnum", ctypes.c_uint8), ("rtype", ctypes.c_uint8),
                ("size", ctypes.c_uint16), ("data", ctypes.c_uint8 * UHID_DATA_MAX)]


class uhid_set_report_reply_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("id", ctypes.c_uint32), ("err", ctypes.c_uint16)]


class uhid_start_req(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("dev_flags", ctypes.c_uint64)]


class uhid_event_union(ctypes.Union):
    _pack_ = 1
    _fields_ = [("create2", uhid_create2_req), ("input2", uhid_input2_req),
                ("output", uhid_output_req), ("get_report", uhid_get_report_req),
                ("get_report_reply", uhid_get_report_reply_req),
                ("set_report", uhid_set_report_req),
                ("set_report_reply", uhid_set_report_reply_req), ("start", uhid_start_req)]


class uhid_event(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("type", ctypes.c_uint32), ("u", uhid_event_union)]


EVENT_SIZE = ctypes.sizeof(uhid_event)
RTYPE = {0: "FEATURE", 1: "OUTPUT", 2: "INPUT"}


def _set_bytes(field, data):
    ctypes.memmove(field, data, min(len(data), len(field)))


def _ascii(b):
    return "".join(chr(c) if 32 <= c < 127 else "." for c in b)


class UpgradeShim:
    def __init__(self):
        self.fd = os.open(UHID_DEV, os.O_RDWR)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.log_file = LOG_PATH.open("a")
        # Default status reply: ack both branches + generic 0x55 everywhere.
        # (all-0x55 removes any wine report-framing offset ambiguity)
        self.status = bytearray([0x55] * 256)
        self.last_cmd = b""
        self.block_count = 0
        self._wlock = threading.Lock()
        self._stream = False
        self._create()
        # wine serves HidD_GetInputReport from its cached last interrupt input
        # report, not a control GET to uhid -- so stream the status report
        # continuously to keep that cache holding a valid ACK.
        threading.Thread(target=self._streamer, daemon=True).start()

    def _streamer(self):
        while True:
            if self._stream:
                try:
                    self._send_input(bytes(self.status))
                except OSError:
                    return
            time.sleep(0.01)

    def _we(self, ev):
        with self._wlock:
            os.write(self.fd, ctypes.string_at(ctypes.addressof(ev), ctypes.sizeof(ev)))

    def _send_input(self, payload):
        ev = uhid_event()
        ev.type = UHID_INPUT2
        ev.u.input2.size = len(payload)
        _set_bytes(ev.u.input2.data, payload)
        self._we(ev)

    def _create(self):
        ev = uhid_event()
        ev.type = UHID_CREATE2
        c = ev.u.create2
        _set_bytes(c.name, DEVICE_NAME)
        c.rd_size = len(REPORT_DESCRIPTOR)
        c.bus = BUS_USB
        c.vendor = VID
        c.product = PID
        _set_bytes(c.rd_data, REPORT_DESCRIPTOR)
        self._we(ev)
        self._log(f"CREATE2 usage=0xAA55 rd_size={len(REPORT_DESCRIPTOR)} "
                  f"vid=0x{VID:04x} pid=0x{PID:04x}")

    def destroy(self):
        ev = uhid_event()
        ev.type = UHID_DESTROY
        try:
            self._we(ev)
        except OSError:
            pass
        os.close(self.fd)
        self._log("DESTROY")
        self.log_file.close()

    def _log(self, msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        self.log_file.write(line + "\n")
        self.log_file.flush()

    def _norm(self, raw):
        # wine/Windows prepend a report-ID byte 0x00 (descriptor has no report IDs).
        if len(raw) >= 1 and raw[0] == 0x00:
            return raw[1:257].ljust(256, b"\x00"), 1
        return raw[:256].ljust(256, b"\x00"), 0

    def _note(self, payload):
        for tag in (b"cxxx", b"codedata", b"constdat", b"upinfo", b"ok", b"er"):
            if payload[:len(tag)] == tag:
                self.last_cmd = tag
                if tag in (b"codedata", b"constdat"):
                    self.block_count = 0
                return tag.decode()
        return f"BLOCK#{self.block_count}" if self.last_cmd in (b"codedata", b"constdat") else "?"

    def _handle_write(self, payload, kind, size, extra=""):
        tag = self._note(payload)
        if self.last_cmd in (b"codedata", b"constdat") and tag.startswith("BLOCK"):
            self.block_count += 1
        self._log(f"{kind}{extra} size={size} [{tag}]\n"
                  f"    hex: {payload[:32].hex(' ')}\n"
                  f"    asc: {_ascii(payload[:32])}")
        # Proactively queue the status as an interrupt INPUT report, in case
        # wine serves HidD_GetInputReport from the last input report instead
        # of issuing a control GET_REPORT.
        self._send_input(bytes(self.status))

    def _handle_output(self, ev):
        size = ev.u.output.size
        raw = bytes(ev.u.output.data[:size])
        payload, _ = self._norm(raw)
        self._handle_write(payload, "OUTPUT", size,
                           extra=f" rtype={RTYPE.get(ev.u.output.rtype,'?')}")

    def _handle_set_report(self, ev):
        req_id = ev.u.set_report.id
        size = ev.u.set_report.size
        raw = bytes(ev.u.set_report.data[:size])
        payload, _ = self._norm(raw)
        self._handle_write(payload, "SET_REPORT", size,
                           extra=f" id={req_id} rtype={RTYPE.get(ev.u.set_report.rtype,'?')}")
        reply = uhid_event()
        reply.type = UHID_SET_REPORT_REPLY
        reply.u.set_report_reply.id = req_id
        reply.u.set_report_reply.err = 0
        self._we(reply)

    def _handle_get_report(self, ev):
        req_id = ev.u.get_report.id
        rtype = ev.u.get_report.rtype
        self._log(f"GET_REPORT id={req_id} rnum={ev.u.get_report.rnum} "
                  f"rtype={RTYPE.get(rtype,'?')} -> status={self.status[0]:02x} "
                  f"{self.status[1]:02x} (after [{self.last_cmd.decode() or '-'}] "
                  f"blk={self.block_count})")
        reply = uhid_event()
        reply.type = UHID_GET_REPORT_REPLY
        reply.u.get_report_reply.id = req_id
        reply.u.get_report_reply.err = 0
        reply.u.get_report_reply.size = 256
        _set_bytes(reply.u.get_report_reply.data, bytes(self.status))
        self._we(reply)

    def run(self):
        self._log(f"listening fd={self.fd}")
        try:
            while True:
                raw = os.read(self.fd, EVENT_SIZE)
                if not raw:
                    break
                ev = uhid_event.from_buffer_copy(raw.ljust(EVENT_SIZE, b"\x00"))
                t = ev.type
                if t == UHID_START:
                    self._log(f"START flags=0x{ev.u.start.dev_flags:x}")
                    self._stream = True
                elif t == UHID_OPEN:
                    self._log("OPEN")
                    self._stream = True
                elif t == UHID_CLOSE:
                    self._log("CLOSE")
                elif t == UHID_STOP:
                    self._log("STOP")
                elif t == UHID_OUTPUT:
                    self._handle_output(ev)
                elif t == UHID_SET_REPORT:
                    self._handle_set_report(ev)
                elif t == UHID_GET_REPORT:
                    self._handle_get_report(ev)
                else:
                    self._log(f"event type={t}")
        except KeyboardInterrupt:
            self._log("interrupted")


if __name__ == "__main__":
    shim = UpgradeShim()
    try:
        shim.run()
    finally:
        shim.destroy()
