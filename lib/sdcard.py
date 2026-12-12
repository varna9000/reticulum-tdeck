# Hardened, zero-allocation SD-over-SPI block driver for shared SPI buses.
#
# Derived from micropython-lib's sdcard.py with four fixes required for
# LilyGO T-Deck (v1 / Plus / Pro), where SD shares SPI1 with display + SX1262:
#   1. Bounded timeouts on every busy-wait (upstream loops forever on MISO=0).
#   2. Zero-allocation readinto/pre-allocated buffers (no per-byte heap churn).
#   3. Fast 400 kHz init with quick no-card bailout (<10 ms when slot empty).
#   4. Unconditional CS-high + 64 trailing 0xFF clocks via try/finally on every
#      path (including errors) so MISO is always tri-stated for SX1262 and the
#      card drops into internal low-power standby.
#   5. Always sets the SD SPI command stop bit (byte 5 bit 0 = 1). Upstream
#      passes crc=0x00, which strict SD cards reject with no response.
#   6. 10 MHz data rate matches _SPI_LORA, so SPI(1) does zero bus teardown
#      between LoRa and SD transactions (machine_hw_spi.c skips re-init when
#      baudrate is unchanged).

import time

try:
    from micropython import const
except ImportError:
    def const(x):
        return x

_R1_IDLE_STATE = const(1 << 0)
_R1_ILLEGAL_COMMAND = const(1 << 2)
_TOKEN_CMD25 = const(0xFC)
_TOKEN_STOP_TRAN = const(0xFD)
_TOKEN_DATA = const(0xFE)

_CMD_POLL_BYTES = const(16)     # SD spec NCR is 0..8 bytes; 16 gives margin
_INIT_TIMEOUT_MS = const(1000)  # ACMD41 ready cap (SD spec max 1 s)
_READ_TIMEOUT_MS = const(200)   # data start token cap (SD spec Nac max 100 ms)
_WRITE_TIMEOUT_MS = const(500)  # block program busy cap (SD spec 250-500 ms)

_FF1 = b"\xff"
_FF2 = b"\xff\xff"
_FF8 = b"\xff\xff\xff\xff\xff\xff\xff\xff"
_FF10 = b"\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff"


class SDCard:
    def __init__(self, spi, cs, baudrate=10_000_000, init_baudrate=400_000,
                 acquire=None, release=None):
        self.spi = spi
        self.cs = cs
        self._baudrate = baudrate
        self._init_baudrate = init_baudrate
        self._acquire_cb = acquire
        self._release_cb = release

        self.cmdbuf = bytearray(6)
        self.dummybuf = bytearray(512)
        for i in range(512):
            self.dummybuf[i] = 0xFF
        self.dummybuf_mv = memoryview(self.dummybuf)
        self.tokenbuf = bytearray(1)
        self._tx1 = bytearray(1)
        self.sectors = 0
        self.cdv = 1

        self.init_card()

    def _acquire(self, baudrate=None):
        rate = self._baudrate if baudrate is None else baudrate
        if self._acquire_cb is not None:
            self._acquire_cb(rate)
        else:
            self.spi.init(baudrate=rate, polarity=0, phase=0)

    def _release(self):
        self.cs(1)
        if self._release_cb is not None:
            self._release_cb()
        else:
            self.spi.write(_FF8)

    def _wait_ready(self, timeout_ms=_WRITE_TIMEOUT_MS):
        """Poll until card stops holding MISO low (busy), with bounded timeout."""
        t0 = time.ticks_ms()
        tb = self.tokenbuf
        while True:
            self.spi.readinto(tb, 0xFF)
            if tb[0] != 0x00:
                return
            if time.ticks_diff(time.ticks_ms(), t0) >= timeout_ms:
                raise OSError(5)

    def init_card(self):
        self.cs.init(self.cs.OUT, value=1)
        self._acquire(self._init_baudrate)
        try:
            # 80+ clock cycles with CS high to enter native/SPI ready state
            self.cs(1)
            self.spi.write(_FF10)

            # CMD0: reset card into SPI idle state (fast bailout if no card)
            for _ in range(5):
                if self._cmd(0, 0, 0x95) == _R1_IDLE_STATE:
                    break
            else:
                raise OSError("no SD card")

            # CMD8: voltage check & v2 detection
            r = self._cmd(8, 0x01AA, 0x87, final=4)
            if r == _R1_IDLE_STATE:
                self._init_card_v2()
            elif r == (_R1_IDLE_STATE | _R1_ILLEGAL_COMMAND):
                self._init_card_v1()
            else:
                raise OSError("unsupported SD card")

            # CMD9: read 16-byte CSD to get sector count
            if self._cmd(9, 0, 0, release=False) != 0:
                raise OSError("no CSD response")
            csd = bytearray(16)
            self._readinto(csd)
            if csd[0] & 0xC0 == 0x40:  # CSD v2.0 (SDHC / SDXC, 22-bit C_SIZE)
                c_size = ((csd[7] & 0x3F) << 16) | (csd[8] << 8) | csd[9]
                self.sectors = (c_size + 1) * 1024
            elif csd[0] & 0xC0 == 0x00:  # CSD v1.0 (SDSC <= 2 GB)
                c_size = (csd[6] & 0x03) << 10 | csd[7] << 2 | csd[8] >> 6
                c_size_mult = (csd[9] & 0x03) << 1 | csd[10] >> 7
                read_bl_len = csd[5] & 0x0F
                capacity = (c_size + 1) * (1 << (c_size_mult + 2)) * (1 << read_bl_len)
                self.sectors = capacity // 512
            else:
                raise OSError("unsupported CSD format")

            # CMD16: set 512-byte block length (required for SDSC)
            if self._cmd(16, 512, 0) != 0:
                raise OSError("can't set 512 block size")
        finally:
            self._release()

    def _init_card_v1(self):
        t0 = time.ticks_ms()
        while True:
            self._cmd(55, 0, 0)
            if self._cmd(41, 0, 0) == 0:
                self.cdv = 512
                return
            if time.ticks_diff(time.ticks_ms(), t0) >= _INIT_TIMEOUT_MS:
                raise OSError("timeout waiting for v1 card")
            time.sleep_ms(10)

    def _init_card_v2(self):
        t0 = time.ticks_ms()
        while True:
            self._cmd(55, 0, 0)
            if self._cmd(41, 0x40000000, 0) == 0:
                self._cmd(58, 0, 0, final=-4)
                ocr = self.tokenbuf[0]
                self.cdv = 1 if (ocr & 0x40) else 512
                return
            if time.ticks_diff(time.ticks_ms(), t0) >= _INIT_TIMEOUT_MS:
                raise OSError("timeout waiting for v2 card")
            time.sleep_ms(10)

    def idle(self):
        """Put card into SPI idle state (CMD0) and release bus with idle clocks."""
        self._acquire(self._baudrate)
        try:
            self.spi.write(_FF1)
            self._cmd(0, 0, 0x95)
        finally:
            self._release()

    def _cmd(self, cmd, arg, crc, final=0, release=True, skip1=False):
        self.cs(0)
        buf = self.cmdbuf
        buf[0] = 0x40 | cmd
        buf[1] = (arg >> 24) & 0xFF
        buf[2] = (arg >> 16) & 0xFF
        buf[3] = (arg >> 8) & 0xFF
        buf[4] = arg & 0xFF
        buf[5] = (crc | 0x01) & 0xFF
        self.spi.write(buf)

        tb = self.tokenbuf
        if skip1:
            self.spi.readinto(tb, 0xFF)

        for _ in range(_CMD_POLL_BYTES):
            self.spi.readinto(tb, 0xFF)
            response = tb[0]
            if not (response & 0x80):
                if final < 0:
                    self.spi.readinto(tb, 0xFF)
                    final = -1 - final
                for _ in range(final):
                    self.spi.write(_FF1)
                if release:
                    self.cs(1)
                    self.spi.write(_FF1)
                return response

        self.cs(1)
        self.spi.write(_FF1)
        return -1

    def _readinto(self, buf):
        self.cs(0)
        tb = self.tokenbuf
        t0 = time.ticks_ms()
        while True:
            self.spi.readinto(tb, 0xFF)
            if tb[0] == _TOKEN_DATA:
                break
            if time.ticks_diff(time.ticks_ms(), t0) >= _READ_TIMEOUT_MS:
                self.cs(1)
                self.spi.write(_FF1)
                raise OSError(5)

        mv = self.dummybuf_mv
        if len(buf) != len(mv):
            mv = mv[:len(buf)]
        self.spi.write_readinto(mv, buf)
        self.spi.write(_FF2)  # discard 16-bit CRC
        self.cs(1)
        self.spi.write(_FF1)

    def _write_block(self, token, buf):
        self.cs(0)
        self._tx1[0] = token
        self.spi.write(self._tx1)
        self.spi.write(buf)
        self.spi.write(_FF2)  # dummy CRC

        tb = self.tokenbuf
        self.spi.readinto(tb, 0xFF)
        if (tb[0] & 0x1F) != 0x05:
            self.cs(1)
            self.spi.write(_FF1)
            raise OSError(5)

        self._wait_ready(_WRITE_TIMEOUT_MS)
        self.cs(1)
        self.spi.write(_FF1)

    def _write_token(self, token):
        self.cs(0)
        self._tx1[0] = token
        self.spi.write(self._tx1)
        self.spi.write(_FF1)
        self._wait_ready(_WRITE_TIMEOUT_MS)
        self.cs(1)
        self.spi.write(_FF1)

    def readblocks(self, block_num, buf):
        nblocks, rem = divmod(len(buf), 512)
        if not nblocks or rem:
            raise ValueError("buffer length must be a non-zero multiple of 512")
        self._acquire(self._baudrate)
        try:
            # Ensure MOSI idles high before selecting card (Kingston/shared-bus quirk)
            self.spi.write(_FF1)
            if nblocks == 1:
                if self._cmd(17, block_num * self.cdv, 0, release=False) != 0:
                    raise OSError(5)
                self._readinto(buf)
            else:
                if self._cmd(18, block_num * self.cdv, 0, release=False) != 0:
                    raise OSError(5)
                offset = 0
                mv = memoryview(buf)
                while nblocks:
                    self._readinto(mv[offset:offset + 512])
                    offset += 512
                    nblocks -= 1
                if self._cmd(12, 0, 0xFF, release=False, skip1=True) != 0:
                    raise OSError(5)
                self._wait_ready(_READ_TIMEOUT_MS)
                self.cs(1)
                self.spi.write(_FF1)
        finally:
            self._release()

    def writeblocks(self, block_num, buf):
        nblocks, rem = divmod(len(buf), 512)
        if not nblocks or rem:
            raise ValueError("buffer length must be a non-zero multiple of 512")
        self._acquire(self._baudrate)
        try:
            self.spi.write(_FF1)
            if nblocks == 1:
                if self._cmd(24, block_num * self.cdv, 0) != 0:
                    raise OSError(5)
                self._write_block(_TOKEN_DATA, buf)
            else:
                if self._cmd(25, block_num * self.cdv, 0) != 0:
                    raise OSError(5)
                offset = 0
                mv = memoryview(buf)
                while nblocks:
                    self._write_block(_TOKEN_CMD25, mv[offset:offset + 512])
                    offset += 512
                    nblocks -= 1
                self._write_token(_TOKEN_STOP_TRAN)
        finally:
            self._release()

    def ioctl(self, op, arg):
        if op == 3:  # SYNC
            return 0
        if op == 4:  # block count
            return self.sectors
        if op == 5:  # block size
            return 512
        return 0
