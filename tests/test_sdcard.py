# Host unit tests for lib/sdcard.py (hardened shared-SPI SD block driver).
#
# Run: python3 tests/test_sdcard.py

import os
import sys
import time as _time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))

_now_ms = [0]
_time.ticks_ms = lambda: _now_ms[0]
_time.ticks_diff = lambda a, b: a - b
_time.sleep_ms = lambda ms: _now_ms.__setitem__(0, _now_ms[0] + ms)

import sdcard

_failures = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s %s" % (name, detail))
        _failures.append(name)


class FakePin:
    OUT = 1

    def __init__(self):
        self.val = 1
        self.history = []

    def init(self, mode, value=1):
        self.val = value
        self.history.append(value)

    def __call__(self, v=None):
        if v is None:
            return self.val
        self.val = v
        self.history.append(v)


class FakeSDCardSPI:
    """Minimal SD v2 SDHC state machine over SPI for testing lib/sdcard.py."""

    def __init__(self, present=True, stuck_busy_on_write=False, sectors=2048):
        self.present = present
        self.stuck_busy_on_write = stuck_busy_on_write
        self.sectors = sectors
        self.blocks = {}
        self.baudrate = None
        self.rx_queue = bytearray()
        self.cmd_log = []
        self._expect_write_block = None   # ("single"|"multi", lba)
        self._write_buf = bytearray()
        self._in_data = False
        self.cs_pin = None

    def init(self, baudrate=10_000_000, polarity=0, phase=0):
        self.baudrate = baudrate

    def _queue(self, data):
        self.rx_queue.extend(data)

    def _handle_cmd(self, buf):
        if not (buf[5] & 0x01):
            # Strict SD cards ignore command frames with stop bit == 0
            self._queue(b"\xff" * 20)
            return
        cmd = buf[0] & 0x3F
        arg = (buf[1] << 24) | (buf[2] << 16) | (buf[3] << 8) | buf[4]
        self.cmd_log.append((cmd, arg))
        if not self.present:
            self._queue(b"\xff" * 20)
            return
        if cmd == 0:
            self._queue(b"\x01")
        elif cmd == 8:
            self._queue(b"\x01\x00\x00\x01\xaa")
        elif cmd == 55:
            self._queue(b"\x01")
        elif cmd == 41:
            self._queue(b"\x00")
        elif cmd == 58:
            self._queue(b"\x00\x40\x00\x00\x00")  # CCS=1 (SDHC)
        elif cmd == 9:
            # CSD v2.0: 22-bit C_SIZE across csd[7]&0x3F, csd[8], csd[9]
            c_size = (self.sectors // 1024) - 1
            csd = bytearray(16)
            csd[0] = 0x40
            csd[7] = (c_size >> 16) & 0x3F
            csd[8] = (c_size >> 8) & 0xFF
            csd[9] = c_size & 0xFF
            self._queue(b"\x00\xfe" + bytes(csd) + b"\x00\x00")
        elif cmd == 16:
            self._queue(b"\x00")
        elif cmd == 17:
            blk = self.blocks.get(arg, b"\x00" * 512)
            self._queue(b"\x00\xfe" + blk + b"\x00\x00")
        elif cmd == 18:
            self._queue(b"\x00")
            for k in range(2):
                blk = self.blocks.get(arg + k, b"\x00" * 512)
                self._queue(b"\xfe" + blk + b"\x00\x00")
        elif cmd == 12:
            self._queue(b"\xff\x00\xff")
        elif cmd == 24:
            self._expect_write_block = ("single", arg)
            self._queue(b"\x00")
        elif cmd == 25:
            self._expect_write_block = ("multi", arg)
            self._queue(b"\x00")

    def write(self, data):
        b = bytes(data)
        if self.cs_pin is not None and self.cs_pin.val == 1:
            return
        if self._expect_write_block is not None:
            mode, lba = self._expect_write_block
            if not self._in_data and len(b) == 1 and b[0] in (0xFE, 0xFC):
                self._in_data = True
                self._write_buf = bytearray()
                return
            if not self._in_data and len(b) == 1 and b[0] == 0xFD:
                self._expect_write_block = None
                self._queue(b"\xff")
                return
            if self._in_data:
                self._write_buf.extend(b)
                if len(self._write_buf) >= 514:  # 512 data + 2 CRC
                    self.blocks[lba] = bytes(self._write_buf[:512])
                    self._in_data = False
                    if mode == "multi":
                        self._expect_write_block = ("multi", lba + 1)
                    else:
                        self._expect_write_block = None
                    if self.stuck_busy_on_write:
                        self._queue(b"\x05")  # accepted, then MISO stays 0x00 forever
                    else:
                        self._queue(b"\x05\x00\xff")
                return
        if len(b) == 6 and (b[0] & 0xC0) == 0x40:
            self._handle_cmd(b)
        else:
            # Full-duplex SPI: writing bytes while CS is low clocks out rx_queue
            for _ in range(min(len(b), len(self.rx_queue))):
                self.rx_queue.pop(0)

    def readinto(self, buf, fill=0xFF):
        for i in range(len(buf)):
            if self.rx_queue:
                buf[i] = self.rx_queue.pop(0)
            elif self.stuck_busy_on_write:
                _now_ms[0] += 50  # advance virtual clock so timeout triggers deterministically
                buf[i] = 0x00
            else:
                buf[i] = 0xFF

    def write_readinto(self, out_buf, in_buf):
        self.readinto(in_buf)


def test_init_and_block_roundtrip():
    print("init at 400kHz, data at 10MHz, single and multi-block round-trip")
    spi = FakeSDCardSPI(present=True, sectors=4096)
    cs = FakePin()
    spi.cs_pin = cs
    events = []

    def acquire(rate):
        events.append(("acq", rate))
        spi.init(baudrate=rate)

    def release():
        events.append(("rel", cs.val))

    card = sdcard.SDCard(spi, cs, baudrate=10_000_000, acquire=acquire, release=release)
    check("sectors parsed from CSD v2", card.sectors == 4096, str(card.sectors))
    check("SDHC cdv == 1", card.cdv == 1)
    check("init acquired at 400kHz", events[0] == ("acq", 400_000), str(events))
    check("init released with CS high", events[1] == ("rel", 1), str(events))
    check("ioctl block count", card.ioctl(4, 0) == 4096)
    check("ioctl block size", card.ioctl(5, 0) == 512)
    check("ioctl sync", card.ioctl(3, 0) == 0)

    # Single-block write + read
    events.clear()
    payload = bytes([i & 0xFF for i in range(512)])
    card.writeblocks(7, payload)
    check("write acquired at 10MHz", events[0] == ("acq", 10_000_000), str(events))
    check("write released with CS high", events[-1] == ("rel", 1), str(events))

    out = bytearray(512)
    card.readblocks(7, out)
    check("single-block round-trip matches", bytes(out) == payload)

    # Multi-block write + read (2 blocks = 1024 B)
    payload2 = bytes([(i * 3 + 1) & 0xFF for i in range(1024)])
    card.writeblocks(10, payload2)
    out2 = bytearray(1024)
    card.readblocks(10, out2)
    check("multi-block round-trip matches", bytes(out2) == payload2)

    # idle() sends CMD0 and releases
    events.clear()
    spi.cmd_log.clear()
    card.idle()
    check("idle sends CMD0", spi.cmd_log == [(0, 0)], str(spi.cmd_log))
    check("idle releases with CS high", events[-1] == ("rel", 1), str(events))


    # 64 GB SDXC card (22-bit C_SIZE > 65535)
    sdxc_sectors = 128_000 * 1024  # ~64 GB
    spi64 = FakeSDCardSPI(present=True, sectors=sdxc_sectors)
    cs64 = FakePin()
    spi64.cs_pin = cs64
    card64 = sdcard.SDCard(spi64, cs64, acquire=lambda r: None, release=lambda: None)
    check("64 GB SDXC 22-bit CSD v2 sectors parsed", card64.sectors == sdxc_sectors, str(card64.sectors))


def test_no_card_fails_fast_and_releases():
    print("missing card fails cleanly and always calls release()")
    spi = FakeSDCardSPI(present=False)
    cs = FakePin()
    spi.cs_pin = cs
    released = []
    try:
        sdcard.SDCard(spi, cs, acquire=lambda r: None, release=lambda: released.append(cs.val))
        check("missing card raises OSError", False, "did not raise")
    except OSError:
        check("missing card raises OSError", True)
    check("release called with CS high on missing card", released == [1], str(released))


def test_stuck_busy_write_times_out_instead_of_hanging():
    print("stuck-zero MISO during write times out cleanly (no infinite hang)")
    spi = FakeSDCardSPI(present=True, stuck_busy_on_write=True)
    cs = FakePin()
    spi.cs_pin = cs
    released = []
    card = sdcard.SDCard(spi, cs, acquire=lambda r: None, release=lambda: released.append(cs.val))
    released.clear()
    try:
        card.writeblocks(3, bytearray(512))
        check("stuck-busy write raises OSError", False, "did not raise")
    except OSError as e:
        check("stuck-busy write raises OSError(5)", e.args and e.args[0] == 5, repr(e))
    check("release called with CS high after write timeout", released == [1], str(released))


if __name__ == "__main__":
    test_init_and_block_roundtrip()
    test_no_card_fails_fast_and_releases()
    test_stuck_busy_write_times_out_instead_of_hanging()
    print()
    if _failures:
        print("%d FAILED: %s" % (len(_failures), ", ".join(_failures)))
        sys.exit(1)
    print("all sdcard tests passed")
