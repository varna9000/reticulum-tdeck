# MicroPython frozen manifest for T-Deck
# This freezes app .py files into firmware ROM.
#
# Benefits:
#   - Zero filesystem RAM usage (executed from ROM)
#   - Instant import (no filesystem read + parse)
#   - Replaces all .mpy bytecode files
#
# Everything the app imports has to be listed here or be a built-in C module
# (tools/c_modules/) — the VFS image tools/build_vfs.py ships carries only
# main.py, tdeck_config.py and logo.jpg, so an unfrozen import is a device
# that boots and then fails at first use. The codec/crypto modules that used
# to be natmod .mpy files on the filesystem (ed25519_fast, bz2_fast,
# codec2_fast, tjpgd_fast, webp_fast) are built-in C modules now.

# Include the default ESP32-S3 manifest first
include("$(PORT_DIR)/boards/manifest.py")

# Project root — the manifest path is this file's own location.
# makemanifest.py resolves the path before exec, so we can extract it
# from the -v args. Use TDECK_ROOT env var set by build_firmware.sh.
import os
_root = os.environ["TDECK_ROOT"]
# The Reticulum stack + board presets come from the uP-reticulum submodule
# (vendor/uP-reticulum) — run `git submodule update --init` before building.
_vendor = _root + "/vendor/uP-reticulum/firmware"

# --- Entry point ---
# tdeck_node.py is frozen AS main.py, not shipped on the filesystem.
#
# This is what makes an app-only update safe. M5Launcher can install a bare app
# image (no partition table), which leaves the data partition — and therefore
# /rns/identity and the message history — untouched. But the filesystem copy of
# main.py would then stay at the OLD version while every frozen module moved to
# the new one, and main.py is precisely the file that wires callbacks into
# ui.py; a signature change between releases would break the pair. Freezing it
# means the entry point travels with the modules it is coupled to.
#
# pyexec_file_if_exists() consults frozen modules BEFORE the filesystem
# (shared/runtime/pyexec.c), so the frozen copy wins even on a device whose VFS
# still carries an older main.py from a previous release.
#
# Trade-off: main.py is no longer user-editable on the device. tdeck_config.py
# stays on the filesystem and stays editable — sys.path puts '' ahead of
# '.frozen', so a filesystem copy still shadows any frozen one — and that is
# the file users actually change (pins, radio parameters, node name).
import shutil
_stage = _root + "/tools/firmware_build/frozen_stage"
os.makedirs(_stage, exist_ok=True)
shutil.copyfile(_root + "/tdeck_node.py", _stage + "/main.py")
freeze(_stage, "main.py")

# --- Splash logo ---
# splash_logo.pbm is a 1-bit (P4) bitmap of the logo, cropped to its ink.
# P4 rows are packed MSB-first and byte-padded -- exactly framebuf's
# MONO_HLSB -- so the bytes are frozen as-is (splash_logo.W/H/BITS) and the
# splash blits them teal-on-black. No image library needed at build time,
# and app-only installs (Launcher, JTAG slot flashes) carry the logo.
with open(_root + "/splash_logo.pbm", "rb") as _f:
    _pbm = _f.read()
_tok, _i = [], 0
while len(_tok) < 3:                 # magic, width, height; skip # comments
    while _pbm[_i:_i + 1].isspace():
        _i += 1
    if _pbm[_i:_i + 1] == b"#":
        _i = _pbm.index(b"\n", _i)
        continue
    _j = _i
    while not _pbm[_j:_j + 1].isspace():
        _j += 1
    _tok.append(_pbm[_i:_j])
    _i = _j
assert _tok[0] == b"P4", "splash_logo.pbm must be a binary PBM (P4)"
_w, _h = int(_tok[1]), int(_tok[2])
_bits = _pbm[_i + 1:_i + 1 + ((_w + 7) // 8) * _h]
with open(_stage + "/splash_logo.py", "w") as _f:
    _f.write("# Generated at build time from splash_logo.pbm by tdeck_manifest.py\n")
    _f.write("W = %d\nH = %d\nBITS = %r\n" % (_w, _h, _bits))
freeze(_stage, "splash_logo.py")

# --- App modules (top-level) ---
# tdeck_config.py is frozen as a FALLBACK and also shipped on the filesystem.
# sys.path is ['', '.frozen', '/lib'] (py/runtime.c:140-143 then
# ports/esp32/main.c:133), so a filesystem copy still shadows this one and stays
# user-editable — the frozen copy only matters when there is no filesystem.
#
# That case is real: deleting the original app in M5Launcher erases the data
# partition registered to it, taking the whole VFS with it. Without a frozen
# fallback the app died on its very first statement (`from tdeck_config import
# ...`) with no display initialised and no way to say why — a blank screen.
# With it, boot gets far enough to bring up the panel and report the problem.
freeze(_root, "tdeck_config.py")

# --- Board layer ---
# tdeck_node.py no longer hardwires the T-Deck v1: board.py picks a hardware
# module from board_id.py. Which board module gets frozen is chosen by the
# TDECK_BOARD env var that build_firmware.sh exports ("tdeck_v1" by default,
# "tdeck_pro" for `build_firmware.sh --pro`), so one manifest serves both
# images and neither carries the other's hardware layer.
#
# v1: board_id.py is frozen at its checked-in value ("tdeck_v1") and, like
# tdeck_config.py, a filesystem copy still shadows it.
#
# Pro: board_id.py is generated into the stage dir with BOARD = "tdeck_pro",
# the Pro config is frozen as the fallback tdeck_config.py is on the v1, the
# e-ink/keyboard/fuel-gauge drivers come along from lib/, and
# board_geometry_tdeck_pro.py is staged under the name ui.py imports
# (board_geometry) -- exactly what tools/deploy_pro.sh does on the filesystem.
_board = os.environ.get("TDECK_BOARD", "tdeck_v1")
freeze(_root, "board.py")
if _board == "tdeck_pro":
    with open(_stage + "/board_id.py", "w") as _f:
        _f.write('# Generated at build time by tdeck_manifest.py -- see board.py.\n'
                 'BOARD = "tdeck_pro"\n')
    freeze(_stage, "board_id.py")
    freeze(_root, "board_tdeck_pro.py")
    freeze(_root, "tdeck_pro_rev.py")
    freeze(_root, "tdeck_pro_config.py")
    shutil.copyfile(_root + "/board_geometry_tdeck_pro.py",
                    _stage + "/board_geometry.py")
    freeze(_stage, "board_geometry.py")
    freeze(_root + "/lib", "eink_gdeq031t10.py")
    freeze(_root + "/lib", "eink_shim.py")
    freeze(_root + "/lib", "tca8418.py")
    freeze(_root + "/lib", "cst328.py")
    freeze(_root + "/lib", "drv2605.py")
    freeze(_root, "touch_gestures.py")
    freeze(_root, "touch_ui.py")
    freeze(_root, "ui_pro.py")
    freeze(_root + "/lib", "bq27220.py")
elif _board == "tdeck_v1":
    freeze(_root, "board_id.py")
    freeze(_root, "board_tdeck_v1.py")
else:
    raise SystemExit("TDECK_BOARD must be tdeck_v1 or tdeck_pro, not %r" % _board)

freeze(_root, "ui.py")
freeze(_root + "/lib", "sdcard.py")
freeze(_root, "storage_manager.py")
freeze(_root, "power.py")
freeze(_root, "supervise.py")
freeze(_root, "sound.py")
freeze(_root, "dtmf.py")
freeze(_root, "qr.py")
freeze(_root, "es7210.py")
freeze(_root, "micron.py")
freeze(_root, "nomad_browser.py")
freeze(_root, "rnsh_proto.py")
freeze(_root, "rnsh_client.py")
# RRC (Reticulum Relay Chat). tdeck_node imports rrc_client at boot, so all
# four must be frozen or the device fails to start -- the shape of the v1.1.0
# release that shipped without its radio driver.
freeze(_root, "rrc_cbor.py")
freeze(_root, "rrc_proto.py")
freeze(_root, "rrc_client.py")
freeze(_root, "rrc_ui.py")
freeze(_root, "terminal.py")
freeze(_vendor, "lora_boards.py")
freeze(_vendor + "/peripherals", "adc_reader.py")

# --- Fonts ---
# System font (tdeck_node imports this as `font`): Spleen 8x16, BSD-2, in the
# CP437+CP866 slot layout — generated by tools/gen_shell_font.py.
freeze(_root + "/lib", "spleen_8x16.py")
# The original VGA ROM font stays frozen: it is the one-line revert for the
# system font, and gen_shell_font.py's --fallback source for the CP866 slots
# Spleen lacks. Drop it if you're sure you won't go back.
freeze(_root + "/lib", "vga2_8x16_cp866.py")
# Shell terminal fonts (same slot layout, smaller cells). Drop the rungs you
# don't use from both this list and ui._SHELL_FONTS.
#   spleen_6x12 -> 53x16   shell_6x10 -> 53x19
#   shell_5x8   -> 64x24   shell_4x6  -> 80x32
# lib/shell_6x12.py is NOT frozen — it is only the --fallback source used when
# regenerating spleen_6x12.
freeze(_root + "/lib", "spleen_6x12.py")
freeze(_root + "/lib", "shell_6x10.py")
freeze(_root + "/lib", "shell_5x8.py")
freeze(_root + "/lib", "shell_4x6.py")

# --- SX1262 radio driver ---
# micropython-lib's lora / lora-sx126x / lora-sync, vendored verbatim in
# lib/lora (see lib/lora/UPSTREAM.md for versions and provenance). This is
# what urns/interfaces/lora.py imports as `from lora import SX1262`; without
# it the radio never comes up. Pure bytecode, so it freezes like the rest —
# it only ever lived on the filesystem because it arrived via `mip install`.
freeze(_root + "/lib", "lora/__init__.py")
freeze(_root + "/lib", "lora/modem.py")
freeze(_root + "/lib", "lora/sx126x.py")
freeze(_root + "/lib", "lora/sync_modem.py")

# --- urns (Reticulum stack) ---
freeze(_vendor, "urns/__init__.py")
freeze(_vendor, "urns/bz2dec.py")
freeze(_vendor, "urns/buffer.py")
freeze(_vendor, "urns/channel.py")
freeze(_vendor, "urns/const.py")
freeze(_vendor, "urns/destination.py")
freeze(_vendor, "urns/identity.py")
freeze(_vendor, "urns/link.py")
freeze(_vendor, "urns/log.py")
freeze(_vendor, "urns/lxmf.py")
freeze(_vendor, "urns/packet.py")
freeze(_vendor, "urns/resource.py")
freeze(_vendor, "urns/reticulum.py")
freeze(_vendor, "urns/transport.py")
freeze(_vendor, "urns/umsgpack.py")
# Reticulum 1.6 stamps. All four are imported LAZILY (on the first stamped
# announce, path request or link, or the first hardware-SHA slice), so leaving
# one out builds and boots fine and then fails at that first use.
freeze(_vendor, "urns/stamp_check.py")
freeze(_vendor, "urns/stamps.py")
freeze(_vendor, "urns/stamp_hw.py")
freeze(_vendor, "urns/announce_stamps.py")

# --- urns/crypto ---
freeze(_vendor, "urns/crypto/__init__.py")
freeze(_vendor, "urns/crypto/aes.py")
freeze(_vendor, "urns/crypto/ed25519.py")
freeze(_vendor, "urns/crypto/hashes.py")
freeze(_vendor, "urns/crypto/hkdf.py")
freeze(_vendor, "urns/crypto/hmac.py")
freeze(_vendor, "urns/crypto/pkcs7.py")
freeze(_vendor, "urns/crypto/sha512.py")
freeze(_vendor, "urns/crypto/token.py")
freeze(_vendor, "urns/crypto/x25519.py")

# --- urns/crypto/pure25519 ---
freeze(_vendor, "urns/crypto/pure25519/__init__.py")
freeze(_vendor, "urns/crypto/pure25519/_ed25519.py")
freeze(_vendor, "urns/crypto/pure25519/basic.py")
freeze(_vendor, "urns/crypto/pure25519/ed25519_oop.py")
freeze(_vendor, "urns/crypto/pure25519/eddsa.py")

# --- urns/interfaces ---
# e32.py and serial.py are not frozen: the T-Deck has neither an EByte E32
# nor a serial KISS link, and urns imports interface modules lazily by
# configured type (a missing one logs an error, it does not crash). Dropping
# them keeps the app image under the 2 MiB M5Launcher slot. udp.py stays: it
# is urns' default interface when /rns/config.json is unreadable.
freeze(_vendor, "urns/interfaces/__init__.py")
freeze(_vendor, "urns/interfaces/lora.py")
freeze(_vendor, "urns/interfaces/tcp.py")
freeze(_vendor, "urns/interfaces/udp.py")
