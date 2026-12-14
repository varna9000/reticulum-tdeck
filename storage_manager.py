# storage_manager.py
"""SD card on the T-Deck Pro's shared SPI(1) bus.

No machine.SDCard: the card is driven by micropython-lib's sdcard.py over the
SAME SPI object the e-ink panel and LoRa radio use. Every block read/write
takes the bus at SD settings and hands it back at the LoRa clock afterwards.
"""

import os
import sys

VERSION = "sd-shared-1"      # printed at boot: proves this file is the one running

_SD_MOUNT_POINT = "/sd"
_SD_CS_PIN = 48
_SD_BAUD = 4_000_000         # drop to 1_000_000 if reads are flaky

# Public status values. Keep these compatible with the navbar icons.
SD_NONE = 0
SD_MOUNTED = 1
SD_ERROR = 2


class _PinnedSPI:
    """sdcard.py calls spi.init(baudrate=...) with no pins, which can drop the
    pin config on ESP32. Re-add the pins on every init, ignore any positional
    MASTER argument, and expose only the methods sdcard.py uses."""

    def __init__(self, spi, pins):
        self._spi = spi
        self._pins = pins
        self.read = spi.read
        self.readinto = spi.readinto
        self.write = spi.write
        self.write_readinto = spi.write_readinto

    def init(self, *args, **kwargs):
        kwargs.update(self._pins)
        self._spi.init(**kwargs)


class _SharedBusCard:
    """Block device wrapper: takes the shared bus for each operation."""

    def __init__(self, card, acquire, release):
        self._c = card
        self._a = acquire
        self._r = release

    def readblocks(self, n, buf):
        self._a()
        try:
            return self._c.readblocks(n, buf)
        finally:
            self._r()

    def writeblocks(self, n, buf):
        self._a()
        try:
            return self._c.writeblocks(n, buf)
        finally:
            self._r()

    def ioctl(self, op, arg):
        self._a()
        try:
            return self._c.ioctl(op, arg)
        finally:
            self._r()


class StorageManager:

    def __init__(self):
        self._card = None
        self._initialised = False
        self._raw_ok = False

        self.mount_state = SD_NONE
        self.free_mb = None
        self.total_mb = None

        self.last_error = None

    # --- raw block access (kept for compatibility) ---

    def read_blocks(self, block_num, buf):
        if self._card is None:
            return False
        return self._card.readblocks(block_num, buf)

    def write_blocks(self, block_num, buf):
        if self._card is None or self.mount_state == SD_ERROR:
            return False
        return self._card.writeblocks(block_num, buf)

    # --- lifecycle ---

    def initialise(self, board_mod=None, force=False):
        """Mount the card on the shared SPI bus. Call AFTER `import board`
        and BEFORE the LoRa interface starts. Pass the board module."""
        print("[STORAGE] storage_manager", VERSION)

        if self._initialised and not force:
            return self.get_status()

        self.mount_state = SD_NONE
        self.last_error = None
        self.free_mb = None
        self.total_mb = None
        self._raw_ok = False
        
        if board_mod is None:
            print("[STORAGE] called without board; importing it")
            import board as board_mod
        
        spi = getattr(board_mod, "spi", None)
        pins = getattr(board_mod, "SPI_PINS", None)
        if getattr(board_mod, "BOARD", None) != "tdeck_pro" or spi is None or pins is None:
            print("[STORAGE] no shared-SPI SD support on this board")
            self._initialised = True
            return self.get_status()

        def acquire():
            # Display CS high + known state first, then SD settings.
            board_mod.spi_acquire_lora()
            spi.init(baudrate=_SD_BAUD, **pins)

        def release():
            board_mod.spi_acquire_lora()    # LoRa clock, display CS high

        try:
            import vfs
            import sdcard
            from machine import Pin

            cs = Pin(_SD_CS_PIN, Pin.OUT, value=1)

            try:
                vfs.umount(_SD_MOUNT_POINT)
            except OSError:
                pass

            import time
            raw = None
            for attempt in range(2):
                acquire()
                try:
                    raw = sdcard.SDCard(_PinnedSPI(spi, pins), cs, baudrate=_SD_BAUD)
                    break
                except OSError as e:
                    print("[STORAGE] init attempt", attempt + 1, "failed:", e)
                    if attempt == 1:
                        raise
                    time.sleep_ms(300)
                finally:
                    release()

            self._card = _SharedBusCard(raw, acquire, release)

            # Sanity read of block 0 (a FAT boot sector is never all zero)
            buf = bytearray(512)
            self._card.readblocks(0, buf)
            self._raw_ok = any(buf)
            if not self._raw_ok:
                print("[STORAGE] Warning: LBA 0 is all zeros")

            vfs.mount(vfs.VfsFat(self._card), _SD_MOUNT_POINT)
            self.mount_state = SD_MOUNTED
            self.refresh_status()
            print("[STORAGE] SD mounted:", self.total_mb, "MB total,", self.free_mb, "MB free")

        except Exception as err:
            self.last_error = err
            if "no SD card" in str(err):
                # Nothing in the slot: not a fault, so show the empty-card icon
                self.mount_state = SD_NONE
                print("[STORAGE] no SD card inserted")
            else:
                self.mount_state = SD_ERROR
                print("[STORAGE] Mount failed:", repr(err))
                sys.print_exception(err)

        finally:
            try:
                release()
            except Exception:
                pass
            self._initialised = True

        return self.get_status()

    def refresh_status(self):
        """Refresh cached capacity. Touches the card; never call from a UI draw."""
        if self.mount_state != SD_MOUNTED:
            return self.get_status()
        try:
            st = os.statvfs(_SD_MOUNT_POINT)
            bsize = st[0] if st[0] else st[1]
            self.total_mb = (st[2] * bsize) // (1024 * 1024)
            self.free_mb = (st[4] * bsize) // (1024 * 1024)
            self.last_error = None
        except Exception as err:
            print("[STORAGE] Capacity refresh failed:", repr(err))
            self.mount_state = SD_ERROR
            self.free_mb = None
            self.total_mb = None
            self.last_error = err
        return self.get_status()

    def get_status(self):
        """Cached (mount_state, free_mb). No I/O."""
        return self.mount_state, self.free_mb

    def get_details(self):
        return {
            "state": self.mount_state,
            "mounted": self.mount_state == SD_MOUNTED,
            "raw_ok": self._raw_ok,
            "free_mb": self.free_mb,
            "total_mb": self.total_mb,
            "last_error": self.last_error,
        }
    
    def append_line(self, filename, line):
        """Append one line to /sd/chat/<filename>. Returns the byte offset
        where the line starts, or None on failure. Synchronous, never raises."""
        if self.mount_state != SD_MOUNTED:
            return None
        try:
            d = _SD_MOUNT_POINT + "/chat"
            try:
                os.mkdir(d)
            except OSError:
                pass                        # already exists
            path = d + "/" + filename
            try:
                start = os.stat(path)[6]
            except OSError:
                start = 0
            with open(path, "a") as f:
                f.write(line + "\n")
            self._write_fails = 0
            return start
        except Exception as err:
            return self._write_failed(err)

    def update_in_place(self, filename, offset, data):
        """Overwrite len(data) bytes at offset in /sd/chat/<filename>.
        The length never changes, so the rest of the file is untouched."""
        if self.mount_state != SD_MOUNTED:
            return False
        try:
            with open(_SD_MOUNT_POINT + "/chat/" + filename, "r+b") as f:
                f.seek(offset)
                f.write(data)
            self._write_fails = 0
            return True
        except Exception as err:
            self._write_failed(err)
            return False

    def _write_failed(self, err):
        self._write_fails = getattr(self, "_write_fails", 0) + 1
        self.last_error = err
        print("[STORAGE] write failed:", repr(err))
        if self._write_fails >= 3:          # card pulled or dead: stop trying
            self.mount_state = SD_ERROR
        return None