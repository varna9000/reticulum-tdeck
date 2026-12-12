# T-Deck GUI Module
# Async state machine: node list + chat screens
# Diff-based drawing: only redraws changed rows. Async yields between rows.

import time
import gc
import uasyncio as asyncio
from machine import Pin

# Screen states
STATE_NODES    = 0
STATE_CHAT     = 1
STATE_SETTINGS = 2
STATE_IMAGE    = 3
STATE_RECORDING = 4
STATE_BROWSER  = 5
STATE_SHELL    = 6
STATE_RRC_ROOMS = 7
STATE_RRC_CHAT  = 8

# E-ink only: the least time between two redraws nobody asked for. An announce
# that renames a row marks the UI dirty, and on a backbone they can come several
# a second while the list fills; each frame whose rows differ is a ~700 ms panel
# refresh that freezes the event loop, touch included. A frame the user caused
# (a key, a tap, a drag) is never held by this: it goes out on the 50 ms
# throttle as before, and carries whatever changed in the background with it.
BG_REDRAW_MS = 2500

# Node-screen tabs
TAB_MSG = 0
TAB_NET = 1
TAB_SSH = 2
TAB_RRC = 3
N_TABS  = 4

MAX_RRC_HUBS = 16
RRC_SCROLLBACK = 120      # lines kept per session, RAM only
MAX_FAVORITES = 5

# Shell control-key menu (trackball-click overlay — needs no special keyboard
# keys, which the T-Deck lacks: no Esc/Tab/Ctrl/~). (label, kind, payload).
_SHELL_CTRL_ITEMS = (
    ("Ctrl-C   interrupt", "send", b"\x03"),
    ("Ctrl-D   EOF",       "send", b"\x04"),
    ("Ctrl-Z   suspend",   "send", b"\x1a"),
    ("Tab      complete",  "send", b"\t"),
    ("Up       history",   "send", b"\x1b[A"),
    ("Down",               "send", b"\x1b[B"),
    ("Esc",                "send", b"\x1b"),
    ("Line/Char mode",     "mode", None),
    # Label is computed live by _shell_menu_label() — it carries the grid.
    ("Font",               "font", None),
    ("Quit shell",         "quit", None),
    ("Close menu",         "close", None),
)

# Shell terminal fonts, cycled largest-first from the control menu, all in the
# CP437+CP866 slot layout _tb() maps into:
#   spleen_6x12 -> 53x16   shell_6x10 -> 53x19
#   shell_5x8   -> 64x24   shell_4x6  -> 80x32
# Default is Spleen (BSD-2) to match the system font; the denser rungs are X11
# misc-fixed (public domain), which is the only family carrying Cyrillic at
# those sizes. 6x12 is the largest cell that still clears the old 40-column
# grid and divides the 192px body evenly.
_SHELL_FONTS = ("spleen_6x12", "shell_6x10", "shell_5x8", "shell_4x6")

# Settings sub-pages
_SET_MAIN      = 0
_SET_WIFI_SCAN = 1
_SET_WIFI_PASS = 2
_SET_TCP_HOST  = 3
_SET_NODE_NAME = 4
_SET_RADIO     = 5
_SET_LORA      = 6   # editable radio params (freq/bw/sf/cr/tx)
_SET_LORA_FREQ = 7   # numeric entry sub-page for the frequency
_SET_QR        = 8   # our lxma:// contact URI as a QR code (from the Addr row)
_SET_TEXT      = 9   # shared text entry for one form field (see _open_text)

# LoRa radio config: allowed values for the editor. BW cycles through every
# bandwidth the SX1262 has (the exact key set of the sx126x driver's
# configure() table, ascending) -- a mesh on a custom plan may sit on 62.5 or
# 31.25 kHz (issue #9). Free text would only snap to one of these anyway.
# Below 62.5 kHz both radios need TCXO-grade frequency accuracy; a peer on a
# plain 20 ppm crystal is ~17 kHz off at 868 MHz. SF/CR/TX clamp at their
# bounds; freq is stepped or typed in kHz. These are the ranges the driver
# accepts (SF 6-12, CR 4/5-4/8), narrowed to sane mesh values.
_LORA_FIELDS = ("freq_khz", "bw", "sf", "coding_rate", "tx_power")
# The LoRa editor's rows: 0-4 the radio params above, 5-6 the access code
# (issue #20), 7 the Apply & Save row.
_LORA_TEXT_FIELDS = ("networkname", "passphrase")
_LORA_APPLY = 7
# The TCP form's rows: the host, the access code, then 4 = Connect.
_TCP_FIELDS = ("host", "port", "networkname", "passphrase", "ifac_size")
_TCP_CONNECT = 5
# IFAC sizes offered, in bytes (urns' unit); shown in bits, the reference
# config's unit, so "ifac_size = 64" on a server reads as 64 here. 16 is the
# reference TCP default. LoRa is always 8 and has no row for it.
_IFAC_SIZES = (8, 16)
_CODE_LEGEND = "Access code (optional)"
_RAIL_X = 10         # the group bracket's rail, right of the selection marker (x 4-6)
_SPACE = ("", "space", None, True)   # air inside the group (see _draw_form)


def _grouped_after(rows, i, spaces_count=True):
    """Is row i followed by more of its group? A "space" row counts only
    where it has height (spaces_count), else it is looked through."""
    j = i + 1
    while j < len(rows):
        r = rows[j]
        if r[1] != "space" or spaces_count:
            return len(r) > 3 and r[3]
        j += 1
    return False
_LORA_BW_CHOICES = ("7.8", "10.4", "15.6", "20.8", "31.25", "41.7", "62.5",
                    "125", "250", "500")
_LORA_SF_MIN = 7
_LORA_SF_MAX = 12
_LORA_CR_MIN = 5     # 4/5
_LORA_CR_MAX = 8     # 4/8
_LORA_TX_MIN = 0
_LORA_TX_MAX = 22
_LORA_FREQ_STEP = 100      # kHz per trackball step
_LORA_FREQ_MIN = 137000    # kHz — SX1262 usable low end
_LORA_FREQ_MAX = 1020000   # kHz — SX1262 usable high end

# Layout constants. The T-Deck v1 is 320x240 landscape; the T-Deck Pro is
# 240x320 portrait. Everything below is derived from the screen size so one
# layout serves both, and a board with a different panel only has to declare
# its geometry. Absent that module the v1 numbers are reproduced exactly.
try:
    from board_geometry import SCREEN_W, SCREEN_H
except ImportError:
    SCREEN_W = 320
    SCREEN_H = 240
CHAR_W = 8
CHAR_H = 16
COLS = SCREEN_W // CHAR_W        # 40 at 320 wide, 30 at 240
NAV_H = 20        # navbar height (1 row + 4px padding)
NAV_TY = 2        # navbar text y offset (2px top padding)
INPUT_Y = SCREEN_H - CHAR_H      # status bar, flush with the bottom edge
BODY_Y = 26       # main area start (6px gap below navbar for frame line)
SEP_Y = INPUT_Y - 2              # separator line just above the input bar
BODY_ROWS = (SEP_Y - 4 - BODY_Y) // CHAR_H
# Setup's last row index. A 32-hex hash plus its label is exactly 40 columns,
# so a narrower panel (the Pro) gives Addr and Id two rows each.
_SET_MAIN_LAST = 13 if COLS >= 40 else 15
# The Setup rows in the order shown (indices as the Enter handlers know
# them): the two transports, each as "switch, then its settings", the
# sound/feel toggles, then what the deck does on its own, then who you
# are, with the read-only Id last (2026-11-01 UX review). The Pro inserts
# Touch feedback after Keyboard light (ui_pro.SETUP_IDX); its Id is 14
# because the hashes take two rows in 30 columns.
SETUP_ORDER = (0, 1, 3, 10, 9, 4, 5, 6, 7, 8, 11, 2, 12, 13 if COLS >= 40 else 14)
SETUP_ARM_MS = 5000   # a WiFi-off confirm (second Enter / tap) must follow within this
_ADDR_ROWS = 1 if COLS >= 40 else 2      # Setup rows 12.. that are the address
# Touch feedback (the Pro's motor click). Past the last row either layout
# numbers, so the v1 cannot reach it; ui_pro.SETUP_IDX places it.
_SET_HAPTICS = 16
# Save conversations to SD card (both v1 and Pro, shown only when an SD card
# is present at boot).
_SET_SD_CHATS = 17
_SETUP_ORDER_SD = (0, 1, 3, 10, 9, 4, 5, 6, 7, 8, 11, _SET_SD_CHATS, 2, 12, 13 if COLS >= 40 else 14)
_QR_HOLD_MS = 120000                     # QR page keeps the screen on this long

# Row cache slots: the navbar, one per body row, then the footer hint line and
# the input line. The body rows have to scale with the panel or a taller screen
# indexes past the end of the list -- the T-Deck Pro has 17 body rows where the
# v1 has 12. On the v1 these come out 15 / 13 / 14, the constants they replace.
CACHE_ROWS = BODY_ROWS + 3
FOOT_SLOT = BODY_ROWS + 1
INPUT_SLOT = BODY_ROWS + 2

# Scrollbar lane — kept 1px clear of the frame's right corner arm at x=319
SBAR_X = SCREEN_W - 3   # 317
SBAR_W = 2

IMG_GAP = 2   # px of breathing room top/bottom inside an inline image block

# Voice recording
REC_MAX_SECS = 15  # matches tdeck_node _rec_buf sizing

# Data limits
MAX_PEERS = 64
MAX_HISTORY = 30  # per peer
MAX_CACHED_IMAGES = 3  # max JPEG payloads kept in RAM

# Trackball filtering (T-Deck v1 Hall-effect ball; Pro uses nav_event() instead).
# The ball rolls freely with no mechanical detents, and its Hall sensors can
# emit single stray pulses at rest, during a click press, or on the cross-axis
# during a vertical roll:
#   - Vertical: require _TB_V_THRESHOLD pulses within _TB_V_WINDOW_MS per step
#     (absorbs single stray/click-nudge pulses and tames hyper-sensitivity).
#   - Horizontal: require _TB_H_THRESHOLD pulses within _TB_H_WINDOW_MS, lock
#     out horizontal for _TB_V_LOCKOUT_MS after any vertical step, and enforce
#     _TB_H_COOLDOWN_MS after emitting a horizontal event so one deliberate
#     roll never overshoots by two tabs/pages.
#   - Click: suppress ball movement while the button is held down and for
#     _TB_CLICK_SETTLE_MS after release so pressing the ball doesn't shift the
#     row right before/after the click.
_TB_DEBOUNCE_MS = 25          # min gap between vertical pulses (contact/Hall bounce)
_TB_V_THRESHOLD = 2           # vertical pulses per scroll step
_TB_V_WINDOW_MS = 400         # max gap between vertical pulses in one step
_TB_H_PULSE_MS = 25           # min gap between horizontal pulses
_TB_H_THRESHOLD = 4           # horizontal pulses per deliberate L/R gesture
_TB_H_WINDOW_MS = 500         # max gap between horizontal pulses in one gesture
_TB_H_COOLDOWN_MS = 350       # min gap between emitted L/R events
_TB_V_LOCKOUT_MS = 300        # ignore H pulses this long after a V step
_TB_CLICK_SETTLE_MS = 150     # ignore ball roll this long after a click release
# Trackball click held at least this long toggles the device lock
_TB_LONG_PRESS_MS = 700

# Screen power-off timeout options (ms); 0 = never sleep
_SCREEN_TIMEOUT_MS = 10000
# Who lit a dark screen: the last WAKE_TRACE_MAX (ticks_ms, reason) pairs in
# RAM, and the same appended to WAKE_TRACE_PATH on the deck so a wake "for
# no reason" seen on battery can be read back later (v1, 2026-10-10).
WAKE_TRACE_MAX = 16
WAKE_TRACE_PATH = "/rns/wake.txt"
WAKE_TRACE_FILE_MAX = 3000
_TIMEOUT_CHOICES = (10000, 30000, 60000, 0)

# Unicode -> font glyph index for the display driver. The font
# (lib/vga2_8x16_cp866.py) keeps the CP437 base and adds Cyrillic in the
# CP866 slots, plus Bulgarian Ѝ/ѝ at 0xFC/0xFD. Generated together with the
# font by tools/gen_cp866_font.py — keep the two in sync.
_CYR = {0x401: 0xF0, 0x451: 0xF1,   # Ё ё
        0x404: 0xF2, 0x454: 0xF3,   # Є є
        0x407: 0xF4, 0x457: 0xF5,   # Ї ї
        0x40E: 0xF6, 0x45E: 0xF7,   # Ў ў
        0x40D: 0xFC, 0x45D: 0xFD}   # Ѝ ѝ
for _i in range(32):
    _CYR[0x410 + _i] = 0x80 + _i    # А-Я
for _i in range(16):
    _CYR[0x430 + _i] = 0xA0 + _i    # а-п
    _CYR[0x440 + _i] = 0xE0 + _i    # р-я
del _i

# Unicode box-drawing / block-element -> font slot. The CP437 half of the
# slot layout natively holds the single/double box set, the shade blocks and
# the half blocks (0xB0-0xDF, plus ° ∙ · √ ■ at 0xF8-0xFE); the eighth
# blocks and quadrants that modern banner art also uses are synthesized into
# the blank dingbat slots 0x01-0x18 by tools/gen_block_glyphs.py — keep the
# two tables in sync. Heavy (┃━┏…) and rounded (╭╮╯╰) variants alias to
# their single-line slots; ╱╲╳ alias to / \ X.
_GFX = {
    0x00B0: 0xF8, 0x00B7: 0xFA, 0x2219: 0xF9, 0x221A: 0xFB,
    0x2500: 0xC4, 0x2501: 0xC4, 0x2502: 0xB3, 0x2503: 0xB3,
    0x250C: 0xDA, 0x250F: 0xDA, 0x2510: 0xBF, 0x2513: 0xBF,
    0x2514: 0xC0, 0x2517: 0xC0, 0x2518: 0xD9, 0x251B: 0xD9,
    0x251C: 0xC3, 0x2523: 0xC3, 0x2524: 0xB4, 0x252B: 0xB4,
    0x252C: 0xC2, 0x2533: 0xC2, 0x2534: 0xC1, 0x253B: 0xC1,
    0x253C: 0xC5, 0x254B: 0xC5, 0x2550: 0xCD, 0x2551: 0xBA,
    0x2552: 0xD5, 0x2553: 0xD6, 0x2554: 0xC9, 0x2555: 0xB8,
    0x2556: 0xB7, 0x2557: 0xBB, 0x2558: 0xD4, 0x2559: 0xD3,
    0x255A: 0xC8, 0x255B: 0xBE, 0x255C: 0xBD, 0x255D: 0xBC,
    0x255E: 0xC6, 0x255F: 0xC7, 0x2560: 0xCC, 0x2561: 0xB5,
    0x2562: 0xB6, 0x2563: 0xB9, 0x2564: 0xD1, 0x2565: 0xD2,
    0x2566: 0xCB, 0x2567: 0xCF, 0x2568: 0xD0, 0x2569: 0xCA,
    0x256A: 0xD8, 0x256B: 0xD7, 0x256C: 0xCE, 0x256D: 0xDA,
    0x256E: 0xBF, 0x256F: 0xD9, 0x2570: 0xC0, 0x2571: 0x2F,
    0x2572: 0x5C, 0x2573: 0x58, 0x2580: 0xDF, 0x2581: 0x01,
    0x2582: 0x02, 0x2583: 0x03, 0x2584: 0xDC, 0x2585: 0x04,
    0x2586: 0x05, 0x2587: 0x06, 0x2588: 0xDB, 0x2589: 0x07,
    0x258A: 0x08, 0x258B: 0x09, 0x258C: 0xDD, 0x258D: 0x0A,
    0x258E: 0x0B, 0x258F: 0x0C, 0x2590: 0xDE, 0x2591: 0xB0,
    0x2592: 0xB1, 0x2593: 0xB2, 0x2594: 0x0D, 0x2595: 0x0E,
    0x2596: 0x0F, 0x2597: 0x10, 0x2598: 0x11, 0x2599: 0x12,
    0x259A: 0x13, 0x259B: 0x14, 0x259C: 0x15, 0x259D: 0x16,
    0x259E: 0x17, 0x259F: 0x18, 0x25A0: 0xFE,
}

# Single lookup table for _tb()'s hot path: Cyrillic + graphics together.
# _CYR stays separate — _ascii() uses it as its keep-filter for names.
_SLOT_MAP = dict(_CYR)
_SLOT_MAP.update(_GFX)


# Keep displayable chars (ASCII + mapped Cyrillic) and drop everything else,
# control codes included. Spacing is left exactly as the sender wrote it, so
# this is the filter for prose that is meant to be rendered verbatim — a
# hub's space-aligned "/list" table, say. _row() rstrips the tail, so trailing
# padding costs nothing.
def _ascii_keep_spacing(s):
    return ''.join(c for c in s if 32 <= ord(c) < 127 or ord(c) in _CYR)


# The same filter, then whitespace collapsed — for names and other single-line
# labels, where emoji/CJK removal would otherwise leave gaps.
def _ascii(s):
    return ' '.join(_ascii_keep_spacing(s).split())

# Pad string to exact width (no clearing needed)
def _tail(s, width):
    """s, or its tail behind a '<' marker when it is too wide for width
    cells -- the convention the input line uses for a long buffer."""
    if len(s) <= width:
        return s
    return "<" + s[-(width - 1):]


def _pad(s, width=COLS):
    if len(s) >= width:
        return s[:width]
    return s + ' ' * (width - len(s))


try:
    import micropython
    _HOST = False
except ImportError:                  # host tests
    _HOST = True


def _viewer_layout(native, sw, sh, rotate):
    """Target size and orientation for the full-screen viewer.

    native: (w, h) of the image or None. sw, sh: the area available. rotate:
    None to decide, or True/False as the user toggled with `r`. Returns (tw,
    th, rotated), tw x th being the size to decode to BEFORE rotation. The
    decoders stretch to the exact size they are given, so the fit preserves
    aspect and never enlarges. Rotation is chosen when the image's
    orientation differs from the panel's and the turn shows more picture
    -- a landscape photo on the Pro's portrait panel is 240x180 upright and
    far larger turned -- and never for a small image that fits either way."""
    if not native:
        return sw, sh, False
    nw, nh = native

    def fit(bw, bh):
        sc = min(bw / nw, bh / nh, 1.0)
        return max(1, int(nw * sc)), max(1, int(nh * sc))

    up = fit(sw, sh)
    turned = fit(sh, sw)
    if rotate is None:
        rotate = turned[0] * turned[1] > up[0] * up[1]
    if rotate:
        return turned[0], turned[1], True
    return up[0], up[1], False


if _HOST:
    def _rotate90_px(src, dst, w, h):
        s = memoryview(src).cast("H")
        d = memoryview(dst).cast("H")
        for y in range(h):
            dx = h - 1 - y
            for x in range(w):
                d[x * h + dx] = s[y * w + x]
else:
    @micropython.viper
    def _rotate90_px(src: ptr16, dst: ptr16, w: int, h: int):
        # Clockwise: source (x, y) -> destination (h-1-y, x), h-wide rows.
        # 76,800 pixels in bytecode would take seconds; viper, tens of ms.
        for y in range(h):
            dx = h - 1 - y
            si = y * w
            for x in range(w):
                dst[x * h + dx] = src[si + x]


def _rotate90(buf, w, h):
    """A w x h RGB565 buffer rotated 90 degrees clockwise: h wide, w tall.
    Pixels are copied as 16-bit words, so byte order does not matter."""
    out = bytearray(len(buf))
    _rotate90_px(buf, out, w, h)
    return out


def _img_native_size(data):
    """(width, height) from a WebP or JPEG header, or None if unparseable.

    The native decoders stretch to whatever target they're handed, so the
    caller needs the source size to scale to fit *without* upscaling."""
    try:
        if len(data) >= 30 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
            fmt = data[12:16]
            if fmt == b'VP8 ':                       # lossy
                return ((data[26] | (data[27] << 8)) & 0x3FFF,
                        (data[28] | (data[29] << 8)) & 0x3FFF)
            if fmt == b'VP8L' and data[20] == 0x2F:   # lossless
                b = data[21] | (data[22] << 8) | (data[23] << 16) | (data[24] << 24)
                return ((b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1)
            if fmt == b'VP8X':                        # extended
                return (1 + (data[24] | (data[25] << 8) | (data[26] << 16)),
                        1 + (data[27] | (data[28] << 8) | (data[29] << 16)))
            return None
        if len(data) >= 4 and data[0] == 0xFF and data[1] == 0xD8:   # JPEG
            i, n = 2, len(data)
            while i + 9 < n:
                if data[i] != 0xFF:
                    i += 1
                    continue
                m = data[i + 1]
                if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):  # SOFn
                    return ((data[i + 7] << 8) | data[i + 8],
                            (data[i + 5] << 8) | data[i + 6])
                i += 2 + ((data[i + 2] << 8) | data[i + 3])
    except Exception:
        pass
    return None


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


# Wall clock is meaningful only after network time sync (no RTC battery)
def _clock_valid():
    return time.localtime()[0] >= 2024


# Display-only time zone offset in seconds (Setup > Time zone). The RTC stays
# on UTC: urns stamps and checks announce emission times against it.
_TZ = 0


def _fmt_clock():
    t = time.localtime(time.time() + _TZ)
    return "%02d:%02d" % (t[3], t[4])


def _hash_rows(label, h):
    """Setup rows for a 32-hex hash: one row where 40 columns fit it, else
    16 + 16 with the second half under the first."""
    h = h or "?"
    if COLS >= 40:
        return [label + h]
    return [label + h[:16], (" " * len(label) + h[16:]) if h[16:] else ""]


def _tz_label(minutes):
    if not minutes:
        return "UTC"
    a = abs(minutes)
    return "UTC" + ("-" if minutes < 0 else "+") + str(a // 60) + (":%02d" % (a % 60) if a % 60 else "")


def _fmt_time(ts):
    """Message timestamp: HH:MM today, MM-DD HH:MM otherwise. '' if the
    clock wasn't synced when the message was stored."""
    if time.localtime(int(ts))[0] < 2024:
        return ""
    t = time.localtime(int(ts) + _TZ)
    now = time.localtime(time.time() + _TZ)
    if (t[0], t[1], t[2]) == (now[0], now[1], now[2]):
        return "%02d:%02d" % (t[3], t[4])
    return "%02d-%02d %02d:%02d" % (t[1], t[2], t[3], t[4])


def _age(ts):
    """Compact age: now / 5m / 2h / 3d. Blank for a time ahead of the clock
    (the clock jumped) or older than ten years (an unset clock)."""
    if not ts:
        return "?"
    d = int(time.time() - ts)
    if d < 0 or d > 315360000:
        return ""
    if d < 60:
        return "now"
    if d < 3600:
        return str(d // 60) + "min"
    if d < 86400:
        return str(d // 3600) + "h"
    return str(d // 86400) + "d"


def _seen_age(e):
    """A row's age: blank until something was really heard from it. Lookup,
    where a time can simply be unknown, says "?" through _age."""
    return _age(e["seen"]) if e.get("seen") else ""


_ATTACH_MARKS = ("[image", "[voice", "[audio")   # how tdeck_node's markers start
_NEW = b"+"        # the "+ New" row: a key in every tab's key list, never in its table
_NEW_ROWS = ("+ New chat", "+ New node", "+ New shell", "+ New hub")   # by TAB_*
_TAB_ATTRS = (("selected_idx", "node_scroll"), ("net_idx", "net_scroll"),   # by TAB_*: cursor, window
              ("ssh_idx", "ssh_scroll"), ("_rrc_idx", "_rrc_scroll"))
_FAV_TYPES = ("peer", "node", "shell", "hub")   # by TAB_*: the favourites file each tab uses
_EMPTY = (("No chats yet.", "Pick someone heard, or", "wait for a message."),
          ("No nodes yet.", "Pick one heard, or", "add one by hash."),
          ("No shells yet.", "Pick one heard, or", "add one by hash."),
          ("No hubs yet.", "Pick one heard, or", "add one by hash."))

_HEX = "0123456789abcdef"


def _hops(n):
    return str(n) + (" hop" if n == 1 else " hops")


def _icon(rows):
    """Pixel icon -> (width, height, runs): one fill_rect per horizontal run."""
    runs = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x] == "#":
                k = x
                while k < len(row) and row[k] == "#":
                    k += 1
                runs.append((x, y, k - x))
                x = k
            else:
                x += 1
    return len(rows[0]), len(rows), tuple(runs)


# Tab icons, shared by both boards (the Pro's bar and sheet use them too): MSG, NET, RNSH, RRC.
_TAB_ICONS = (
    _icon((".############.", "#............#", "#............#", "#..########..#", "#............#",
           "#............#", "#..#####.....#", "#............#", "#............#", ".############.",
           "...###........", "..###.........", ".###..........", ".#............")),
    _icon(("#########...", "#.......##..", "#.......#.#.", "#.......####", "#..........#", "#..#####...#", "#..........#",
           "#..#######.#", "#..........#", "#..#######.#", "#..........#", "#..#####...#", "#..........#", "############")),
    _icon((".############.", "#............#", "#............#", "#..#.........#", "#...#........#",
           "#....#.......#", "#.....#......#", "#....#.......#", "#...#........#", "#..#...#####.#",
           "#............#", "#............#", "#............#", ".############.")),
    _icon(("...####.......", "..#....#......", "..#....#.###..", "..#....##...#.", "..#....##...#.",
           "...####.#...#.", ".........###..", "..######......", ".#......#.###.", "#........#...#",
           "#........#...#", "#........#...#", "#........#...#", "#........#...#")),
)


_SUBPAGE = _icon(("#...", "##..", "###.", "####", "###.", "##..", "#..."))
_STAR = _icon(("....#....", "....#....", "...###...", "#########", ".#######.",
               "..#####..", "..##.##..", ".##...##.", ".#.....#."))
_ANTENNA = _icon((".#.......#.", "#..#...#..#", "#.#..#..#.#", "#.#.###.#.#",
                  "#..#.#.#..#", ".#...#...#.", ".....#.....", "....###....",
                  "...#.#.#...", "..#..#..#.."))
# The header band's backbone glyphs: the WiFi fan (the link is up), and the
# fan with a "!" badge (WiFi on, the backbone not there: dialing, no server,
# no network). A crossed fan would mean "WiFi off" to anyone with a phone.
_WIFI_ROWS = ("...............", "...............", "....#######....", "..##.......##..", ".#...........#.",
              "#....#####....#", "...##.....##...", "..#.........#..", ".....#####.....", "....#.....#....",
              "...#.......#...", "......###......", ".....#####.....", "......###......", "...............")
_WIFI = _icon(_WIFI_ROWS)
_WIFI_BANG = _icon(tuple((r[:14] + "##.") if y in (7, 8, 9, 10, 11, 13, 14) else (r + "..") for y, r in enumerate(_WIFI_ROWS)))


def band_slots(state, link, lora_online, rssi, snr):
    """The header band's centre: (carrier icon, carrier text, badge). Left,
    what carries the traffic: the fan when the backbone link is up, else
    the antenna with "snr N" (or "FAIL"). Right, the backbone waiting (the
    badged fan) while WiFi is on but not carrying. While a TCP interface is
    still registered but offline (a live link lost its server and urns is
    reconnecting) nothing carries -- LoRa was stopped when the link came
    up, and lora_online is not cleared by that -- so the badged fan stands
    alone; `link` decides that row, lora_online only "FAIL"."""
    if state == "up":
        return _WIFI, "", None
    waiting = state in ("connecting", "no_server", "no_network")
    if waiting and link:
        return _WIFI_BANG, "", None
    if not lora_online:
        text = "FAIL"
    elif rssi is not None:
        text = "snr " + str(snr or 0)
    else:
        text = ""
    return _ANTENNA, text, (_WIFI_BANG if waiting else None)


# The keyboard's mic key (Sym+0), for the DM footer's record hint.
_MIC = _icon(("..###..", ".#####.", ".#####.", ".#####.", ".#####.",
              "#.###.#", "#.....#", ".#...#.", "..###..", "...#...", "..###.."))


def _heard_order(entries, now):
    """Newest first. Before the clock syncs `now` is small and a flash
    entry's saved time is a real epoch far above it: those sort below
    everything stamped by this boot's clock, instead of above it."""
    return sorted(entries, key=lambda e: (e[2] <= now, e[2]), reverse=True)


def match_contacts(snap, q):
    """Find-contact filter: the (dest_hash, name, ts) entries of snap, in
    snap's order, whose name contains q (any case) or -- when q is hex --
    whose hash starts with it. A hex word like "dee" can hit both ways."""
    q = q.lower()
    if not q:
        return list(snap)
    is_hex = all(c in _HEX for c in q)
    return [e for e in snap
            if (is_hex and e[0].hex().startswith(q)) or q in e[1].lower()]


def _sw565(c):
    """Byte-swap an RGB565 colour for framebuf.

    framebuf stores 16-bit pixels in native (little-endian) order and
    blit_buffer() ships the bytes to the panel raw, but the ST7789 wants
    big-endian on the wire. tft.text() hides this by swapping internally
    (_swap_bytes in st7789.c); blit_buffer does not, so we pre-swap here."""
    return ((c << 8) | (c >> 8)) & 0xFFFF


class _SmallText:
    """Small-font text through a framebuf, pushed with one blit_buffer.

    The st7789 driver's text() only handles 8- and 16-pixel-wide fonts; a
    6-wide font through it draws garbage (solid boxes). Same technique as
    _ShellFont: 1-bit MONO_HLSB glyph views over the font's bytes, blitted
    through a 2-colour palette into an RGB565 strip."""

    def __init__(self, mod):
        import framebuf
        self._fbm = framebuf
        self.w = mod.WIDTH
        self.h = mod.HEIGHT
        self._mv = memoryview(bytearray(mod.FONT))
        self._glyphs = [None] * 256
        self._buf = bytearray(SCREEN_W * self.h * 2)
        self._pal = framebuf.FrameBuffer(bytearray(4), 2, 1, framebuf.RGB565)

    def draw(self, tft, slots, x, y, fg, bg):
        n = min(len(slots), (SCREEN_W - x) // self.w)
        if n <= 0:
            return
        w = n * self.w
        fbm = self._fbm
        fb = fbm.FrameBuffer(self._buf, w, self.h, fbm.RGB565)
        b = _sw565(bg)
        fb.fill(b)
        self._pal.pixel(0, 0, b)
        self._pal.pixel(1, 0, _sw565(fg))
        h = self.h
        for i in range(n):
            c = slots[i]
            if c == 0x20:
                continue
            g = self._glyphs[c]
            if g is None:
                g = fbm.FrameBuffer(self._mv[c * h:(c + 1) * h], self.w, h, fbm.MONO_HLSB)
                self._glyphs[c] = g
            fb.blit(g, i * self.w, 0, -1, self._pal)
        tft.blit_buffer(memoryview(self._buf)[:w * h * 2], x, y, w, h)


class _ShellFont:
    """Glyph cache + row compositor for the rnsh terminal.

    The shell deliberately does NOT render through tft.text() or tft.write().
    Both cost one SPI window-set per glyph — measured at ~210us on this board
    — so a body repaint costs 135ms for today's 40x12 text() screen and 565ms
    for 80x32 via write(). Compositing a whole row into a framebuf and pushing
    it with a single blit_buffer() measures 93ms at 64x24 and 102ms at 80x32
    on real shell output: up to five times the characters, still faster than
    the screen it replaces. tft.text() stays in use everywhere else.

    Glyphs are 1-bit MONO_HLSB views over the font module's own bytes, drawn
    through a 2-entry palette. That is ~9ms/screen slower than pre-rendered
    RGB565 sprites, but it lets the foreground vary per cell — which is what
    SGR colour needs, and we declare TERM=vt100 so those codes already arrive.
    """

    def __init__(self, modname, fg, bg, width=SCREEN_W):
        import framebuf
        self._fb = framebuf
        mod = __import__(modname)
        self.name = modname
        self.w = mod.WIDTH
        self.h = mod.HEIGHT
        # width: the pixels the grid may use. The v1 keeps the whole panel
        # (53x16 is documented, and the scroll lane's overlap of the last
        # 6 px column is tolerated); the Pro reserves the lane, since 40
        # columns of 6 px would fill its 240 px exactly and the lane then
        # cuts the last column off.
        self.cols = width // self.w
        self.rows = (BODY_ROWS * CHAR_H) // self.h   # same 192px body
        # One writable copy of the glyph data; per-slot FrameBuffers are
        # memoryview slices over it, built on first use — shell output touches
        # ~95 of the 256 slots and each FrameBuffer object costs ~50 bytes.
        self._glyphdata = bytearray(mod.FONT)
        self._mv = memoryview(self._glyphdata)
        self._glyphs = [None] * 256
        self._rowbuf = bytearray(SCREEN_W * self.h * 2)
        self._rowfb = framebuf.FrameBuffer(self._rowbuf, SCREEN_W, self.h,
                                           framebuf.RGB565)
        self._palbuf = bytearray(4)
        self._pal = framebuf.FrameBuffer(self._palbuf, 2, 1, framebuf.RGB565)
        self.set_colors(fg, bg)

    def set_colors(self, fg, bg):
        self._bg = _sw565(bg)
        self._pal.pixel(0, 0, self._bg)
        self._pal.pixel(1, 0, _sw565(fg))

    def _glyph(self, slot):
        g = self._glyphs[slot]
        if g is None:
            h = self.h
            g = self._fb.FrameBuffer(self._mv[slot * h:(slot + 1) * h],
                                     self.w, h, self._fb.MONO_HLSB)
            self._glyphs[slot] = g
        return g

    def draw_row(self, tft, slots, y):
        """Composite one row of glyph-index bytes (ui._tb output) and push it
        with a single blit_buffer. Spaces are skipped — the row is already
        background — so short lines cost proportionally less."""
        fb = self._rowfb
        fb.fill(self._bg)
        pal = self._pal
        w = self.w
        x = 0
        for s in slots:
            if s != 0x20:
                fb.blit(self._glyph(s), x, 0, -1, pal)
            x += w
        tft.blit_buffer(self._rowbuf, 0, y, SCREEN_W, self.h)


class UI:

    def __init__(self, tft, font, get_key_func, node_name="T-Deck",
                 trackball=True):
        self.tft = tft
        self.font = font
        self.get_key = get_key_func
        self.node_name = node_name

        # Panels that are written directly have nothing to push; an e-ink panel
        # does, and the cost is a ~700 ms refresh. So drawing never touches it
        # and _flush() is called once per rendered screen instead. Resolved
        # once here rather than per redraw.
        self._panel_flush = getattr(tft, "flush", None)
        self._panel_flush_async = getattr(tft, "flush_async", None)
        self._flushing = False
        self._user_redraw = False
        self._force_full_flush = False
        # A tick until which gui_loop leaves a pending redraw alone, or None.
        # The touch layer sets it while a stroke is young: on e-ink a frame
        # started mid-flick costs ~750 ms and is stale when it lands.
        self._redraw_hold = None
        # True from a touch DOWN to its UP (touch_ui keeps it). A background
        # redraw waits for the lift: a refresh started under a finger would
        # land the tap or the first drag step ~700 ms late.
        self._stroke_down = False
        # Footer hints name the gesture the board has: CLICK with a ball,
        # ENT without one (the Pro's keyboard; Enter mirrors the click).
        self._has_trackball = trackball

        # On a 1-bit panel there is no dim: DIM_CYAN and NEON_GREEN both land
        # on the ink side of the shim's luminance threshold (80 and 63 on its
        # 0..187 scale), so an unlit battery segment drawn dim comes out just
        # as black as a lit one and the pack always reads full. Unlit has to be
        # background there. Colour displays keep the dim shade.
        self._mono = bool(getattr(tft, "mono", False))

        # Cyberpunk color palette (RGB565)
        self.YELLOW     = 0xFFE0
        self.BG_DARK    = 0x0821  # very dark blue-grey — main background
        self.NEON_CYAN  = 0x07FF  # primary text, borders
        self.NEON_GREEN = 0x07E0  # "me>" prefix, input prompt, active items
        self.NEON_MAG   = 0xF81F  # unread markers, accents
        self.DIM_CYAN   = 0x0514  # secondary/dimmed text
        self.HEADER_BG  = 0x0011  # very dark blue — navbar background
        self.SEL_BG     = 0x2966  # selection highlight — bright blue tint
        self.TAB_BG     = 0x02AA  # teal — selected tab, and the Find band under it
        self.ORANGE     = 0xFD20  # favourite star
        self.WHITE      = 0xFFFF  # unread-count digits on the magenta pill

        # Small font for secondary text: header, footer, hashes, ages, pill
        # counts. The e-ink shim draws 8px-wide fonts only, so the Pro keeps
        # the main font; every layout below measures with SW/SH, not 6/12.
        self.sfont = font
        self._small = None
        if self._mono:
            # The selection tint is paper on a 1-bit panel, the same as the
            # background, so a selected row could not be told apart. Make it
            # ink instead: the shim draws glyphs on an ink background as
            # paper, so every selected row -- lists, Setup, chat, browser,
            # the RRC panels -- comes out inverted, black with white text.
            self.SEL_BG = 0xFFFF
        else:
            try:
                import spleen_6x12
                self.sfont = spleen_6x12
                self._small = _SmallText(spleen_6x12)
            except ImportError:
                pass            # host tests: no framebuf; text() stands in
        self.SW = getattr(self.sfont, "WIDTH", CHAR_W)
        self.SH = getattr(self.sfont, "HEIGHT", CHAR_H)
        self.BODY_FG    = 0xC618  # light grey — message body text (matches micron)

        # State
        self.state = STATE_NODES
        self.dirty = True
        self._input_dirty = False
        self._prev_state = -1  # force full clear on first draw
        self._state_change_ms = 0  # debounce rapid state flips

        # Row cache: navbar + one slot per body row + footer + input.
        # Compared before drawing — skip SPI if row unchanged.
        # Where the footer hints were last drawn: (state, x0, x1, key bytes
        # or None). Touch boards tap these; nothing else reads it. Tagged
        # with the state because footers are drawn by several cached paths,
        # so a list cleared in one of them could outlive its screen.
        self._hint_zones = []
        # The Pro's actions sheet (ui_pro.py): None, or the tab it is open
        # on. Always None on the v1.
        self._sheet = None
        self._sheet_scroll = 0
        self._tools_up = False        # ui_pro: its toolbar is on the panel
        self._chat_nvis = BODY_ROWS - 1   # chat rows on screen (ui_pro shows fewer: gaps)
        self._setup_up = False        # ui_pro: its Setup main page is on the panel
        self._cache = [''] * CACHE_ROWS
        self._nav_bat_cache = ''
        self._nav_mid_cache = ''

        # Peers: dest_hash_bytes -> {"name": str, "rssi": int,
        #                            "hops": int|None, "via": str|None, "seen": ts}
        self.peers = {}
        self._peer_keys = [_NEW]  # + New row, pins, then most recent first
        self._heard = (set(), set(), set(), set())   # newly heard addresses, by TAB_*
        self.selected_idx = 0
        self.node_scroll = 0
        self._route_cache = ''   # footer route/ping line cache (node list)
        self.ping_status = None  # transient "ping: 2.4s" text
        self._ping_status_ms = 0
        self.ping_pending = False  # True while a ping is awaiting its receipt

        # NET tab: NomadNet nodes
        self.node_tab = 0        # 0 = MSG (LXMF peers), 1 = NET (nomad nodes), 2 = SSH (rnsh)
        self.nomad_nodes = {}    # dest_hash -> {"name": str, "hops": int|None, "seen": ts}
        self._node_keys = [_NEW]     # ordered like _peer_keys
        self.net_idx = 0
        self.net_scroll = 0

        # SSH tab: rnsh listeners
        self.shell_nodes = {}    # dest_hash -> {"name": str, "hops": int|None, "seen": ts}
        self._shell_keys = [_NEW]    # ordered like _peer_keys
        self.ssh_idx = 0
        self.ssh_scroll = 0
        # Manual hex-entry sub-mode, shared by the SSH and RRC tabs: same
        # 32-hex-char destination, same screen, same key handler; the tab in
        # force decides what Enter opens.
        # Find sub-mode, (m) on any tab: typeahead over every heard address of
        # the tab's kind (snapshot taken on open), filtered into _find_res; a
        # full 32-hex hash with no match is added as-is.
        self._find = False
        self._find_q = ""
        self._find_snap = []
        self._find_res = []
        self._find_sel = 0
        self._find_scroll = 0
        # Listening for a hash played as DTMF (0 = the mic key, on an empty
        # query): None, "on" while the mic decodes, "failed" after a timeout.
        self._find_listen = None
        self._listen_digits = 0

        # Shell session (STATE_SHELL)
        self._terminal = None        # terminal.Terminal, created on connect
        self._shell_status = None    # transient status/footer text
        self._shell_line_mode = True # True: local line-edit; False: char-at-a-time
        self._shell_input = bytearray()   # local line buffer (line mode)
        self._shell_at_line_start = True  # for the ~. disconnect escape
        self._shell_escape = False        # saw '~' at line start
        self._shell_view = 0              # scrollback offset from bottom (0 = live)
        self._shell_connected = False
        self._shell_dest = None
        self._shell_menu = False          # control-key menu overlay open?
        self._shell_menu_idx = 0
        self._shell_font = None           # _ShellFont, created on connect
        self._shell_font_idx = 0          # index into _SHELL_FONTS
        self._shell_cache = []            # body-row cache (own grid, own size)

        # Browser page view (STATE_BROWSER)
        self.browser_lines = []   # micron.render() rows of styled spans
        self.browser_links = []   # [(url, label)]
        self.browser_title = ""
        self.browser_path = ""
        self.browser_scroll = 0
        self.browser_cursor = -1  # -1 = inactive, else visible-row index
        self.browser_status = None  # transient status/error footer text
        self._browser_status_until = 0
        self._browser_can_back = False
        self._page_gen = 0        # bumped per page; keys the row cache
        self._browser_link_rows = {}  # visible row -> selected link index
        self._browser_link_sub = 0    # selected link index within a multi-link row

        # Inline page images (colour TFT only). link_idx -> state dict;
        # doc_row -> (link_idx, subrow). Populated by _expand_image_blocks().
        self._page_images = {}
        self._browser_image_rows = {}
        self._img_lru = []          # link_idx order, for decoded-buffer eviction

        # Chat: dest_hash_bytes -> [(is_mine, text, timestamp, status), ...]
        # status: 0=none, 1=pending, 2=delivered, 3=failed
        self.chat_history = {}
        self.chat_scroll = 0
        self.chat_cursor = -1  # -1 = inactive (at bottom), else index into visible lines
        self.selected_peer = None  # dest_hash_bytes of current chat peer

        # Input
        self.cmd_buf = bytearray()

        # Navbar state
        self.bat_v = 0.0
        self.rssi = None
        self.snr = None
        self.lora_online = True
        self.transfer_progress = None  # (received, total) or None
        self._transfer_res = None      # the resource behind transfer_progress
        self._transfer_ms = 0          # ticks of its last progress report
        self._audio_status = None      # None, "decoding", or "playing"
        self._playing_mid = None       # (peer_hash, mid) while that voice clip plays
        self._nav_status_drawn = None  # the status text the navbar last painted
        self._rec_seconds = 0          # recording duration counter (driven by node)
        self._rec_max = REC_MAX_SECS   # max recording length in seconds
        self._rec_level = 0            # live mic peak, 0..10 bar units
        self._rec_warming = False      # True while the ADC warms before capture
        self._rec_warm_secs = 0        # seconds spent warming (driven by node)
        self._progress_dirty = False
        self.announce_flash = 0  # timestamp of last announce flash

        # IRQ counters (written by ISR, drained by main loop)
        self._irq_up = 0
        self._irq_down = 0
        self._irq_click = 0
        self._irq_long_click = 0
        self._irq_left = 0
        self._irq_right = 0
        # ISR debounce/filter state (ticks_ms is ISR-safe; ints only, no allocs)
        self._irq_last_scroll = 0
        self._irq_last_click = 0
        self._irq_last_h = 0
        self._irq_press_ms = 0  # falling edge of the click currently held
        self._irq_pressed = 0   # 1 between a press and its release
        self._irq_v_dir = 0     # +1 up, -1 down, 0 none
        self._irq_v_count = 0
        self._irq_v_fire_ms = 0
        self._irq_v_fired = 0
        self._irq_h_dir = 0     # -1 left, +1 right, 0 none
        self._irq_h_count = 0
        self._irq_h_fire_ms = 0
        self._irq_h_fired = 0
        self._irq_click_ms = 0
        self._irq_click_settle = 0

        # Trackball pins, and the hardware interrupts that feed the counters
        # above. Boards without a trackball pass trackball=False and drive the
        # same counters through nav_event() instead -- on the T-Deck Pro these
        # GPIOs are LoRa CS, GPS PPS, the keyboard interrupt and the
        # vibration motor, so claiming them as pulled-up inputs would break
        # the radio. The click pin needs both edges: press starts the timer,
        # release decides short vs. long (the long-press lock).
        if trackball:
            self._tb_up    = Pin(3, Pin.IN, Pin.PULL_UP)
            self._tb_down  = Pin(15, Pin.IN, Pin.PULL_UP)
            self._tb_left  = Pin(1, Pin.IN, Pin.PULL_UP)
            self._tb_right = Pin(2, Pin.IN, Pin.PULL_UP)
            self._tb_click = Pin(0, Pin.IN, Pin.PULL_UP)
            self._tb_up.irq(trigger=Pin.IRQ_FALLING, handler=self._irq_handler_up)
            self._tb_down.irq(trigger=Pin.IRQ_FALLING, handler=self._irq_handler_down)
            self._tb_click.irq(trigger=Pin.IRQ_FALLING | Pin.IRQ_RISING,
                               handler=self._irq_handler_click)
            self._tb_left.irq(trigger=Pin.IRQ_FALLING, handler=self._irq_handler_left)
            self._tb_right.irq(trigger=Pin.IRQ_FALLING, handler=self._irq_handler_right)
        else:
            self._tb_up = self._tb_down = self._tb_left = None
            self._tb_right = self._tb_click = None

        # Battery voltage comes from adc_reader (board-declared pin/divider,
        # initialized by tdeck_node via adc_reader.init_battery)

        # Unread message tracking: dest_hash -> count
        self.unread = {}

        # Settings state
        self._settings_page = _SET_MAIN
        self._settings_idx = 0
        self._settings_editing = False   # inline option edit mode (trackball v1)
        self._settings_edit_orig = None  # original value saved for cancel
        self._backbone = "off"       # the WiFi row's one state (power.backbone_state), set by the node
        self._setup_armed = -1       # Setup row whose first Enter/tap armed a teardown (-1: none)
        self._setup_armed_ms = 0     # when; the arm expires after SETUP_ARM_MS
        self._wifi_networks = []     # [(ssid, rssi), ...]
        self._wifi_scanning = False
        self._wifi_ssid = ""         # selected SSID for password entry
        self._wifi_connected = False
        self._wifi_ssid_current = ""
        self._wifi_ip = ""
        self._tcp_enabled = False
        self._tcp_target = ""  # "host:port" string, set from saved settings on boot
        # The TCP link's access code as last saved (tdeck_node pushes it via
        # set_tcp_ifac); _tcp_edit is the form's working copy while the page
        # is open, _tcp_field its selected row (0-3 fields, 4 = Connect).
        self._tcp_ifac = {"networkname": "", "passphrase": "", "ifac_size": 16}
        self._tcp_edit = None
        self._tcp_field = 0
        self._text_entry = None   # (title, dict, key, back page, keep on empty Enter)
        self._tcp_default = ""  # "host:port" from TCP_CONFIG, set by tdeck_node.py
        self._settings_scroll = 0
        self._radio_rows = 0  # row count of the radio stats page (for scroll clamp)
        self._volume = 8  # 0-10, synced with sound.volume
        # The keyboard backlight has a preference and a hardware state: the
        # light follows the screen in and out of its inactivity sleep on all
        # boards, while _kbd_bl stays whatever the user chose.
        self._kbd_bl = False      # user preference (restored from settings)
        self._kbd_bl_lit = False  # what the hardware is actually doing
        self._auto_announce = False   # periodic re-announce toggle
        self._wifi_connecting = False  # True while an async WiFi connect is running
        self._wifi_err = ""            # last connect failure note (shown on scan page)
        self._tcp_connecting = False   # True while an async TCP connect is running
        self._screen_timeout_ms = _SCREEN_TIMEOUT_MS  # configurable inactivity sleep
        self._wake_mode = 0  # 0 = messages only, 1 = messages + announces, 2 = never

        # LoRa radio config editor (Settings > LoRa cfg). _lora_cfg mirrors the
        # live interface params (pushed in by tdeck_node.py via set_lora_config);
        # _lora_edit is a working copy held only while the page is open, so
        # backing out without Apply discards. _lora_field is the selected row
        # (0-4 = radio fields, 5-6 = the access code, 7 = the Apply & Save row).
        self._lora_cfg = {"freq_khz": 868000, "bw": "125", "sf": 7,
                          "coding_rate": 5, "tx_power": 14,
                          "networkname": "", "passphrase": ""}
        self._lora_edit = None
        self._lora_field = 0
        self._lora_applying = ""   # "", "applied", or "failed" — transient status
        # The form rows on screen as (y, field), recorded by _draw_form for
        # the touch screen: the forms place their rows at an explicit y, with
        # gaps, so a tap cannot find its row by dividing y by CHAR_H.
        self._form_hits = ()

        # Message ids. Every cache and callback below refers to a message by
        # id, never by list position: trimming history at MAX_HISTORY shifts
        # every position, so positions silently point at the wrong message
        # once a chat fills up. Ids are unique per boot and never reused.
        self._next_mid = 0

        # Image viewer state
        self._image_cache = {}  # (peer_hash, msg_id) -> jpeg/webp bytes
        self._audio_cache = {}  # (peer_hash, msg_id) -> (codec2_bytes, mode)
        self._image_cache_order = []  # LRU order of (peer_hash, msg_id) keys
        self._viewing_image = None  # jpeg_bytes currently displayed
        self._image_drawn = False  # True once JPEG has been blitted
        self._image_rotate = None  # viewer orientation: None = decide, else the r toggle
        self._visible_image_lines = {}  # display_row -> msg_id (populated by draw_chat)
        self._visible_msg_lines = {}    # display_row -> msg_id for ALL messages

        # Chat lines cache (avoids rebuilding word-wrapped lines on every draw)
        self._chat_lines_cache = None
        self._chat_lines_peer = None

        # Screen power management
        self._last_activity = time.ticks_ms()
        self._wake_trace = []           # (ticks_ms, reason) of dark-to-lit wakes
        self._screen_on = True
        self._bl = None  # backlight pin, set by set_backlight()
        self.locked = False  # long-press lock: screen off, all input dropped

        # Node identity/info (set by tdeck_node.py)
        self.my_address = None       # own LXMF address hex string
        self.my_identity_hash = None # own identity hash (for rnsh -a auth lists)
        self.my_lxma_uri = None      # "lxma://<addr>:<pubkey hex>", shown as a QR
        self._qr = None              # (uri, module grid) once encoded
        self._qr_ms = 0              # when the QR page was opened
        self._qr_hold = False        # QR page is still keeping the screen on
        self.get_radio_stats = None  # () -> [(label, value), ...] for radio page

        # Callbacks (set by tdeck_node.py)
        self.on_send = None       # on_send(dest_hash_bytes, text)
        self.on_announce = None   # on_announce()
        self.on_ping = None       # on_ping(dest_hash_bytes)
        self.on_tz = None                # (minutes) -> None — persist the time zone
        self._tz_min = 0
        self.on_contact_snapshot = None  # (tab) -> [(dest_hash, name, ts)], newest first
        self.on_add_contact = None       # (dest_hash) -> None — added by Find; seek a path
        self.on_favorite = None          # (dest_hash, pinned) -> None — keep a pin's key out of urns' cleanup
        self.on_wifi_scan = None      # () -> [(ssid, rssi), ...]
        self.on_wifi_connect = None   # (ssid, password) -> None — async; calls set_wifi_result
        self.on_wifi_disconnect = None # () -> bool: the backbone switch off (link, station, LoRa back)
        self.on_backbone_apply = None # (host, port, ifac) -> None — async; saves, re-dials; calls set_tcp_result
        self.on_node_name = None      # (name) -> None
        self.on_lora_reset = None     # () -> bool
        self.on_lora_config = None    # (params) -> bool — live-apply + persist radio params
        self.on_volume = None         # (level) -> None
        self.on_kbd_backlight = None  # (enabled) -> bool; persists the setting
        self.on_kbd_backlight_drive = None  # (on) -> bool; drives only, no save
        self._haptics = False         # a click for every accepted touch (Pro); off unless saved on
        self.on_haptics = None        # (enabled); persists the setting
        self._sd_present = False      # True when a readable SD card was detected at boot
        self._save_chats_sd = False   # Save conversations to SD card toggle
        self.on_save_chats_sd = None  # (enabled) -> bool | None; persists + mounts/flushes
        self.on_chat_message = None   # (dest, name, mid, is_mine, text, ts, status, has_img, has_aud, image, audio, audio_mode)
        self.on_message_status = None # (dest, mid, status)
        self.on_peer_name = None      # (dest, name)
        self.on_has_media = None      # (dest, mid) -> bool (O(1) SD media index check)
        self.on_load_media = None     # (dest, mid) -> ("img"|"aud", bytes, audio_mode) | None
        self.on_screen_sleep = None   # () -> None; flush pending SD writes before sleep
        self.on_battery = None        # () -> volts | None, set from the board
        self.on_usb_power = None      # () -> bool: external power present, set from the board
        self.ext_power = False        # last on_usb_power() (or the 4.3 V rule without one)
        self.on_audio_play = None     # (codec2_bytes, mode) -> None
        self.on_audio_stop = None     # () -> bool — stop active voice playback
        self.on_record_start = None   # () -> None
        self.on_record_stop = None    # (send: bool) -> None
        self.on_listen_start = None   # () -> None; decode a DTMF hash, then listen_result()
        self.on_listen_stop = None    # () -> None
        self.on_browse = None         # (dest_hash_bytes) -> None — open node index page
        self.on_browse_follow = None  # (url_str) -> None — follow a micron link
        self.on_browse_back = None    # () -> bool — went back (False: at stack bottom)
        self.on_browse_refresh = None # () -> None
        self.on_browser_exit = None   # () -> None — left the browser (free the link)
        self.on_fetch_page_image = None   # (link_idx, src) -> None; async fetch
        self.on_net_seed = None       # () -> None — populate nomad_nodes from storage
        self.on_screen_timeout = None # (ms) -> None — persist inactivity timeout
        self.on_wake_mode = None      # (mode) -> None — persist auto-wake policy
        self.on_auto_announce = None  # (enabled) -> None — start/stop periodic announce
        self.on_delete_peer = None    # (dest_hash_bytes) -> None — forget a peer/node
        # rnsh shell callbacks (wired by tdeck_node.py)
        self.on_shell_connect = None    # (dest_hash, cols, rows) -> None
        self.on_shell_input = None      # (bytes) -> None — send stdin to remote
        self.on_shell_disconnect = None # () -> None — tear down the session
        self.on_shell_seed = None       # () -> None — populate shell_nodes from storage
        self.on_shell_resize = None     # (rows, cols) -> None
        # RRC (Reticulum Relay Chat) callbacks (wired by tdeck_node.py)
        self.on_rrc_connect = None      # (dest_hash) -> None
        self.on_rrc_join = None         # (room, key) -> None
        self.on_rrc_say = None          # (text) -> None
        self.on_rrc_part = None         # () -> None
        self.on_rrc_list = None         # () -> None — re-request /list
        self.on_rrc_disconnect = None   # () -> None
        self.on_rrc_seed = None         # () -> None
        self.on_rrc_mention = None      # (identity_hash) -> "@token" string
        self.on_rrc_cap = None          # () -> composer byte budget (int)

        self.rrc_hubs = {}              # dest_hash -> {"name", "hops", "seen"}
        self._rrc_keys = [_NEW]         # ordered like _peer_keys
        self._rrc_idx = 0
        self._rrc_scroll = 0
        self._rrc_lines = []            # (kind, nick, text), RAM only
        self._rrc_flat = None           # rrc_ui._flatten() cache; None = stale
        self._rrc_nick_colors = {}      # nick -> palette index, this hub session
        self._rrc_scroll_chat = 0
        self._rrc_input = ""
        self._rrc_room = None
        self._rrc_hub_name = None
        self._rrc_members = 0
        self._rrc_members_exact = False  # is the count the room, or just who we saw?
        self._rrc_status = ""
        self._rrc_panel = False         # a panel overlay is open (trackball click)
        self._rrc_panel_kind = "members"  # "members" in a room, "rooms" in the console
        self._rrc_panel_idx = 0
        self._rrc_panel_scroll = 0
        self._rrc_roster = []           # [(identity_hash, nick_or_None), ...]
        self._rrc_rooms = []            # [(bare_name, topic), ...] from /list
        self._rrc_list_seen = False     # has any /list reply ever landed?
        self._rrc_list_ms = 0           # last /list request, for the refresh throttle
        self._rrc_prompt = False

    # --- Screen power management ---

    def set_backlight(self, bl_pin):
        self._bl = bl_pin

    def _drive_kbd_backlight(self, on):
        """Drive the light for a sleep or a wake, leaving the preference alone.

        Deliberately not on_kbd_backlight: that one persists the setting, and
        going through it here would rewrite settings.json on every idle and
        every keypress that wakes the deck.
        """
        cb = self.on_kbd_backlight_drive
        if cb is None or not cb(on):
            return False
        self._kbd_bl_lit = bool(on)
        return True

    def toggle_kbd_backlight(self):
        """Alt+B. Goes through the preference so the Settings screen agrees,
        the choice is persisted, and sleep/wake keep tracking it."""
        return self.set_kbd_backlight_pref(not self._kbd_bl)

    def restore_kbd_backlight(self, on):
        """Boot: write the saved preference to the keyboard, on OR off.

        The v1 keyboard is its own MCU and keeps its backlight state across
        an S3 restart; M5Launcher leaves it lit (issue #10). Only driving an
        ON here, and trusting the keyboard to power up dark, let that light
        survive a saved OFF. Drives without persisting: the setting is what
        we are restoring from. Returns False when the write was refused, in
        which case the recorded state is left as it was.
        """
        on = bool(on)
        if not self._drive_kbd_backlight(on):
            return False
        self._kbd_bl = on
        return True

    def set_kbd_backlight_pref(self, on):
        """The user changed the setting: persist it, and match the hardware."""
        on = bool(on)
        if self.on_kbd_backlight is None or not self.on_kbd_backlight(on):
            return False
        self._kbd_bl = on
        self._kbd_bl_lit = on
        return True

    def note_user_input(self):
        """Record that the next redraw is the user's doing (a key press, a
        trackball move), not an announce's or a timer's. The e-ink shim
        saves its whole-panel flash for those redraws; see eink_shim.flush.
        kbd_loop calls this; tests do too."""
        self._user_redraw = True

    def _flush(self):
        """Push a completed frame to the panel, where the panel needs it.

        Every call site sits between spi_acquire_display() and
        spi_release_display(), because on e-ink this is the transfer.
        """
        user = self._user_redraw
        full = self._force_full_flush
        self._user_redraw = False
        self._force_full_flush = False
        if self._panel_flush is not None:
            self._panel_flush(force_full=full, user=user)

    async def _flush_async(self):
        """Async push for e-ink: the panel driver acquires/releases SPI around
        its own short transfers and yields to uasyncio while BUSY is low."""
        user = self._user_redraw
        full = self._force_full_flush
        self._user_redraw = False
        self._force_full_flush = False
        if self._panel_flush_async is not None:
            self._flushing = True
            try:
                await self._panel_flush_async(force_full=full, user=user)
            finally:
                self._flushing = False
        elif self._panel_flush is not None:
            self._panel_flush(force_full=full, user=user)

    def _redraw_held(self, now):
        """True while the touch layer has asked gui_loop to wait (see
        _redraw_hold). The hold ends itself: nothing can leave it set."""
        h = self._redraw_hold
        if h is None:
            return False
        if time.ticks_diff(now, h) >= 0:
            self._redraw_hold = None
            return False
        return True

    def _redraw_due(self, now):
        """Should gui_loop draw the pending full redraw on this pass?

        The 50 ms frame throttle (120 in the shell) and the touch layer's
        hold apply to every redraw. On the Pro a redraw the user did not
        cause -- an announce, a received message, the clock -- also waits
        BG_REDRAW_MS since the last frame and for any finger to lift, so an
        announce storm costs one refresh every few seconds, not one each.
        The model is live throughout; only the panel is lazy.
        """
        if not self.dirty or self._redraw_held(now):
            return False
        since = time.ticks_diff(now, self._last_draw)
        if since <= (120 if self.state == STATE_SHELL else 50):
            return False
        if _pro is not None and not self._user_redraw:
            return not self._stroke_down and since >= BG_REDRAW_MS
        return True

    def wake_screen(self, force=False, why=None):
        # One guard for every wake source — including the message/announce
        # wakes tdeck_node.py fires from the RX path. Only unlocking forces.
        if self.locked and not force:
            return
        if not self._screen_on:
            self._trace_wake(why)
            if self._bl:
                self._bl.value(1)
            self._screen_on = True
            self.dirty = True
            self._cache = [''] * CACHE_ROWS
            # The shell keeps its own row cache; without this the rows the
            # sleep screen painted over stay "already drawn" and the sleep
            # text survives the wake in the terminal window.
            self._shell_cache = [''] * len(self._shell_cache)
            if self._bl is None:
                # Replacing the sleep screen: a whole-panel change, done as a
                # full refresh so the sleep text leaves no ghost.
                self._force_full_flush = True
                # The image viewer draws once and then idles: without this
                # the sleep screen stays on the panel after a wake there.
                self._image_drawn = False
            if self._kbd_bl and not self._kbd_bl_lit:
                self._drive_kbd_backlight(True)
        self._last_activity = time.ticks_ms()

    def _trace_wake(self, why):
        """Record who lit a dark screen; see WAKE_TRACE_PATH. Never raises."""
        why = why or "?"
        now = time.ticks_ms()
        self._wake_trace.append((now, why))
        if len(self._wake_trace) > WAKE_TRACE_MAX:
            del self._wake_trace[0]
        try:
            try:
                with open(WAKE_TRACE_PATH) as f:
                    old = f.read()
            except OSError:
                old = ""
            body = old + "%d %d %s\n" % (int(time.time()), now, why)
            if len(body) > WAKE_TRACE_FILE_MAX:
                body = body[-WAKE_TRACE_FILE_MAX:]
                body = body[body.find("\n") + 1:]
            with open(WAKE_TRACE_PATH, "w") as f:
                f.write(body)
        except Exception:
            pass

    def set_sd_available(self, present):
        """Show or hide the Setup 'Save conversations to SD' row."""
        present = bool(present)
        if self._sd_present == present:
            return
        self._sd_present = present
        if not present and self._settings_idx == _SET_SD_CHATS:
            self._settings_idx = 11
        if ((self.state == STATE_SETTINGS and self._settings_page == _SET_MAIN)
                or self.state == STATE_CHAT):
            self._cache = [''] * CACHE_ROWS
            self.dirty = True

    def _setup_order(self):
        return _SETUP_ORDER_SD if self._sd_present else SETUP_ORDER

    def sleep_screen(self):
        if self._screen_on:
            if self._bl:
                self._bl.value(0)
            self._screen_on = False
            if self._kbd_bl_lit:
                self._drive_kbd_backlight(False)
            if self.on_screen_sleep is not None:
                try:
                    self.on_screen_sleep()
                except Exception:
                    pass
            if self._bl is None:
                self._draw_sleep_screen()

    def _draw_sleep_screen(self):
        """A panel with no backlight (e-ink) keeps showing whatever was on it,
        so a sleeping deck looks awake, and the key that wakes it -- which the
        kbd loop swallows -- looks ignored. Show that it sleeps instead. The
        full refresh here doubles as the ghost clear for the frame that was
        up, and the wake redraw is forced full so none of this lingers."""
        acquire = getattr(self, "_spi_acquire", None)
        release = getattr(self, "_spi_release", None)
        if acquire:
            acquire()
        try:
            self.tft.fill(self.BG_DARK)
            if _pro is not None:
                _pro.draw_sleep(self)     # name, "asleep since", unread box, battery
            else:
                mid = SCREEN_H // 2
                self._center_text(self.node_name[:COLS], mid - 3 * CHAR_H, self.NEON_CYAN)
                if _clock_valid():
                    self._center_text(_fmt_clock(), mid - CHAR_H, self.DIM_CYAN)
                self._center_text("sleeping", mid + CHAR_H, self.NEON_CYAN)
                self._center_text("press any key", mid + 3 * CHAR_H, self.DIM_CYAN)
            self._force_full_flush = True
            self._flush()
        finally:
            if release:
                release()
        self._cache = [''] * CACHE_ROWS
        self._shell_cache = [''] * len(self._shell_cache)

    def power_off_screen(self):
        """The last frame before the deck cuts its own battery (power.py
        LowBattery -> board.power_off): e-ink keeps it for free, so it says
        what happened and what brings the deck back. A whole-panel refresh;
        nothing will draw after it."""
        acquire = getattr(self, "_spi_acquire", None)
        release = getattr(self, "_spi_release", None)
        if acquire:
            acquire()
        try:
            self.tft.fill(self.BG_DARK)
            mid = SCREEN_H // 2
            self._center_text("battery empty", mid - 2 * CHAR_H, self.NEON_CYAN)
            self._center_text("%.2fV" % self.bat_v, mid, self.DIM_CYAN)
            self._center_text("plug in to charge", mid + 2 * CHAR_H, self.DIM_CYAN)
            self._force_full_flush = True
            self._flush()
        finally:
            if release:
                release()

    def lock(self):
        """Blank the screen and ignore input until the next trackball click.
        Sounds, unread counters and the radio keep running."""
        self.locked = True
        self.sleep_screen()

    def unlock(self):
        self.locked = False
        self.wake_screen(force=True, why="unlock")
        self._cache = [''] * CACHE_ROWS  # row caches are stale after the screen blanked
        self.dirty = True

    # --- Drawing helpers ---

    @staticmethod
    def _tb(text):
        """Convert text to glyph-index bytes for the display driver (one
        glyph per byte — a str would be consumed as UTF-8 and mangle
        anything > 0x7F). ASCII and raw CP437 positions (like the \\xfb
        checkmark) pass through; Cyrillic transcodes via _CYR into the
        vga2_8x16_cp866 slots; anything unmapped renders as '?'."""
        if isinstance(text, str):
            return bytes([o if o < 0x80 else _SLOT_MAP.get(o, o if o < 0x100 else 0x3F)
                          for o in [ord(c) for c in text]])
        return text

    @staticmethod
    def _hint_key(k):
        """The key a footer hint names, as handle_key() takes it; None for a
        hint that names no single key (e.g. "U/D")."""
        if isinstance(k, tuple):
            return b'0'                    # the mic icon: Sym+0
        if k == "CLICK":
            return "click"                 # the click gesture: Enter on most
                                           # screens, but the keys menu in the shell
        if k in ("ENT", "ENTER"):
            return b'\r'
        if k == "BKSP":
            return b'\x08'
        if len(k) == 1:
            return k.lower().encode()
        return None

    def _draw_hints(self, hints, prefix=""):
        """Footer hotkeys in the node-list style, e.g. (R)eload (BKSP)back:
        brackets and label dim cyan, the key neon green. `hints` holds
        (key, rest) or (key, rest, optional) tuples; optional ones are
        dropped, last first, until the row fits COLS -- so the 30-column
        Pro loses a nicety instead of clipping the exit key. A plain-text
        `prefix` (e.g. "link 3/12 ") goes first. Clears the row; returns the
        x just past the last hint's trailing space."""
        hints = list(hints)

        def width():
            return len(prefix) + sum(len(h[0]) + len(h[1]) + 3 for h in hints) - 1

        i = len(hints) - 1
        while width() > COLS and i >= 0:
            if len(hints[i]) > 2 and hints[i][2]:
                hints.pop(i)
            i -= 1
        self.tft.fill_rect(0, INPUT_Y, SCREEN_W, CHAR_H, self.BG_DARK)
        self._hint_zones = []
        x = 0
        if prefix:
            self.tft.text(self.font, self._tb(prefix), 0, INPUT_Y, self.DIM_CYAN, self.BG_DARK)
            x = len(prefix) * CHAR_W
        for h in hints:
            x = self._hint_at(h[0], h[1], x)
        return x

    def _hint_at(self, k, rest, x):
        """One (KEY)rest footer hint at x; returns x past it and a space.
        k may be an icon tuple (see _icon) drawn in one cell, e.g. _MIC."""
        self.tft.text(self.font, "(", x, INPUT_Y, self.DIM_CYAN, self.BG_DARK)
        if isinstance(k, tuple):
            self.tft.fill_rect(x + CHAR_W, INPUT_Y, CHAR_W, CHAR_H, self.BG_DARK)
            self._bitmap(k, x + CHAR_W + (CHAR_W - k[0]) // 2,
                         INPUT_Y + (CHAR_H - k[1]) // 2, self.NEON_GREEN)
            kw = 1
        else:
            self.tft.text(self.font, k, x + CHAR_W, INPUT_Y, self.NEON_GREEN, self.BG_DARK)
            kw = len(k)
        self.tft.text(self.font, ")" + rest, x + (kw + 1) * CHAR_W, INPUT_Y,
                      self.DIM_CYAN, self.BG_DARK)
        end = x + (kw + len(rest) + 2) * CHAR_W
        self._hint_zones.append((self.state, x, end, self._hint_key(k)))
        return end + CHAR_W

    @staticmethod
    def _marker_span(text, keyword):
        """Locate a '[keyword...]' marker in a chat row and return
        (start_col, length). Tolerates trailing metadata like '[voice 3s]'.
        Returns (-1, 0) when absent."""
        p = text.find("[" + keyword)
        if p < 0:
            return (-1, 0)
        e = text.find("]", p)
        if e < 0:
            return (p, len(text) - p)
        return (p, e - p + 1)

    def _draw_row_cached(self, idx, text, y, fg, bg=None):
        """Draw row only if content changed. Returns True if drawn.

        The stored key for an empty row is ' ' (never ''): '' doubles as
        the invalidation marker, and if it also matched empty text, blank
        rows would be skipped right after a cache wipe — leaving stale
        pixels from a previous page (e.g. radio stats rows under a shorter
        settings menu)."""
        if _pro is not None and idx == 1 and y == BODY_Y and self.state == STATE_SETTINGS:
            return _pro.sub_header(self, text)   # a "< title" band a finger can tap
        key = text or ' '
        if self._cache[idx] == key:
            return False
        self._cache[idx] = key
        self._row(text, y, fg, bg)
        return True

    def _row(self, text, y, fg, bg=None):
        """Draw a row and erase to full width — overwrites old content, no
        flicker. Glyph compositing in the C driver costs ~220us per cell,
        so padding with trailing spaces made every row pay for all COLS
        cells; drawing the bare text and erasing the tail with fill_rect
        (SPI-only, ~6x cheaper than space glyphs) roughly halves a typical
        scroll frame."""
        if bg is None:
            bg = self.BG_DARK
        g = self._tb(text[:COLS].rstrip()) if text else b''
        if g:
            self.tft.text(self.font, g, 0, y, fg, bg)
        w = len(g) * CHAR_W
        if w < SCREEN_W:
            self.tft.fill_rect(w, y, SCREEN_W - w, 16, bg)

    def _sdraw(self, text, x, y, fg, bg):
        """Small-font text with its top at y."""
        if self._small:
            self._small.draw(self.tft, self._tb(text), x, y, fg, bg)
        else:
            self.tft.text(self.sfont, self._tb(text), x, y, fg, bg)

    def _stext(self, text, x, y, fg, bg=None):
        """Small-font text vertically centred in the 16px row at y."""
        self._sdraw(text, x, y + (CHAR_H - self.SH) // 2, fg, bg or self.BG_DARK)

    def _bitmap(self, icon, x, y, c):
        for dx, dy, w in icon[2]:
            self.tft.fill_rect(x + dx, y + dy, w, 1, c)

    def _pill_w(self, n):
        """Width of the unread pill for count n (see _pill)."""
        return len(str(min(n, 99))) * self.SW + 6     # 3px either side

    def _pill(self, n, xr, y, bg):
        """Magenta unread-count pill ending at x=xr in the row at y; returns
        its width. Two digits max (99), small font, white digits."""
        t = str(min(n, 99))
        w = self._pill_w(n)
        x = xr - w
        top = y + (CHAR_H - self.SH) // 2
        self.tft.fill_rect(x, top, w, self.SH, self.NEON_MAG)
        self._sdraw(t, x + 3, top, self.WHITE, self.NEON_MAG)
        for cx in (x, x + w - 1):          # rounded ends
            self.tft.fill_rect(cx, top, 1, 1, bg)
            self.tft.fill_rect(cx, top + self.SH - 1, 1, 1, bg)
        return w

    def _text(self, text, x, y, fg, bg=None):
        """Draw text at pixel position."""
        self.tft.text(self.font, self._tb(text), x, y, fg, bg or self.BG_DARK)

    def _draw_input_line(self, inp):
        """Draw the '> ...' input at the bottom, showing the tail of a long
        buffer with a '<' continuation marker so typing past the visible
        width stays visible (the caret is always the last cell)."""
        self._hint_zones = []     # this line is text now, not hints
        avail = COLS - 3  # cols after "> ", minus 1 for the caret
        text_padded = _pad(_tail(inp, avail) + "_", COLS - 2)
        self.tft.text(self.font, "> ", 0, INPUT_Y, self.NEON_GREEN, self.BG_DARK)
        self.tft.text(self.font, self._tb(text_padded), 2 * CHAR_W, INPUT_Y,
                      self.NEON_CYAN, self.BG_DARK)

    def _draw_frame(self):
        """Neon body frame — top/bottom rails + short corner arms. Drawn last
        each redraw (over content) so it stays crisp on every screen and the
        corners never get chewed by full-width rows or the scrollbar."""
        if _pro is not None and (self.state in (STATE_NODES, STATE_CHAT, STATE_RECORDING,
                                               STATE_BROWSER, STATE_SHELL, STATE_RRC_ROOMS, STATE_RRC_CHAT)
                                 or (self.state == STATE_SETTINGS and self._settings_page == _SET_MAIN)):
            return      # the Pro's Concept 3 screens have their own clean inset rules
        _cx = self.NEON_CYAN
        _L = 12  # corner arm length
        _top = NAV_H                  # right under the navbar, no gap
        _bot = BODY_Y + BODY_ROWS * CHAR_H + 1
        self.tft.fill_rect(0, _top, SCREEN_W, 1, _cx)
        self.tft.fill_rect(0, _bot, SCREEN_W, 1, _cx)
        self.tft.fill_rect(0, _top, 1, _L, _cx)
        self.tft.fill_rect(SCREEN_W - 1, _top, 1, _L, _cx)
        self.tft.fill_rect(0, _bot - _L + 1, 1, _L, _cx)
        self.tft.fill_rect(SCREEN_W - 1, _bot - _L + 1, 1, _L, _cx)

    # --- Navbar ---

    def _nav_state(self):
        """What the header shows, for both boards: (battery text, bars 0-3,
        clock, status, fan, antenna, antenna text, announce flash). status is
        "" or the bracketed audio text / "RX n/total"; fan and antenna are
        icons or None; the clock is "--:--" until the mesh time is synced."""
        # On external power say so; a bare voltage there reads like a bug.
        # And 0.0V is an unknown, not a flat pack.
        if self.ext_power:
            bat = "USB"
        elif self.bat_v <= 0.0:
            bat = "--"
        else:
            bat = "{:.1f}V".format(self.bat_v)
        bars = 3 if self.bat_v > 3.9 else (2 if self.bat_v > 3.6 else (1 if self.bat_v > 3.3 else 0))
        ann = bool(self.announce_flash and time.ticks_diff(time.ticks_ms(), self.announce_flash) < 2000)
        status = ""
        if self._audio_status:
            status = "[" + self._audio_status + "]"
        elif self.transfer_progress:
            status = "RX " + str(self.transfer_progress[0]) + "/" + str(self.transfer_progress[1])
        ic, text, badge = band_slots(self._backbone, self._tcp_enabled, self.lora_online, self.rssi, self.snr)
        ant = ic if ic is _ANTENNA else None
        fan = badge if ant else ic
        clock = _fmt_clock() if _clock_valid() else "--:--"
        return bat, bars, clock, status, fan, ant, text, ann

    def audio_status_shown(self):
        """True once the navbar on the panel shows the current _audio_status.
        tdeck_node waits for this before work that starves the GUI task (the
        playback thread's I2S writes, the codec2 decode): a status set right
        before it was painted only when that work had finished."""
        want = "[" + self._audio_status + "]" if self._audio_status else ""
        return self._nav_status_drawn == want

    def draw_navbar(self):
        """Battery on the left, the clock on the right, WiFi, LoRa and the
        announce flash packed leftwards from it; sending / RX / FAIL centred."""
        if _pro is not None:
            return _pro.draw_navbar(self)
        bat, bl, clock, status, fan, ant, text, ann = self._nav_state()
        key = clock + status + text + bat + str(bl) + ("W" if fan is _WIFI else "B" if fan else "") \
            + ("A" if ant else "") + (">" if ann else "")
        self._nav_status_drawn = status   # painted below, or already on the panel (same key)
        if self._cache[0] == key:
            return
        self._cache[0] = key
        hb = self.HEADER_BG
        sw = self.SW
        ny = (NAV_H - self.SH) // 2
        bad = not self._tcp_enabled and not self.lora_online
        col = self.NEON_MAG if bad else self.DIM_CYAN
        self.tft.fill_rect(0, 0, SCREEN_W, NAV_H, hb)
        x = SCREEN_W - 4 - 5 * sw
        self._sdraw(clock, x, ny, self.NEON_CYAN, hb)
        # Packed from the clock leftwards, 10 px between items: whichever of
        # WiFi and LoRa is showing sits next to the clock.
        fail = text == "FAIL"
        if fan:
            x -= 10 + 17                # the fan's slot also fits its "!" form
            self._bitmap(fan, x, (NAV_H - fan[1]) // 2, col)
        if ant:
            t = "" if status or fail else text
            x -= 10 + ant[0] + (4 + len(t) * sw if t else 0)
            self._bitmap(ant, x, (NAV_H - ant[1]) // 2, col)
            if t:
                self._sdraw(t, x + ant[0] + 4, ny, col, hb)
        if ann and not status:
            x -= 10 + 3 * sw
            self._sdraw(">>>", x, ny, self.NEON_MAG, hb)
        mid = status[:27] or ("FAIL" if fail else "")
        if mid:
            self._sdraw(mid, (SCREEN_W - len(mid) * sw) // 2, ny, col if fail else self.NEON_CYAN, hb)
        gr = self.NEON_GREEN
        self.tft.fill_rect(1, 4, 26, 12, gr)
        self.tft.fill_rect(2, 5, 24, 10, hb)
        self.tft.fill_rect(27, 7, 2, 6, gr)
        for i in range(3):
            self.tft.fill_rect(3 + 8 * i, 6, 7, 8, gr if bl > i else (self.BG_DARK if self._mono else self.DIM_CYAN))
        self._sdraw(bat, 4 * CHAR_W, ny, gr, hb)

    # --- Node list screen ---

    def _tab_counts(self):
        """The four tab counts, counted from the tables (so a sentinel row in
        a key list never inflates them); MSG carries a * when anything is
        unread."""
        un = 0
        for v in self.unread.values():
            un += v
        return (str(len(self.peers)) + ("*" if un else ""),
                str(len(self.nomad_nodes)),
                str(len(self.shell_nodes)),
                str(len(self.rrc_hubs)))

    def _draw_tab_bar(self):
        """The tab bar: an icon and a count in each of four cells, as on the Pro."""
        if _pro is not None:
            return _pro.draw_tab_bar(self)
        counts = self._tab_counts()
        ck = str(self.node_tab) + ("F" if self._find else "") + "/".join(counts)
        if self._cache[1] == ck:
            return
        self._cache[1] = ck
        bg = self.BG_DARK
        top = NAV_H + 1
        line = BODY_Y + CHAR_H - 1
        cw = SCREEN_W // 4
        self.tft.fill_rect(0, top, SCREEN_W, line - top + 1, bg)
        for i in range(4):
            act = i == self.node_tab
            x = i * cw
            if act:
                self.tft.fill_rect(x, top, cw, line - top + (1 if self._find else 0), self.TAB_BG)
            fg = self.NEON_GREEN if act else self.DIM_CYAN
            ic = _TAB_ICONS[i]
            s = counts[i]
            tx = x + (cw - (ic[0] + 4 + len(s) * CHAR_W)) // 2
            self._bitmap(ic, tx, top + (line - top - ic[1]) // 2, fg)
            self.tft.text(self.font, s, tx + ic[0] + 4, BODY_Y - 2, fg, self.TAB_BG if act else bg)
        if not self._find:
            self.tft.fill_rect(0, line, SCREEN_W, 1, self.DIM_CYAN)

    def _new_row_label(self):
        n = len(self._heard[self.node_tab])
        if not n:
            return "search or add by hash"
        return ("99+" if n >= 100 else str(n)) + " newly heard"

    def _chat_cols(self, key):
        """(name, preview, age) of a chat row."""
        e = self.peers[key]
        name = _ascii(e.get("name") or "?")
        if name == "?":
            name = "? " + key.hex()[:8]
        hist = self.chat_history.get(key)
        if not hist:
            return name, "", ""
        m = hist[-1]
        # Whitespace first: the filter would delete a newline and join the
        # words. Sliced first: this runs per visible row on every draw.
        t = _ascii(" ".join(m[1][:64].split()))
        if (m[4] or m[5]) and t[:6] not in _ATTACH_MARKS:
            t = (("[image] " if m[4] else "[voice] ") + t).rstrip()
        return name, ("me: " + t if m[0] else t), _age(m[2])

    def _draw_list_rows(self, keys, table, scroll, sel_idx):
        """Every tab's list body, 11 rows below the tab bar: name, unread
        pill (MSG) and age; the hash and hops live in the footer."""
        sw = self.SW
        age_r = SCREEN_W - 8
        msg = self.node_tab == TAB_MSG
        empty = len(keys) == 0 or (len(keys) == 1 and keys[0] == _NEW)
        for i in range(BODY_ROWS - 1):
            y = BODY_Y + (i + 1) * CHAR_H
            ci = i + 2
            idx = scroll + i
            if idx >= len(keys):
                if empty and i in (4, 5, 6):
                    t = _EMPTY[self.node_tab][i - 4]
                    self._draw_row_cached(ci, t.center(COLS), y, self.NEON_CYAN if i == 4 else self.DIM_CYAN)
                else:
                    self._draw_row_cached(ci, "", y, self.NEON_CYAN)
                continue
            key = keys[idx]
            sel = idx == sel_idx
            bg = self.SEL_BG if sel else self.BG_DARK
            if key == _NEW:
                t = self._new_row_label()
                ck = "+" + ("\x01" if sel else "") + str(self.node_tab) + t
                if self._cache[ci] != ck:
                    self._cache[ci] = ck
                    self._row("  " + _NEW_ROWS[self.node_tab], y, self.YELLOW if sel else self.NEON_GREEN, bg)
                    self._stext(t, age_r - len(t) * sw, y, self.YELLOW if sel else self.DIM_CYAN, bg)
                    if sel:
                        self.tft.fill_rect(0, y, 3, CHAR_H, self.NEON_MAG)
                continue
            e = table[key]
            if msg:
                name, _, age = self._chat_cols(key)
            else:
                name = _ascii(e.get("name") or "?")
                age = _seen_age(e)
            fav = e.get("fav") == True
            uc = self.unread.get(key, 0) if msg else 0
            tx = age_r - 5 * sw
            # Names stop at the unread column on every row, pill or not.
            name = name[:(tx - 14 - self._pill_w(10) - 4 - 16) // CHAR_W]
            ck = ("\x01" if sel else "") + name + "\x00" + age + str(uc) + ("*" if fav else "")
            if self._cache[ci] == ck:
                continue
            self._cache[ci] = ck
            self._row("  " + name, y, self.YELLOW if sel else self.NEON_CYAN, bg)
            if age:
                self._stext(age, age_r - len(age) * sw, y, self.YELLOW if sel else self.DIM_CYAN, bg)
            if uc:
                self._pill(uc, tx - 14, y, bg)
            if fav:
                self._bitmap(_STAR, 3, y + (CHAR_H - _STAR[1]) // 2, self.ORANGE)
            if sel:
                self.tft.fill_rect(0, y, 3, CHAR_H, self.NEON_MAG)

    def draw_node_list(self):
        if _pro is not None:
            return _pro.draw_node_list(self)
        self._draw_tab_bar()
        _rows = BODY_ROWS - 1
        if self._find:
            self._draw_find()
            return
        if self.node_tab == TAB_MSG:
            keys, table, scroll, idx = self._peer_keys, self.peers, self.node_scroll, self.selected_idx
        elif self.node_tab == TAB_NET:
            keys, table, scroll, idx = self._node_keys, self.nomad_nodes, self.net_scroll, self.net_idx
        elif self.node_tab == TAB_RRC:
            keys, table, scroll, idx = self._rrc_keys, self.rrc_hubs, self._rrc_scroll, self._rrc_idx
        else:  # TAB_SSH
            keys, table, scroll, idx = self._shell_keys, self.shell_nodes, self.ssh_scroll, self.ssh_idx
        self._draw_list_rows(keys, table, scroll, idx)
        _total = len(keys)
        _scroll = scroll

        # Scroll indicator on right edge (below the tab bar)
        _track_h = _rows * CHAR_H
        self.tft.fill_rect(SBAR_X, BODY_Y + CHAR_H, SBAR_W, _track_h, self.BG_DARK)
        if _total > _rows:
            _bar_h = max(6, _track_h * _rows // _total)
            _bar_y = BODY_Y + CHAR_H + _scroll * _track_h // _total
            self.tft.fill_rect(SBAR_X, _bar_y, SBAR_W, _bar_h, self.DIM_CYAN)

        # Footer hints — drawn once per state/tab change (frame is drawn
        # centrally by draw()).
        _nf_key = "NF" + str(self.node_tab)
        if self._cache[FOOT_SLOT] != _nf_key:
            self._cache[FOOT_SLOT] = _nf_key
            self.tft.fill_rect(0, INPUT_Y, SCREEN_W, CHAR_H, self.BG_DARK)
            # One footer for every tab; hotkeys in the main font, capitals.
            # (P)ing and (D)el still work on MSG but go unadvertised: only
            # urns nodes answer probes, so ping times out on Sideband/MeshChat.
            x = self._draw_hints((("A", "nnc"), ("S", "etup"), ("F", "av"), ("M", "new")))
            self._foot_x = x - CHAR_W
            self._route_cache = ''

        # Dynamic footer info in the small font, right-aligned with a one-char
        # margin, clear of the hints: transient ping result (MSG), else the
        # selected entry's hash and hops, e.g. "a1b2c3d4 2 hops". The rows
        # carry no hash, so this is where it is read.
        info = ""
        if self.node_tab == TAB_MSG and self.ping_status:
            info = self.ping_status
        elif idx < len(keys):
            entry = table.get(keys[idx])
            if entry:
                info = (keys[idx].hex()[:8] + " "
                        + (_hops(entry["hops"]) if entry.get("hops") else "")).rstrip()
        sw = self.SW
        x0 = getattr(self, "_foot_x", 0) + sw
        room = (SCREEN_W - sw - x0) // sw
        info = info[:room]
        if self._route_cache != info:
            self._route_cache = info
            self.tft.fill_rect(x0, INPUT_Y, SCREEN_W - x0, CHAR_H, self.BG_DARK)
            self._stext(info, SCREEN_W - sw - len(info) * sw, INPUT_Y, self.DIM_CYAN)

    # --- Browser page view ---

    def draw_browser(self):
        # Header row: node name left, page path right (dim), separator
        title = "> " + _ascii(self.browser_title)[:20]
        path = self.browser_path
        if len(path) > 16:
            path = "..." + path[-13:]
        cache_key = title + path
        if _pro is not None:
            # The band every Pro screen has: "< title" (a tap there leaves).
            _hdr_prev = self._cache[1]
            _pro.rrc_header(self, "< " + self.browser_title, path)
            if self._cache[1] != _hdr_prev:
                self.tft.fill_rect(0, _pro.CHAT_HDR_Y + _pro.CHAT_HDR_H, SCREEN_W, _pro.BROWSER_Y - (_pro.CHAT_HDR_Y + _pro.CHAT_HDR_H), self.BG_DARK)
                _bot = _pro.BROWSER_Y + _pro.BROWSER_ROWS * CHAR_H
                self.tft.fill_rect(0, _bot, SCREEN_W, _pro.BROWSER_DOCK_Y - _bot, self.BG_DARK)
        elif self._cache[1] != cache_key:
            self._cache[1] = cache_key
            self.tft.text(self.font, self._tb(_pad(title)), 0, BODY_Y, self.NEON_CYAN, self.BG_DARK)
            self.tft.text(self.font, ">", 0, BODY_Y, self.NEON_GREEN, self.BG_DARK)
            px = (COLS - len(path) - 1) * CHAR_W
            self.tft.text(self.font, self._tb(path), px, BODY_Y, self.DIM_CYAN, self.BG_DARK)
        if _pro is None:
            self.tft.fill_rect(0, BODY_Y + CHAR_H - 1, SCREEN_W, 1, self.DIM_CYAN)

        _rows = self._browser_rows()
        _y0 = _pro.BROWSER_Y if _pro is not None else (BODY_Y + CHAR_H)
        _pad_x = _pro.BROWSER_PAD_X if _pro is not None else 0
        _max_cols = _pro.BROWSER_COLS if _pro is not None else COLS
        lines = self.browser_lines
        max_scroll = max(0, len(lines) - _rows)
        if self.browser_scroll > max_scroll:
            self.browser_scroll = max_scroll
        visible = lines[self.browser_scroll:self.browser_scroll + _rows]
        if self.browser_cursor >= len(visible):
            self.browser_cursor = len(visible) - 1

        self._browser_link_rows = {}
        for i in range(_rows):
            y = _y0 + i * CHAR_H
            ci = i + 2
            if i < len(visible):
                d = self.browser_scroll + i
                if d in self._browser_image_rows:
                    li, subrow = self._browser_image_rows[d]
                    img = self._page_images.get(li)
                    st = img["state"] if img else "failed"
                    ck = "img:%d:%d:%d:%s" % (self._page_gen, li, subrow, st)
                    if self._cache[ci] == ck:
                        continue
                    self._cache[ci] = ck
                    self._draw_image_row(li, subrow, y)   # defined in Task 8
                    continue
                spans = visible[i]
                row_links = self._browser_row_links(d)
                hl = (i == self.browser_cursor)
                sel_li = None
                if row_links:
                    if hl:
                        if self._browser_link_sub >= len(row_links):
                            self._browser_link_sub = len(row_links) - 1
                        sel_li = row_links[self._browser_link_sub]
                        self._browser_link_rows[i] = sel_li
                    else:
                        self._browser_link_rows[i] = row_links[0]
                # On Pro e-paper, only a focused LINK changes row appearance (never a full-row black bar).
                eff_hl = (hl and sel_li is not None) if _pro is not None else hl
                ck = (str(self._page_gen) + ":" + str(d)
                      + ((":h" + (str(sel_li) if sel_li is not None else "")) if eff_hl else ""))
                if self._cache[ci] == ck:
                    continue
                self._cache[ci] = ck
                if _pro is not None:
                    self.tft.fill_rect(0, y, SBAR_X, CHAR_H, self.BG_DARK)
                    for col, text, fg, bg, link in spans:
                        if col >= _max_cols:
                            continue
                        t_draw = text[:_max_cols - col]
                        if not t_draw:
                            continue
                        sx = _pad_x + col * CHAR_W
                        sw = len(t_draw) * CHAR_W
                        if eff_hl and link == sel_li:
                            # Tight rounded pill around ONLY the focused link span
                            if bg == self.BG_DARK:
                                _pro._rrect_fill(self.tft, max(2, sx - 2), y, min(SBAR_X - 2 - max(2, sx - 2), sw + 4), CHAR_H, self.SEL_BG, 2)
                                self.tft.text(self.font, self._tb(t_draw), sx, y, self.BG_DARK, self.SEL_BG)
                            else:
                                _pro._rrect_fill(self.tft, max(2, sx - 2), y, min(SBAR_X - 2 - max(2, sx - 2), sw + 4), CHAR_H, self.BG_DARK, 2)
                                self.tft.text(self.font, self._tb(t_draw), sx, y, self.NEON_CYAN, self.BG_DARK)
                        else:
                            self.tft.text(self.font, self._tb(t_draw), sx, y, fg, bg)
                            if link is not None:
                                # Style A: subtle 1 px dotted underline under every unfocused link span
                                _pro.draw_dotted_underline(self.tft, sx, y + CHAR_H - 1, sw, fg)
                else:
                    row_bg = self.SEL_BG if hl else self.BG_DARK
                    self.tft.text(self.font, _pad(""), 0, y, self.NEON_CYAN, row_bg)
                    multi = hl and len(row_links) > 1
                    for col, text, fg, bg, link in spans:
                        # span bg wins (e.g. h1 bar); default bg follows highlight
                        bg_use = row_bg if bg == self.BG_DARK else bg
                        fg_use = fg
                        if multi and link == sel_li:
                            if self._mono:
                                fg_use = self.WHITE
                                bg_use = self.BG_DARK
                            else:
                                fg_use = self.YELLOW
                        self.tft.text(self.font, self._tb(text), col * CHAR_W, y, fg_use, bg_use)
                    # Cursor accent bar (magenta on link rows, dim otherwise)
                    if hl:
                        ac = self.NEON_MAG if i in self._browser_link_rows else self.DIM_CYAN
                        self.tft.fill_rect(0, y, 3, CHAR_H, ac)
            else:
                if _pro is not None:
                    if self._cache[ci] != "":
                        self._cache[ci] = ""
                        self.tft.fill_rect(0, y, SBAR_X, CHAR_H, self.BG_DARK)
                else:
                    self._draw_row_cached(ci, "", y, self.NEON_CYAN)

        # Scroll indicator on right edge (below the header)
        _track_h = _rows * CHAR_H
        self.tft.fill_rect(SBAR_X, _y0, SBAR_W, _track_h, self.BG_DARK)
        if len(lines) > _rows:
            _bar_h = max(6, _track_h * _rows // len(lines))
            _bar_y = _y0 + self.browser_scroll * _track_h // len(lines)
            self.tft.fill_rect(SBAR_X, _bar_y, SBAR_W, _bar_h, self.DIM_CYAN)

        # Footer: transient status/error, link position, else key hints
        if _pro is not None:
            _li = self._browser_link_rows.get(self.browser_cursor)
            _on_link = _li is not None and bool(self.browser_links)
            _pos = ("%d/%d " % (_li + 1, len(self.browser_links))) if _on_link else ""
            _pro.draw_browser_footer(self, _pos, _on_link)
            return
        if self.browser_status:
            foot = self.browser_status[:COLS]
            if self._cache[FOOT_SLOT] != foot:
                self._cache[FOOT_SLOT] = foot
                self._hint_zones = []
                self.tft.text(self.font, self._tb(_pad(foot)), 0, INPUT_Y,
                              self.NEON_MAG, self.BG_DARK)
            return
        _li = self._browser_link_rows.get(self.browser_cursor)
        if _li is not None and self.browser_links:
            pos = "%d/%d " % (_li + 1, len(self.browser_links))
            if COLS >= 40:
                pos = "link " + pos
            fkey = "\x02" + pos
            hints = (("CLICK", "open"), ("BKSP", "back"))
        else:
            pos = ""
            fkey = "\x02"
            hints = (("R", "eload", True), ("N", "ext"), ("P", "rev"), ("BKSP", "back"))
        if self._cache[FOOT_SLOT] != fkey:
            self._cache[FOOT_SLOT] = fkey
            self._draw_hints(hints, pos)

    def _draw_image_row(self, li, subrow, y):
        img = self._page_images.get(li)
        self.tft.fill_rect(0, y, SCREEN_W, CHAR_H, self.BG_DARK)
        if img is None:
            return
        if img["state"] == "idle":
            img["state"] = "loading"
            if self.on_fetch_page_image:
                self.on_fetch_page_image(li, img["src"])
        n = BODY_ROWS - 1
        mid = n // 2
        if img["state"] in ("idle", "loading") and subrow == mid:
            self._center_text("loading image...", y, self.DIM_CYAN)
        elif img["state"] == "failed" and subrow == mid:
            self._center_text("[image failed]", y, self.NEON_MAG)
        if img["state"] == "ready" and img["buf"] is not None:
            n = BODY_ROWS - 1
            block_h = n * CHAR_H
            voff = (block_h - img["h"]) // 2          # centre vertically
            row_top = subrow * CHAR_H
            top = max(row_top, voff)
            bot = min(row_top + CHAR_H, voff + img["h"])
            if bot > top:
                src_y = top - voff
                strip_h = bot - top
                xoff = (SCREEN_W - img["w"]) // 2
                off = src_y * img["w"] * 2
                strip = memoryview(img["buf"])[off:off + strip_h * img["w"] * 2]
                self.tft.blit_buffer(strip, xoff, y + (top - row_top),
                                     img["w"], strip_h)

    # --- Chat screen ---

    def _chat_max_scroll(self):
        """How many lines the chat can be scrolled back."""
        if _pro is not None:
            return _pro.chat_max_scroll(self)
        return max(0, len(self._build_chat_lines()) - (BODY_ROWS - 1))

    def _invalidate_chat_lines(self):
        """Invalidate cached chat lines — call when messages change."""
        self._chat_lines_cache = None

    def _build_chat_lines(self):
        """Build word-wrapped display lines for current chat.
        Returns list of (is_mine, text, is_first, suffix_len, status, msg_id, has_image, has_audio)"""
        if self.selected_peer is None:
            return []

        # Return cached result if still valid
        if self._chat_lines_cache is not None and self._chat_lines_peer == self.selected_peer:
            return self._chat_lines_cache
        if _pro is not None:
            self._chat_lines_cache = _pro.chat_lines(self)
            self._chat_lines_peer = self.selected_peer
            return self._chat_lines_cache

        # 1 pending, 2 delivered, 3 failed, 4 queued (route discovery),
        # 5 sent — awaiting delivery proof (DIRECT transfers)
        _suffix_map = {1: " ..", 2: " \xfb", 3: " !", 4: " ~", 5: " >"}
        msgs = self.chat_history.get(self.selected_peer, [])
        lines = []
        for msg in msgs:
            is_mine = msg[0]
            text = msg[1]
            status = msg[3]
            has_image = msg[4]
            has_audio = msg[5]
            mid = msg[6]
            if is_mine:
                prefix = "me> "
            else:
                peer = self.peers.get(self.selected_peer)
                pname = _ascii(peer.get("name") or "?")[:8]
                prefix = pname + "> "
            # Reserve space for suffix on last wrapped line
            suffix = _suffix_map.get(status, "") if is_mine else ""
            width = COLS - len(suffix) if suffix else COLS
            # A message keeps the line breaks its sender typed: each
            # paragraph wraps on its own (an empty one is a blank row), the
            # prefix goes on the first. _wrap_text() wraps one paragraph.
            wrapped = []
            for k, para in enumerate(text.replace("\r", "").split("\n")):
                wrapped.extend(self._wrap_text((prefix if k == 0 else "") + para, width))
            if suffix:
                wrapped[-1] = wrapped[-1] + suffix
            for j, wl in enumerate(wrapped):
                # status_suffix_len: how many chars of suffix on this line
                slen = len(suffix) if (suffix and j == len(wrapped) - 1) else 0
                lines.append((is_mine, wl, j == 0, slen, status, mid, has_image, has_audio))
        self._chat_lines_cache = lines
        self._chat_lines_peer = self.selected_peer
        return lines

    def draw_chat(self):
        # Chat header row: "< PeerName" left, "[hash]" right
        if _pro is not None:
            return _pro.draw_chat(self)
        peer = self.peers.get(self.selected_peer)
        pname = _ascii(peer.get("name") or "?")[:20] if peer else "?"
        phash = "[" + self.selected_peer.hex()[:8] + "]"
        header = "< " + pname
        cache_key = header + phash
        if self._cache[1] != cache_key:
            self._cache[1] = cache_key
            self.tft.text(self.font, self._tb(_pad(header)), 0, BODY_Y, self.NEON_CYAN, self.BG_DARK)
            self.tft.text(self.font, "<", 0, BODY_Y, self.NEON_GREEN, self.BG_DARK)
            hx = (COLS - len(phash) - 1) * CHAR_W
            self.tft.text(self.font, phash, hx, BODY_Y, self.DIM_CYAN, self.BG_DARK)
        # Separator under header
        self.tft.fill_rect(0, BODY_Y + CHAR_H - 1, SCREEN_W, 1, self.DIM_CYAN)

        lines = self._build_chat_lines()
        _chat_rows = BODY_ROWS - 1  # 11 rows for messages

        # Clamp scroll. Max is total-_chat_rows so the top-most position still
        # fills the window with lines[0:_chat_rows]; scrolling further would
        # shrink the view and make messages vanish off the bottom.
        total = len(lines)
        max_scroll = max(0, total - _chat_rows)
        if self.chat_scroll > max_scroll:
            self.chat_scroll = max_scroll

        # Apply scroll — show last N lines, scrollable up
        view_end = max(0, total - self.chat_scroll)
        view_start = max(0, view_end - _chat_rows)
        visible = lines[view_start:view_end]

        # Track which visible lines have images/audio
        self._visible_image_lines = {}  # display_row -> msg_id
        self._visible_audio_lines = {}  # display_row -> msg_id
        self._visible_msg_lines = {}    # display_row -> msg_id (all messages)

        # Clamp chat_cursor to visible range
        if self.chat_cursor >= len(visible):
            self.chat_cursor = len(visible) - 1

        _status_color = {1: self.YELLOW, 2: self.NEON_GREEN, 3: self.NEON_MAG,
                         4: self.DIM_CYAN, 5: self.YELLOW}
        for i in range(_chat_rows):
            y = BODY_Y + (i + 1) * CHAR_H
            ci = i + 2  # cache index (1=header, 2..12=chat rows)
            if i < len(visible):
                is_mine, text, is_first, slen, status, mid, has_image, has_audio = visible[i]

                # Track image/audio lines for click detection
                if has_image and is_first:
                    self._visible_image_lines[i] = mid
                if has_audio and is_first:
                    self._visible_audio_lines[i] = mid
                self._visible_msg_lines[i] = mid

                is_highlighted = (i == self.chat_cursor)
                in_cache = self._has_image(self.selected_peer, mid) if has_image and is_first else True
                audio_ok = self._has_audio(self.selected_peer, mid) if has_audio and is_first else True

                # Cache check: skip row if text, highlight, or expiry state unchanged
                ck = text + ("\x01" if is_highlighted else "\x00") + ("\x02" if not (in_cache and audio_ok) else "")
                if self._cache[ci] == ck:
                    continue
                self._cache[ci] = ck

                row_bg = self.SEL_BG if is_highlighted else self.BG_DARK

                self._row(text, y, self.BODY_FG, row_bg)
                if is_highlighted:
                    # Accent bar in the left margin, as Setup and the node list
                    # draw. The tinted row background is the only other cue,
                    # and on the 1-bit panel SEL_BG is paper like BG_DARK, so
                    # without this the cursor is invisible there and alt+E/X
                    # appear to do nothing until the view finally scrolls.
                    self.tft.fill_rect(0, y, 3, CHAR_H, self.NEON_MAG)
                if is_first:
                    if is_mine:
                        self.tft.text(self.font, text[:4], 0, y, self.NEON_GREEN, row_bg)
                    else:
                        gt = text.find(">")
                        if gt >= 0:
                            self.tft.text(self.font, self._tb(text[:gt + 1]), 0, y, self.NEON_MAG, row_bg)
                    # Image rendering
                    if has_image:
                        img_pos, img_len = self._marker_span(text, "image")
                        if img_pos >= 0:
                            seg = text[img_pos:img_pos + img_len]
                            if not in_cache:
                                # Expired: dim + strikethrough
                                self.tft.text(self.font, self._tb(seg), img_pos * CHAR_W, y,
                                              self.DIM_CYAN, row_bg)
                                self.tft.fill_rect(img_pos * CHAR_W, y + 7,
                                                   img_len * CHAR_W, 1, self.DIM_CYAN)
                            elif is_highlighted:
                                # Highlighted: yellow + accent bar
                                self.tft.text(self.font, self._tb(seg), img_pos * CHAR_W, y,
                                              self.YELLOW, row_bg)
                                self.tft.fill_rect(0, y, 3, CHAR_H, self.NEON_MAG)
                            else:
                                # Normal: magenta
                                self.tft.text(self.font, self._tb(seg), img_pos * CHAR_W, y,
                                              self.NEON_MAG, row_bg)
                    # Voice rendering
                    if has_audio:
                        vpos, vlen = self._marker_span(text, "voice")
                        if vpos >= 0:
                            seg = text[vpos:vpos + vlen]
                            if not audio_ok:
                                self.tft.text(self.font, self._tb(seg), vpos * CHAR_W, y,
                                              self.DIM_CYAN, row_bg)
                                self.tft.fill_rect(vpos * CHAR_W, y + 7,
                                                   vlen * CHAR_W, 1, self.DIM_CYAN)
                            else:
                                vc = self.YELLOW if is_highlighted else self.NEON_GREEN
                                self.tft.text(self.font, self._tb(seg),
                                              vpos * CHAR_W, y, vc, row_bg)
                                if is_highlighted:
                                    self.tft.fill_rect(0, y, 3, CHAR_H, self.NEON_GREEN)
                if slen > 0 and status in _status_color:
                    sx = (len(text) - slen) * CHAR_W
                    self.tft.text(self.font, self._tb(text[-slen:]), sx, y, _status_color[status], row_bg)
            else:
                self._draw_row_cached(ci, "", y, self.NEON_CYAN)

        # Scroll indicator on right edge (cached)
        if total > _chat_rows:
            _track_h = _chat_rows * CHAR_H
            _track_y = BODY_Y + CHAR_H
            _bar_h = max(6, _track_h * _chat_rows // total)
            _pos = max_scroll - self.chat_scroll if max_scroll else 0
            _bar_y = _track_y + _pos * (_track_h - _bar_h) // max(1, max_scroll)
            _sk = str(_bar_y) + ":" + str(_bar_h)
            if self._cache[FOOT_SLOT] != _sk:
                self._cache[FOOT_SLOT] = _sk
                self.tft.fill_rect(SBAR_X, _track_y, SBAR_W, _track_h, self.BG_DARK)
                self.tft.fill_rect(SBAR_X, _bar_y, SBAR_W, _bar_h, self.DIM_CYAN)

        # Input line drawn by draw() after draw_chat() returns

    def draw_input(self):
        if _pro is not None and self.state == STATE_CHAT:
            return _pro.draw_chat_input(self)
        inp = self.cmd_buf.decode()
        if inp:
            ik = "> " + inp
            if self._cache[INPUT_SLOT] == ik:
                return
            self._cache[INPUT_SLOT] = ik
            self._hint_zones = []
            self._draw_input_line(inp)
        else:
            _on_image = self.chat_cursor >= 0 and self.chat_cursor in self._visible_image_lines
            # Timestamp of the highlighted message (empty pre-time-sync)
            _ts_txt = ""
            if self.chat_cursor >= 0 and self.chat_cursor in self._visible_msg_lines:
                try:
                    _hist = self.chat_history[self.selected_peer]
                    _i = self._msg_index(_hist, self._visible_msg_lines[self.chat_cursor])
                    _ts_txt = _fmt_time(_hist[_i][2]) if _i >= 0 else ""
                except Exception:
                    _ts_txt = ""
            # Record hint only when not navigating messages (0 = mic key), and
            # only where there is a microphone to record with. on_record_start
            # is left unset by boards that have none -- the T-Deck Pro has no
            # ES7210 -- so offering the key there advertises a dead end.
            _show_rec = self.chat_cursor < 0 and self.on_record_start is not None
            ik = ("IMG" if _on_image else "BACK") + _ts_txt + ("R" if _show_rec else "")
            if self._cache[INPUT_SLOT] == ik:
                return
            self._cache[INPUT_SLOT] = ik
            self._hint_zones = []
            self._row("> _", INPUT_Y, self.NEON_GREEN, self.BG_DARK)
            if _ts_txt:
                self.tft.text(self.font, _ts_txt[:16], 6 * CHAR_W, INPUT_Y,
                              self.DIM_CYAN, self.BG_DARK)
            elif _show_rec:
                # The key is Sym+0, printed as a mic on the keycap: show the
                # mic rather than a bare "0".
                self._hint_at(_MIC, "rec", 4 * CHAR_W)
            # Same (KEY)label style as every other footer, right-aligned
            # with a one-column margin.
            k, rest = ("CLICK", "view") if _on_image else ("BKSP", "back")
            self._hint_at(k, rest, (COLS - 1 - len(k) - len(rest) - 2) * CHAR_W)

    # --- Image viewer ---

    def _has_image(self, peer, mid):
        return ((peer, mid) in self._image_cache
                or (self.on_has_media is not None and bool(self.on_has_media(peer, mid))))

    def _has_audio(self, peer, mid):
        return ((peer, mid) in self._audio_cache
                or (self.on_has_media is not None and bool(self.on_has_media(peer, mid))))

    def _get_image(self, peer, mid):
        cache_key = (peer, mid)
        data = self._image_cache.get(cache_key)
        if data is not None:
            return data
        if self.on_load_media is not None:
            res = self.on_load_media(peer, mid)
            if res is not None and res[0] == "img" and res[1]:
                data = res[1]
                self._image_cache[cache_key] = data
                self._image_cache_order.append(cache_key)
                while len(self._image_cache_order) > MAX_CACHED_IMAGES:
                    old_key = self._image_cache_order.pop(0)
                    self._image_cache.pop(old_key, None)
                return data
        return None

    def _get_audio(self, peer, mid):
        cache_key = (peer, mid)
        entry = self._audio_cache.get(cache_key)
        if entry is not None:
            return entry
        if self.on_load_media is not None:
            res = self.on_load_media(peer, mid)
            if res is not None and res[0] == "aud" and res[1]:
                entry = (res[1], res[2])
                self._audio_cache[cache_key] = entry
                return entry
        return None

    def _chat_open_cursor_media(self):
        """Open the image, or play the voice message, on the highlighted
        chat line: the trackball click and, with an empty composer, Enter."""
        if self._audio_status and self.on_audio_stop is not None:
            if self.on_audio_stop():
                return
        if self.chat_cursor < 0:
            return
        if self.chat_cursor in self._visible_image_lines:
            mid = self._visible_image_lines[self.chat_cursor]
            if self._has_image(self.selected_peer, mid):
                self._enter_image_view(mid)
        elif self.chat_cursor in self._visible_audio_lines:
            mid = self._visible_audio_lines[self.chat_cursor]
            if self.on_audio_play:
                entry = self._get_audio(self.selected_peer, mid)
                if entry is not None:
                    self._playing_mid = (self.selected_peer, mid)
                    self.on_audio_play(entry[0], entry[1])

    def _enter_image_view(self, mid):
        """Enter full-screen image view for the message with this id."""
        jpeg_data = self._get_image(self.selected_peer, mid)
        if jpeg_data is None:
            return  # image expired from cache
        self._viewing_image = jpeg_data
        self._image_drawn = False
        self._image_rotate = None
        self._prev_image_state = self.state
        self.state = STATE_IMAGE
        self._state_change_ms = time.ticks_ms()
        self.dirty = True

    def view_page_image(self, data):
        """Full-screen a page image (raw bytes) fetched from a node's /media.
        Returns to whatever state we came from (the browser)."""
        self._viewing_image = data
        self._image_drawn = False
        self._image_rotate = None
        self._prev_image_state = self.state
        self.state = STATE_IMAGE
        self._state_change_ms = time.ticks_ms()
        self.dirty = True

    def page_image_loaded(self, li, data):
        """Called by the browser when a /media fetch for inline image `li`
        completes. `data` is bytes, or None on failure."""
        img = self._page_images.get(li)
        if img is None:
            return
        if data is None:
            img["state"] = "failed"
        else:
            img["_raw"] = data
            self._decode_page_image(li)     # defined in Task 8
        self.dirty = True

    def _decode_page_image(self, li):
        """Decode img['_raw'] to an RGB565 buffer scaled to fit the page
        viewport (width x block height), preserving aspect ratio. Colour TFT
        only; the decoders are native modules present on that firmware."""
        img = self._page_images.get(li)
        if img is None:
            return
        data = img.pop("_raw", None)
        if not data:
            img["state"] = "failed"
            return
        n = BODY_ROWS - 1
        box_h = n * CHAR_H - 2 * IMG_GAP
        box_w = SBAR_X - 2                      # leave the scrollbar lane clear
        try:
            if len(data) > 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
                import webp_fast_xtensawin as _dec
            elif len(data) > 2 and data[0] == 0xFF and data[1] == 0xD8:
                import tjpgd_fast_xtensawin as _dec
            else:
                img["state"] = "failed"
                return
            # The native decoder stretches to the exact target it's given, so
            # scale to fit the viewport ourselves — preserving aspect ratio and
            # never enlarging a small image past its native size.
            nsz = _img_native_size(data)
            if nsz:
                nw, nh = nsz
                scale = min(box_w / nw, box_h / nh, 1.0)
                tw, th = max(1, int(nw * scale)), max(1, int(nh * scale))
            else:
                tw, th = box_w, box_h
            w, h, buf = _dec.decode(data, tw, th)
            img["w"], img["h"], img["buf"], img["state"] = w, h, buf, "ready"
            self._img_lru_touch(li)
        except Exception:
            img["state"] = "failed"
        finally:
            gc.collect()

    def _img_lru_touch(self, li):
        """Keep at most MAX_CACHED_IMAGES decoded buffers; free the rest."""
        if li in self._img_lru:
            self._img_lru.remove(li)
        self._img_lru.append(li)
        while len(self._img_lru) > MAX_CACHED_IMAGES:
            old = self._img_lru.pop(0)
            oimg = self._page_images.get(old)
            if oimg is not None:
                oimg["buf"] = None
                oimg["state"] = "idle"   # re-fetch/re-decode if scrolled back to

    def _center_text(self, msg, y, fg):
        self.tft.text(self.font, msg, max(0, (SCREEN_W - len(msg) * CHAR_W) // 2),
                      y, fg, 0x0000)

    def draw_image(self, spi_acquire_display, spi_release_display):
        """Render the full-screen image: fit to the panel (aspect kept, never
        enlarged), turned 90 degrees when that shows more of it, decoded and
        scaled in C, then blitted (dithered on a 1-bit panel). A bar along
        the very bottom line names the keys."""
        if self._image_drawn or self._viewing_image is None:
            return
        gc.collect()
        spi_acquire_display()
        try:
            try:
                data = self._viewing_image
                # Pick the decoder from the magic bytes, never from the type
                # the sender declared — MeshChat labels JPEGs "jpeg" and
                # passes through whatever the browser's file picker reported.
                _dec = None
                if len(data) > 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
                    import webp_fast_xtensawin as _dec
                elif len(data) > 2 and data[0] == 0xFF and data[1] == 0xD8:
                    import tjpgd_fast_xtensawin as _dec
                if _dec is None:
                    _fmt = ("PNG" if data[:4] == b'\x89PNG'
                            else "GIF" if data[:3] == b'GIF' else "This format")
                    self.tft.fill(0x0000)
                    self._center_text(_fmt + " is not supported", 104, self.NEON_MAG)
                    self._center_text("JPEG and WebP only", 128, self.DIM_CYAN)
                else:
                    tw, th, rotated = _viewer_layout(
                        _img_native_size(data), SCREEN_W, SCREEN_H - CHAR_H,
                        self._image_rotate)
                    w, h, rgb565 = _dec.decode(data, tw, th)
                    if rotated:
                        rgb565 = _rotate90(rgb565, w, h)
                        w, h = h, w
                    self.tft.fill(0x0000)
                    # Centre on the panel above the hint bar.
                    _ix = (SCREEN_W - w) // 2 if w < SCREEN_W else 0
                    _ih = SCREEN_H - CHAR_H
                    _iy = (_ih - h) // 2 if h < _ih else 0
                    if self._mono:
                        # 1-bit panel: dither, dark = ink. The plain blit
                        # thresholds with the UI's inverted polarity and
                        # would show a negative with no grey in it.
                        self.tft.blit_dither(rgb565, _ix, _iy, w, h)
                    else:
                        self.tft.blit_buffer(rgb565, _ix, _iy, w, h)
                    del rgb565
                    gc.collect()
            except ImportError:
                self.tft.fill(0x0000)
                self._center_text("No image decoder", 104, self.NEON_MAG)
                self._center_text("decoder natmod missing", 128, self.DIM_CYAN)
            except Exception:
                self.tft.fill(0x0000)
                self._center_text("Image decode error", 112, self.NEON_MAG)
            # Hint bar on the very bottom line — on the error screens too, or
            # nothing on display tells the user how to get back. Black with
            # white text: on the 1-bit panel the shim inverts luminance, so
            # the bar is filled bright (ink) and glyphs on ink come out paper.
            _bar_bg = 0xFFFF if self._mono else 0x0000
            _by = SCREEN_H - CHAR_H
            self.tft.fill_rect(0, _by, SCREEN_W, CHAR_H, _bar_bg)
            _hint = "r = rotate   any key = back"
            self.tft.text(self.font, _hint, max(0, (SCREEN_W - len(_hint) * CHAR_W) // 2),
                          _by, 0xFFFF, _bar_bg)
        finally:
            self._flush()
            spi_release_display()
        self._image_drawn = True

    def _exit_image_view(self):
        """Return from the image viewer to wherever it was entered from."""
        self._viewing_image = None
        self._image_drawn = False
        dest = getattr(self, "_prev_image_state", STATE_CHAT)
        self.state = dest
        if dest == STATE_CHAT:
            self.chat_cursor = -1
            self._cache = [''] * CACHE_ROWS
        self._prev_state = -1  # force full screen clear in draw()
        self._state_change_ms = time.ticks_ms()
        self.dirty = True

    # --- Text wrapping ---

    @staticmethod
    def _wrap_text(text, width):
        """Simple word wrap. Returns list of strings."""
        if len(text) <= width:
            return [text]
        lines = []
        while text:
            if len(text) <= width:
                lines.append(text)
                break
            idx = text.rfind(" ", 0, width)
            if idx <= 0:
                idx = width
            lines.append(text[:idx])
            text = text[idx:].lstrip(" ")
        return lines

    # --- Favorite handling ---
    def _save_favorites(self, data, type=None):
        file = "/rns/"
        if None == type:
            return # Unknown favorite usecase
        elif "peer" == type:
            file += "peers.json"
        elif "node" == type:
            file += "nodes.json"
        elif "hub" == type:
            file += "hubs.json"
        elif "shell" == type:
            file += "shells.json"
        try:
            import json
            with open(file, 'w') as f:
                json.dump(data, f)
                return True
        except Exception as e:
            return False

    def _get_favorites(self, type=None):
        file = "/rns/"
        if None == type:
            return {} # Unknown favorite usecase
        elif "peer" == type:
            file += "peers.json"
        elif "node" == type:
            file += "nodes.json"
        elif "hub" == type:
            file += "hubs.json"
        elif "shell" == type:
            file += "shells.json"
        try:
            import json
            with open(file, 'r') as f:
                return json.load(f)
        except Exception as e:
            return {}

    def _favorite_key_exists(self, key, type=None):
        if "peer" == type:
            if key in self._peer_keys:
                return True
        elif "node" == type:
            if key in self._node_keys:
                return True
        elif "hub" == type:
            if key in self._rrc_keys:
                return True
        elif "shell" == type:
            if key in self._shell_keys:
                return True
        return False

    def _favorite_add_entity(self, key, entity, type=None):
        """seen=0: nothing has been heard from it this boot, and a pin that
        counts up from the boot would make a dead node look alive."""
        if "peer" == type:
            self.add_peer(key, name=entity.get("name"), seen=0, fav=True)
        elif "node" == type:
            self.add_nomad_node(key, entity.get("name"), seen=0, fav=True)
        elif "hub" == type:
            self.add_rrc_hub(key, entity.get("name"), seen=0, fav=True)
        elif "shell" == type:
            name = entity.get("name")   # an older pick saved Lookup's "?" here
            self.add_shell_node(key, None if name == "?" else name, seen=0, fav=True)
        else:
            return False # Unknown favorite usecase
        return True

    def _load_favorite(self, type=None):
        if type not in ["peer", "node", "hub", "shell"]:
            return False # Unknown favorite usecase
        favs = self._get_favorites(type)
        loaded = []     # (key, entity) of the filled slots, in slot order
        hole = False
        for i in range(MAX_FAVORITES):
            try:
                entity = favs.get(type + "_" + str(i))
                if None != entity:
                    ek = favs.get(type + "Key_" + str(i))
                    if None != ek:
                        hole = hole or len(loaded) != i
                        loaded.append((ek, entity))
                        if self._favorite_key_exists(bytes.fromhex(ek), type):
                            continue # Entity already exists
                        self._favorite_add_entity(bytes.fromhex(ek), entity, type)
                    else:
                        # Something is wrong, discard favorite
                        favs[type + "_" + str(i)] = None
                        favs[type + "Key_" + str(i)] = None
                        self._save_favorites(favs, type)
                else:
                    continue # Slot empty
            except Exception as e:
                return
        if hole:
            # The old code filled slots from the end; a new pin takes the first
            # free one, so it would load ahead of them after a reboot. The
            # load order is the pin order from here on.
            for i in range(MAX_FAVORITES):
                ek, entity = loaded[i] if i < len(loaded) else (None, None)
                favs[type + "Key_" + str(i)] = ek
                favs[type + "_" + str(i)] = entity
            self._save_favorites(favs, type)

    def load_favorites(self):
        for type in ["peer", "node", "hub", "shell"]:
            self._load_favorite(type)
        self._cursor_home()

    def _notify_favorite(self, key, pinned):
        if self.on_favorite is not None:
            try:
                self.on_favorite(key, pinned)
            except Exception:
                pass

    def _favorite(self, type=None):
        """Star or unstar the tab's selected row. Slots stay in pin order, so
        a boot loads the pins as they were: a new pin takes the first free
        slot and an unpin closes the gap it leaves."""
        if type not in _FAV_TYPES:
            return False # Unknown type
        tab = _FAV_TYPES.index(type)
        keys, table = self._tab_list(tab)
        idx = getattr(self, _TAB_ATTRS[tab][0])
        if not (0 <= idx < len(keys)) or keys[idx] == _NEW:
            return False # Nothing to star
        selected_key = keys[idx]
        favs = self._get_favorites(type)
        kslot = type + "Key_"
        eslot = type + "_"
        empty_slot_idx = -1
        for i in range(MAX_FAVORITES):
            slot = favs.get(kslot + str(i))
            if slot == None:
                if empty_slot_idx < 0:
                    empty_slot_idx = i
            elif slot == selected_key.hex():
                # Already a favorite, unfavorite it
                table[selected_key]["fav"] = False
                for j in range(i, MAX_FAVORITES):
                    favs[kslot + str(j)] = favs.get(kslot + str(j + 1))
                    favs[eslot + str(j)] = favs.get(eslot + str(j + 1))
                self._save_favorites(favs, type)
                self._place(tab, selected_key)
                self._notify_favorite(selected_key, False)
                self.dirty = True
                return True
        if 0 <= empty_slot_idx:
            # Empty slot, add to favorite
            table[selected_key]["fav"] = True
            favs[kslot + str(empty_slot_idx)] = selected_key.hex()
            favs[eslot + str(empty_slot_idx)] = table[selected_key]
            self._save_favorites(favs, type)
            self._place(tab, selected_key)
            self._notify_favorite(selected_key, True)
            self.dirty = True
            return True
        if tab == TAB_MSG:
            self.ping_status = "max 5 favs"
            self._ping_status_ms = time.ticks_ms()
            self.dirty = True
        return False

    # --- Input handling ---

    # Screens that consume typed characters. Everywhere else, e and x are
    # free -- the node list binds a, s, b, m, d and p, the browser r, n, p, b,
    # g and G, and neither takes e or x -- so they can move the selection
    # without the alt layer. See _bare_nav_key().
    _TEXT_ENTRY_PAGES = (_SET_WIFI_PASS, _SET_NODE_NAME, _SET_LORA_FREQ, _SET_TEXT)

    def _accepting_text(self):
        """True where a letter key has to mean the letter."""
        if self.state == STATE_CHAT or self.state == STATE_SHELL:
            return True
        if self.state == STATE_RECORDING:
            return True
        if self.state == STATE_RRC_CHAT:
            # The room composer takes every letter, so e and x have to stay
            # letters here: without this a bare 'e' was eaten as a scroll
            # event before rrc_ui.handle_key() ever saw it, and "hex test"
            # arrived as "h tst".
            return True
        if self.state == STATE_RRC_ROOMS:
            # The hub console has no text field -- until (j) opens the
            # room-name prompt, which does. Room names carry e and x
            # (#mesh, #mesh-extra), so the prompt could not be typed at all.
            return self._rrc_prompt
        if self.state == STATE_NODES:
            # The node list is pure navigation -- except in Find, a text
            # field for names and hashes, where 'e' is a hex DIGIT. Roughly
            # seven in eight 16-byte hashes contain one, and a bare e used to
            # be eaten as a scroll event before the entry ever saw it.
            return self._find
        if self.state == STATE_SETTINGS:
            return self._settings_page in self._TEXT_ENTRY_PAGES
        return False

    def _bare_nav_key(self, key):
        """Map e/x to up/down on screens that are not accepting text.

        Navigation is on the alt layer -- alt+E and alt+X -- with a sticky
        modifier, so moving one row down a list is two keystrokes on a device
        whose main screen is a list. On a screen with no text field there is
        nothing for a bare e or x to collide with, so they move the selection
        there. Alt+E and alt+X keep working everywhere, including in chat and
        the shell, where a bare letter has to stay a letter.
        """
        if self._accepting_text():
            return None
        if key == b'e' or key == b'E':
            return "up"
        if key == b'x' or key == b'X':
            return "down"
        return None

    def handle_key(self, key):
        """Handle a keyboard key press. Returns True if UI needs redraw."""
        ch = key[0]

        if ch == 0:
            return False

        if self.state == STATE_IMAGE:
            if ch == ord('r'):
                # Turn the picture the other way and repaint; the current
                # orientation is whatever the last draw decided.
                _native = _img_native_size(self._viewing_image or b"")
                _cur = _viewer_layout(_native, SCREEN_W, SCREEN_H - CHAR_H,
                                      self._image_rotate)[2]
                self._image_rotate = not _cur
                self._image_drawn = False
                self.dirty = True
                return True
            # Any other key closes the image, e and x included.
            self._exit_image_view()
            return True

        nav = self._bare_nav_key(key)
        if nav is not None:
            self.nav_event(nav)
            return True
        elif self.state == STATE_RECORDING:
            return self._handle_key_recording(ch, key)
        elif self.state == STATE_NODES:
            return self._handle_key_nodes(ch, key)
        elif self.state == STATE_SETTINGS:
            return self._handle_key_settings(ch, key)
        elif self.state == STATE_BROWSER:
            return self._handle_key_browser(ch, key)
        elif self.state == STATE_SHELL:
            return self._handle_key_shell(ch, key)
        elif self.state in (STATE_RRC_ROOMS, STATE_RRC_CHAT):
            import rrc_ui
            return rrc_ui.handle_key(self, ch, key)
        else:
            return self._handle_key_chat(ch, key)

    def _enter_chat(self):
        """Enter chat for the selected row, or Lookup on the + New row."""
        if self._selected_key() == _NEW:
            self._find_open()
        elif self._peer_keys and 0 <= self.selected_idx < len(self._peer_keys):
            self.selected_peer = self._peer_keys[self.selected_idx]
            self.unread.pop(self.selected_peer, None)
            self.chat_scroll = 0
            self.chat_cursor = -1
            self.cmd_buf = bytearray()
            self._invalidate_chat_lines()
            self.state = STATE_CHAT
            self._state_change_ms = time.ticks_ms()
            self.dirty = True

    def _handle_key_nodes(self, ch, key):
        if _pro is not None and self._sheet is not None:
            if _pro.sheet_key(self, ch):
                return True
        # Find sub-mode captures all keys.
        if self._find:
            return self._handle_find_key(ch)
        if key == b'a' or key == b'A':
            if self.on_announce:
                self.on_announce()
            self.announce_flash = time.ticks_ms()
            self.dirty = True
            return True
        elif key == b's' or key == b'S':
            self._settings_page = _SET_MAIN
            self._settings_idx = 0
            self._settings_editing = False
            self._settings_edit_orig = None
            self.state = STATE_SETTINGS
            self._state_change_ms = time.ticks_ms()
            self.dirty = True
            return True
        elif ch == 0x20 or key == b'b' or key == b'B':
            # Space / b cycles MSG -> NET -> SSH -> RRC tabs
            self._switch_tab((self.node_tab + 1) % N_TABS)
            return True
        elif 0x31 <= ch <= 0x34:
            # 1-4 jump directly to MSG / NET / SSH / RRC tabs
            self._switch_tab(ch - 0x31)
            return True
        elif key in (b'm', b'M', b'l', b'L'):   # L(ookup): the Pro toolbar's label
            self._find_open()
            return True
        elif key == b'd' or key == b'D':
            self.delete_selected()
            return True
        elif key == b'p' or key == b'P':
            if (self.node_tab == TAB_MSG and self.on_ping
                    and self._selected_key() not in (None, _NEW)):
                self.ping_status = "ping..."
                self.ping_pending = True
                self._ping_status_ms = time.ticks_ms()
                self.dirty = True
                self.on_ping(self._peer_keys[self.selected_idx])
            return True
        elif ch == 0x0D:  # Enter mirrors the trackball click
            if self.node_tab == TAB_MSG:
                self._enter_chat()
            elif self.node_tab == TAB_NET:
                self._open_selected_node()
            elif self.node_tab == TAB_RRC:
                import rrc_ui
                rrc_ui.open_selected_hub(self)
            else:  # TAB_SSH
                self._open_selected_shell()
            return True
        elif key == b'f' or key == b'F': # F to favorite the node
            if self.node_tab == TAB_MSG:
                self._favorite("peer")
            elif self.node_tab == TAB_NET:
                self._favorite("node")
            elif self.node_tab == TAB_RRC:
                self._favorite("hub")
            elif self.node_tab == TAB_SSH:
                self._favorite("shell")
            return True
        return False

    def _switch_tab(self, tab):
        """Switch MSG/NET/SSH tab on the node screen."""
        tab = tab % N_TABS
        if tab == self.node_tab:
            return
        self.node_tab = tab
        self._listen_end()
        self._find = False
        if tab == TAB_NET and self.on_net_seed:
            try:
                self.on_net_seed()  # populate from persisted announces (once)
            except Exception:
                pass
        elif tab == TAB_SSH and self.on_shell_seed:
            try:
                self.on_shell_seed()
            except Exception:
                pass
        elif tab == TAB_RRC and self.on_rrc_seed:
            try:
                self.on_rrc_seed()
            except Exception:
                pass
        self._cache = [''] * CACHE_ROWS  # rows, tab bar and footer all change
        self.dirty = True

    def _open_selected_node(self):
        """NET tab click/Enter: fetch the selected node's index page."""
        if self._selected_key() == _NEW:
            self._find_open()
            return
        if not (self._node_keys and 0 <= self.net_idx < len(self._node_keys)):
            return
        dest = self._node_keys[self.net_idx]
        node = self.nomad_nodes.get(dest)
        title = (node.get("name") if node else None) or dest.hex()[:8]
        # Enter the page view immediately with an empty page; the fetch
        # fills it in (or leaves an error in browser_status).
        self.show_page(title, "/page/index.mu", [], [], can_back=False)
        self.browser_status = "connecting..."
        if self.on_browse:
            self.on_browse(dest)

    # --- rnsh shell (SSH tab + STATE_SHELL) ---------------------------------

    def _open_selected_shell(self):
        """SSH tab click/Enter: connect to the selected rnsh listener."""
        if self._selected_key() == _NEW:
            self._find_open()
            return
        if not (self._shell_keys and 0 <= self.ssh_idx < len(self._shell_keys)):
            return
        self._start_shell(self._shell_keys[self.ssh_idx])

    def _set_shell_font(self, notify=False):
        """(Re)build the shell row compositor for the current _shell_font_idx.
        With notify set, the new geometry is also pushed to the remote pty.

        Returns the _ShellFont, or None if no font module could be imported —
        draw_shell then falls back to the 8x16 tft.text() grid so a missing
        font file degrades the shell instead of breaking it."""
        self._shell_font = None
        gc.collect()
        # On a mono panel the grid stops short of the scroll lane; see
        # _ShellFont.__init__.
        width = SCREEN_W - SBAR_W - 2 if self._mono else SCREEN_W
        for _ in range(len(_SHELL_FONTS)):
            name = _SHELL_FONTS[self._shell_font_idx]
            try:
                self._shell_font = _ShellFont(name, self.BODY_FG, self.BG_DARK, width)
                break
            except Exception as e:
                print("shell font", name, "unavailable:", e)
                self._shell_font_idx = (self._shell_font_idx + 1) % len(_SHELL_FONTS)
        sf = self._shell_font
        cols = sf.cols if sf else COLS
        rows = _pro.shell_body_rows(self) if _pro is not None else (sf.rows if sf else BODY_ROWS)
        self._shell_cache = [''] * rows
        if _pro is not None:
            self._shell_band_cleared = None
        if self._terminal is not None:
            self._terminal.cols = cols
        if notify and self.on_shell_resize:
            try:
                self.on_shell_resize(rows, cols)
            except Exception:
                pass
        self._shell_view = 0
        self._cache = [''] * CACHE_ROWS
        self.dirty = True
        return sf

    def _start_shell(self, dest_hash):
        """Enter the shell screen and kick off the connection."""
        self._shell_dest = dest_hash
        self._shell_connected = False
        self._shell_status = "connecting..."
        self._shell_input = bytearray()
        self._shell_at_line_start = True
        self._shell_escape = False
        self._shell_view = 0
        self._shell_menu = False
        self._shell_quit_armed = False
        self._terminal = None
        import terminal
        sf = self._set_shell_font()
        cols = sf.cols if sf else COLS
        rows = _pro.shell_body_rows(self) if _pro is not None else (sf.rows if sf else BODY_ROWS)
        self._terminal = terminal.Terminal(cols=cols)
        self.state = STATE_SHELL
        self._state_change_ms = time.ticks_ms()
        self._cache = [''] * CACHE_ROWS
        self.dirty = True
        if self.on_shell_connect:
            self.on_shell_connect(dest_hash, cols, rows)

    # --- Find: search heard addresses, or add one by hash (m, any tab) ---

    def _tab_list(self, tab=None):
        """(keys, table) behind a tab's list, by default the current tab's."""
        if tab is None:
            tab = self.node_tab
        if tab == TAB_MSG:
            return self._peer_keys, self.peers
        if tab == TAB_NET:
            return self._node_keys, self.nomad_nodes
        if tab == TAB_RRC:
            return self._rrc_keys, self.rrc_hubs
        return self._shell_keys, self.shell_nodes

    def _selected_key(self):
        """The key under the current tab's cursor: _NEW on the top row, None
        if the cursor is off the list."""
        keys = self._tab_list()[0]
        idx = getattr(self, _TAB_ATTRS[self.node_tab][0])
        return keys[idx] if 0 <= idx < len(keys) else None

    def _cursor_home(self):
        """Cursor to the first entry and the window to the top, on every tab.
        A tab with no entries has only its top row to be on."""
        for tab in range(N_TABS):
            ia, sa = _TAB_ATTRS[tab]
            setattr(self, ia, 1 if len(self._tab_list(tab)[0]) > 1 else 0)
            setattr(self, sa, 0)

    def _cursor_on(self, tab, key):
        """Rows moved: put the tab's cursor back on key (or in range, if key
        has gone) and keep it inside the window. The Pro's sheet holds its own
        window while it is up, and its draw re-clamps once it closes."""
        keys = self._tab_list(tab)[0]
        ia, sa = _TAB_ATTRS[tab]
        idx = keys.index(key) if key in keys else max(0, min(getattr(self, ia), len(keys) - 1))
        setattr(self, ia, idx)
        if self._sheet is None:
            n = getattr(self, sa)
            if idx < n:
                n = idx
            elif idx >= n + LIST_ROWS:
                n = idx - LIST_ROWS + 1
            setattr(self, sa, max(0, min(n, len(keys) - LIST_ROWS)))

    def _place(self, tab, key):
        """Move key to just under the pins, or to the end of the pins if it is
        a favourite: the first row after them either way. Top row first, so
        the search starts at 1. The cursor stays on its entry."""
        keys, table = self._tab_list(tab)
        idx = getattr(self, _TAB_ATTRS[tab][0])
        cur = keys[idx] if 0 <= idx < len(keys) else None
        if key in keys:
            keys.remove(key)
        n = 1
        while n < len(keys):
            e = table.get(keys[n])
            if not (e and e.get("fav")):
                break
            n += 1
        keys.insert(n, key)
        self._cursor_on(tab, cur)

    def _evict(self, tab):
        """At the tab's cap, drop one entry: the oldest, never a favourite. On
        MSG also never the open chat, and unread only if nothing else is left;
        its age there is its last message. The row under the cursor goes last
        of all: an open Pro sheet acts on it, and Delete must not land on its
        neighbour. Walks the table, which the top row is not in. With nothing
        to drop (the pins are all there is) it leaves the table over the cap
        rather than take down the receive path."""
        keys, table = self._tab_list(tab)
        if len(table) < (MAX_RRC_HUBS if tab == TAB_RRC else MAX_PEERS):
            return
        msg = tab == TAB_MSG
        idx = getattr(self, _TAB_ATTRS[tab][0])
        cur = keys[idx] if 0 <= idx < len(keys) else None
        best = None
        bt = 0
        for spare, unread_too in ((cur, False), (cur, True), (None, True)) if msg else ((cur, True), (None, True)):
            for k, e in table.items():
                if e.get("fav") or k == spare or (msg and (k == self.selected_peer
                                                           or (k in self.unread and not unread_too))):
                    continue
                h = self.chat_history.get(k) if msg else None
                t = h[-1][2] if h else e.get("seen", 0)
                if best is None or t < bt:
                    best = k
                    bt = t
            if best is not None:
                break
        if best is None:
            return
        keys.remove(best)
        del table[best]
        if msg:
            self._forget_peer_state(best)
        self._cursor_on(tab, cur)

    def _find_open(self):
        """Snapshot every heard address of this tab's kind, plus any listed
        entry the snapshot lacks (e.g. one added by hash, still waiting on
        its announce)."""
        snap = None
        if self.on_contact_snapshot:
            try:
                snap = self.on_contact_snapshot(self.node_tab)
            except Exception:
                pass
        snap = list(snap or ())
        have = set(e[0] for e in snap)
        keys, table = self._tab_list()
        for k in keys:
            if k != _NEW and k not in have:
                p = table[k]
                snap.append((k, p.get("name") or "?", p.get("seen", 0)))
        self._find_snap = snap
        self._find = True
        self._heard[self.node_tab].clear()   # what Lookup lists is now seen
        self._find_q = ""
        self._find_filter()
        self._cache = [''] * CACHE_ROWS

    def _find_filter(self):
        self._find_res = match_contacts(self._find_snap, self._find_q)
        self._find_sel = 0
        self._find_scroll = 0
        self.dirty = True

    def _find_close(self):
        self._listen_end()
        self._find = False
        self._find_snap = []
        self._find_res = []
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _find_rows(self):
        if _pro is not None:
            return _pro.FIND_ROWS      # two-line rows there
        return BODY_ROWS - 3

    def _find_move(self, d):
        n = len(self._find_res)
        if not n:
            return
        self._find_sel = max(0, min(n - 1, self._find_sel + d))
        rows = self._find_rows()
        if self._find_sel < self._find_scroll:
            self._find_scroll = self._find_sel
        elif self._find_sel >= self._find_scroll + rows:
            self._find_scroll = self._find_sel - rows + 1
        self.dirty = True

    def _handle_find_key(self, ch):
        if self._find_listen == "on":
            if ch == 0x0D:
                return True      # nothing to add yet
            # any other key ends listening; a character also lands in the query,
            # after the 0 that started it -- so a hash starting with 0 can
            # still be typed
            self._listen_end()
            if 0x20 <= ch < 0x7F:
                self._find_q = "0" + chr(ch)
            self._find_filter()
            return True
        if self._find_listen == "failed":
            self._find_listen = None
            self._cache = [''] * CACHE_ROWS
            self.dirty = True
            if ch == 0x1B:
                return True
        if ch == 0x30 and not self._find_q and self.on_listen_start:   # the mic key
            self._listen_start()
            return True
        if ch == 0x1B:   # Esc
            self._find_close()
        elif ch == 0x08:   # Backspace: widen the query, or leave when empty
            # Leaving on an empty field is how every other screen goes back,
            # and the only Esc either keyboard has is the Pro's alt+Q.
            if self._find_q:
                self._find_q = self._find_q[:-1]
                self._find_filter()
            else:
                self._find_close()
        elif ch == 0x0D:   # Enter
            self._find_pick()
        elif 0x20 <= ch < 0x7F and len(self._find_q) < 32:
            self._find_q += chr(ch)
            self._find_filter()
        return True

    def _listen_start(self):
        self._find_listen = "on"
        self._listen_digits = 0
        self._cache = [''] * CACHE_ROWS
        self.dirty = True
        try:
            self.on_listen_start()
        except Exception:
            self._find_listen = None

    def _listen_end(self):
        """Stop listening (if on) and drop the listen panel."""
        if self._find_listen == "on" and self.on_listen_stop:
            try:
                self.on_listen_stop()
            except Exception:
                pass
        if self._find_listen:
            self._find_listen = None
            self._cache = [''] * CACHE_ROWS
            self.dirty = True

    def listen_progress(self, n):
        """Digits decoded so far (tdeck_node, while listening)."""
        if self._find_listen == "on" and n != self._listen_digits:
            self._listen_digits = n
            self.dirty = True

    def listen_result(self, hash_hex):
        """Listening ended (tdeck_node): the decoded 32-hex hash, or None on
        a timeout. The hash goes into the query like typed text, so a heard
        contact shows as the match and an unheard one as 'Enter: add' --
        nothing is added until Enter. Ignored if the user cancelled."""
        if self._find_listen != "on":
            return
        if hash_hex:
            self._find_listen = None
            self._find_q = hash_hex
            self._find_filter()
        else:
            self._find_listen = "failed"
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _find_pick(self):
        """Add the highlighted result -- or, with no result, a full 32-hex
        hash nobody has announced yet -- to this tab's list and select it.
        On MSG the chat opens, since opening one sends nothing; on the other
        tabs opening it is the usual click away and nothing connects by surprise."""
        if self._find_listen:
            return
        if self._find_res:
            dest, name, ts = self._find_res[self._find_sel]
            if name == "?":        # Lookup's word for no name: a shell's row then shows its hash
                name = None
        else:
            q = self._find_q.lower()
            if len(q) != 32 or not all(c in _HEX for c in q):
                return
            dest, name, ts = bytes.fromhex(q), None, 0
        keys, table = self._tab_list()
        new = dest not in table
        if new:
            if self.node_tab == TAB_MSG:
                self.add_peer(dest, name, seen=ts)
            elif self.node_tab == TAB_NET:
                self.add_nomad_node(dest, name, seen=ts)
            elif self.node_tab == TAB_RRC:
                self.add_rrc_hub(dest, name=name, seen=ts)
            else:
                self.add_shell_node(dest, name=name, seen=ts)
        if new and self.on_add_contact:
            try:
                self.on_add_contact(dest)
            except Exception:
                pass
        self._find_close()
        i = keys.index(dest)
        rows = BODY_ROWS - 1
        if self.node_tab == TAB_MSG:
            self.selected_idx = i
            self.node_scroll = max(0, i - rows + 1) if i >= self.node_scroll + rows else min(self.node_scroll, i)
        elif self.node_tab == TAB_NET:
            self.net_idx = i
            self.net_scroll = max(0, i - rows + 1) if i >= self.net_scroll + rows else min(self.net_scroll, i)
        elif self.node_tab == TAB_RRC:
            self._rrc_idx = i
            self._rrc_scroll = max(0, i - rows + 1) if i >= self._rrc_scroll + rows else min(self._rrc_scroll, i)
        else:
            self.ssh_idx = i
            self.ssh_scroll = max(0, i - rows + 1) if i >= self.ssh_scroll + rows else min(self.ssh_scroll, i)
        self._route_cache = ''
        if self.node_tab == TAB_MSG:
            self._enter_chat()

    _FIND_TITLES = ("New chat: name or hash", "New node: name or hash",
                    "New shell: hash", "New hub: name or hash")   # by TAB_*
    _FIND_NOT_HEARD = ("Not heard yet.", "Enter: and ask the network for a path.")
    _FIND_NO_MATCH = ("No match.", "Type the full 32-hex hash to add it.")
    _FIND_EMPTY = ("Nothing heard yet.", "Or type a 32-hex hash.")
    _FIND_LISTEN = ("Listening...", "Play the address from your Mac.")
    _FIND_NOTHING = ("Nothing heard.", "Hold the T-Deck near the speaker.")

    def _draw_find(self):
        """Find screen: a teal title band continuing the selected tab,
        results (name, hash prefix, age), a count/keys row, and the query on
        the input line. With no results, a centred hint instead."""
        if _pro is not None:
            return _pro.draw_find(self)
        q = self._find_q
        ql = q.lower()
        y = BODY_Y + CHAR_H
        title = self._FIND_TITLES[self.node_tab]
        if self._cache[2] != title:
            self._cache[2] = title
            self.tft.fill_rect(0, y, SCREEN_W, CHAR_H, self.TAB_BG)
            self.tft.text(self.font, title, (COLS - len(title)) // 2 * CHAR_W, y,
                          self.NEON_GREEN, self.TAB_BG)
        rows = self._find_rows()
        res = self._find_res
        lines = None
        if self._find_listen == "on":
            res = ()
            lines = self._FIND_LISTEN + ("", "digits heard: %d" % self._listen_digits)
        elif self._find_listen == "failed":
            res = ()
            lines = self._FIND_NOTHING
        elif not res:
            lines = (self._FIND_NOT_HEARD if len(ql) == 32 and all(c in _HEX for c in ql)
                     else self._FIND_NO_MATCH if q or self._find_snap else self._FIND_EMPTY)
        if not res:
            # word-wrap to the panel (the Pro has 30 columns), then centre
            # the block both ways in the results area
            msg = []
            for ln in lines:
                cur = ""
                for w in ln.split(" "):
                    if cur and len(cur) + 1 + len(w) > COLS - 2:
                        msg.append(cur)
                        cur = w
                    else:
                        cur = cur + " " + w if cur else w
                msg.append(cur)
            top = (BODY_ROWS - 3 - len(msg)) // 2
        if _pro is not None and res:
            _pro.draw_find_rows(self, res)
        for i in range(0 if (_pro is not None and res) else BODY_ROWS - 3):
            slot = i + 3
            y = BODY_Y + (i + 2) * CHAR_H
            if not res:
                t = msg[i - top] if 0 <= i - top < len(msg) else ""
                self._draw_row_cached(slot, " " * ((COLS - len(t)) // 2) + t if t else "",
                                      y, self.NEON_CYAN if i == top else self.DIM_CYAN)
                continue
            idx = self._find_scroll + i
            if idx >= len(res):
                self._draw_row_cached(slot, "", y, self.NEON_CYAN)
                continue
            dest, name, ts = res[idx]
            a = _age(ts)
            tail = dest.hex()[:8] + " " + " " * (5 - len(a)) + a
            tx = SCREEN_W - 8 - len(tail) * self.SW
            name = _ascii(name or "?")[:(tx - 4) // CHAR_W - 2]
            line = "  " + name
            sel = idx == self._find_sel
            key = ('\x01' if sel else '') + line + '\x00' + ql
            if self._cache[slot] == key:
                continue
            self._cache[slot] = key
            bg = self.SEL_BG if sel else self.BG_DARK
            self._row(line, y, self.YELLOW if sel else self.NEON_CYAN, bg)
            self._stext(tail, tx, y, self.YELLOW if sel else self.DIM_CYAN, bg)
            if ql:
                m = name.lower().find(ql)
                if m >= 0:
                    self.tft.text(self.font, name[m:m + len(ql)], (2 + m) * CHAR_W, y,
                                  self.NEON_GREEN, bg)
                elif tail.startswith(ql[:8]):
                    self._stext(ql[:8], tx, y, self.NEON_GREEN, bg)
            if sel:
                self.tft.fill_rect(0, y, 3, CHAR_H, self.NEON_MAG)
        n = str(len(self._find_snap)) + " heard"
        if q:
            n = str(len(res)) + "/" + n
        if self._find_listen == "on":
            n, keys = "", "Bsp=cancel"
        elif self._find_listen == "failed":
            n, keys = "", "0=try again Bsp=back"
        else:
            go = "chat" if self.node_tab == TAB_MSG else "add"
            keys = ("0=listen Ent=%s Bsp=back" if self.on_listen_start
                    else "Ent=%s Bsp=back") % go
        if self._cache[BODY_ROWS] != n + keys:
            self._cache[BODY_ROWS] = n + keys
            y = BODY_Y + (BODY_ROWS - 1) * CHAR_H
            self._row("", y, self.DIM_CYAN)
            if _pro is not None:
                _pro.find_count_row(self, n, keys, y)   # 30 columns: needs the small font
            else:
                self._stext(n, 8, y, self.DIM_CYAN)
                self._stext(keys, SCREEN_W - 8 - len(keys) * self.SW, y, self.DIM_CYAN)
        if self._cache[INPUT_SLOT] != "F" + q:
            self._cache[INPUT_SLOT] = "F" + q
            self._draw_input_line(q)

    def add_shell_node(self, dest_hash, name=None, hops=None, seen=None, fav=False):
        """Add or update an rnsh listener's row (SSH tab): a Lookup pick or a
        favourite."""
        prev = self.shell_nodes.get(dest_hash)
        if prev is None:
            self._evict(TAB_SSH)
        else:
            name = name or prev.get("name")
            if seen is not None and prev.get("seen", 0) > seen:
                seen = prev["seen"]
            fav = fav or prev.get("fav", False)
        # rnsh announces carry no name — show a short hash so the row isn't "?"
        self.shell_nodes[dest_hash] = {"name": name or dest_hash.hex()[:10],
                                       "hops": hops,
                                       "seen": time.time() if seen is None else seen, "fav": fav}
        if prev is None:
            self._place(TAB_SSH, dest_hash)
        if self.state == STATE_NODES and self.node_tab == TAB_SSH:
            self.dirty = True

    # Callbacks invoked by rnsh_client -------------------------------------

    def shell_status(self, text):
        self._shell_status = text
        if self.state == STATE_SHELL:
            self.dirty = True

    def shell_feed(self, stream_id, data):
        """Remote stdout/stderr bytes -> terminal scrollback. When at the live
        bottom (_shell_view==0) new output shows immediately; if the user has
        scrolled up (>0) their position persists — scroll down (or type) to
        follow along again."""
        if self._terminal is not None:
            self._terminal.feed(data)
            if self.state == STATE_SHELL:
                self.dirty = True
                self.wake_screen(why="shell")

    def shell_connected(self):
        self._shell_connected = True
        self._shell_status = None
        if self.state == STATE_SHELL:
            self.dirty = True

    def shell_exited(self, code):
        if self._terminal is not None:
            self._terminal.feed(("\r\n[process exited: %s]\r\n" % str(code)).encode())
        self._shell_connected = False
        self._shell_status = "exited (%s): any key to leave" % str(code)
        if self.state == STATE_SHELL:
            self.dirty = True

    def shell_closed(self):
        self._shell_connected = False
        if self._shell_status is None or "exited" not in self._shell_status:
            self._shell_status = "disconnected: any key to leave"
        if self.state == STATE_SHELL:
            self.dirty = True

    # --- RRC (Reticulum Relay Chat) GUI API, called by rrc_client ---------

    def add_rrc_hub(self, dest_hash, name=None, hops=None, seen=None, fav=False):
        """Add or update a hub's row (RRC tab): a Lookup pick or a favourite.
        The cursor stays on its hub across an eviction: the next click must
        not open a different one."""
        entry = self.rrc_hubs.get(dest_hash)
        if entry is None:
            self._evict(TAB_RRC)
            self.rrc_hubs[dest_hash] = {"name": name, "hops": hops,
                                        "seen": time.time() if seen is None else seen, "fav": fav}
            self._place(TAB_RRC, dest_hash)
        else:
            if name:
                entry["name"] = name
            if hops is not None:
                entry["hops"] = hops
            entry["seen"] = time.time() if seen is None else max(entry.get("seen", 0), seen)
            if fav is True:
                entry["fav"] = fav
        self.dirty = True

    def rrc_status(self, text):
        self._rrc_status = text
        self.dirty = True

    def rrc_line(self, kind, nick, text):
        self._rrc_lines.append((kind, nick, text))
        while len(self._rrc_lines) > RRC_SCROLLBACK:
            self._rrc_lines.pop(0)
        self._rrc_flat = None            # the wrapped view is now stale
        if self._rrc_scroll_chat > 0:
            # The user is deliberately reading back. Snapping to the newest
            # line here yanked them to the bottom on every arrival, which a
            # busy room, a long /list reply or the MOTD burst makes constant
            # -- the LXMF view only snaps for your own messages. Hold the
            # anchor exactly instead: the window is measured back from the
            # end (_visible_lines), so keeping the same rows on screen means
            # adding the new line's *wrapped* height, not 1. That is exact
            # whether or not the ring just evicted an older line, because
            # eviction shifts the window and the content by the same amount
            # -- until the ring is FULL. Then the flattened length plateaus
            # while an unclamped anchor keeps climbing: the view sticks on
            # the oldest screen, and _scroll_down needs one trackball tick
            # per excess line to get back, with nothing on screen to say
            # why. Clamp to the top of the scrollback.
            import rrc_ui
            anchor = self._rrc_scroll_chat + len(rrc_ui._wrap_line(kind, nick,
                                                                   text))
            top = max(0, len(rrc_ui._flatten(self)) - (BODY_ROWS - 1))
            self._rrc_scroll_chat = max(0, min(anchor, top))
        self.dirty = True

    def rrc_roster(self, count, exact=True):
        """Member count, and whether it is the room or only what we saw.

        `exact` is defaulted so any caller predating the member panel keeps
        working. rrc_client passes it from _roster_exact: True when the hub
        volunteered its member list or answered /who, False when the roster
        is just who we watched arrive.
        """
        self._rrc_members = count
        self._rrc_members_exact = exact
        self.dirty = True

    def rrc_rooms(self, rooms):
        """Room snapshot from a /list reply: [(bare_name, topic), ...].

        Names arrive without the "#" -- rrc_client.join() owns that strip
        and the wire must never carry one -- so the picker adds it for
        display exactly like every other room name on screen.

        _rrc_list_seen records that a reply landed at all, which is what
        separates "this hub has no registered public rooms" (a normal
        state on a hub whose rooms are all on-demand) from "we never
        asked". The picker only re-requests in the second case.
        """
        self._rrc_rooms = rooms
        self._rrc_list_seen = True
        if self._rrc_panel and self._rrc_panel_kind == "rooms":
            import rrc_ui
            rrc_ui.panel_clamp(self)
        self.dirty = True

    def rrc_members(self, members):
        """Roster snapshot: [(identity_hash, nick_or_None), ...]. The member
        panel (rrc_ui.draw_member_panel) reads ui._rrc_roster directly; the
        selection has to be re-clamped here too, or a roster that shrank
        while the panel was open leaves _rrc_panel_idx pointing past the
        end for the next draw.

        The scroll offset is clamped against the top of the valid window
        (len(members) - PANEL_ROWS), not against the selection index: a
        mass PART can shrink the roster to fewer members than fit on
        screen while idx and scroll are both still deep in a long list, and
        clamping scroll to idx would leave it stranded above 0, hiding
        members that now fit. Clamp scroll first, then idx, so both land
        correctly regardless of which was further out of range."""
        import rrc_ui
        self._rrc_roster = members
        self._rrc_members = len(members)
        max_scroll = max(0, len(members) - rrc_ui.PANEL_ROWS)
        if self._rrc_panel_scroll > max_scroll:
            self._rrc_panel_scroll = max_scroll
        if self._rrc_panel_idx >= len(members):
            self._rrc_panel_idx = max(0, len(members) - 1)
        self.dirty = True

    def rrc_joined(self, room):
        self._rrc_room = room
        self.state = STATE_RRC_CHAT
        # Stamped like every other state change (see _state_change_ms uses):
        # rrc_ui's "empty composer + backspace parts the room" reads this to
        # ignore a phantom keyboard byte arriving on the switch, which would
        # otherwise part the room the instant it was joined.
        self._state_change_ms = time.ticks_ms()
        self.dirty = True

    def rrc_welcome(self, hub_name):
        self._rrc_hub_name = hub_name
        self.state = STATE_RRC_ROOMS
        self._state_change_ms = time.ticks_ms()
        self.dirty = True

    def rrc_closed(self):
        self._rrc_room = None
        self.dirty = True

    # --- Browser page view ---

    def _row_image_link(self, row):
        """Return the link index if `row` is an image marker (a link whose
        URL carries the \\x01 sentinel), else None."""
        for s in row:
            li = s[4]
            if (li is not None and li < len(self.browser_links)
                    and self.browser_links[li][0].startswith("\x01")):
                return li
        return None

    def _expand_image_blocks(self):
        """Replace each single image-marker row with a full page-viewport
        block of rows, so the image scrolls row-by-row. Colour TFT only."""
        n = BODY_ROWS - 1
        out = []
        self._browser_image_rows = {}
        self._page_images = {}
        for row in self.browser_lines:
            li = self._row_image_link(row)
            if li is None:
                out.append(row)
                continue
            self._page_images[li] = {
                "src": self.browser_links[li][0][1:],  # strip \x01 sentinel
                "state": "idle", "buf": None, "w": 0, "h": 0,
            }
            base = len(out)
            for r in range(n):
                self._browser_image_rows[base + r] = (li, r)
                out.append([])   # purely visual; the draw loop blits the strip
        self.browser_lines = out

    def show_page(self, title, path, lines, links, can_back=False, keep_pos=False):
        """Display a rendered micron page (called by nomad_browser). keep_pos
        preserves the scroll/cursor across a reload of the same page."""
        self.browser_title = title
        self.browser_path = path
        self.browser_lines = lines
        self.browser_links = links
        self._browser_can_back = can_back
        self._browser_status_until = 0
        if not self._mono:
            self._expand_image_blocks()   # reassigns self.browser_lines
        else:
            self._browser_image_rows = {}
            self._page_images = {}
        if keep_pos:
            # clamp the preserved scroll to the (possibly changed) content
            _rows = self._browser_rows()
            self.browser_scroll = max(0, min(self.browser_scroll, max(0, len(self.browser_lines) - _rows)))
        else:
            self.browser_scroll = 0
            self.browser_cursor = -1
            self._browser_link_sub = 0
        self._browser_link_rows = {}
        self._page_gen += 1
        if self.state != STATE_BROWSER:
            self.state = STATE_BROWSER
            self._state_change_ms = time.ticks_ms()
        self.dirty = True

    def _browser_exit(self):
        """Leave the browser back to the node screen (NET tab)."""
        if self.on_browser_exit:
            try:
                self.on_browser_exit()
            except Exception:
                pass
        self.browser_status = None
        self._browser_status_until = 0
        self.browser_lines = []
        self.browser_links = []
        self._browser_link_sub = 0
        self.node_tab = 1
        self.state = STATE_NODES
        self._state_change_ms = time.ticks_ms()
        self.dirty = True

    def _browser_back(self):
        went = False
        if self.on_browse_back:
            try:
                went = self.on_browse_back()
            except Exception:
                went = False
        if not went:
            self._browser_exit()

    def _browser_row_links(self, doc_idx):
        """Ordered list of distinct link indices on document row doc_idx."""
        if doc_idx < 0 or doc_idx >= len(self.browser_lines):
            return []
        out = []
        for s in self.browser_lines[doc_idx]:
            if s[4] is not None and (not out or out[-1] != s[4]):
                out.append(s[4])
        return out

    def _browser_cursor_links(self):
        """Distinct link indices on the current cursor row, or []."""
        if self.browser_cursor < 0:
            return []
        return self._browser_row_links(self.browser_scroll + self.browser_cursor)

    def _browser_follow_cursor(self):
        """Open the selected link on the cursor row."""
        if self.browser_cursor < 0:
            return
        links = self._browser_cursor_links()
        if links:
            sub = min(self._browser_link_sub, len(links) - 1)
            li = links[sub]
        else:
            li = self._browser_link_rows.get(self.browser_cursor)
        if li is None or li >= len(self.browser_links):
            return
        if self.on_browse_follow:
            self.browser_status = "opening..."
            self.dirty = True
            self.on_browse_follow(self.browser_links[li][0])

    def _row_has_link(self, idx):
        for s in self.browser_lines[idx]:
            if s[4] is not None:
                return True
        return False

    def _browser_rows(self):
        return _pro.BROWSER_ROWS if _pro is not None else (BODY_ROWS - 1)

    def _jump_next_link(self):
        """Move the cursor to the next link (stepping across multi-link rows)."""
        _rows = self._browser_rows()
        lines = self.browser_lines
        if self.browser_cursor >= 0:
            cur_links = self._browser_cursor_links()
            if self._browser_link_sub + 1 < len(cur_links):
                self._browser_link_sub += 1
                self.dirty = True
                return
        cur = self.browser_cursor if self.browser_cursor >= 0 else -1
        start = self.browser_scroll + cur + 1
        for idx in range(start, len(lines)):
            if self._row_has_link(idx):
                if idx < self.browser_scroll or idx >= self.browser_scroll + _rows:
                    self.browser_scroll = max(0, min(idx, len(lines) - _rows))
                self.browser_cursor = idx - self.browser_scroll
                self._browser_link_sub = 0
                self.dirty = True
                return
        self.dirty = True

    def _jump_prev_link(self):
        """Move the cursor to the previous link (stepping across multi-link rows)."""
        _rows = self._browser_rows()
        lines = self.browser_lines
        if self.browser_cursor >= 0:
            cur_links = self._browser_cursor_links()
            if cur_links and self._browser_link_sub > 0:
                self._browser_link_sub -= 1
                self.dirty = True
                return
        cur = self.browser_cursor if self.browser_cursor >= 0 else 0
        start = self.browser_scroll + cur - 1
        for idx in range(min(start, len(lines) - 1), -1, -1):
            row_links = self._browser_row_links(idx)
            if row_links:
                if idx < self.browser_scroll or idx >= self.browser_scroll + _rows:
                    self.browser_scroll = max(0, min(idx, len(lines) - _rows))
                self.browser_cursor = idx - self.browser_scroll
                self._browser_link_sub = len(row_links) - 1
                self.dirty = True
                return
        self.dirty = True

    def _browser_page(self, delta):
        """Page the viewport by delta rows, clamped; cursor stays in-window."""
        _rows = self._browser_rows()
        max_scroll = max(0, len(self.browser_lines) - _rows)
        self.browser_scroll = max(0, min(self.browser_scroll + delta, max_scroll))
        if self.browser_cursor >= _rows:
            self.browser_cursor = _rows - 1
        self._browser_link_sub = 0
        self.dirty = True

    def _browser_goto(self, top):
        """Jump to the top or bottom of the page."""
        _rows = self._browser_rows()
        self.browser_scroll = 0 if top else max(0, len(self.browser_lines) - _rows)
        self.browser_cursor = -1
        self._browser_link_sub = 0
        self.dirty = True

    def _handle_key_browser(self, ch, key):
        if self.browser_status and self._browser_status_until:
            self.browser_status = None
            self._browser_status_until = 0
            self.dirty = True
        if ch == 0x08:    # Backspace — back, or exit at stack bottom
            self._browser_back()
            return True
        elif ch == 0x1B:  # Esc — straight out to the NET tab
            self._browser_exit()
            return True
        elif ch == 0x0D:  # Enter mirrors the trackball click
            self._browser_follow_cursor()
            return True
        elif ch == 0x20:  # Space — page down
            self._browser_page(BODY_ROWS - 2)
            return True
        elif key == b'r' or key == b'R':
            if self.on_browse_refresh and self.browser_path:
                self.browser_status = "reloading..."
                self.dirty = True
                self.on_browse_refresh()
            return True
        elif key == b'n' or key == b'N':
            self._jump_next_link()
            return True
        elif key == b'p' or key == b'P':
            self._jump_prev_link()
            return True
        elif key == b'b' or key == b'B':  # page up
            self._browser_page(-(BODY_ROWS - 2))
            return True
        elif key == b'g':  # top
            self._browser_goto(True)
            return True
        elif key == b'G':  # bottom
            self._browser_goto(False)
            return True
        return False

    # --- Shell screen (STATE_SHELL) -----------------------------------------

    @staticmethod
    def _safe_decode(buf):
        try:
            return bytes(buf).decode("utf-8")
        except Exception:
            return "".join(chr(b) if 32 <= b < 127 else "?" for b in buf)

    def draw_shell(self):
        if self._shell_menu:
            self._draw_shell_menu()
            return
        if _pro is not None:
            _pro.shell_menu_gone(self)
            _pro.draw_shell_chrome(self)
        # Body grid comes from the shell font (64x24 or 80x32); the 8x16
        # tft.text() grid is the fallback when no font module could be loaded.
        sf = self._shell_font
        rh = sf.h if sf else CHAR_H
        cols = sf.cols if sf else COLS
        if _pro is not None:
            rows = _pro.shell_body_rows(self)
            y0 = _pro.SHELL_BODY_Y
            _track_h = _pro.SHELL_DOCK_Y - y0
        else:
            rows = sf.rows if sf else BODY_ROWS
            y0 = BODY_Y
            _track_h = BODY_ROWS * CHAR_H
        lines = self._terminal.lines if self._terminal else [""]
        n = len(lines)
        mx = max(0, n - rows)
        if self._shell_view > mx:          # clamp (scrollback may have trimmed)
            self._shell_view = mx
        start = max(0, n - rows - self._shell_view)
        visible = lines[start:start + rows]
        if len(self._shell_cache) != rows:
            self._shell_cache = [''] * rows
        cache = self._shell_cache
        for i in range(rows):
            y = y0 + i * rh
            text = visible[i] if i < len(visible) else ""
            # cache key keys on absolute line index so a scroll shift forces redraw
            key = str(start + i) + "\x00" + text
            if cache[i] == key:
                continue
            cache[i] = key
            if sf:
                # Glyph-index bytes. Fast path: an all-ASCII line encodes 1:1
                # to UTF-8, so the C encoder does the work and _tb()'s per-char
                # Python loop is skipped — which is every line a shell emits
                # except ones carrying Cyrillic or CP437 box glyphs.
                clipped = text[:cols]
                slots = clipped.encode()
                if len(slots) != len(clipped):
                    slots = self._tb(clipped)
                sf.draw_row(self.tft, slots, y)
            else:
                self.tft.text(self.font, self._tb(_pad(text)), 0, y,
                              self.BODY_FG, self.BG_DARK)

        # Scroll indicator on the right edge (below the navbar), when there's
        # more scrollback than one screen. Drawn after the rows: a composited
        # row blits the full 320px width and would otherwise paint over it.
        self.tft.fill_rect(SBAR_X, y0, SBAR_W, _track_h, self.BG_DARK)
        if n > rows:
            _bar_h = max(6, _track_h * rows // n)
            _bar_y = y0 + (n - rows - self._shell_view) * _track_h // n
            self.tft.fill_rect(SBAR_X, _bar_y, SBAR_W, _bar_h, self.DIM_CYAN)

        if _pro is not None:
            _pro.draw_shell_dock(self)
            return

        # Footer: transient status wins; else the input line (line mode, while
        # typing) or a hint that always advertises how to quit + scroll.
        if self._shell_status:
            foot = self._shell_status[:COLS]
            fkey = "S\x00" + foot
            if self._cache[FOOT_SLOT] != fkey:
                self._cache[FOOT_SLOT] = fkey
                self._hint_zones = []
                self.tft.text(self.font, self._tb(_pad(foot)), 0, INPUT_Y, self.NEON_MAG, self.BG_DARK)
        elif self._shell_line_mode and self._shell_input:
            self._cache[FOOT_SLOT] = ''           # input redraws live; repaint on next status change
            self._draw_input_line(self._safe_decode(self._shell_input))
        else:
            # Line mode quits on Backspace; raw mode sends Backspace to the
            # remote and quits from the keys menu (or ~.).
            if self._shell_line_mode:
                hints = (("BKSP", "quit"), ("CLICK", "keys"), ("BALL", "scroll", True))
            else:
                hints = (("CLICK", "keys"), ("BALL", "scroll", True))
            pos = "[+" + str(self._shell_view) + "] " if self._shell_view else ""
            fkey = "\x02" + str(self._shell_line_mode) + pos
            if self._cache[FOOT_SLOT] != fkey:
                self._cache[FOOT_SLOT] = fkey
                self._draw_hints(hints, pos)

    def _shell_send(self, data):
        if data:
            self._shell_at_line_start = data[-1] in (0x0d, 0x0a)
        self._shell_view = 0   # sending input snaps the view back to the live bottom
        if self.on_shell_input:
            try:
                self.on_shell_input(bytes(data))
            except Exception:
                pass

    def _shell_rows(self):
        """Visible terminal rows for the active shell font (8x16 fallback)."""
        if _pro is not None:
            return _pro.shell_body_rows(self)
        return self._shell_font.rows if self._shell_font else BODY_ROWS

    def _shell_scroll(self, delta):
        """Scroll the local terminal scrollback (delta>0 = toward older lines)."""
        if self._terminal is None:
            return
        mx = max(0, len(self._terminal.lines) - self._shell_rows())
        self._shell_view = max(0, min(self._shell_view + delta, mx))
        self.dirty = True

    # --- shell control-key menu (trackball-click overlay) -------------------

    def _shell_menu_open(self):
        self._shell_menu = True
        self._shell_menu_idx = 0
        self._cache = [''] * CACHE_ROWS
        # The menu paints over the body with the 8x16 font, so every composited
        # terminal row underneath it is stale once the menu closes.
        self._shell_cache = [''] * len(self._shell_cache)
        self.dirty = True

    def _shell_menu_move(self, delta):
        self._shell_menu_idx = (self._shell_menu_idx + delta) % len(_SHELL_CTRL_ITEMS)
        self.dirty = True

    def _shell_menu_close(self):
        self._shell_menu = False
        self._cache = [''] * CACHE_ROWS
        self._shell_cache = [''] * len(self._shell_cache)
        self.dirty = True

    def _shell_menu_label(self, i):
        """Menu row text. The font row shows the live grid, so the size can be
        read off — and watched change — without leaving the menu."""
        label, kind, _ = _SHELL_CTRL_ITEMS[i]
        if kind == "font":
            sf = self._shell_font
            return "Font     %dx%d" % (sf.cols if sf else COLS,
                                       sf.rows if sf else BODY_ROWS)
        return label

    def _shell_menu_exec(self):
        _, kind, payload = _SHELL_CTRL_ITEMS[self._shell_menu_idx]
        if kind == "font":
            # Cycle in place. The menu deliberately stays open so repeated
            # clicks step through the sizes with the label updating each time,
            # instead of closing and making you reopen it to try the next one.
            self._shell_font_idx = (self._shell_font_idx + 1) % len(_SHELL_FONTS)
            self._set_shell_font(notify=True)   # clears both row caches
            return
        self._shell_menu = False
        self._cache = [''] * CACHE_ROWS
        self._shell_cache = [''] * len(self._shell_cache)
        self.dirty = True
        if kind == "send":
            self._shell_send(payload)
        elif kind == "mode":
            self._shell_line_mode = not self._shell_line_mode
            self._shell_view = 0
        elif kind == "quit":
            self._leave_shell()
        # "close": already closed above

    def _draw_shell_menu(self):
        if _pro is not None:
            return _pro.draw_shell_menu(self)
        self._draw_row_cached(1, "Control keys (trackball):", BODY_Y, self.NEON_CYAN)
        rows = BODY_ROWS - 1
        n = len(_SHELL_CTRL_ITEMS)
        for i in range(rows):
            y = BODY_Y + (i + 1) * CHAR_H
            ci = i + 2
            if i < n:
                line = ("> " if i == self._shell_menu_idx else "  ") + self._shell_menu_label(i)
                if i == self._shell_menu_idx:
                    ck = "\x01" + line
                    if self._cache[ci] != ck:
                        self._cache[ci] = ck
                        self.tft.text(self.font, self._tb(_pad(line)), 0, y, self.YELLOW, self.SEL_BG)
                else:
                    self._draw_row_cached(ci, line, y, self.NEON_CYAN, self.BG_DARK)
            else:
                self._draw_row_cached(ci, "", y, self.NEON_CYAN)
        if self._cache[FOOT_SLOT] != "\x02menu":
            self._cache[FOOT_SLOT] = "\x02menu"
            self._draw_hints((("CLICK", "send"), ("U/D", "move", True), ("BKSP", "close")))

    def _leave_shell(self):
        if self.on_shell_disconnect:
            try:
                self.on_shell_disconnect()
            except Exception:
                pass
        self._terminal = None
        self._shell_status = None
        self._shell_connected = False
        self._shell_menu = False
        # Release the glyph cache + row buffer (~10KB) back to the heap.
        self._shell_font = None
        self._shell_cache = []
        gc.collect()
        self.node_tab = TAB_SSH
        self.state = STATE_NODES
        self._state_change_ms = time.ticks_ms()
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _handle_key_shell(self, ch, key):
        if ch == 0:
            return False
        # Control-key menu open: Enter sends the selection, Backspace closes.
        if self._shell_menu:
            if ch == 0x0D:
                self._shell_menu_exec()
            elif ch == 0x08:
                self._shell_menu_close()
            return True
        # After the session ended, any key returns to the SSH tab.
        if not self._shell_connected and self._shell_status and "leave" in self._shell_status:
            self._leave_shell()
            return True
        # Control bytes straight from the keyboard (Ctrl-C=0x03, Ctrl-D=0x04,
        # Ctrl-Z=0x1a, ...) always go to the remote in either mode.
        if 0 < ch < 0x20 and ch not in (0x08, 0x09, 0x0d, 0x1b):
            self._shell_send(bytes([ch]))
            return True
        if self._shell_line_mode:
            return self._handle_shell_line(ch, key)
        return self._handle_shell_char(ch, key)

    def _handle_shell_line(self, ch, key):
        if ch == 0x08:                     # Backspace: edit the line, or leave when empty
            if self._shell_input:
                self._shell_input = self._shell_input[:-1]
                self._input_dirty = True
            elif time.ticks_diff(time.ticks_ms(), self._state_change_ms) > 500:
                # Empty input + Backspace = leave the shell (the T-Deck has no
                # Esc key; this matches how chat/browser exit).
                self._leave_shell()
            return True
        if ch == 0x1B:                     # Esc also leaves (if the keyboard ever emits it)
            self._leave_shell()
            return True
        if ch == 0x0D:                     # Enter — escapes, else send line
            line = bytes(self._shell_input)
            self._shell_input = bytearray()
            self._input_dirty = True
            if line == b"~.":
                self._leave_shell()
                return True
            if line == b"~l":
                self._shell_line_mode = False
                self._shell_view = 0
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            self._shell_send(line + b"\n")
            return True
        if ch == 0x09:                     # Tab (completion is remote-side)
            self._shell_input += b"\t"
            self._shell_view = 0
            self._input_dirty = True
            return True
        if 0x20 <= ch < 0x7F:
            self._shell_input += key
            self._shell_view = 0           # typing snaps to the live bottom
            self._input_dirty = True
            return True
        return True

    def _handle_shell_char(self, ch, key):
        # SSH-style ~ escape at the start of a line.
        if self._shell_at_line_start and not self._shell_escape and ch == 0x7E:  # '~'
            self._shell_escape = True
            return True
        if self._shell_escape:
            self._shell_escape = False
            if ch == 0x2E:                 # '.' -> quit
                self._leave_shell()
                return True
            if ch == 0x6C:                 # 'l' -> line mode
                self._shell_line_mode = True
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            if ch == 0x7E:                 # '~~' -> literal tilde
                self._shell_send(b"~")
                return True
            self._shell_send(b"~")         # not a command: send ~ then the char
        if ch == 0x0D:
            self._shell_send(b"\r")
        elif ch == 0x08:
            self._shell_send(b"\x7f")      # DEL — typical erase char
        elif ch == 0x09:
            self._shell_send(b"\t")
        elif ch == 0x1B:
            self._shell_send(b"\x1b")
        elif 0x20 <= ch < 0x7F:
            self._shell_send(key)
        return True

    def _handle_key_chat(self, ch, key):
        if ch == 0x08:  # Backspace
            if len(self.cmd_buf) > 0:
                self.cmd_buf = self.cmd_buf[:-1]
                self._input_dirty = True
            elif time.ticks_diff(time.ticks_ms(), self._state_change_ms) > 500:
                # Empty input + backspace = return to node list
                # (500ms guard prevents phantom keyboard bytes from flipping back)
                self.state = STATE_NODES
                self.chat_scroll = 0
                self._state_change_ms = time.ticks_ms()
                self.dirty = True
            return True
        elif ch == 0x0D:  # Enter — send message, or open the media under the cursor
            if len(self.cmd_buf) > 0 and self.selected_peer:
                text = self.cmd_buf.decode()
                self.cmd_buf = bytearray()
                mid = self.add_chat_message(self.selected_peer, True, text, status=1)
                if self.on_send:
                    self.on_send(self.selected_peer, text, mid)
                self.dirty = True
            elif self.chat_cursor >= 0:
                # Nothing to send: Enter mirrors the trackball click on the
                # highlighted line, which is the only click the Pro has here
                # (alt+w aside). An empty composer never sends, so this
                # takes nothing away from the v1.
                self._chat_open_cursor_media()
            return True
        elif ch == 0x1B:  # Escape — back to node list
            if time.ticks_diff(time.ticks_ms(), self._state_change_ms) > 500:
                self.state = STATE_NODES
                self.chat_scroll = 0
                self._state_change_ms = time.ticks_ms()
                self.dirty = True
            return True
        elif 0x20 <= ch < 0x7F:  # Printable
            # '0' (Sym+0 mic key) with empty input = start voice recording.
            # Only '0' triggers it so messages can start with r/R/other chars.
            if key == b'0' and len(self.cmd_buf) == 0 and self.selected_peer:
                self._enter_recording()
                return True
            self.cmd_buf += key
            self._input_dirty = True
            return True
        return False

    def _draw_recording(self):
        """Draw the recording screen. Deliberately STATIC — it is painted once
        when warming starts and once when capture starts, and never updated
        during capture. Any redraw makes the C display driver hold the GIL,
        which starves the core-1 mic thread and hurts the audio, so there is no
        VU meter or live counter here (row cache skips the unchanged rows)."""
        if _pro is not None:
            return _pro.draw_recording(self)
        if self._rec_warming:
            # After a light sleep the v1's ADC takes a few seconds to come
            # back; the count shows it is still trying (the node cancels
            # the recording if it gives up), so it cannot read as a hang.
            title, tcol = "Warming mic... %ds" % self._rec_warm_secs, self.NEON_CYAN
            hint = "Esc=cancel"
        else:
            title, tcol = "* Recording *", self.NEON_MAG
            hint = "Enter=send   Esc=cancel"
        mid = BODY_ROWS // 2
        for i in range(BODY_ROWS):
            y = BODY_Y + i * CHAR_H
            if i == mid - 1:
                self._draw_row_cached(i + 1, title.center(COLS), y, tcol)
            elif i == mid + 1:
                self._draw_row_cached(i + 1, hint.center(COLS), y, self.DIM_CYAN)
            else:
                self._draw_row_cached(i + 1, "", y, self.NEON_CYAN)
        self._hint_zones = []
        self.tft.text(self.font, _pad(""), 0, INPUT_Y, self.DIM_CYAN, self.BG_DARK)

    def _enter_recording(self):
        """Switch to recording state. Shows '* Recording *' immediately —
        capture content includes audio from ~the keypress (DMA ring), so the
        user can speak at once; 'Warming mic...' appears only if the slow
        ADC re-warm fallback engages (driven by _recording_loop)."""
        # No callback means the board has no microphone. Entering the state
        # anyway would show a recording screen that never records.
        if self.on_record_start is None:
            return
        self._rec_seconds = 0
        self._rec_level = 0
        self._rec_warming = False
        self._rec_warm_secs = 0
        self.state = STATE_RECORDING
        self._prev_state = -1
        self._state_change_ms = time.ticks_ms()
        self._cache = [''] * CACHE_ROWS
        self.dirty = True
        if self.on_record_start:
            self.on_record_start()

    def _handle_key_recording(self, ch, key):
        """Any key stops recording. Esc/Backspace=cancel, anything else=send."""
        if ch == 0x1B or ch == 0x08:  # Esc or Backspace — cancel
            send = False
        else:
            send = True  # Enter, space, any key — stop & send
        if self.on_record_stop:
            self.on_record_stop(send=send)
        self.state = STATE_CHAT
        self._state_change_ms = time.ticks_ms()
        self._cache = [''] * CACHE_ROWS
        self.dirty = True
        return True

    def _handle_key_settings(self, ch, key):
        if self._settings_editing:
            if ch == 0x0D:
                self._settings_edit_accept()
                return True
            if ch == 0x08 or ch == 0x1B:
                self._settings_edit_cancel()
                return True
            return True
        if self._settings_page == _SET_MAIN:
            armed = self._setup_armed
            if armed != -1 and time.ticks_diff(time.ticks_ms(), self._setup_armed_ms) > SETUP_ARM_MS:
                armed = -1                   # the window closed: this Enter arms again
            self._disarm_setup()             # any key disarms; Enter on WiFi re-arms below
            if ch == 0x1B or (ch == 0x08 and time.ticks_diff(time.ticks_ms(), self._state_change_ms) > 500):
                self.state = STATE_NODES
                self._state_change_ms = time.ticks_ms()
                self.dirty = True
                return True
            elif ch == 0x0D:  # Enter
                if self._settings_idx == 0:  # WiFi: the backbone switch
                    if self._backbone != "off":
                        # Switch off: link, station, LoRa back. It drops the
                        # session and clears every chat, so it takes a second
                        # Enter (the Pro's confirming tap arrives with the arm
                        # set); any other key disarms.
                        if armed != 0:
                            self._setup_armed = 0
                            self._setup_armed_ms = time.ticks_ms()
                            self._cache = [''] * CACHE_ROWS
                            self.dirty = True
                            return True
                        self._wifi_scanning = False
                        if self.on_wifi_disconnect:
                            self.on_wifi_disconnect()
                        self._cache = [''] * CACHE_ROWS
                        self.dirty = True
                        return True
                    self._settings_page = _SET_WIFI_SCAN
                    self._settings_idx = 0
                    self._settings_scroll = 0
                    self._wifi_networks = []
                    self._wifi_scanning = True
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    if self.on_wifi_scan:
                        asyncio.create_task(self._do_wifi_scan())
                    return True
                elif self._settings_idx == 1:  # Backbone: host and access code
                    self._open_tcp_form()
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 2:  # Node name
                    self._settings_page = _SET_NODE_NAME
                    self.cmd_buf = bytearray(self.node_name.encode())
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 3:  # LoRa reset (only a wedged radio)
                    if self.lora_online or self._tcp_enabled:
                        return True          # healthy, or paused under the link: select only
                    if self.on_lora_reset:
                        self.on_lora_reset()
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 4:  # Volume
                    if self._has_trackball:
                        self._settings_edit_begin()
                        return True
                    self._volume = (self._volume + 1) % 11  # cycle 0-10
                    if self.on_volume:
                        self.on_volume(self._volume)
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 5:  # Keyboard backlight toggle
                    self.set_kbd_backlight_pref(not self._kbd_bl)
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 6:  # Auto-announce toggle
                    self._auto_announce = not self._auto_announce
                    if self.on_auto_announce:
                        try:
                            self.on_auto_announce(self._auto_announce)
                        except Exception:
                            pass
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 7:  # Sleep timeout
                    if self._has_trackball:
                        self._settings_edit_begin()
                        return True
                    self._cycle_timeout(1)
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 8:  # Auto-wake policy
                    if self._has_trackball:
                        self._settings_edit_begin()
                        return True
                    self._cycle_wake(1)
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 9:  # Radio stats page
                    self._settings_page = _SET_RADIO
                    self._settings_scroll = 0
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 10:  # LoRa radio config page
                    self._settings_page = _SET_LORA
                    self._lora_edit = dict(self._lora_cfg)
                    self._lora_field = 0
                    self._lora_applying = ""
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == 11:  # Time zone
                    if self._has_trackball:
                        self._settings_edit_begin()
                        return True
                    self._step_tz(1)
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == _SET_HAPTICS:  # Touch feedback toggle (Pro)
                    self._haptics = not self._haptics
                    if self.on_haptics:
                        try:
                            self.on_haptics(self._haptics)
                        except Exception:
                            pass
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif self._settings_idx == _SET_SD_CHATS and self._sd_present:  # Save conversations to SD
                    self._save_chats_sd = not self._save_chats_sd
                    if self.on_save_chats_sd:
                        try:
                            ok = self.on_save_chats_sd(self._save_chats_sd)
                            if ok is False:
                                self._save_chats_sd = not self._save_chats_sd
                        except Exception:
                            pass
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                elif (12 <= self._settings_idx < 12 + _ADDR_ROWS
                      and self.my_lxma_uri):  # Addr -> its QR code
                    self._settings_page = _SET_QR
                    self._qr_ms = time.ticks_ms()
                    self._qr_hold = True
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
                # the Id rows are informational — Enter does nothing
        elif self._settings_page == _SET_QR:
            if ch == 0x1B or ch == 0x08:
                self._settings_page = _SET_MAIN
                self._settings_idx = 12
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
        elif self._settings_page == _SET_RADIO:
            if ch == 0x1B or ch == 0x08:
                self._settings_page = _SET_MAIN
                self._settings_idx = 9
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
        elif self._settings_page == _SET_LORA:
            if ch == 0x1B or ch == 0x08:   # back — discard unapplied edits
                self._lora_edit = None
                self._lora_applying = ""
                self._settings_page = _SET_MAIN
                self._settings_idx = 10
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif ch == 0x0D:   # Enter / trackball click
                if self._lora_field == 0:          # Freq -> numeric entry page
                    self._settings_page = _SET_LORA_FREQ
                    self.cmd_buf = bytearray()     # type a fresh value; Enter empty keeps current
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                elif self._lora_field == _LORA_APPLY:
                    self._lora_apply()
                elif self._lora_field >= 5:        # Net / Pass -> text entry
                    key = _LORA_TEXT_FIELDS[self._lora_field - 5]
                    self._lora_applying = ""
                    self._open_text("Network name" if key == "networkname" else "Passphrase",
                                    self._lora_edit, key, _SET_LORA)
                else:                              # BW/SF/CR/TX -> edit (v1) or cycle (Pro)
                    if self._has_trackball:
                        self._settings_edit_begin()
                    else:
                        self._lora_cycle(_LORA_FIELDS[self._lora_field], 1)
                        self._lora_applying = ""
                        self._cache = [''] * CACHE_ROWS
                        self.dirty = True
                return True
        elif self._settings_page == _SET_LORA_FREQ:
            if ch == 0x1B:   # cancel, keep old freq
                self._settings_page = _SET_LORA
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif ch == 0x08:   # Backspace (empty -> back)
                if len(self.cmd_buf) > 0:
                    self.cmd_buf = self.cmd_buf[:-1]
                    self._input_dirty = True
                else:
                    self._settings_page = _SET_LORA
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                return True
            elif ch == 0x0D:   # save — parse, clamp, store into the edit copy
                try:
                    v = int(self.cmd_buf.decode().strip())
                except Exception:
                    v = self._lora_edit["freq_khz"]
                self._lora_edit["freq_khz"] = _clamp(v, _LORA_FREQ_MIN, _LORA_FREQ_MAX)
                self._lora_applying = ""
                self.cmd_buf = bytearray()
                self._settings_page = _SET_LORA
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif 0x30 <= ch <= 0x39:   # digits only
                self.cmd_buf += key
                self._input_dirty = True
                return True
            return True   # swallow anything else on the numeric page
        elif self._settings_page == _SET_WIFI_SCAN:
            if ch == 0x1B or ch == 0x08:
                self._settings_page = _SET_MAIN
                self._settings_idx = 0
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif ch == 0x0D and self._wifi_networks:
                idx = self._settings_idx
                if 0 <= idx < len(self._wifi_networks):
                    self._wifi_ssid = self._wifi_networks[idx][0]
                    self._wifi_err = ""
                    self._settings_page = _SET_WIFI_PASS
                    self.cmd_buf = bytearray()
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                    return True
            elif key == b'r' or key == b'R':  # rescan
                self._settings_idx = 0
                self._settings_scroll = 0
                self._wifi_err = ""
                self._wifi_networks = []
                self._wifi_scanning = True
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                if self.on_wifi_scan:
                    asyncio.create_task(self._do_wifi_scan())
                return True
        elif self._settings_page == _SET_WIFI_PASS:
            if self._wifi_connecting:
                return True  # ignore input while the async connect runs
            if ch == 0x1B:
                self._settings_page = _SET_WIFI_SCAN
                self._settings_idx = 0
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif ch == 0x08:  # Backspace
                if len(self.cmd_buf) > 0:
                    self.cmd_buf = self.cmd_buf[:-1]
                    self._input_dirty = True
                else:
                    self._settings_page = _SET_WIFI_SCAN
                    self._settings_idx = 0
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                return True
            elif ch == 0x0D:  # Enter — connect (async; UI shows "connecting")
                password = self.cmd_buf.decode()
                self.cmd_buf = bytearray()
                self._cache = [''] * CACHE_ROWS
                if self.on_wifi_connect:
                    self._wifi_connecting = True
                    self.dirty = True
                    self.on_wifi_connect(self._wifi_ssid, password)
                else:
                    self._settings_page = _SET_MAIN
                    self._settings_idx = 0
                    self.dirty = True
                return True
            elif 0x20 <= ch < 0x7F:  # Printable
                self.cmd_buf += key
                self._input_dirty = True
                return True
        elif self._settings_page == _SET_TCP_HOST:
            if self._tcp_connecting:
                return True  # ignore input while the async connect runs
            if self._tcp_edit is None:        # the page set directly, not via the row
                self._tcp_edit = self._tcp_seed()
            if ch == 0x1B or ch == 0x08:   # back -- discard the edits
                self._tcp_edit = None
                self._settings_page = _SET_MAIN
                self._settings_idx = 1
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif ch == 0x0D:   # Enter / trackball click on the selected row
                f = self._tcp_field
                if f == _TCP_CONNECT:
                    self._tcp_apply()
                elif f == 4:                       # IFAC size cycles
                    self._tcp_cycle_size(1)
                else:                              # Host / Port / Net / Pass -> text entry
                    self._open_text(("Host", "Port", "Network name", "Passphrase")[f],
                                    self._tcp_edit, _TCP_FIELDS[f], _SET_TCP_HOST,
                                    keep_empty=(f <= 1))
                return True
            return True
        elif self._settings_page == _SET_TEXT:
            if self._text_entry is None:      # the page set without _open_text()
                self._close_text(_SET_MAIN)
                return True
            title, d, fkey, back, keep = self._text_entry
            if ch == 0x1B:   # cancel, keep the old value
                self._close_text(back)
                return True
            elif ch == 0x08:   # Backspace (empty -> back)
                if len(self.cmd_buf) > 0:
                    self.cmd_buf = self.cmd_buf[:-1]
                    self._input_dirty = True
                else:
                    self._close_text(back)
                return True
            elif ch == 0x0D:   # store; an empty line clears (or keeps, for the host)
                value = self.cmd_buf.decode().strip()
                if fkey == "port" and not value.isdigit():
                    value = ""                     # letters: keep the old port
                if fkey == "host" and ":" in value:
                    h, _, pt = value.rpartition(":")   # a pasted host:port fills both rows
                    if h and pt.isdigit():
                        value = h
                        d["port"] = pt
                if value or not keep:
                    d[fkey] = value
                self._close_text(back)
                return True
            elif 0x20 <= ch < 0x7F:  # Printable
                self.cmd_buf += key
                self._input_dirty = True
                return True
            return True
        elif self._settings_page == _SET_NODE_NAME:
            if ch == 0x1B:
                self._settings_page = _SET_MAIN
                self._settings_idx = 2
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif ch == 0x08:  # Backspace
                if len(self.cmd_buf) > 0:
                    self.cmd_buf = self.cmd_buf[:-1]
                    self._input_dirty = True
                else:
                    self._settings_page = _SET_MAIN
                    self._settings_idx = 2
                    self._cache = [''] * CACHE_ROWS
                    self.dirty = True
                return True
            elif ch == 0x0D:  # Enter — save name
                name = self.cmd_buf.decode().strip()
                self.cmd_buf = bytearray()
                if name:
                    self.node_name = name
                    if self.on_node_name:
                        self.on_node_name(name)
                self._settings_page = _SET_MAIN
                self._settings_idx = 2
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
                return True
            elif 0x20 <= ch < 0x7F:  # Printable
                self.cmd_buf += key
                self._input_dirty = True
                return True
        return False

    # --- Settings drawing ---

    def draw_settings(self):
        if _pro is not None:
            _pro.settings_page(self)
        if self._settings_page == _SET_MAIN:
            self._draw_settings_main()
        elif self._settings_page == _SET_WIFI_SCAN:
            self._draw_wifi_scan()
        elif self._settings_page == _SET_WIFI_PASS:
            self._draw_wifi_pass()
        elif self._settings_page == _SET_TCP_HOST:
            self._draw_settings_tcp()
        elif self._settings_page == _SET_TEXT:
            self._draw_text_entry()
        elif self._settings_page == _SET_NODE_NAME:
            self._draw_node_name()
        elif self._settings_page == _SET_RADIO:
            self._draw_settings_radio()
        elif self._settings_page == _SET_LORA:
            self._draw_settings_lora()
        elif self._settings_page == _SET_LORA_FREQ:
            self._draw_lora_freq()
        elif self._settings_page == _SET_QR:
            self._draw_settings_qr()

    def set_tz(self, minutes):
        """Display time zone offset in minutes (UTC-12..UTC+14, wrapping)."""
        global _TZ
        if minutes > 14 * 60:
            minutes = -12 * 60
        elif minutes < -12 * 60:
            minutes = 14 * 60
        self._tz_min = minutes
        _TZ = minutes * 60
        self._cache[0] = ''              # header clock
        self._invalidate_chat_lines()    # message timestamps
        self.dirty = True

    def _step_tz(self, delta):
        self.set_tz(self._tz_min + 30 * delta)
        if self.on_tz:
            try:
                self.on_tz(self._tz_min)
            except Exception:
                pass

    def _timeout_label(self):
        ms = self._screen_timeout_ms
        return "never" if not ms else str(ms // 1000) + "s"

    def _wake_label(self):
        return ("msgs", "all", "never")[self._wake_mode]

    def _setup_title(self, text):
        """A Setup page's title row: two columns in on the v1, like the rows
        under it (the Pro draws its own header band from the bare text)."""
        return text if _pro is not None else "  " + text

    def _draw_settings_main(self):
        if _pro is not None:
            return _pro.draw_setup(self)
        self._draw_row_cached(1, self._setup_title("Setup"), BODY_Y, self.NEON_CYAN)

        wifi_line = "WiFi: " + self._wifi_value(width=COLS - 8)
        tcp_line = "Backbone: " + (self._tcp_target or self._tcp_default)
        name_line = "Name: " + self.node_name
        # The radio is stopped while the backbone link carries the traffic;
        # lora_online keeps the last health reading, so the row says why.
        lora_line = "LoRa: " + ("paused (backbone)" if self._tcp_enabled else
                                "Online" if self.lora_online else "OFFLINE (click=reset)")

        vol_bar = "#" * self._volume + "." * (10 - self._volume)
        vol_line = "Vol:  [" + vol_bar + "] " + str(self._volume)
        kbbl_line = "Kbd light: " + ("ON" if self._kbd_bl else "OFF")
        anc_line = "Announce: " + ("AUTO" if self._auto_announce else "manual")
        sleep_line = "Sleep: " + self._timeout_label()
        wake_line = "Wake: " + self._wake_label()
        radio_line = "Radio stats"
        c = self._lora_cfg
        loracfg_line = ("LoRa cfg: %dk SF%d BW%s"
                        % (c["freq_khz"], c["sf"], c["bw"]))
        tz_line = "Time zone: " + _tz_label(self._tz_min)
        # Our LXMF address, then our identity hash (what an rnsh listener's
        # -a list and an RRC hub operator ask for). Inert rows.
        tail = (_hash_rows("Addr: ", self.my_address)
                + _hash_rows("Id:   ", self.my_identity_hash))
        items = [wifi_line, tcp_line, name_line, lora_line, vol_line,
                 kbbl_line, anc_line, sleep_line, wake_line, radio_line,
                 loracfg_line, tz_line] + tail
        # Rows whose click opens a sub-page get a small > marker: WiFi (the
        # scan list, only while disconnected -- connected, a click drops it),
        # Backbone (its form), Name, Radio stats, LoRa cfg, Addr (its QR code).
        subpage = (self._backbone == "off",
                   True,
                   True, False, False, False, False, False, False, True, True,
                   False, bool(self.my_lxma_uri)) + (False,) * (len(tail) - 1)
        # items/subpage are by index; the rows are shown in _setup_order().
        # More rows than the v1 body holds: scroll with the selection.
        order = self._setup_order()
        rows = BODY_ROWS - 1
        try:
            pos = order.index(self._settings_idx)
        except ValueError:
            pos = 0
        top = max(0, pos - rows + 1)
        for i in range(rows):
            y = BODY_Y + (i + 1) * CHAR_H
            if top + i < len(order):
                idx = order[top + i]
                if idx == _SET_SD_CHATS:
                    line = "  Save conversations to SD: " + ("ON" if self._save_chats_sd else "OFF")
                    sub = False
                else:
                    line = "  " + items[idx]
                    sub = subpage[idx]
                sel = idx == self._settings_idx
                editing = sel and self._settings_editing
                if editing and ":" in line:
                    colon = line.index(":") + 1
                    val = line[colon:].lstrip()
                    pad = line[colon:len(line) - len(val)]
                    line = line[:colon] + pad + "<" + val + ">"
                cache_key = (('\x01' if sel else '') + ('\x02' if sub else '')
                             + ('\x03' if editing else '') + line)
                if self._cache[i + 2] == cache_key:
                    continue
                self._cache[i + 2] = cache_key
                # The label (up to the colon, or the whole row when it has no
                # value) in its own colour: dim, so the value carries the row;
                # white on the selected row against the yellow value.
                label = line[:line.index(":") + 1] if ":" in line else line
                if sel:
                    self._row(line, y, self.YELLOW, self.SEL_BG)
                    self.tft.text(self.font, self._tb(label), 0, y, self.WHITE, self.SEL_BG)
                    self.tft.fill_rect(4, y, 3, CHAR_H,
                                       self.NEON_GREEN if editing else self.NEON_MAG)
                else:
                    self._row(line, y, self.NEON_CYAN)
                    self.tft.text(self.font, self._tb(label), 0, y, self.DIM_CYAN, self.BG_DARK)
                if sub:
                    self._bitmap(_SUBPAGE, 9, y + (CHAR_H - _SUBPAGE[1]) // 2,
                                 self.YELLOW if sel else self.DIM_CYAN)
            else:
                self._draw_row_cached(i + 2, "", y, self.NEON_CYAN)

        self._draw_settings_bottom_bar()

    def _draw_settings_qr(self):
        """Our contact URI as a QR code: dark modules on a light square with
        the 4-module quiet zone scanners expect, as large as whole pixels
        per module allow. Static, so it is painted once per visit."""
        if self._cache[1] == '\x00qr':
            return
        uri = self.my_lxma_uri
        if self._qr is None or self._qr[0] != uri:
            import qr
            self._qr = (uri, qr.encode(uri))
        mod = self._qr[1]
        n = 49
        top = BODY_Y + CHAR_H
        self.tft.fill_rect(0, BODY_Y, SCREEN_W, SEP_Y - BODY_Y, self.BG_DARK)
        if _pro is not None:
            _pro.rrc_header(self, "< Scan: Columba, MeshChatX", "")
        else:
            self.tft.text(self.font, "< Scan: Columba, MeshChatX", 0, BODY_Y,
                          self.NEON_CYAN, self.BG_DARK)
        s = min(SCREEN_W, SEP_Y - top) // (n + 8)
        side = (n + 8) * s
        x0 = (SCREEN_W - side) // 2
        y0 = top + (SEP_Y - top - side) // 2
        # The e-ink shim inks bright colours and leaves dark ones as paper,
        # so there the "light" square is the background colour.
        paper, ink = (self.BG_DARK, 0xFFFF) if self._mono else (0xFFFF, 0x0000)
        self.tft.fill_rect(x0, y0, side, side, paper)
        x0 += 4 * s
        y0 += 4 * s
        for y in range(n):
            row = y * n
            x = 0
            while x < n:
                if mod[row + x]:
                    e = x + 1
                    while e < n and mod[row + e]:
                        e += 1
                    self.tft.fill_rect(x0 + x * s, y0 + y * s, (e - x) * s, s, ink)
                    x = e
                else:
                    x += 1
        self._draw_settings_bottom_bar(False)
        for i in range(1, BODY_ROWS + 1):
            self._cache[i] = '\x00qr'

    def _draw_settings_radio(self):
        stats = []
        if self.get_radio_stats:
            try:
                stats = self.get_radio_stats()
            except Exception:
                stats = [("error", "")]
        if COLS < 40:
            # A narrow screen: shorter label column, and a value that still
            # does not fit goes on its own row(s) under the label.
            lines = []
            for label, value in stats:
                line = "  " + _pad(str(label), 11) + str(value)
                if len(line) <= COLS:
                    lines.append(line)
                else:
                    lines.append("  " + str(label))
                    for w in self._wrap_text(str(value), COLS - 4):
                        lines.append("    " + w)
        else:
            lines = ["  " + _pad(str(label), 14) + str(value) for label, value in stats]
        stats = lines
        self._radio_rows = len(stats)
        _rows = BODY_ROWS - 1
        # clamp scroll to content (stats count varies as the page refreshes)
        max_scroll = max(0, len(stats) - _rows)
        if self._settings_scroll > max_scroll:
            self._settings_scroll = max_scroll
        hdr = "< Radio / Mesh"
        if len(stats) > _rows:
            hdr = hdr + "   (scroll)"
        self._draw_row_cached(1, hdr, BODY_Y, self.NEON_CYAN)
        visible = stats[self._settings_scroll:self._settings_scroll + _rows]
        for i in range(_rows):
            y = BODY_Y + (i + 1) * CHAR_H
            if i < len(visible):
                self._draw_row_cached(i + 2, visible[i], y, self.NEON_CYAN)
            else:
                self._draw_row_cached(i + 2, "", y, self.NEON_CYAN)
        self._draw_settings_bottom_bar(_pro is None)   # nothing here to select

    def _lora_field_lines(self):
        """Human-readable value strings for the five editable fields, in
        _LORA_FIELDS order. Reads the pending edit copy if the page is open."""
        e = self._lora_edit or self._lora_cfg
        return [
            "Freq   " + str(e["freq_khz"]) + " kHz",
            "BW     " + str(e["bw"]) + " kHz",
            "SF     " + str(e["sf"]),
            "CR     4/" + str(e["coding_rate"]),
            "TX     " + str(e["tx_power"]) + " dBm",
        ]

    def _draw_settings_lora(self):
        """The five radio rows, the access-code group, Apply & Save. The
        Apply row carries the result of the last apply itself: the LCD has
        no row left for a status line once the group is on the page."""
        e = self._lora_edit or self._lora_cfg
        modified = self._lora_edit is not None and self._lora_edit != self._lora_cfg
        hdr = "< LoRa Radio" + ("   *modified" if modified else "")
        self._draw_row_cached(1, hdr, BODY_Y,
                              self.NEON_MAG if modified else self.NEON_CYAN)
        if self._lora_applying == "applied":
            apply_row = ("[ Applied & saved ]", "action", _LORA_APPLY)
        elif self._lora_applying == "failed":
            apply_row = ("[ Apply FAILED ]", "fail", _LORA_APPLY)
        else:
            apply_row = ("[ Apply & Save ]", "action", _LORA_APPLY)
        rows = [("", "gap")]
        for fi, fl in enumerate(self._lora_field_lines()):
            if self._settings_editing and fi == self._lora_field:
                fl = fl[:7] + "<" + fl[7:] + ">"
            rows.append((fl, "text", fi))
        rows.append(("", "gap"))
        rows += self._code_rows(e, 5)
        rows.append(("", "gap"))
        rows.append(apply_row)
        self._draw_form(rows, self._lora_field)
        self._draw_settings_bottom_bar()

    # --- forms: the TCP page and the LoRa editor share this ---------------

    def _code_rows(self, e, first):
        """The bracketed access-code group: legend, Net, Pass (and, where
        e has one, the IFAC size). Fields number from `first`. Blank values
        read "none" in the dim colour, so an optional field looks optional."""
        rows = [(_CODE_LEGEND, "legend"), _SPACE]
        on = bool(e.get("networkname") or e.get("passphrase"))
        for i, (label, key) in enumerate((("Net    ", "networkname"), ("Pass   ", "passphrase"))):
            v = e.get(key) or ""
            if i:
                rows.append(_SPACE)
            rows.append((label + (v or "none"), "text" if v else "dim", first + i, True))
        if "ifac_size" in e:
            rows.append(_SPACE)
            rows.append(("IFAC   " + (str(e["ifac_size"] * 8) + " bit" if on else "off"),
                         "text" if on else "dim", first + 2, True))
        rows.append(_SPACE)           # the rows sit centred between legend and foot
        return rows

    def _draw_form(self, rows, sel):
        """Rows: (text, kind[, field[, in_group]]), kind one of gap, blank,
        space, legend, text, dim, action, fail; `field` is the row's index
        for the cursor, `in_group` puts it inside the bracket. Rows sit at an
        explicit y, so a "gap" can be half a row on the LCD, where the LoRa
        editor has no spare rows; "blank" is a full one; "space" is the air
        between a group's rows, half a row where there is room (the Pro) and
        nothing on the LCD, with the rail running through it. Gaps and the
        tail of the body are painted on the first draw after an
        invalidation, so the page before cannot show through; rows keep
        their own cache."""
        first = self._cache[2] == ''
        y = BODY_Y + CHAR_H
        bottom = BODY_Y + BODY_ROWS * CHAR_H
        idx = 2
        n = len(rows)
        hits = []
        for i in range(n):
            r = rows[i]
            kind = r[1]
            if kind == "gap" or kind == "blank":
                h = CHAR_H if (kind == "blank" or BODY_ROWS >= 14) else CHAR_H // 2
                if first:
                    self.tft.fill_rect(0, y, SCREEN_W, h, self.BG_DARK)
                y += h
                continue
            if kind == "space":
                if BODY_ROWS >= 14:
                    h = CHAR_H // 2
                    if first:
                        self.tft.fill_rect(0, y, SCREEN_W, h, self.BG_DARK)
                        self.tft.fill_rect(_RAIL_X, y, 2, h, self.DIM_CYAN)
                        if not _grouped_after(rows, i):
                            self.tft.fill_rect(_RAIL_X, y + h - 2, 12, 2, self.DIM_CYAN)   # the foot
                    y += h
                continue
            text = r[0]
            field = r[2] if len(r) > 2 else None
            grouped = len(r) > 3 and r[3]
            if field is not None:
                hits.append((y, field))
            if kind == "legend":
                self._draw_legend(idx, y, text)
            else:
                line = ("   " if grouped else "  ") + text
                selected = field is not None and field == sel
                drawn = False
                if selected:
                    editing = self._settings_editing
                    cache_key = ('\x03' if editing else '\x01') + line
                    if self._cache[idx] != cache_key:
                        self._cache[idx] = cache_key
                        self.tft.text(self.font, self._tb(_pad(line)), 0, y,
                                      self.YELLOW, self.SEL_BG)
                        self.tft.fill_rect(4, y, 3, CHAR_H,
                                           self.NEON_GREEN if editing else self.NEON_MAG)
                        drawn = True
                else:
                    if kind == "action":
                        color = self.NEON_GREEN
                    elif kind == "dim":
                        color = self.DIM_CYAN
                    elif kind == "fail":
                        color = self.NEON_MAG
                    else:
                        color = self.NEON_CYAN
                    drawn = self._draw_row_cached(idx, line, y, color)
                if grouped and drawn:
                    # The foot goes under this row where the air after it is
                    # nothing (the LCD); where it is half a row, that draws it.
                    last = not _grouped_after(rows, i, BODY_ROWS >= 14)
                    self._draw_rail(y, last, selected)
            idx += 1
            y += CHAR_H
        if first and y < bottom:
            self.tft.fill_rect(0, y, SCREEN_W, bottom - y, self.BG_DARK)
        self._form_hits = tuple(hits)

    def _draw_legend(self, idx, y, text):
        """A group's caption row: a stub from the rail, the text in the dim
        colour, a rule out to the right margin, the rail starting below.
        Lines, not glyphs, like the body frame -- cheap on the LCD."""
        cache_key = "L" + text
        if self._cache[idx] == cache_key:
            return
        self._cache[idx] = cache_key
        self.tft.fill_rect(0, y, SCREEN_W, CHAR_H, self.BG_DARK)
        tx = 3 * CHAR_W
        self.tft.text(self.font, text, tx, y, self.DIM_CYAN, self.BG_DARK)
        mid = y + CHAR_H // 2
        self.tft.fill_rect(_RAIL_X, mid, tx - 4 - _RAIL_X, 1, self.DIM_CYAN)
        x1 = tx + len(text) * CHAR_W + 4
        self.tft.fill_rect(x1, mid, SCREEN_W - CHAR_W - x1, 1, self.DIM_CYAN)
        self.tft.fill_rect(_RAIL_X, mid, 2, CHAR_H - CHAR_H // 2, self.DIM_CYAN)

    def _draw_rail(self, y, last, selected):
        """The bracket's rail beside one grouped row, with a foot under the
        last. Drawn after the row, so it rides on the selection band: there
        the Pro's band is ink and only a dark fill comes out as paper."""
        c = self.BG_DARK if (selected and self._mono) else self.DIM_CYAN
        self.tft.fill_rect(_RAIL_X, y, 2, CHAR_H, c)
        if last:
            self.tft.fill_rect(_RAIL_X, y + CHAR_H - 2, 12, 2, c)

    def _draw_lora_freq(self):
        self._draw_row_cached(1, self._setup_title("LoRa Frequency (kHz)"), BODY_Y, self.NEON_CYAN)
        cur = (self._lora_edit or self._lora_cfg)["freq_khz"]
        self._draw_row_cached(2, "  current " + str(cur) + " kHz",
                              BODY_Y + CHAR_H, self.NEON_CYAN)
        self._draw_row_cached(3, "  range " + str(_LORA_FREQ_MIN) + "-"
                              + str(_LORA_FREQ_MAX), BODY_Y + 2 * CHAR_H, self.DIM_CYAN)
        for i in range(3, BODY_ROWS):
            self._draw_row_cached(i + 1, "", BODY_Y + i * CHAR_H, self.NEON_CYAN)
        self._draw_input_line(self.cmd_buf.decode())

    def _draw_settings_bottom_bar(self, select=True):
        """(CLICK)select ... (BKSP)back (or ok/cancel in inline edit mode):
        hotkeys in the main font and capitals like the node-list footer,
        one-char right margin."""
        self.tft.fill_rect(0, INPUT_Y, SCREEN_W, CHAR_H, self.BG_DARK)
        self._hint_zones = []
        left_rest = "ok" if self._settings_editing else "select"
        right_rest = "cancel" if self._settings_editing else "back"
        x = SCREEN_W - CHAR_W - len("(BKSP)" + right_rest) * CHAR_W
        # The select key is the ball's click where there is a ball.
        for kx, key, rest in ((0, "CLICK" if self._has_trackball else "ENT", left_rest),
                              (x, "BKSP", right_rest))[0 if select else 1:]:
            self.tft.text(self.font, "(", kx, INPUT_Y, self.DIM_CYAN, self.BG_DARK)
            self.tft.text(self.font, key, kx + CHAR_W, INPUT_Y, self.NEON_GREEN, self.BG_DARK)
            self.tft.text(self.font, ")" + rest, kx + (len(key) + 1) * CHAR_W, INPUT_Y,
                          self.DIM_CYAN, self.BG_DARK)
            self._hint_zones.append((self.state, kx, kx + (len(key) + len(rest) + 2) * CHAR_W,
                                     self._hint_key(key)))

    def _draw_wifi_scan(self):
        _hdr = ("WiFi: " + self._wifi_err[:18] + "  (r)escan"
                if self._wifi_err else "WiFi Networks   (r)escan")
        self._draw_row_cached(1, _hdr, BODY_Y,
                              self.NEON_MAG if self._wifi_err else self.NEON_CYAN)

        if not self._wifi_networks:
            msg = "  Scanning..." if self._wifi_scanning else "  No networks found"
            self._draw_row_cached(2, msg, BODY_Y + CHAR_H, self.DIM_CYAN)
            for i in range(2, BODY_ROWS):
                self._draw_row_cached(i + 1, "", BODY_Y + i * CHAR_H, self.NEON_CYAN)
        elif _pro is not None:
            _pro.draw_wifi_rows(self)
        else:
            visible_start = self._settings_scroll
            visible = self._wifi_networks[visible_start:visible_start + BODY_ROWS - 1]
            for i in range(BODY_ROWS - 1):
                y = BODY_Y + (i + 1) * CHAR_H
                if i < len(visible):
                    ssid, rssi = visible[i]
                    _w = COLS - 12             # 28 on the v1; leaves the signal on screen
                    line = "  " + _pad(ssid[:_w], _w) + str(rssi) + "dBm"
                    abs_idx = visible_start + i
                    if abs_idx == self._settings_idx:
                        cache_key = '\x01' + line
                        if self._cache[i + 2] != cache_key:
                            self._cache[i + 2] = cache_key
                            self.tft.text(self.font, self._tb(_pad(line)), 0, y, self.YELLOW, self.SEL_BG)
                            self.tft.fill_rect(4, y, 3, CHAR_H, self.NEON_MAG)
                    else:
                        self._draw_row_cached(i + 2, line, y, self.NEON_CYAN)
                else:
                    self._draw_row_cached(i + 2, "", y, self.NEON_CYAN)

        self._draw_settings_bottom_bar()

    def _draw_wifi_pass(self):
        self._draw_row_cached(1, self._setup_title("Connect to: " + self._wifi_ssid[:26]), BODY_Y, self.NEON_CYAN)

        for i in range(1, BODY_ROWS):
            self._draw_row_cached(i + 1, "", BODY_Y + i * CHAR_H, self.NEON_CYAN)

        if self._wifi_connecting:
            self._draw_row_cached(5, "Connecting...".center(COLS),
                                  BODY_Y + 4 * CHAR_H, self.NEON_GREEN)
            self.tft.text(self.font, _pad(""), 0, INPUT_Y, self.DIM_CYAN, self.BG_DARK)
        else:
            # Password input line
            self._draw_input_line(self.cmd_buf.decode())

    async def _do_wifi_scan(self):
        """Run WiFi scan in async task so UI renders 'Scanning...' first."""
        await asyncio.sleep_ms(100)  # yield to let UI draw "Scanning..."
        try:
            results = self.on_wifi_scan()
            self._wifi_networks = results or []
        except Exception as e:
            self._wifi_networks = []
            msg = str(e)
            # 0x0101 = ESP_ERR_NO_MEM: WLAN init needs ~120KB internal RAM,
            # already claimed by the native codecs + I2S (see README).
            self._wifi_err = ("no RAM for WiFi" if "0x0101" in msg
                              else (msg or "scan failed"))
            print("[WiFi] scan failed:", repr(e))
        self._wifi_scanning = False
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def set_backbone_state(self, state, ssid, ip, link=False):
        """The node's one state for the WiFi row (power.backbone_state):
        off / connecting / no_network / no_server / up. The older flags are
        derived from it: _wifi_connected for the pages that ask about the
        station, _tcp_enabled = `link` (the TCP interface exists, so TCP is
        the transport and the header shows the globe, through a blip too).
        Setup repaints when it is up."""
        self._backbone = state
        self._wifi_ssid_current = ssid or ""
        self._wifi_ip = ip or ""
        self._wifi_connected = state in ("up", "no_server")
        self._tcp_enabled = bool(link)
        if self.state == STATE_SETTINGS and self._settings_page == _SET_MAIN:
            self._cache = [''] * CACHE_ROWS
            self.dirty = True

    def _wifi_value(self, ip=True, width=None):
        """The WiFi row's value for the state (ip=False on the Pro's narrow
        row). With a width, a long network name is cut so the state after
        it still shows: the row's job is to tell the truth about the link."""
        st = self._backbone
        if st == "off":
            return "off"
        if self._setup_armed == 0:
            return "Enter again to disconnect"
        if st == "connecting":
            return "connecting..."
        name = self._wifi_ssid_current
        if st == "no_server":
            tail = ", no server"
        elif st == "no_network":
            tail = ", no network"
        elif ip and self._wifi_ip:
            tail = " [" + self._wifi_ip + "]"
        else:
            tail = ""
        if width and len(name) + len(tail) > width:
            name = name[:max(1, width - len(tail))]
        return name + tail

    def set_wifi_result(self, ip):
        """Async WiFi connect finished — ip string on success, None on fail."""
        self._wifi_connecting = False
        if ip:
            # Back to Setup: the node dials the backbone itself and the WiFi
            # row says how that goes (set_backbone_state).
            self._wifi_connected = True
            self._wifi_ssid_current = self._wifi_ssid
            self._wifi_ip = ip
            self._wifi_err = ""
            self._settings_page = _SET_MAIN
            self._settings_idx = 0
        else:
            self._wifi_err = "connect failed"
            self._settings_page = _SET_WIFI_SCAN
            self._settings_idx = 0
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def set_tcp_result(self, ok, addr):
        """Apply finished (the dial may have failed): what was typed is what
        the node saved, so the row and the form's seed show it either way;
        the link's state reaches the WiFi row through set_backbone_state."""
        self._tcp_connecting = False
        self._tcp_target = addr
        if self._tcp_edit is not None:
            self._tcp_ifac = {k: self._tcp_edit[k] for k in _TCP_FIELDS[2:]}
        self._tcp_edit = None
        self._settings_page = _SET_MAIN
        self._settings_idx = 1
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _draw_node_name(self):
        self._draw_row_cached(1, self._setup_title("Node Name"), BODY_Y, self.NEON_CYAN)

        for i in range(1, BODY_ROWS):
            self._draw_row_cached(i + 1, "", BODY_Y + i * CHAR_H, self.NEON_CYAN)

        # Name input line
        self._draw_input_line(self.cmd_buf.decode())

    def _draw_settings_tcp(self):
        """Settings > Backbone: the server host (its own group, the address
        is the row), the optional access code group, Apply."""
        self._draw_row_cached(1, self._setup_title("< Backbone"), BODY_Y, self.NEON_CYAN)
        if self._tcp_connecting:
            for i in range(1, BODY_ROWS):
                self._draw_row_cached(i + 1, "", BODY_Y + i * CHAR_H, self.NEON_CYAN)
            self._draw_row_cached(5, "Connecting...".center(COLS),
                                  BODY_Y + 4 * CHAR_H, self.NEON_GREEN)
            self.tft.text(self.font, _pad(""), 0, INPUT_Y, self.DIM_CYAN, self.BG_DARK)
            self._form_hits = ()      # no rows to tap while the connect runs
            return
        e = self._tcp_edit
        if e is None:                 # the page set directly, not via the row
            e = self._tcp_seed()
        # Host and Port with labels; on 30 columns a one-space gap keeps 22
        # characters for the host (the default fills them exactly).
        gap = "   " if COLS >= 40 else " "
        rows = [("", "blank"), ("Server", "legend"), _SPACE,
                ("Host" + gap + _tail(e["host"], COLS - 3 - 4 - len(gap)), "text", 0, True), _SPACE,
                ("Port" + gap + e["port"], "text", 1, True), _SPACE,
                ("", "blank")]
        rows += self._code_rows(e, 2)
        rows.append(("", "blank"))
        rows.append(("[ Apply ]", "action", _TCP_CONNECT))
        self._draw_form(rows, self._tcp_field)
        self._draw_settings_bottom_bar()

    def _draw_text_entry(self):
        if self._text_entry is None:
            self._close_text(_SET_MAIN)
            return
        title, d, key, back, keep = self._text_entry
        self._draw_row_cached(1, self._setup_title("< " + title), BODY_Y, self.NEON_CYAN)
        cur = d.get(key) or ""
        rows = [("", "blank"),
                ("current: " + (_tail(cur, COLS - 2 - 9) if cur else "none"), "text"),
                ("", "blank"),
                ("Enter empty keeps it" if keep else "Enter empty clears it", "dim")]
        self._draw_form(rows, -1)
        self._draw_input_line(self.cmd_buf.decode())

    def _tcp_seed(self):
        e = dict(self._tcp_ifac)
        addr = self._tcp_target or self._tcp_default
        host, _, port = addr.rpartition(":")
        if not host:                          # no colon: the whole thing is the host
            host, port = addr, "4242"
        e["host"] = host
        e["port"] = port
        return e

    def _open_tcp_form(self):
        """Settings > TCP (while off): the form, seeded from the saved link."""
        self._tcp_edit = self._tcp_seed()
        self._tcp_field = 0
        self._settings_page = _SET_TCP_HOST
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _tcp_cycle_size(self, delta):
        e = self._tcp_edit
        try:
            i = _IFAC_SIZES.index(e["ifac_size"])
        except ValueError:
            i = len(_IFAC_SIZES) - 1
        e["ifac_size"] = _IFAC_SIZES[(i + delta) % len(_IFAC_SIZES)]
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _tcp_apply(self):
        """The Apply row: parse host:port and hand it, with the code fields
        as typed, to the node (it saves, re-dials a link that is up, and
        reports back through set_tcp_result). A host that does not parse
        drops back to Setup, as the old entry page did."""
        e = self._tcp_edit
        host = e["host"].strip()
        port = int(e["port"]) if e["port"].strip().isdigit() else None
        if host and port and self.on_backbone_apply:
            self._tcp_connecting = True
            self._cache = [''] * CACHE_ROWS
            self.dirty = True
            self.on_backbone_apply(host, port, {k: e[k] for k in _TCP_FIELDS[2:]})
            return
        self._tcp_edit = None
        self._settings_page = _SET_MAIN
        self._settings_idx = 1
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def set_tcp_ifac(self, networkname, passphrase, ifac_size):
        """The saved access code of the TCP link (tdeck_node, at boot), what
        the form opens with."""
        self._tcp_ifac = {"networkname": networkname or "", "passphrase": passphrase or "",
                          "ifac_size": ifac_size or 16}

    def _open_text(self, title, d, key, back, keep_empty=False):
        """The shared text entry page for one string field of a form. Enter
        stores the line into d[key]; an empty line clears the field, or keeps
        it where keep_empty (the host, which cannot be blank). Esc, and
        Backspace on an empty line, go back with the field untouched."""
        self._text_entry = (title, d, key, back, keep_empty)
        self.cmd_buf = bytearray()
        self._settings_page = _SET_TEXT
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _close_text(self, back):
        self._text_entry = None
        self.cmd_buf = bytearray()
        self._settings_page = back
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def nav_event(self, name):
        """Feed a navigation event from something other than a trackball.

        Boards constructed with trackball=False have no pointing device, so
        their key handler calls this for the arrow and select keys. It drives
        the same counters the ISRs do, which keeps every navigation path in
        this class identical across boards.
        """
        if name == "up":
            self._irq_up += 1
        elif name == "down":
            self._irq_down += 1
        elif name == "left":
            self._irq_left += 1
        elif name == "right":
            self._irq_right += 1
        elif name == "click":
            self._irq_click += 1

    def _irq_handler_up(self, pin):
        if self._irq_pressed:
            return
        t = time.ticks_ms()
        if self._irq_click_settle:
            if 0 <= time.ticks_diff(t, self._irq_click_ms) < _TB_CLICK_SETTLE_MS:
                return
            self._irq_click_settle = 0
        dt = time.ticks_diff(t, self._irq_last_scroll)
        if self._irq_v_dir and 0 <= dt < _TB_DEBOUNCE_MS:
            return
        self._irq_last_scroll = t
        if self._irq_v_dir == 1 and 0 <= dt <= _TB_V_WINDOW_MS:
            self._irq_v_count += 1
        else:
            self._irq_v_dir = 1
            self._irq_v_count = 1
        if self._irq_v_count >= _TB_V_THRESHOLD:
            self._irq_v_count = 0
            self._irq_v_fire_ms = t
            self._irq_v_fired = 1
            self._irq_h_count = 0
            self._irq_up += 1

    def _irq_handler_down(self, pin):
        if self._irq_pressed:
            return
        t = time.ticks_ms()
        if self._irq_click_settle:
            if 0 <= time.ticks_diff(t, self._irq_click_ms) < _TB_CLICK_SETTLE_MS:
                return
            self._irq_click_settle = 0
        dt = time.ticks_diff(t, self._irq_last_scroll)
        if self._irq_v_dir and 0 <= dt < _TB_DEBOUNCE_MS:
            return
        self._irq_last_scroll = t
        if self._irq_v_dir == -1 and 0 <= dt <= _TB_V_WINDOW_MS:
            self._irq_v_count += 1
        else:
            self._irq_v_dir = -1
            self._irq_v_count = 1
        if self._irq_v_count >= _TB_V_THRESHOLD:
            self._irq_v_count = 0
            self._irq_v_fire_ms = t
            self._irq_v_fired = 1
            self._irq_h_count = 0
            self._irq_down += 1

    def _irq_handler_click(self, pin):
        # Fires on both edges. Hard-IRQ context: int arithmetic and attribute
        # stores only — anything that allocates raises inside the ISR.
        t = time.ticks_ms()
        if pin.value():  # rising edge: button released, classify the press
            # A release we never saw the press of (button held across boot)
            # carries no valid hold time — drop it rather than read it as long.
            if self._irq_pressed:
                self._irq_pressed = 0
                self._irq_v_count = 0
                self._irq_h_count = 0
                self._irq_click_ms = t
                self._irq_click_settle = 1
                if time.ticks_diff(t, self._irq_press_ms) >= _TB_LONG_PRESS_MS:
                    self._irq_last_click = t  # release bounce adds no click
                    self._irq_long_click += 1
                elif time.ticks_diff(t, self._irq_last_click) >= 200:
                    self._irq_last_click = t
                    self._irq_click += 1
        else:            # falling edge: button pressed, start the hold timer
            self._irq_press_ms = t
            self._irq_pressed = 1
            self._irq_v_count = 0
            self._irq_h_count = 0

    def _irq_handler_left(self, pin):
        if self._irq_pressed:
            return
        t = time.ticks_ms()
        if self._irq_click_settle:
            if 0 <= time.ticks_diff(t, self._irq_click_ms) < _TB_CLICK_SETTLE_MS:
                return
            self._irq_click_settle = 0
        if self._irq_v_fired:
            if 0 <= time.ticks_diff(t, self._irq_v_fire_ms) < _TB_V_LOCKOUT_MS:
                self._irq_h_count = 0
                return
            self._irq_v_fired = 0
        if self._irq_h_fired:
            if 0 <= time.ticks_diff(t, self._irq_h_fire_ms) < _TB_H_COOLDOWN_MS:
                self._irq_h_count = 0
                return
            self._irq_h_fired = 0
        dt = time.ticks_diff(t, self._irq_last_h)
        if self._irq_h_dir and 0 <= dt < _TB_H_PULSE_MS:
            return
        self._irq_last_h = t
        if self._irq_h_dir == -1 and 0 <= dt <= _TB_H_WINDOW_MS:
            self._irq_h_count += 1
        else:
            self._irq_h_dir = -1
            self._irq_h_count = 1
        if self._irq_h_count >= _TB_H_THRESHOLD:
            self._irq_h_count = 0
            self._irq_v_count = 0
            self._irq_h_fire_ms = t
            self._irq_h_fired = 1
            self._irq_left += 1

    def _irq_handler_right(self, pin):
        if self._irq_pressed:
            return
        t = time.ticks_ms()
        if self._irq_click_settle:
            if 0 <= time.ticks_diff(t, self._irq_click_ms) < _TB_CLICK_SETTLE_MS:
                return
            self._irq_click_settle = 0
        if self._irq_v_fired:
            if 0 <= time.ticks_diff(t, self._irq_v_fire_ms) < _TB_V_LOCKOUT_MS:
                self._irq_h_count = 0
                return
            self._irq_v_fired = 0
        if self._irq_h_fired:
            if 0 <= time.ticks_diff(t, self._irq_h_fire_ms) < _TB_H_COOLDOWN_MS:
                self._irq_h_count = 0
                return
            self._irq_h_fired = 0
        dt = time.ticks_diff(t, self._irq_last_h)
        if self._irq_h_dir and 0 <= dt < _TB_H_PULSE_MS:
            return
        self._irq_last_h = t
        if self._irq_h_dir == 1 and 0 <= dt <= _TB_H_WINDOW_MS:
            self._irq_h_count += 1
        else:
            self._irq_h_dir = 1
            self._irq_h_count = 1
        if self._irq_h_count >= _TB_H_THRESHOLD:
            self._irq_h_count = 0
            self._irq_v_count = 0
            self._irq_h_fire_ms = t
            self._irq_h_fired = 1
            self._irq_right += 1

    def handle_trackball(self):
        """Drain IRQ-captured trackball events."""
        # Read and reset counters — no disable_irq needed; worst case
        # an ISR fires between read and reset, losing one tick (harmless).
        long_click = self._irq_long_click;  self._irq_long_click = 0
        up = self._irq_up;  self._irq_up = 0
        down = self._irq_down;  self._irq_down = 0
        click = self._irq_click;  self._irq_click = 0
        left = self._irq_left;  self._irq_left = 0
        right = self._irq_right;  self._irq_right = 0
        if _pro is not None and self._sheet is not None and (up or down or left or right or click):
            _pro.sheet_close(self)      # a navigation key: the sheet goes, the key acts

        # Locking takes a long click; getting back in takes any click. The
        # ball sits recessed and stiff enough that a pocket press is not a
        # real risk, and demanding a 0.7s hold to look at the screen reads as
        # a stuck device. Either way the event is swallowed, so the click
        # that unlocks cannot also act on whatever it landed on.
        if self.locked:
            if click or long_click:
                self.unlock()
                return True
            return False

        # Locking is refused while recording: the mic thread owns the CPU and
        # no display state may change until capture ends.
        if long_click:
            if self.state != STATE_RECORDING:
                self.lock()
            return True

        if not (up or down or click or left or right):
            return False

        # If screen is off, consume the event and just wake
        if not self._screen_on:
            self.wake_screen(why="ball:" + ("click" if click else "up" if up else "down" if down
                                            else "left" if left else "right"))
            return True

        self.wake_screen(why="ball")

        # Clicking the trackball while voice playback is active cancels
        # playback immediately from any screen without acting underneath.
        if click and self._audio_status and self.on_audio_stop is not None:
            if self.on_audio_stop():
                return True

        # An open RRC panel takes the trackball entirely: scroll the rows,
        # click to act on the highlighted one, no page/tab switching and no
        # scrollback movement underneath it. Both panels behave this way --
        # members in a room, rooms in the console.
        if self._rrc_panel and self.state in (STATE_RRC_CHAT, STATE_RRC_ROOMS):
            import rrc_ui
            if up:
                rrc_ui.panel_scroll(self, -up)
            if down:
                rrc_ui.panel_scroll(self, down)
            if click:
                rrc_ui.panel_click(self)
            self.dirty = True
            return True

        # Diagonal-roll jitter: the ball emits stray pulses on the other
        # axis — only the dominant axis of this drain cycle counts
        # (vertical wins ties: scrolling is the common gesture).
        if up + down >= left + right:
            left = right = 0
        else:
            up = down = 0

        for _ in range(up):
            self._scroll_up()
        for _ in range(down):
            self._scroll_down()
        if left or right:
            if self.state == STATE_NODES:
                if not self._find:
                    # Cycle MSG -> NET -> SSH -> RRC (left = previous, right = next).
                    self._switch_tab((self.node_tab - 1 if left else self.node_tab + 1) % N_TABS)
            elif self.state == STATE_BROWSER:
                # Left never goes back (Backspace is back, Esc exits).
                # On a row with multiple links, left/right selects between
                # them; otherwise left/right pages up/down.
                links = self._browser_cursor_links()
                if len(links) > 1:
                    if left:
                        if self._browser_link_sub > 0:
                            self._browser_link_sub -= 1
                    else:
                        if self._browser_link_sub < len(links) - 1:
                            self._browser_link_sub += 1
                else:
                    self._browser_page(-(BODY_ROWS - 2) if left else (BODY_ROWS - 2))
            elif self.state == STATE_CHAT:
                # left/right = page through chat history
                _page = BODY_ROWS - 2
                if left:
                    self.chat_scroll = min(self.chat_scroll + _page, self._chat_max_scroll())
                else:
                    self.chat_scroll = max(0, self.chat_scroll - _page)
                self.chat_cursor = -1
                self.dirty = True
            elif self.state == STATE_SHELL:
                if not self._shell_menu:   # page scroll (menu ignores left/right)
                    _pg = self._shell_rows() - 1
                    self._shell_scroll(_pg if left else -_pg)
            elif self.state == STATE_SETTINGS:
                if self._settings_editing:
                    self._settings_edit_step(-1 if left else 1)
                elif not self._has_trackball:
                    self._settings_adjust(-1 if left else 1)
        if click:
            if self.state == STATE_IMAGE:
                self._exit_image_view()
            elif self.state == STATE_NODES:
                if self._find:
                    self._find_pick()
                elif self.node_tab == TAB_MSG:
                    self._enter_chat()
                elif self.node_tab == TAB_NET:
                    self._open_selected_node()
                elif self.node_tab == TAB_RRC:
                    import rrc_ui
                    rrc_ui.open_selected_hub(self)
                elif self.node_tab == TAB_SSH:
                    self._open_selected_shell()
            elif self.state == STATE_BROWSER:
                self._browser_follow_cursor()
            elif self.state == STATE_CHAT:
                self._chat_open_cursor_media()
            elif self.state == STATE_SETTINGS:
                self.handle_key(b'\x0D')
            elif self.state == STATE_RRC_ROOMS:
                # The console's own footer has always promised click=open.
                # It is also the only way in now: this screen has no text
                # field, so nothing else claims the gesture -- except the
                # join prompt, which owns the screen while it is up.
                if not self._rrc_prompt:
                    import rrc_ui
                    rrc_ui.panel_toggle(self, "rooms")
            elif self.state == STATE_RRC_CHAT:
                # Same gesture, the list this screen is about. The keyboard
                # cannot reach it: alt+w is resolved inside the keyboard's
                # own firmware and arrives as a plain 'w'.
                import rrc_ui
                rrc_ui.panel_toggle(self, "members")
            elif self.state == STATE_SHELL:
                # click opens the control-key menu, or sends the selection
                if self._shell_menu:
                    self._shell_menu_exec()
                else:
                    self._shell_menu_open()

        self.dirty = True
        return True

    def _scroll_up(self):
        if self.state == STATE_IMAGE:
            return
        elif self.state == STATE_NODES:
            if self._find:
                self._find_move(-1)
            elif _pro is not None:
                _pro.list_step(self, -1)
            elif self.node_tab == TAB_MSG:
                if self.selected_idx > 0:
                    self.selected_idx -= 1
                    if self.selected_idx < self.node_scroll:
                        self.node_scroll = self.selected_idx
            elif self.node_tab == TAB_NET:
                if self.net_idx > 0:
                    self.net_idx -= 1
                    if self.net_idx < self.net_scroll:
                        self.net_scroll = self.net_idx
            elif self.node_tab == TAB_RRC:
                if self._rrc_idx > 0:
                    self._rrc_idx -= 1
                    if self._rrc_idx < self._rrc_scroll:
                        self._rrc_scroll = self._rrc_idx
            else:  # TAB_SSH
                if self.ssh_idx > 0:
                    self.ssh_idx -= 1
                    if self.ssh_idx < self.ssh_scroll:
                        self.ssh_scroll = self.ssh_idx
        elif self.state == STATE_SETTINGS:
            if self._settings_editing:
                self._settings_edit_step(1)
            else:
                self._settings_scroll_up()
        elif self.state == STATE_BROWSER:
            # Move cursor up; scroll viewport when cursor reaches top
            if self.browser_cursor > 0:
                self.browser_cursor -= 1
                self._browser_link_sub = 0
            elif self.browser_cursor == 0 and self.browser_scroll > 0:
                self.browser_scroll -= 1
                self._browser_link_sub = 0
            elif self.browser_cursor < 0:
                self.browser_cursor = 0
                self._browser_link_sub = 0
        elif self.state == STATE_SHELL:
            if self._shell_menu:
                self._shell_menu_move(-1)
            else:
                self._shell_scroll(1)     # scroll terminal toward older output
        elif self.state in (STATE_RRC_CHAT, STATE_RRC_ROOMS):
            # Covers both RRC screens that render through _visible_lines --
            # the room view and the hub console (MOTD / "/list" replies,
            # both routinely longer than one screen). Panel-open is handled
            # earlier in handle_trackball and never reaches here. One tick
            # = one wrapped line toward older scrollback, clamped so the
            # window can't run past the top (same flatten _visible_lines
            # uses, so the clamp matches what actually gets drawn).
            import rrc_ui
            rows = BODY_ROWS - 1
            max_scroll = max(0, len(rrc_ui._flatten(self)) - rows)
            if self._rrc_scroll_chat < max_scroll:
                self._rrc_scroll_chat += 1
        elif self.state == STATE_CHAT:
            # Move cursor up; scroll viewport when cursor reaches top
            _chat_rows = self._chat_nvis
            if self.chat_cursor < 0:
                self.chat_cursor = _chat_rows - 1  # activate at bottom
            elif self.chat_cursor > 0:
                self.chat_cursor -= 1
            else:
                # Cursor at top — scroll viewport up (bounded so the view
                # never shrinks past the oldest full window)
                if self.chat_scroll < self._chat_max_scroll():
                    self.chat_scroll += 1
        else:
            # A state that wants trackball scrolling must claim it above --
            # this used to be a bare `else:` that silently meant "the LXMF
            # chat view" (STATE_RRC_CHAT/STATE_RRC_ROOMS both fell into it
            # in turn before they got their own branch). Doing nothing here
            # is a screen that just doesn't scroll, which gets noticed;
            # inheriting chat_cursor/chat_scroll doesn't.
            pass

    def _scroll_down(self):
        if self.state == STATE_IMAGE:
            return
        elif self.state == STATE_NODES:
            _rows = LIST_ROWS  # what the list shows (the Pro's rows are taller)
            if self._find:
                self._find_move(1)
            elif _pro is not None:
                _pro.list_step(self, 1)
            elif self.node_tab == TAB_MSG:
                if self.selected_idx < len(self._peer_keys) - 1:
                    self.selected_idx += 1
                    if self.selected_idx >= self.node_scroll + _rows:
                        self.node_scroll = self.selected_idx - _rows + 1
            elif self.node_tab == TAB_NET:
                if self.net_idx < len(self._node_keys) - 1:
                    self.net_idx += 1
                    if self.net_idx >= self.net_scroll + _rows:
                        self.net_scroll = self.net_idx - _rows + 1
            elif self.node_tab == TAB_RRC:
                if self._rrc_idx < len(self._rrc_keys) - 1:
                    self._rrc_idx += 1
                    if self._rrc_idx >= self._rrc_scroll + _rows:
                        self._rrc_scroll = self._rrc_idx - _rows + 1
            else:  # TAB_SSH
                if self.ssh_idx < len(self._shell_keys) - 1:
                    self.ssh_idx += 1
                    if self.ssh_idx >= self.ssh_scroll + _rows:
                        self.ssh_scroll = self.ssh_idx - _rows + 1
        elif self.state == STATE_SETTINGS:
            if self._settings_editing:
                self._settings_edit_step(-1)
            else:
                self._settings_scroll_down()
        elif self.state == STATE_BROWSER:
            # Move cursor down; scroll viewport when cursor reaches bottom
            _rows = self._browser_rows()
            max_scroll = max(0, len(self.browser_lines) - _rows)
            if self.browser_cursor < 0:
                self.browser_cursor = 0
                self._browser_link_sub = 0
            elif self.browser_cursor < _rows - 1:
                self.browser_cursor += 1
                self._browser_link_sub = 0
            elif self.browser_scroll < max_scroll:
                self.browser_scroll += 1
                self._browser_link_sub = 0
        elif self.state == STATE_SHELL:
            if self._shell_menu:
                self._shell_menu_move(1)
            else:
                self._shell_scroll(-1)    # scroll terminal toward newer output
        elif self.state in (STATE_RRC_CHAT, STATE_RRC_ROOMS):
            # One tick = one wrapped line toward the newest message; 0 is
            # the floor, and the only way back to it. rrc_line() no longer
            # snaps here on arrival -- it holds the reader's anchor instead
            # -- so this is what returns the view to the live tail.
            if self._rrc_scroll_chat > 0:
                self._rrc_scroll_chat -= 1
        elif self.state == STATE_CHAT:
            # Move cursor down; scroll viewport when cursor reaches bottom
            _chat_rows = self._chat_nvis
            if self.chat_cursor < 0:
                self.chat_cursor = 0  # activate at top
            elif self.chat_cursor < _chat_rows - 1:
                self.chat_cursor += 1
            else:
                # Cursor at bottom — scroll viewport down
                if self.chat_scroll > 0:
                    self.chat_scroll -= 1
        else:
            # A state that wants trackball scrolling must claim it above --
            # see the matching comment in _scroll_up.
            pass

    def _setup_step(self, d):
        """Move the Setup selection one row along _setup_order() (clamped)."""
        order = self._setup_order()
        try:
            r = order.index(self._settings_idx)
        except ValueError:
            r = 0
        if 0 <= r + d < len(order):
            r += d
        self._settings_idx = order[r]

    def _disarm_setup(self):
        """A move or a key other than the confirming Enter drops the arm,
        and the row's "Enter again" text with it."""
        if self._setup_armed != -1:
            self._setup_armed = -1
            self._cache = [''] * CACHE_ROWS
            self.dirty = True

    def _settings_scroll_up(self):
        if self._settings_page == _SET_MAIN:
            self._disarm_setup()
            if _pro is not None:
                _pro.setup_step(self, -1)
            else:
                self._setup_step(-1)
        elif self._settings_page == _SET_WIFI_SCAN:
            if self._settings_idx > 0:
                self._settings_idx -= 1
                if self._settings_idx < self._settings_scroll:
                    self._settings_scroll = self._settings_idx
        elif self._settings_page == _SET_RADIO:
            if self._settings_scroll > 0:
                self._settings_scroll -= 1
        elif self._settings_page == _SET_LORA:
            if self._lora_field > 0:
                self._lora_field -= 1
                self.dirty = True
        elif self._settings_page == _SET_TCP_HOST:
            if self._tcp_field > 0:
                self._tcp_field -= 1
                self.dirty = True

    def _settings_scroll_down(self):
        if self._settings_page == _SET_MAIN:
            self._disarm_setup()
            if _pro is not None:
                _pro.setup_step(self, 1)
            else:
                self._setup_step(1)
        elif self._settings_page == _SET_WIFI_SCAN:
            if self._settings_idx < len(self._wifi_networks) - 1:
                self._settings_idx += 1
                max_visible = _pro.MENU_ROWS if _pro is not None else BODY_ROWS - 2  # header row + 0-indexed
                if self._settings_idx >= self._settings_scroll + max_visible:
                    self._settings_scroll = self._settings_idx - max_visible + 1
        elif self._settings_page == _SET_RADIO:
            if self._settings_scroll < max(0, self._radio_rows - (BODY_ROWS - 1)):
                self._settings_scroll += 1
        elif self._settings_page == _SET_LORA:
            if self._lora_field < _LORA_APPLY:   # the Apply row is the last
                self._lora_field += 1
                self.dirty = True
        elif self._settings_page == _SET_TCP_HOST:
            if self._tcp_field < _TCP_CONNECT:
                self._tcp_field += 1
                self.dirty = True

    def _sleep_blocked(self):
        """Something the user is watching or waiting on: a transfer, audio
        playback, a voice recording (up to 15 s) or a DTMF listen (up to
        30 s) -- both longer than the default 10 s sleep -- or our QR code
        while someone lines a phone up on it (capped, in case it is left)."""
        return (self.transfer_progress is not None or self._audio_status is not None
                or self.state == STATE_RECORDING or self._find_listen == "on"
                or self._qr_holding())

    def _qr_holding(self):
        """True for _QR_HOLD_MS after the QR page opens. Latched off once it
        lapses: ticks_diff wraps after ~6 days, and a page left open that
        long would otherwise read as freshly opened and hold the screen on."""
        if self._qr_hold and not (
                self.state == STATE_SETTINGS and self._settings_page == _SET_QR
                and time.ticks_diff(time.ticks_ms(), self._qr_ms) < _QR_HOLD_MS):
            self._qr_hold = False
        return self._qr_hold

    def _cycle_timeout(self, delta=1):
        """Step the screen inactivity timeout through the preset choices."""
        choices = _TIMEOUT_CHOICES
        try:
            i = choices.index(self._screen_timeout_ms)
        except ValueError:
            i = 0
        self._screen_timeout_ms = choices[(i + delta) % len(choices)]
        if self.on_screen_timeout:
            try:
                self.on_screen_timeout(self._screen_timeout_ms)
            except Exception:
                pass

    def _cycle_wake(self, delta=1):
        """Step the auto-wake policy: 0 = messages, 1 = everything, 2 = never."""
        self._wake_mode = (self._wake_mode + delta) % 3
        if self.on_wake_mode:
            try:
                self.on_wake_mode(self._wake_mode)
            except Exception:
                pass

    def set_lora_config(self, cfg):
        """Sync the live radio params into the UI (called on boot and after a
        successful apply). Keeps _lora_cfg as the truth the editor starts from.
        bw is normalised to str so it matches _LORA_BW_CHOICES."""
        for k in _LORA_FIELDS:
            if k in cfg and cfg[k] is not None:
                self._lora_cfg[k] = cfg[k]
        self._lora_cfg["bw"] = str(self._lora_cfg["bw"])
        for k in _LORA_TEXT_FIELDS:       # absent = no code, as tdeck_node keeps LORA_CONFIG
            self._lora_cfg[k] = cfg.get(k) or ""

    def _lora_cycle(self, field, delta):
        """Step one pending field by delta (trackball L/R or click). BW wraps
        through the choice list; SF/CR/TX clamp; freq steps by _LORA_FREQ_STEP."""
        e = self._lora_edit
        if e is None:
            return
        if field == "freq_khz":
            e["freq_khz"] = _clamp(e["freq_khz"] + delta * _LORA_FREQ_STEP,
                                   _LORA_FREQ_MIN, _LORA_FREQ_MAX)
        elif field == "bw":
            choices = _LORA_BW_CHOICES
            try:
                i = choices.index(str(e["bw"]))
            except ValueError:
                i = 0
            e["bw"] = choices[(i + delta) % len(choices)]
        elif field == "sf":
            e["sf"] = _clamp(e["sf"] + delta, _LORA_SF_MIN, _LORA_SF_MAX)
        elif field == "coding_rate":
            e["coding_rate"] = _clamp(e["coding_rate"] + delta, _LORA_CR_MIN, _LORA_CR_MAX)
        elif field == "tx_power":
            e["tx_power"] = _clamp(e["tx_power"] + delta, _LORA_TX_MIN, _LORA_TX_MAX)

    def _lora_apply(self):
        """Push the pending edit to the radio via on_lora_config; on success
        commit it to _lora_cfg (so the main-page summary and a later reset use
        the new values). The page stays open showing the result."""
        params = dict(self._lora_edit)
        params["bw"] = str(params["bw"])
        ok = False
        if self.on_lora_config:
            try:
                ok = bool(self.on_lora_config(params))
            except Exception:
                ok = False
        if ok:
            self._lora_cfg = dict(self._lora_edit)
            self._lora_applying = "applied"
        else:
            self._lora_applying = "failed"
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _settings_edit_begin(self):
        """Enter inline edit mode for the selected multi-value settings row."""
        if self._settings_page == _SET_MAIN:
            if self._settings_idx == 4:
                self._settings_edit_orig = self._volume
            elif self._settings_idx == 7:
                self._settings_edit_orig = self._screen_timeout_ms
            elif self._settings_idx == 8:
                self._settings_edit_orig = self._wake_mode
            elif self._settings_idx == 11:
                self._settings_edit_orig = self._tz_min
            else:
                return False
        elif self._settings_page == _SET_LORA and 1 <= self._lora_field <= 4:
            if self._lora_edit is None:
                return False
            self._settings_edit_orig = self._lora_edit[_LORA_FIELDS[self._lora_field]]
        else:
            return False
        self._settings_editing = True
        self._cache = [''] * CACHE_ROWS
        self.dirty = True
        return True

    def _settings_edit_step(self, delta):
        """Step the option currently in inline edit mode (preview only;
        persisted on accept, restored on cancel)."""
        if self._settings_page == _SET_LORA:
            if 1 <= self._lora_field <= 4:
                self._lora_cycle(_LORA_FIELDS[self._lora_field], delta)
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
            return
        if self._settings_page != _SET_MAIN:
            return
        if self._settings_idx == 4:      # Volume
            self._volume = max(0, min(10, self._volume + delta))
        elif self._settings_idx == 7:    # Sleep timeout
            choices = _TIMEOUT_CHOICES
            try:
                i = choices.index(self._screen_timeout_ms)
            except ValueError:
                i = 0
            self._screen_timeout_ms = choices[(i + delta) % len(choices)]
        elif self._settings_idx == 8:    # Auto-wake policy
            self._wake_mode = (self._wake_mode + delta) % 3
        elif self._settings_idx == 11:   # Time zone
            self.set_tz(self._tz_min + 30 * delta)
        else:
            return
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _settings_edit_accept(self):
        """Commit the inline-edited setting and leave edit mode."""
        orig = self._settings_edit_orig
        self._settings_editing = False
        self._settings_edit_orig = None
        if self._settings_page == _SET_MAIN:
            if self._settings_idx == 4 and self._volume != orig:
                if self.on_volume:
                    self.on_volume(self._volume)
            elif self._settings_idx == 7 and self._screen_timeout_ms != orig:
                if self.on_screen_timeout:
                    try:
                        self.on_screen_timeout(self._screen_timeout_ms)
                    except Exception:
                        pass
            elif self._settings_idx == 8 and self._wake_mode != orig:
                if self.on_wake_mode:
                    try:
                        self.on_wake_mode(self._wake_mode)
                    except Exception:
                        pass
            elif self._settings_idx == 11 and self._tz_min != orig:
                if self.on_tz:
                    try:
                        self.on_tz(self._tz_min)
                    except Exception:
                        pass
        elif self._settings_page == _SET_LORA and 1 <= self._lora_field <= 4:
            if (self._lora_edit is not None
                    and self._lora_edit[_LORA_FIELDS[self._lora_field]] != orig):
                self._lora_applying = ""
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _settings_edit_cancel(self):
        """Restore the original value and leave inline edit mode."""
        orig = self._settings_edit_orig
        self._settings_editing = False
        self._settings_edit_orig = None
        if orig is not None:
            if self._settings_page == _SET_MAIN:
                if self._settings_idx == 4:
                    self._volume = orig
                elif self._settings_idx == 7:
                    self._screen_timeout_ms = orig
                elif self._settings_idx == 8:
                    self._wake_mode = orig
                elif self._settings_idx == 11:
                    self.set_tz(orig)
            elif self._settings_page == _SET_LORA and 1 <= self._lora_field <= 4:
                if self._lora_edit is not None:
                    self._lora_edit[_LORA_FIELDS[self._lora_field]] = orig
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def _settings_adjust(self, delta):
        """Left/right on an adjustable settings row (Pro arrows & touch)."""
        if self._settings_page == _SET_TCP_HOST:
            if self._tcp_field == 4 and self._tcp_edit is not None:
                self._tcp_cycle_size(delta)
            return
        if self._settings_page == _SET_LORA:
            if 0 <= self._lora_field <= 4:
                self._lora_cycle(_LORA_FIELDS[self._lora_field], delta)
                self._lora_applying = ""
                self._cache = [''] * CACHE_ROWS
                self.dirty = True
            return
        if self._settings_page != _SET_MAIN:
            return
        if self._settings_idx == 4:      # Volume
            self._volume = max(0, min(10, self._volume + delta))
            if self.on_volume:
                self.on_volume(self._volume)
        elif self._settings_idx == 7:    # Sleep timeout
            self._cycle_timeout(delta)
        elif self._settings_idx == 8:    # Auto-wake policy
            self._cycle_wake(delta)
        elif self._settings_idx == 11:   # Time zone
            self._step_tz(delta)
        else:
            return
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    # --- Data management ---

    def heard(self, tab, dest, name=None, rssi=None, hops=None, via=None):
        """An announce for a tab. A row takes the news in place and True comes
        back; anything else only counts toward the top row and False comes
        back. Never moves a row, the cursor or the window, and repaints only
        for a changed name: on a backbone these come several a second. A route
        this announce doesn't know (None) keeps the last one; via goes with
        hops, since a direct path has no relay."""
        if tab not in (TAB_MSG, TAB_NET, TAB_SSH, TAB_RRC):
            return False
        e = self._tab_list(tab)[1].get(dest)
        if e is None:
            if len(self._heard[tab]) < 100:
                self._heard[tab].add(dest[:4])
            return False
        # The first announce is also what a blank age was waiting for.
        if not e.get("seen") or (name and name != e.get("name")):
            self.dirty = True
        if name:
            old_name = e.get("name")
            e["name"] = name
            if tab == TAB_MSG and name != old_name and self.on_peer_name is not None:
                try:
                    self.on_peer_name(dest, name)
                except Exception:
                    pass
        if rssi is not None:
            e["rssi"] = rssi
        if hops is not None:
            e["hops"] = hops
            e["via"] = via
        e["seen"] = time.time()
        self._route_cache = ''
        return True

    def set_route(self, tab, dest, hops, via):
        """The path table already knows a route to a row just added. That is
        no announce, so the row's age stands."""
        e = self._tab_list(tab)[1].get(dest)
        if e is not None:
            e["hops"] = hops
            e["via"] = via
            self._route_cache = ''

    def message_row(self, key, name, hops=None, via=None):
        """A message arrived: give its sender a chat row if it has none. An
        existing row keeps its name and route; only an announce changes them."""
        if key not in self.peers:
            self.add_peer(key, name, hops=hops, via=via)

    def forget_routes(self):
        """The link changed. Routes and heard counts die with it; rows, chats,
        unread, media and the open chat do not, and nothing moves. A send
        looks its path up, so a row with no route is still a row you can use."""
        for tab in (TAB_MSG, TAB_NET, TAB_SSH, TAB_RRC):
            for e in self._tab_list(tab)[1].values():
                for k in ("rssi", "hops", "via"):
                    if k in e:
                        e[k] = None
            self._heard[tab].clear()
        self._cache = [''] * CACHE_ROWS
        self._route_cache = ''
        self.dirty = True

    def _forget_peer_state(self, key):
        """Drop every local trace of a peer key: chat, unread, media caches."""
        self.chat_history.pop(key, None)
        self.unread.pop(key, None)
        if self._chat_lines_peer == key:
            self._chat_lines_cache = None
        for cache in (self._image_cache, self._audio_cache):
            for k in [ck for ck in cache if ck[0] == key]:
                cache.pop(k, None)
        self._image_cache_order = [ck for ck in self._image_cache_order if ck[0] != key]

    def add_peer(self, dest_hash, name, rssi=None, hops=None, via=None, seen=None, fav=False):
        """Add or update a chat row: a message, a Lookup pick or a favourite."""
        e = self.peers.get(dest_hash)
        if e is None:
            self._evict(TAB_MSG)
        else:
            fav = fav or e.get("fav", False)
            name = name or e.get("name")
        self.peers[dest_hash] = {"name": name or "?", "rssi": rssi,
                                 "hops": hops, "via": via,
                                 "seen": time.time() if seen is None else seen, "fav": fav}
        if e is None:
            self._place(TAB_MSG, dest_hash)
        self._route_cache = ''  # selected-peer footer may show new route info
        self.dirty = True

    def delete_selected(self):
        """Forget the selected peer (MSG) / node (NET) / hub (RRC) / listener
        (SSH) and its local state. Announces won't bring the row back; a
        message or a Lookup pick will."""
        if self._selected_key() == _NEW:
            return
        if self.node_tab == TAB_MSG:
            if not (0 <= self.selected_idx < len(self._peer_keys)):
                return
            if self.peers[self._peer_keys[self.selected_idx]].get("fav") == True:
                return # Don't delete favorites
            key = self._peer_keys.pop(self.selected_idx)
            self.peers.pop(key, None)
            self._forget_peer_state(key)
            if self.selected_peer == key:
                self.selected_peer = None
            if self.selected_idx >= len(self._peer_keys):
                self.selected_idx = max(0, len(self._peer_keys) - 1)
            if self.node_scroll > max(0, len(self._peer_keys) - (BODY_ROWS - 1)):
                self.node_scroll = max(0, len(self._peer_keys) - (BODY_ROWS - 1))
            if self.on_delete_peer:
                try:
                    self.on_delete_peer(key)
                except Exception:
                    pass
        elif self.node_tab == TAB_NET:
            if not (0 <= self.net_idx < len(self._node_keys)):
                return
            if self.nomad_nodes[self._node_keys[self.net_idx]].get("fav") == True:
                return # Don't delete favorites
            key = self._node_keys.pop(self.net_idx)
            self.nomad_nodes.pop(key, None)
            if self.net_idx >= len(self._node_keys):
                self.net_idx = max(0, len(self._node_keys) - 1)
            if self.net_scroll > max(0, len(self._node_keys) - (BODY_ROWS - 1)):
                self.net_scroll = max(0, len(self._node_keys) - (BODY_ROWS - 1))
        elif self.node_tab == TAB_RRC:
            if not (0 <= self._rrc_idx < len(self._rrc_keys)):
                return
            if self.rrc_hubs[self._rrc_keys[self._rrc_idx]].get("fav") == True:
                return # Don't delete favorites
            key = self._rrc_keys.pop(self._rrc_idx)
            self.rrc_hubs.pop(key, None)
            if self._rrc_idx >= len(self._rrc_keys):
                self._rrc_idx = max(0, len(self._rrc_keys) - 1)
            if self._rrc_scroll > max(0, len(self._rrc_keys) - (BODY_ROWS - 1)):
                self._rrc_scroll = max(0, len(self._rrc_keys) - (BODY_ROWS - 1))
        else:  # TAB_SSH
            if not (0 <= self.ssh_idx < len(self._shell_keys)):
                return
            if self.shell_nodes[self._shell_keys[self.ssh_idx]].get("fav") == True:
                return # Don't delete favorites
            key = self._shell_keys.pop(self.ssh_idx)
            self.shell_nodes.pop(key, None)
            if self.ssh_idx >= len(self._shell_keys):
                self.ssh_idx = max(0, len(self._shell_keys) - 1)
            if self.ssh_scroll > max(0, len(self._shell_keys) - (BODY_ROWS - 1)):
                self.ssh_scroll = max(0, len(self._shell_keys) - (BODY_ROWS - 1))
        self._cache = [''] * CACHE_ROWS
        self.dirty = True

    def add_nomad_node(self, dest_hash, name, hops=None, seen=None, fav=False):
        """Add or update a NomadNet node's row (NET tab): a Lookup pick or a
        favourite."""
        prev = self.nomad_nodes.get(dest_hash)
        if prev is None:
            self._evict(TAB_NET)
        else:
            name = name or prev.get("name")
            # never let a stale storage seed overwrite a fresher announce
            if seen is not None and prev.get("seen", 0) > seen:
                seen = prev["seen"]
            fav = fav or prev.get("fav", False)
        self.nomad_nodes[dest_hash] = {"name": name or "?", "hops": hops,
                                       "seen": time.time() if seen is None else seen, "fav": fav}
        if prev is None:
            self._place(TAB_NET, dest_hash)
        self._route_cache = ''
        self.dirty = True

    @staticmethod
    def _msg_index(hist, mid):
        """List position of a message id, or -1 once it has aged out. Walks
        backwards: status updates and clicks target recent messages."""
        for i in range(len(hist) - 1, -1, -1):
            if hist[i][6] == mid:
                return i
        return -1

    def _drop_message(self, dest_hash, msg):
        """Release the media held by a message that just aged out of history.
        Ids are never reused, so nothing else would ever collect these."""
        key = (dest_hash, msg[6])
        self._image_cache.pop(key, None)
        self._audio_cache.pop(key, None)
        if key in self._image_cache_order:
            self._image_cache_order.remove(key)

    def load_chat_history(self, dest_hash, messages, on_media=None):
        """Restore persisted chat history at boot without bumping unread or
        firing notifications or write callbacks."""
        if not messages:
            return
        hist = self.chat_history.setdefault(dest_hash, [])
        for m in messages[-MAX_HISTORY:]:
            mid = self._next_mid
            self._next_mid += 1
            hist.append((bool(m[0]), m[1], m[2], m[3], bool(m[4]), bool(m[5]), mid))
            if on_media is not None and len(m) > 6 and m[6] is not None:
                on_media(dest_hash, mid, m[6])
        while len(hist) > MAX_HISTORY:
            self._drop_message(dest_hash, hist.pop(0))

    def add_chat_message(self, dest_hash, is_mine, text, status=0, image=None, audio=None, audio_mode=None):
        """Add a message to chat history. Returns its id — a handle that stays
        valid while the chat scrolls, which a list position does not."""
        if dest_hash not in self.chat_history:
            self.chat_history[dest_hash] = []
        hist = self.chat_history[dest_hash]
        has_image = image is not None
        has_audio = audio is not None
        mid = self._next_mid
        self._next_mid += 1
        ts = time.time()
        hist.append((is_mine, text, ts, status, has_image, has_audio, mid))
        while len(hist) > MAX_HISTORY:
            self._drop_message(dest_hash, hist.pop(0))
        if self.on_chat_message is not None:
            try:
                pe = self.peers.get(dest_hash)
                self.on_chat_message(dest_hash, pe.get("name") if pe else None,
                                     mid, is_mine, text, ts, status,
                                     has_image, has_audio,
                                     image=image, audio=audio,
                                     audio_mode=audio_mode)
            except Exception:
                pass

        # Cache audio data for replay
        if audio is not None:
            self._audio_cache[(dest_hash, mid)] = (audio, audio_mode)

        # Cache image data (LRU eviction)
        if image is not None:
            cache_key = (dest_hash, mid)
            self._image_cache[cache_key] = image
            self._image_cache_order.append(cache_key)
            while len(self._image_cache_order) > MAX_CACHED_IMAGES:
                old_key = self._image_cache_order.pop(0)
                self._image_cache.pop(old_key, None)

        # Track unread: incoming message when not viewing that chat
        if not is_mine and (self.state == STATE_NODES or self.selected_peer != dest_hash):
            self.unread[dest_hash] = self.unread.get(dest_hash, 0) + 1
        # Either direction moves the chat under the pins; pins stay put.
        e = self.peers.get(dest_hash)
        if e and not e.get("fav"):
            self._place(TAB_MSG, dest_hash)

        # The line cache outlives the chat screen: leaving a chat keeps it
        # tagged with that peer, so a message arriving meanwhile (node list,
        # recording, image viewer) must drop it or reopening shows stale lines.
        if (self._chat_lines_peer == dest_hash
                and not (self.state == STATE_CHAT and self.selected_peer == dest_hash)):
            self._invalidate_chat_lines()

        if self.state == STATE_CHAT:
            if self.selected_peer == dest_hash:
                # Snap to bottom for our own sends or when already at the
                # bottom; otherwise keep the reader's position while scrolled up.
                if is_mine or self.chat_scroll == 0:
                    self.chat_scroll = 0
                    self._invalidate_chat_lines()
                elif (self._chat_lines_cache is not None
                      and self._chat_lines_peer == dest_hash):
                    old_n = len(self._chat_lines_cache)
                    self._invalidate_chat_lines()
                    new_n = len(self._build_chat_lines())
                    self.chat_scroll += max(0, new_n - old_n)
                else:
                    self._invalidate_chat_lines()
            # Invalidate body row cache — lines shift when new message arrives
            for i in range(1, BODY_ROWS + 1):
                self._cache[i] = ''
            self.dirty = True
        elif self.state != STATE_RECORDING:
            # On node list — mark dirty so unread indicator shows. Skip during
            # recording: the screen redraw would steal GIL from the mic thread;
            # the message is stored and shows when recording ends.
            self.dirty = True
        return mid

    def update_message_status(self, dest_hash, mid, status):
        """Update delivery status of a message, located by id: a long-running
        send outlives its row's position, and may outlive the row itself."""
        hist = self.chat_history.get(dest_hash)
        if not hist:
            return
        i = self._msg_index(hist, mid)
        if i < 0:
            return  # aged out of history while the send was in flight
        old = hist[i]
        hist[i] = (old[0], old[1], old[2], status, old[4], old[5], old[6])
        if self.on_message_status is not None:
            try:
                self.on_message_status(dest_hash, mid, status)
            except Exception:
                pass
        if self._chat_lines_peer == dest_hash:
            self._invalidate_chat_lines()
        if self.state == STATE_CHAT and self.selected_peer == dest_hash:
            for j in range(1, BODY_ROWS + 1):
                self._cache[j] = ''
            self.dirty = True

    def update_battery(self):
        """Read pack voltage, leaving the last good value alone on a miss.

        on_battery comes from the board, because the two boards sense the
        battery in completely different ways: the v1 through an ADC divider,
        the Pro through a BQ27220 gauge. Falls back to adc_reader so a board
        that sets no hook behaves as it always did.
        """
        v = None
        if self.on_battery is not None:
            try:
                v = self.on_battery()
            except Exception:
                v = None
        else:
            try:
                import adc_reader
                v = adc_reader.battery_voltage()
            except Exception:
                v = None
        if v is not None:
            self.bat_v = v
        self.ext_power = self._read_ext_power()

    def _read_ext_power(self):
        """External power from the board's sense (on_usb_power), else the old
        voltage rule. The rule only works where bat_v is the supply rail: the
        v1's ADC reads above 4.3 V on USB, but the Pro's BQ27220 reads the cell,
        which stops near 4.2 V while charging, so the Pro never showed USB."""
        if self.on_usb_power is not None:
            try:
                return bool(self.on_usb_power())
            except Exception:
                pass
        return self.bat_v >= 4.3

    # --- Main draw ---

    def draw(self):
        """Cached screen redraw — skips unchanged rows."""
        # Image state is handled separately in gui_loop (needs SPI acquire/release)
        if self.state == STATE_IMAGE:
            self.dirty = False
            return

        # Clear body + invalidate cache on screen state change
        if self.state != self._prev_state:
            self.tft.fill_rect(0, NAV_H, SCREEN_W, SCREEN_H - NAV_H, self.BG_DARK)
            self._cache = [''] * CACHE_ROWS  # invalidate all rows
            self._sheet = None
            self._prev_state = self.state
            # A screen change is where the e-ink shim spends its full
            # refresh (the ghost-clearing flash); cursor steps and scrolls
            # never do. See eink_shim.flush.
            self._force_full_flush = True

        self.draw_navbar()
        if self.state == STATE_NODES:
            self.draw_node_list()
        elif self.state == STATE_SETTINGS:
            self.draw_settings()
        elif self.state == STATE_CHAT:
            self.draw_chat()
            self.draw_input()
        elif self.state == STATE_BROWSER:
            self.draw_browser()
        elif self.state == STATE_SHELL:
            self.draw_shell()
        elif self.state == STATE_RRC_ROOMS:
            import rrc_ui
            rrc_ui.draw_rooms(self)
        elif self.state == STATE_RRC_CHAT:
            import rrc_ui
            rrc_ui.draw_room(self)
        elif self.state == STATE_RECORDING:
            self._draw_recording()
        # Shared neon body frame — drawn last so corners stay crisp on every
        # screen (cheap: 2 rails + 4 short arms).
        self._draw_frame()
        self.dirty = False
        self._input_dirty = False

    # --- Async loops ---

    async def kbd_loop(self):
        """Fast keyboard + trackball polling — independent of drawing."""
        _tick = 0
        while True:
            # On TFT trackball boards (_pro is None) poll IRQ trackball every
            # 10 ms while keeping I2C keyboard reads at the original 20 ms rate.
            if _pro is not None or (_tick & 1) == 0:
                for _ in range(5):  # drain up to 5 keys per cycle
                    key = self.get_key()
                    if key == b'\x00':
                        break
                    if self.locked:
                        continue  # keep draining the I2C queue, drop the keys
                    self.note_user_input()
                    if not self._screen_on:
                        self.wake_screen(why="key")
                        # Drain remaining keys — first press only wakes
                        for _ in range(10):
                            if self.get_key() == b'\x00':
                                break
                        break
                    self.wake_screen(why="key")
                    self.handle_key(key)
            _tick += 1
            if (self._irq_up or self._irq_down or self._irq_left or self._irq_right
                    or self._irq_click or self._irq_long_click):
                self.note_user_input()
            self.handle_trackball()
            await asyncio.sleep_ms(10 if (self._stroke_down or _pro is None) else 20)

    async def gui_loop(self, spi_acquire_display, spi_release_display):
        """Drawing + input loop. kbd_loop handles fast polling separately."""
        self._spi_acquire = spi_acquire_display
        self._spi_release = spi_release_display
        self._last_draw = 0

        # Initial draw
        spi_acquire_display()
        self.draw()
        self._flush()
        spi_release_display()

        while True:
            now = time.ticks_ms()

            # Auto-dismiss transient browser error notices (e.g. "bad link")
            if (self.browser_status and self._browser_status_until
                    and time.ticks_diff(now, self._browser_status_until) >= 0):
                self.browser_status = None
                self._browser_status_until = 0
                self.dirty = True
                self.note_user_input()

            # Screen timeout: turn off after inactivity (0 = never), unless
            # something the user is waiting on is in progress.
            if (self._screen_on and self._screen_timeout_ms and not self._sleep_blocked()
                    and time.ticks_diff(now, self._last_activity) > self._screen_timeout_ms):
                self.sleep_screen()
                spi_release_display()

            if not self._screen_on:
                if _pro is not None:
                    _pro.sleep_tick(self)     # keeps the sleep screen's unread box true
                await asyncio.sleep_ms(200)
                continue

            # Image view: render JPEG once, then idle until key press
            if self.state == STATE_IMAGE:
                if not self._image_drawn:
                    self.draw_image(spi_acquire_display, spi_release_display)
                await asyncio.sleep_ms(50)
                continue

            # Progress update: redraw center section only, no full clear
            if self._progress_dirty and not self.dirty:
                self._progress_dirty = False
                self._nav_mid_cache = ''  # force center section redraw
                if self._panel_flush_async is not None:
                    self.draw_navbar()
                    await self._flush_async()
                else:
                    spi_acquire_display()
                    self.draw_navbar()
                    self._flush()
                    spi_release_display()

            # Redraw: immediate for input line, throttled for full redraws
            # (see _redraw_due: the shell throttles harder, and e-ink holds
            # background redraws back). draw_input() is the chat input
            # renderer; settings text pages (WiFi pass / node name / TCP
            # host) redraw via their own draw().
            if self._input_dirty and not self.dirty:
                self._input_dirty = False
                if self._panel_flush_async is not None:
                    if self.state == STATE_CHAT:
                        self.draw_input()
                    elif self.state == STATE_RRC_CHAT and not self._rrc_panel and _pro is not None:
                        import rrc_ui
                        _pro.draw_rrc_composer(self, rrc_ui._hashed(self._rrc_room))
                    else:
                        self.draw()
                    await self._flush_async()
                else:
                    spi_acquire_display()
                    if self.state == STATE_CHAT:
                        self.draw_input()
                    elif self.state == STATE_RRC_CHAT and not self._rrc_panel:
                        import rrc_ui
                        rrc_ui._draw_composer(self)
                    else:
                        self.draw()
                    self._flush()
                    spi_release_display()
                if self._input_dirty:
                    continue
            elif self._redraw_due(now):
                if self._panel_flush_async is not None:
                    self.draw()
                    await self._flush_async()
                    self._last_draw = time.ticks_ms()
                else:
                    self._last_draw = now
                    spi_acquire_display()
                    self.draw()
                    self._flush()
                    spi_release_display()

            # Poll at 10 ms while the user is actively typing/tapping (within
            # 2.5 s of input) so the first keystroke never waits out a 100 ms
            # idle sleep; drop back to 100 ms when idle on e-ink.
            _active = time.ticks_diff(now, self._last_activity) < 2500
            await asyncio.sleep_ms(10 if (_pro is None or _active or self._input_dirty or (
                self.dirty and self._user_redraw)) else 100)

    async def battery_loop(self, spi_acquire_display, spi_release_display):
        """Update battery reading every 10s, only redraw if changed."""
        _last_bl = -1
        while True:
            self.update_battery()
            # Bars and USB: plugging in changes the label long before the cell
            # voltage moves a bar.
            bl = (3 if self.bat_v > 3.9 else (2 if self.bat_v > 3.6 else (1 if self.bat_v > 3.3 else 0))) \
                + (10 if self.ext_power else 0)
            # Don't redraw mid-recording — the display SPI would steal GIL from
            # the mic thread (the level is re-checked after recording ends).
            if bl != _last_bl and self._screen_on and self.state != STATE_RECORDING:
                _last_bl = bl
                self._nav_bat_cache = ''  # only invalidate battery section
                self.dirty = True
            await asyncio.sleep(10)

    # Resource status at or past which a transfer is over (urns resource.py:
    # COMPLETE 0x05, FAILED 0x06, CORRUPT 0x07).
    _RES_CONCLUDED = 0x05
    # No progress for this long and the transfer is treated as over, even if
    # the resource never reported an ending.
    _TRANSFER_STALE_MS = 120000

    def set_transfer(self, resource):
        """Progress callback for any incoming resource (LXMF, Nomad): shows
        "RX n/total" in the navbar until the transfer ends."""
        self.transfer_progress = (resource.received_count, resource.total_parts)
        self._transfer_res = resource
        self._transfer_ms = time.ticks_ms()
        self._progress_dirty = True

    def clear_transfer(self):
        if self.transfer_progress is not None:
            self.transfer_progress = None
            self._progress_dirty = True
        self._transfer_res = None

    def _expire_transfer(self):
        """Drop "RX n/total" once its resource has ended, however it ended.
        It used to clear only when a message was delivered, so a transfer
        that failed, timed out, or turned out to be a duplicate (a sender
        re-sending an image whose proof it never got -- urns drops it without
        a delivery callback) left the counter in the header for good, the
        LoRa icon never came back, and the screen never slept (a transfer
        in progress keeps it awake)."""
        if self.transfer_progress is None:
            return
        r = self._transfer_res
        if (r is None or getattr(r, "status", 0) >= self._RES_CONCLUDED
                or time.ticks_diff(time.ticks_ms(), self._transfer_ms)
                   >= self._TRANSFER_STALE_MS):
            self.clear_transfer()

    async def ticker_loop(self):
        """1s housekeeping tick: refresh the radio stats page while open,
        expire the transient ping status, and repaint the navbar clock on
        minute changes. Never draws — row caches skip unchanged text."""
        _last_min = -1
        while True:
            # Outside the screen-on check: a stuck transfer is exactly what
            # would keep the screen from ever sleeping.
            self._expire_transfer()
            # Skip entirely during recording: no housekeeping redraw is worth
            # stealing GIL cycles from the mic capture thread.
            if self._screen_on and self.state != STATE_RECORDING:
                if self.state == STATE_SETTINGS and self._settings_page == _SET_RADIO:
                    self.dirty = True
                # Expire a finished ping result 8s after it resolved; keep
                # "ping..." on screen while the receipt is still outstanding.
                if (self.ping_status and not self.ping_pending
                        and time.ticks_diff(time.ticks_ms(), self._ping_status_ms) >= 8000):
                    self.ping_status = None
                    if self.state == STATE_NODES:
                        self.dirty = True
                # Drop the announce ">>>" flash once its 2s window has passed.
                if (self.announce_flash
                        and time.ticks_diff(time.ticks_ms(), self.announce_flash) >= 2000):
                    self.announce_flash = 0
                    self.dirty = True
                if _clock_valid():
                    m = time.localtime()[4]
                    if m != _last_min:
                        _last_min = m
                        self.dirty = True
            await asyncio.sleep(1)


# --- the Pro's own screens ---------------------------------------------------
# Imported last, so ui_pro can use everything above. The T-Deck v1 image does
# not carry the module, and a landscape panel never uses it.
try:
    import ui_pro as _pro
except ImportError:
    _pro = None
if _pro is not None and SCREEN_H <= SCREEN_W:
    _pro = None
LIST_ROWS = _pro.LIST_ROWS if _pro is not None else BODY_ROWS - 1
