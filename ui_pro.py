# The T-Deck Pro's own node list and chrome: two-line rows a finger can hit,
# an actions sheet, icon tabs, an icon toolbar, and a top bar with the clock
# on the right. Drawing functions over the UI instance, the way rrc_ui.py
# works; ui.py hands over to these on a portrait panel and the T-Deck v1's
# image does not contain this file at all.
#
# Everything is laid out in native pixels for the 240x320 panel:
#
#   y   0..19   top bar      battery | radio state | clock
#   y  20..41   tab bar      four 60 px cells: icon + count
#   y  42..297  list         eight rows of 32 px
#   y 298..319  toolbar      four 60 px cells: icon + label
#
# The panel is 1-bit: "selected" is an ink block with paper marks.

# Constants first: ui.py imports this module at its very end and reads
# LIST_ROWS, and this module imports ui back just below.
LIST_ROWS = 8
ROW_H = 32
LIST_Y = 42
TAB_Y = 20
TAB_H = 22
TOOL_Y = 298
TOOL_H = 22
MARGIN = 16        # left margin: unread pill (line 1) and star (line 2)
DOTS_X = 216       # the "..." column starts here
INFO_R = 212       # right-hand second-line text ends here
NAME_COLS = 25
INFO_COLS = 22
SW = 6             # this module's small font: spleen 6x12, see _sd()
SH = 12
SHEET_SLOT = 10    # ui._cache slot for the sheet
SBAR_SLOT = 11     # ...and for the scroll lane

import time

import ui as _u


def cur(ui):
    """The list the node screen is showing: (index attr, scroll attr, keys,
    table, show unread, the two empty-list lines)."""
    t = ui.node_tab
    if t == _u.TAB_MSG:
        return ("selected_idx", "node_scroll", ui._peer_keys, ui.peers, True,
                ("No peers yet.", "Waiting for announces..."))
    if t == _u.TAB_NET:
        return ("net_idx", "net_scroll", ui._node_keys, ui.nomad_nodes, False,
                ("No nodes yet.", "Waiting for node announces..."))
    if t == _u.TAB_RRC:
        return ("_rrc_idx", "_rrc_scroll", ui._rrc_keys, ui.rrc_hubs, False,
                ("No RRC hubs.", "(L) to find or add one"))
    return ("ssh_idx", "ssh_scroll", ui._shell_keys, ui.shell_nodes, False,
            ("No rnsh nodes.", "(L) to find or add one"))


_small = None      # ui._SmallText(spleen_6x12), made on first use


def _sd(ui, s, x, y, fg, bg):
    """Small text, top at y. ui.py has no small font on the Pro -- the e-ink
    shim's text() draws 8 px glyphs only, so ui.SW/SH are 8/16 there and
    ui._sdraw is the main font. This layout needs a real 6x12 for the second
    line, the pill and the toolbar, so it composites one and blits it, the way
    the shell's fonts already reach this panel."""
    global _small
    if _small is None:
        try:
            import spleen_6x12
            _small = _u._SmallText(spleen_6x12)
        except ImportError:
            _small = False           # host tests without framebuf
    if _small:
        _small.draw(ui.tft, ui._tb(s), x, y, fg, bg)
    else:
        ui._sdraw(s, x, y, fg, bg)


def _info(entry):
    """Hops, RSSI and last-seen: what the old footer showed for the selection."""
    hops = _u._hops(entry["hops"]) + " " if entry.get("hops") else ""
    age = _u._seen_age(entry)
    rs = entry.get("rssi")
    if rs is not None:
        long = hops + str(rs) + "dB " + age
        if len(long) <= INFO_COLS:
            return long
    return (hops + age)[:INFO_COLS]


def _pill(ui, n, y, fg, bg):
    """Unread count in the margin, inverse to its row; the count stops at
    99. Two digits get 1 px of padding and sit against the panel edge, which
    leaves 2 px of paper before the name."""
    s = str(min(n, 99))
    pad = 1 if len(s) > 1 else 2
    w = len(s) * SW + 2 * pad
    x = 0 if len(s) > 1 else (MARGIN - w) // 2
    ui.tft.fill_rect(x, y, w, SH, fg)
    _sd(ui, s, x + pad, y, bg, fg)


def _draw_new_row(ui, y, sel):
    """The "+ New ..." row: label over a count of what was heard since the
    last look. No dots, pill or star: it opens Find, it is not a node."""
    paper = ui.BG_DARK
    bg = ui.SEL_BG if sel else paper
    n = len(ui._heard[ui.node_tab])
    t = ("search, or add by hash" if not n else
         ("99+" if n >= 100 else str(n)) + " heard since last look")
    ui.tft.fill_rect(0, y, _u.SBAR_X, ROW_H - 1, bg)
    ui.tft.fill_rect(0, y + ROW_H - 1, _u.SBAR_X, 1, ui.DIM_CYAN)
    ui.tft.text(ui.font, _u._NEW_ROWS[ui.node_tab], MARGIN, y, paper if sel else ui.NEON_CYAN, bg)
    _sd(ui, t, MARGIN, y + 17, paper if sel else ui.DIM_CYAN, bg)


def draw_rows(ui, limit=LIST_ROWS):
    """The eight two-line rows (or the first `limit` of them, when the sheet
    covers the rest). Line 1 is the name, with the age at the right; line 2
    is the last message on MSG and the hops elsewhere. A selected row's
    ping result, or its open sheet's address and route, replaces line 2.
    Each row is redrawn only when its cache key changes."""
    ia, sa, keys, table, _, _ = cur(ui)
    msg = ui.node_tab == _u.TAB_MSG
    tft = ui.tft
    paper = ui.BG_DARK
    width = _u.SBAR_X
    scroll = getattr(ui, sa)
    sel_idx = getattr(ui, ia)
    ping = ui.ping_status if msg else None
    for i in range(limit):
        y = LIST_Y + i * ROW_H
        ci = i + 2
        idx = scroll + i
        if idx >= len(keys):
            if (len(keys) == 0 or (len(keys) == 1 and keys[0] == _u._NEW)) and i in (2, 3):
                # Nothing but the + New row (or not even that): the three
                # empty-tab lines, centred across rows 2 and 3.
                ck = "E" + str(i) + str(ui.node_tab)
                if ui._cache[ci] != ck:
                    ui._cache[ci] = ck
                    tft.fill_rect(0, y, width, ROW_H, paper)
                    L = _u._EMPTY[ui.node_tab]
                    if i == 2:
                        tft.text(ui.font, ui._tb(L[0].center(_u.COLS)), 0, y + 8, ui.NEON_CYAN, paper)
                    else:
                        tft.text(ui.font, ui._tb(L[1].center(_u.COLS)), 0, y - 8, ui.DIM_CYAN, paper)
                        tft.text(ui.font, ui._tb(L[2].center(_u.COLS)), 0, y + 8, ui.DIM_CYAN, paper)
            elif ui._cache[ci] != "-":
                ui._cache[ci] = "-"
                tft.fill_rect(0, y, width, ROW_H, paper)
            continue
        key = keys[idx]
        sel = idx == sel_idx
        if key == _u._NEW:
            ck = "+" + str(ui.node_tab) + ("\x01" if sel else "") + str(min(len(ui._heard[ui.node_tab]), 100))
            if ui._cache[ci] != ck:
                ui._cache[ci] = ck
                _draw_new_row(ui, y, sel)
            continue
        e = table[key]
        if msg:
            name, pv, age = ui._chat_cols(key)
        else:
            name = _u._ascii(e.get("name") or "?")
            pv = _u._hops(e["hops"]) if e.get("hops") else ""
            age = _u._seen_age(e)
        uc = ui.unread.get(key, 0) if msg else 0
        fav = e.get("fav") == True
        if sel and ping:
            pv = ping
        elif sel and ui._sheet is not None:
            pv = key.hex()[:8] + "  " + _info(e)
        name = name[:20 if age else NAME_COLS]
        ck = ("\x01" if sel else "") + name + "\x00" + pv[:32] + "\x00" + age + "\x00" + str(uc) + ("*" if fav else "")
        if ui._cache[ci] == ck:
            continue
        ui._cache[ci] = ck
        bg = ui.SEL_BG if sel else paper
        fg = paper if sel else ui.NEON_CYAN
        dim = paper if sel else ui.DIM_CYAN
        tft.fill_rect(0, y, width, ROW_H - 1, bg)
        tft.fill_rect(0, y + ROW_H - 1, width, 1, ui.DIM_CYAN)
        tft.text(ui.font, ui._tb(name), MARGIN, y, fg, bg)
        if age:
            _sd(ui, age, INFO_R - len(age) * SW, y + 2, dim, bg)
        if pv:
            _sd(ui, pv[:32], MARGIN, y + 17, dim, bg)
        for k in range(3):
            tft.fill_rect(DOTS_X + 4 + k * 5, y + 14, 3, 3, fg)
        if uc:
            _pill(ui, uc, y + 2, fg, bg)
        if fav:
            ui._bitmap(_STAR, 2, y + 18, fg)


def _scrollbar(ui):
    ia, sa, keys, table, show_unread, empty = cur(ui)
    total = len(keys)
    track = LIST_ROWS * ROW_H
    ck = (total, getattr(ui, sa))
    if ui._cache[SBAR_SLOT] == ck:
        return                       # an unchanged lane is not worth a refresh
    ui._cache[SBAR_SLOT] = ck
    # To the panel's edge: Find inks its selected row as far as x 239.
    ui.tft.fill_rect(_u.SBAR_X, LIST_Y, _u.SCREEN_W - _u.SBAR_X, track, ui.BG_DARK)
    if total > LIST_ROWS:
        h = max(6, track * LIST_ROWS // total)
        ui.tft.fill_rect(_u.SBAR_X, LIST_Y + getattr(ui, sa) * track // total, _u.SBAR_W, h, ui.DIM_CYAN)


# Icons, pixel for pixel. The canvas draws them in squares -- 14 px on the tab
# bar (shared with the v1: ui._TAB_ICONS), 11 px on the toolbar and the sheet,
# a 12 px star in the row margin.
_GEAR = _u._icon((
    "....###....", ".#..###..#.", "..#######..", "..##...##..", "###.....###", "###.....###",
    "###.....###", "..##...##..", "..#######..", ".#..###..#.", "....###...."))
_FAV = _u._icon((
    ".....#.....", "....#.#....", "....#.#....", "####...####", "#.........#", ".##.....##.",
    "..#.....#..", "..#..#..#..", ".#..#.#..#.", ".#.#...#.#.", ".##.....##."))
_LENS = _u._icon((
    "..####.....", ".#....#....", "#......#...", "#......#...", "#......#...", "#......#...",
    ".#....#....", "..#####....", "......###..", ".......###.", "........###"))
_PING = _u._icon((
    ".#.......#.", "#..#...#..#", "#.#.....#.#", "#.#.###.#.#", "#.#.###.#.#", "#.#.###.#.#",
    "#.#.....#.#", "#..#...#..#", ".#.......#."))
_TRASH = _u._icon((
    "...#####...", "...#...#...", "###########", ".#.......#.", ".#..#.#..#.", ".#..#.#..#.",
    ".#..#.#..#.", ".#..#.#..#.", ".#..#.#..#.", ".#.......#.", ".#########."))
_STAR = _u._icon((
    ".....##.....", ".....##.....", "....####....", "....####....", "############",
    ".##########.", "..########..", "...######...", "..########..", "..###..###..",
    ".###....###.", ".#........#."))

_TOOLS = ((_u._ANTENNA, "Annc", b'a'), (_GEAR, "Setup", b's'),
          (_FAV, "Fav", b'f'), (_LENS, "Lookup", b'l'))


def draw_tab_bar(ui):
    counts = ui._tab_counts()
    ck = "P" + str(ui.node_tab) + ("F" if ui._find else "") + "/".join(counts)
    if ui._cache[1] == ck:
        return
    ui._cache[1] = ck
    tft = ui.tft
    paper = ui.BG_DARK
    cw = _u.SCREEN_W // 4
    tft.fill_rect(0, TAB_Y, _u.SCREEN_W, TAB_H, paper)
    for i in range(4):
        act = i == ui.node_tab
        bg = ui.SEL_BG if act else paper
        fg = paper if act else ui.NEON_CYAN
        x = i * cw
        if act:
            tft.fill_rect(x, TAB_Y + 1, cw, TAB_H - 2, bg)
        ic = _u._TAB_ICONS[i]
        s = counts[i]
        tx = x + (cw - (ic[0] + 4 + len(s) * _u.CHAR_W)) // 2
        ui._bitmap(ic, tx, TAB_Y + (TAB_H - ic[1]) // 2, fg)
        tft.text(ui.font, s, tx + ic[0] + 4, TAB_Y + 3, fg, bg)
    tft.fill_rect(0, TAB_Y, _u.SCREEN_W, 1, ui.DIM_CYAN)
    tft.fill_rect(0, TAB_Y + TAB_H - 1, _u.SCREEN_W, 1, ui.DIM_CYAN)


def draw_toolbar(ui):
    """The bottom line: four cells, icon + label, each a touch target and a
    reminder of its key (the underlined letter)."""
    sheet = ui._sheet is not None
    ck = "\x03sheet" if sheet else "\x03tools"
    if ui._cache[_u.FOOT_SLOT] == ck:
        return
    ui._cache[_u.FOOT_SLOT] = ck
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    tft.fill_rect(0, TOOL_Y, _u.SCREEN_W, TOOL_H, paper)
    tft.fill_rect(0, TOOL_Y, _u.SCREEN_W, 1, ui.DIM_CYAN)
    ui._hint_zones = []
    if sheet:
        ty = TOOL_Y + 1 + (TOOL_H - 1 - SH) // 2
        _sd(ui, "tap outside to close", 4, ty, ui.DIM_CYAN, paper)
        s = "(BKSP)close"
        x = _u.SCREEN_W - 4 - len(s) * SW
        _sd(ui, s, x, ty, ink, paper)
        ui._hint_zones.append((ui.state, x, _u.SCREEN_W, b'\x08'))
        return
    cw = _u.SCREEN_W // 4
    ty = TOOL_Y + 1 + (TOOL_H - 1 - SH) // 2
    for i in range(4):
        ic, label, key = _TOOLS[i]
        x = i * cw + (cw - (ic[0] + 3 + len(label) * SW)) // 2
        ui._bitmap(ic, x, TOOL_Y + 1 + (TOOL_H - 1 - ic[1]) // 2, ink)
        lx = x + ic[0] + 3
        _sd(ui, label, lx, ty, ink, paper)
        # The small font has no bold face; an underline marks the hotkey.
        tft.fill_rect(lx, ty + SH - 1, SW - 1, 1, ink)
        ui._hint_zones.append((ui.state, i * cw, (i + 1) * cw, key))


def _clamp(ui):
    """Bring the window to the selection. The keys that step the selection
    scroll with it, but a delete, a Find pick, a message bubbling its sender
    up and an eviction all move it with ui.py's own row count in mind, which
    on this layout is twice what is on screen."""
    ia, sa, keys = cur(ui)[:3]
    sel = getattr(ui, ia)
    sc = getattr(ui, sa)
    n = sc
    if sel < n:
        n = sel
    elif sel >= n + LIST_ROWS:
        n = sel - LIST_ROWS + 1
    n = max(0, min(n, len(keys) - LIST_ROWS))
    if n != sc:
        setattr(ui, sa, n)


def draw_node_list(ui):
    draw_tab_bar(ui)
    if ui._find:
        ui._sheet = None
        if ui._tools_up:
            # Find paints its own footer text lower down; clear the toolbar's
            # band once. (A flag, not the cache slot: opening Find wipes the
            # whole cache before this runs.)
            ui._tools_up = False
            ui._cache[_u.FOOT_SLOT] = ''
            ui.tft.fill_rect(0, TOOL_Y, _u.SCREEN_W, TOOL_H, ui.BG_DARK)
        ui._draw_find()          # Find keeps its own single-line layout
        return
    if ui._sheet is not None and (ui._sheet != ui.node_tab or ui._selected_key() in (None, _u._NEW)):
        sheet_close(ui)              # the tab changed or the list emptied under it
    ui._tools_up = True
    if ui._sheet is not None:
        draw_rows(ui, LIST_ROWS - len(sheet_items(ui)))
        _scrollbar(ui)
        draw_sheet(ui)
    else:
        _clamp(ui)
        draw_rows(ui)
        _scrollbar(ui)
    draw_toolbar(ui)

def draw_navbar(ui):
    """Battery left, the clock right with WiFi, LoRa, SD and the announce flash
    packed leftwards from it, sending / RX / FAIL centred. Ink only. The
    battery and the middle keep separate caches so a voltage change does not
    repaint the middle on e-ink."""
    tft = ui.tft
    W = _u.SCREEN_W
    NAV_H = _u.NAV_H
    bat, bl, clock, status, fan, ant, text, ann, sd_status, sd_txt = ui._nav_state()
    fail = text == "FAIL"
    mid = status[:18] or ("FAIL" if fail else "")
    mx = (W - len(mid) * SW) // 2
    t = "" if mid else text
    hb = ui.HEADER_BG
    ny = (NAV_H - SH) // 2
    bat_key = bat + str(bl)
    x = W - 4 - 5 * SW
    fx = x - 10 - 17 if fan else x
    ax = fx - 10 - (ant[0] + (4 + len(t) * SW if t else 0)) if ant else fx
    # A long status beside both icons: the WiFi warning stays, the antenna goes.
    if ant and fan and mid and mx + len(mid) * SW + 6 > ax:
        ant = None
        ax = fx

    left_end = 4 * _u.CHAR_W + 5 * SW
    sd_icon = _u._SD_FULL if sd_status == 1 else ""
    sd_label = sd_txt if sd_status == 1 else ""
    sd_w = (sd_icon[0] + (2 + len(sd_label) * SW if sd_label else 0)) if sd_icon else 0
    sx = ax - 6 - sd_w if sd_icon else ax
    if sx < left_end + 4 or (mid and mx + len(mid) * SW + 4 > sx):
        sd_icon = None
        sd_label = ""
        sx = ax

    sd_key = ("S1:" + sd_label) if (sd_icon is _u._SD_FULL) else ("S0" if sd_icon else "S-")
    mid_key = (
        ("W" if fan is _u._WIFI else "B" if fan else "")
        + ("A" if ant else "")
        + t
        + "|"
        + mid
        + "|"
        + clock
        + (">" if ann else "")
        + sd_key
    )
    if ui._cache[0] == '':
        ui._nav_bat_cache = ''
        ui._nav_mid_cache = ''
        tft.fill_rect(0, 0, W, NAV_H, hb)
    if ui._nav_bat_cache != bat_key:
        ui._nav_bat_cache = bat_key
        gr = ui.NEON_GREEN
        dm = ui.BG_DARK
        tft.fill_rect(1, 4, 26, 12, gr)
        tft.fill_rect(2, 5, 24, 10, hb)
        tft.fill_rect(27, 7, 2, 6, gr)
        tft.fill_rect(3, 6, 7, 8, gr if bl >= 1 else dm)
        tft.fill_rect(11, 6, 7, 8, gr if bl >= 2 else dm)
        tft.fill_rect(19, 6, 7, 8, gr if bl >= 3 else dm)
        tft.fill_rect(4 * _u.CHAR_W, 0, 5 * SW, NAV_H, hb)
        _sd(ui, bat, 4 * _u.CHAR_W, ny, gr, hb)
    if ui._nav_mid_cache != mid_key:
        ui._nav_mid_cache = mid_key
        tft.fill_rect(left_end, 0, W - left_end, NAV_H, hb)
        ink = ui.NEON_CYAN
        _sd(ui, clock, x, ny, ink, hb)
        if fan:
            ui._bitmap(fan, fx, (NAV_H - fan[1]) // 2, ink)
        if ant:
            ui._bitmap(ant, ax, (NAV_H - ant[1]) // 2, ink)
            if t:
                _sd(ui, t, ax + ant[0] + 4, ny, ink, hb)
        if sd_icon:
            ui._bitmap(sd_icon, sx, (NAV_H - sd_icon[1]) // 2, ink)
            if sd_label:
                _sd(ui, sd_label, sx + sd_icon[0] + 2, ny, ink, hb)
        if ann and not status:
            _sd(ui, ">>>", sx - 6 - 3 * SW, ny, ink, hb)
        if mid:
            _sd(ui, mid, mx, ny, ink, hb)
    ui._cache[0] = bat_key + mid_key
    ui._nav_status_drawn = status        # see UI.audio_status_shown

# --- the actions sheet ---------------------------------------------------------
# A touch menu for the selected row. It adds nothing the keys cannot do: each
# item closes the sheet and then does exactly what its key does.

_OPEN = {0: "Open chat", 1: "Open page", 2: "Open shell", 3: "Open hub"}   # by tab id


def sheet_items(ui):
    """(label, key label, key bytes or None for the click, icon), top to bottom."""
    items = [(_OPEN[ui.node_tab], "Enter", None, _u._TAB_ICONS[ui.node_tab]),
             ("Favorite", "F", b'f', _FAV)]
    if ui.node_tab == _u.TAB_MSG:
        items.append(("Ping", "P", b'p', _PING))
    items.append(("Delete", "D", b'd', _TRASH))
    return tuple(items)


def sheet_rect(ui):
    """(top y, item count): the sheet covers the list's last rows."""
    n = len(sheet_items(ui))
    return TOOL_Y - n * ROW_H, n


def sheet_open(ui):
    ia, sa, keys, table, show_unread, empty = cur(ui)
    if ui.state != _u.STATE_NODES or ui._find or not keys:
        return False
    sel = getattr(ui, ia)
    if not (0 <= sel < len(keys)) or keys[sel] == _u._NEW:
        return False
    ui._sheet = ui.node_tab
    # Keep the row it is about in view: the last row above the sheet at most.
    free = LIST_ROWS - len(sheet_items(ui))
    scroll = getattr(ui, sa)
    ui._sheet_scroll = scroll
    if sel - scroll >= free:
        setattr(ui, sa, sel - free + 1)
    ui._cache[SHEET_SLOT] = ''
    ui._cache[_u.FOOT_SLOT] = ''
    ui.dirty = True
    return True


def sheet_close(ui):
    if ui._sheet is None:
        return False
    tab = ui._sheet
    ui._sheet = None
    if tab == ui.node_tab:
        setattr(ui, cur(ui)[1], ui._sheet_scroll)
    for i in range(2, 2 + LIST_ROWS):
        ui._cache[i] = ''
    ui._cache[SHEET_SLOT] = ''
    ui._cache[_u.FOOT_SLOT] = ''
    ui.dirty = True
    return True


def sheet_act(ui, i):
    items = sheet_items(ui) if ui._sheet is not None else ()
    sheet_close(ui)
    if not (0 <= i < len(items)):
        return
    key = items[i][2]
    if key is None:
        ui.nav_event("click")       # what Enter / the ball's click does here
    else:
        ui.handle_key(key)


def sheet_key(ui, ch):
    """A key while the sheet is up: it always closes. Backspace / Esc are
    consumed; anything else is then handled as it would be on the list."""
    sheet_close(ui)
    return ch == 0x08 or ch == 0x1B


def draw_sheet(ui):
    ck = "S" + str(ui._sheet)
    if ui._cache[SHEET_SLOT] == ck:
        return
    ui._cache[SHEET_SLOT] = ck
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    y0, n = sheet_rect(ui)
    items = sheet_items(ui)
    width = _u.SBAR_X
    tft.fill_rect(0, y0, width, n * ROW_H, paper)
    for i in range(n):
        label, klabel, key, icon = items[i]
        y = y0 + i * ROW_H
        tft.fill_rect(0, y, width, 2 if i == 0 else 1, ink)
        ui._bitmap(icon, 14, y + (ROW_H - icon[1]) // 2, ink)
        tft.text(ui.font, label, 34, y + 8, ink, paper)
        _sd(ui, klabel, INFO_R - len(klabel) * SW, y + 10, ui.DIM_CYAN, paper)


# --- chat ------------------------------------------------------------------------
# A DM thread as blocks: consecutive messages from one sender, the time on the
# block. One tuple per 16 px row, so ui.py's scrolling, cursor and row cache
# carry on unchanged: (kind, mine, text, mid, flags, extra, status).

K_HDR = 0          # small "name . time" line opening a block
K_INLINE = 1       # a whole one-line block: "name: text", time on the right
K_TEXT = 2
K_TOP = 3          # upper half of a media tile
K_BOT = 4          # lower half
F_LAST = 1         # last row of its block: carries the rule
F_IMG = 2
F_VOICE = 4
F_FIRST = 8        # first row of its block: a gap is left above it
GAP = 6            # px of paper between blocks (no rules: tried on the panel, cramped)
CHAT_H = 256       # the body: what sixteen bare rows fill
CHAT_Y = 42
PEER_X = 6
PEER_COLS = 28
ME_X = 16
ME_COLS = 26
BLOCK_GAP = 600    # seconds of silence that end a block
_MARKS = {1: "..", 2: "\xfb", 3: "!", 4: "~", 5: ">"}


def _markers(text):
    """(text without its [image ...] / [voice ...] markers, {kind: caption})."""
    caps = {}
    for kw in ("image", "voice"):
        p = text.find("[" + kw)
        if p < 0:
            continue
        e = text.find("]", p)
        if e < 0:
            e = len(text)
        caps[kw] = text[p + 1 + len(kw):e].strip()
        text = text[:p] + text[e + 1:]
    return text.strip(), caps


def _block(ui, rows, msgs, mine, name):
    cols = ME_COLS if mine else PEER_COLS
    x0 = ME_X if mine else PEER_X
    first = msgs[0]
    tm = _u._fmt_time(first[2])
    if len(msgs) == 1 and not first[4] and not first[5] and "\n" not in first[1]:
        st = first[3] if (mine and first[3] in _MARKS) else 0
        # My rows always keep two columns for the delivery mark: a proof
        # arriving must change one row's mark, not reflow the thread.
        right = (len(tm) * SW + 4 if tm else 0) + (2 * _u.CHAR_W + 4 if mine else 0)
        line = name + ": " + first[1].replace("\r", "")
        if len(line) * _u.CHAR_W <= cols * _u.CHAR_W - right:
            rows.append((K_INLINE, mine, line, first[6], F_LAST | F_FIRST, tm, st))
            return
    rows.append((K_HDR, mine, name + (" \xfa " + tm if tm else ""), first[6], F_FIRST, "", 0))
    for m in msgs:
        text, caps = _markers(m[1]) if (m[4] or m[5]) else (m[1], {})
        st = m[3] if (mine and m[3] in _MARKS) else 0
        mark_at = -1
        if m[4]:
            mark_at = len(rows)
            cap = caps.get("image", "")
            rows.append((K_TOP, mine, "image", m[6], F_IMG, cap, 0))
            rows.append((K_BOT, mine, "image", m[6], F_IMG, cap, 0))
        if m[5]:
            mark_at = len(rows)
            cap = caps.get("voice", "")
            cap = (cap + " - " if cap else "") + "tap to play"
            rows.append((K_TOP, mine, "voice", m[6], F_VOICE, cap, 0))
            rows.append((K_BOT, mine, "voice", m[6], F_VOICE, cap, 0))
        if text:
            w = cols - 3 if mine else cols      # mark columns, kept whatever the status
            for para in text.replace("\r", "").split("\n"):
                for wl in ui._wrap_text(para, w):
                    rows.append((K_TEXT, mine, wl, m[6], 0, "", 0))
            mark_at = len(rows) - 1
        if st and mark_at >= 0:
            r = rows[mark_at]
            rows[mark_at] = (r[0], r[1], r[2], r[3], r[4], r[5], st)
    r = rows[-1]
    rows[-1] = (r[0], r[1], r[2], r[3], r[4] | F_LAST, r[5], r[6])


def _fit_up(lines, end):
    """First row of the window that ends before row `end`: as many rows as
    fit in the body, counting the gap above every block but the top one."""
    h = 0
    s = end
    ch = _u.CHAR_H
    while s > 0:
        cost = ch + (GAP if (s < end and lines[s][4] & F_FIRST) else 0)
        if h + cost > CHAT_H:
            break
        h += cost
        s -= 1
    return s


def chat_max_scroll(ui):
    """How far up the thread scrolls: until its first row is at the top.
    With gaps the window holds fewer than sixteen rows, so ui.py's
    `rows - 16` would leave the oldest lines out of reach."""
    lines = ui._build_chat_lines()
    h = 0
    n = 0
    ch = _u.CHAR_H
    for k in range(len(lines)):
        cost = ch + (GAP if (k and lines[k][4] & F_FIRST) else 0)
        if h + cost > CHAT_H:
            break
        h += cost
        n = k + 1
    return len(lines) - n


def chat_lines(ui):
    msgs = ui.chat_history.get(ui.selected_peer, [])
    peer = ui.peers.get(ui.selected_peer)
    pname = _u._ascii((peer.get("name") if peer else None) or "?")[:8]
    rows = []
    i = 0
    n = len(msgs)
    while i < n:
        mine = msgs[i][0]
        j = i + 1
        while j < n and msgs[j][0] == mine and msgs[j][2] - msgs[j - 1][2] <= BLOCK_GAP:
            j += 1
        _block(ui, rows, msgs[i:j], mine, "me" if mine else pname)
        i = j
    return rows


ME_BAR_X = 233


# Tile icons: 20 px wide, drawn over the tile's two rows.
_PIC = _u._icon((
    ".##################.", "#..................#", "#..................#", "#...###............#",
    "#..#####...........#", "#..#####...........#", "#...###......#.....#", "#...........###....#",
    "#.....#....#####...#", "#....###..#######..#", "#...#####.########.#", "#..#################",
    "#.##################", "#..................#", "#..................#", ".##################."))
_WAVE = _u._icon((
    ".........##.........", ".........##.........", ".....##..##.........", ".....##..##..##.....",
    ".....##..##..##.....", ".##..##..##..##.....", ".##..##..##..##..##.", ".##..##..##..##..##.",
    ".##..##..##..##..##.", ".##..##..##..##..##.", ".##..##..##..##.....", ".....##..##..##.....",
    ".....##..##..##.....", ".....##..##.........", ".........##.........", ".........##........."))

TILE_W = 150


def _tile(ui, r, x0, y, fg, bg, expired):
    """One 16 px half of a media tile; the two halves stack into a 30 px
    framed box, so a tile cut by the window's edge still draws what is in
    view."""
    tft = ui.tft
    top = r[0] == K_TOP
    h = 16 if top else 14
    if top:
        tft.text(ui.font, r[2], x0 + 32, y, fg, bg)
        if expired:
            tft.fill_rect(x0 + 32, y + 8, len(r[2]) * _u.CHAR_W, 1, fg)
        tft.fill_rect(x0, y, TILE_W, 1, fg)
    else:
        _sd(ui, "expired" if expired else r[5], x0 + 32, y, fg, bg)
        tft.fill_rect(x0, y + 13, TILE_W, 1, fg)
    tft.fill_rect(x0, y, 1, h, fg)
    tft.fill_rect(x0 + TILE_W - 1, y, 1, h, fg)
    icon = _PIC if r[4] & F_IMG else _WAVE
    off = 7 if top else -9           # the icon's 16 rows start 7 px into the tile
    for dx, dy, w in icon[2]:
        yy = dy + off
        if 0 <= yy < h:
            tft.fill_rect(x0 + 6 + dx, y + yy, w, 1, fg)


def draw_chat(ui):
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    CH = _u.CHAR_H
    CW = _u.CHAR_W
    peer = ui.peers.get(ui.selected_peer)
    pname = _u._ascii(peer.get("name") or "?")[:20] if peer else "?"
    phash = "[" + ui.selected_peer.hex()[:8] + "]"
    ck = "C" + pname + phash
    if ui._cache[1] != ck:
        ui._cache[1] = ck
        tft.fill_rect(0, TAB_Y, W, TAB_H, paper)
        tft.text(ui.font, ui._tb("< " + pname), 4, TAB_Y + 3, ink, paper)
        _sd(ui, phash, 232 - len(phash) * SW, TAB_Y + 5, ui.DIM_CYAN, paper)
        tft.fill_rect(0, TAB_Y, W, 1, ui.DIM_CYAN)
        tft.fill_rect(0, TAB_Y + TAB_H - 1, W, 1, ink)
        tft.fill_rect(0, 299, W, 1, ui.DIM_CYAN)      # where the body frame's rail was

    lines = ui._build_chat_lines()
    nrows = _u.BODY_ROWS - 1
    total = len(lines)
    max_scroll = chat_max_scroll(ui)
    if ui.chat_scroll > max_scroll:
        ui.chat_scroll = max_scroll
    view_end = max(0, total - ui.chat_scroll)
    visible = lines[_fit_up(lines, view_end):view_end]
    ui._chat_nvis = len(visible) or 1      # ui.py's cursor keys step over this many rows
    if ui.chat_cursor >= len(visible):
        ui.chat_cursor = len(visible) - 1
    cur = visible[ui.chat_cursor] if ui.chat_cursor >= 0 else None
    vimg = {}
    vaud = {}
    vmsg = {}
    width = _u.SBAR_X
    ys = []
    y = CHAT_Y - CH
    for i in range(nrows):
        ci = i + 2
        if i >= len(visible):
            # The first free slot clears everything under the thread; the
            # rest have nothing left to do.
            ck = "-" + str(y + CH) if i == len(visible) else "-"
            if ui._cache[ci] != ck:
                ui._cache[ci] = ck
                if i == len(visible) and y + CH < CHAT_Y + CHAT_H:
                    tft.fill_rect(0, y + CH, width, CHAT_Y + CHAT_H - y - CH, paper)
            continue
        r = visible[i]
        kind, mine, text, mid, flags, extra, status = r
        gap = GAP if (i and flags & F_FIRST) else 0
        y += CH + gap
        ys.append(y)
        vmsg[i] = mid
        tile = kind >= K_TOP
        expired = False
        if tile:
            if flags & F_IMG:
                vimg[i] = mid
                expired = (ui.selected_peer, mid) not in ui._image_cache
            else:
                vaud[i] = mid
        hl = i == ui.chat_cursor or (tile and cur is not None and cur[0] >= K_TOP
                                     and cur[3] == mid and (cur[4] & 6) == (flags & 6))
        ck = (chr(48 + kind) + ("m" if mine else "p") + text + "\x00" + extra + "\x00"
              + chr(48 + flags) + chr(48 + status) + ("H" if hl else "") + ("X" if expired else "")
              + str(y) + ("g" if gap else ""))
        if ui._cache[ci] == ck:
            continue
        ui._cache[ci] = ck
        if gap:
            tft.fill_rect(0, y - gap, width, gap, paper)
        bg = ui.SEL_BG if hl else paper
        fg = paper if hl else ui.BODY_FG
        dim = paper if hl else ui.DIM_CYAN
        x0 = ME_X if mine else PEER_X
        xr = x0 + (ME_COLS if mine else PEER_COLS) * CW
        tft.fill_rect(0, y, width, CH, bg)
        tft.fill_rect(ME_BAR_X if mine else 0, y, 2, CH, fg)
        if kind == K_HDR:
            _sd(ui, text, x0, y + 2, dim, bg)
        elif tile:
            _tile(ui, r, x0, y, fg, bg, expired)
        else:
            tft.text(ui.font, ui._tb(text), x0, y, fg, bg)
        x = xr
        if kind == K_INLINE and extra:
            x -= len(extra) * SW
            _sd(ui, extra, x, y + 2, dim, bg)
            x -= 4
        if status and kind != K_BOT:
            mk = _MARKS[status]
            tft.text(ui.font, ui._tb(mk), x - len(mk) * CW, y, fg, bg)
    ui._chat_ys = ys                       # row tops, for the touch layer
    ui._visible_image_lines = vimg
    ui._visible_audio_lines = vaud
    ui._visible_msg_lines = vmsg

    track = CHAT_H
    nvis = len(visible)
    if total > nvis:
        bar_h = max(6, track * nvis // total)
        bar_y = CHAT_Y + (max_scroll - ui.chat_scroll) * (track - bar_h) // max(1, max_scroll)
        sk = str(bar_y) + ":" + str(bar_h)
    else:
        sk = "none"
    if ui._cache[_u.FOOT_SLOT] != sk:
        ui._cache[_u.FOOT_SLOT] = sk
        tft.fill_rect(_u.SBAR_X, CHAT_Y, W - _u.SBAR_X, track, paper)
        if total > nvis:
            tft.fill_rect(_u.SBAR_X, bar_y, _u.SBAR_W, bar_h, ui.DIM_CYAN)


# --- recording ---------------------------------------------------------------------
# Two targets, because a tap has no key identity: the upper half sends, the
# lower half cancels. Painted once per phase -- a redraw during capture holds
# the GIL and starves the mic thread.

REC_MID = 178

# Drawn at twice their size (see _bitmap2), so they read from arm's length.
_SEND = _u._icon((
    "...........##", ".........####", ".......#####.", ".....#######.", "...########..", ".##########..",
    "...#######...", "......####...", "......####...", ".......##....", ".......##....", ".......#....."))
_CROSS = _u._icon((
    "#.......#", "##.....##", ".##...##.", "..##.##..", "...###...", "..##.##..", ".##...##.", "##.....##",
    "#.......#"))


def _bitmap2(ui, icon, x, y, c):
    for dx, dy, w in icon[2]:
        ui.tft.fill_rect(x + 2 * dx, y + 2 * dy, 2 * w, 2, c)


def _disc(tft, cx, cy, r, c):
    rr = r * r + r                   # (r + 0.5)^2: no one-pixel nubs at the poles
    for dy in range(-r, r + 1):
        w = int((rr - dy * dy) ** 0.5)
        tft.fill_rect(cx - w, cy + dy, 2 * w + 1, 1, c)


def draw_recording(ui):
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    CW = _u.CHAR_W
    warm = ui._rec_warming
    title = ("Warming mic... %ds" % ui._rec_warm_secs) if warm else "* Recording *"
    if ui._cache[1] != title:
        ui._cache[1] = title
        tft.fill_rect(0, TAB_Y, W, 44, paper)
        tft.text(ui.font, title, (W - len(title) * CW) // 2, 46, ink, paper)
    ck = "W" if warm else "R"
    if ui._cache[2] == ck:
        return
    ui._cache[2] = ck
    tft.fill_rect(0, 64, W, 236, paper)
    cx = W // 2
    if not warm:
        _disc(tft, cx, 104, 28, ink)
        _bitmap2(ui, _SEND, cx - 14, 92, paper)
        s = "tap to SEND"
        tft.text(ui.font, s, (W - len(s) * CW) // 2, 140, ink, paper)
    tft.fill_rect(12, REC_MID, W - 24, 1, ink)
    _disc(tft, cx, 222, 22, ink)
    _disc(tft, cx, 222, 19, paper)
    _bitmap2(ui, _CROSS, cx - 9, 213, ink)
    s = "tap to CANCEL"
    tft.text(ui.font, s, (W - len(s) * CW) // 2, 252, ink, paper)
    ui._hint_zones = []
    s = "BKSP=cancel" if warm else "Enter=send  BKSP=cancel"
    tft.fill_rect(0, 299, W, 1, ui.DIM_CYAN)
    tft.text(ui.font, _u._pad(s.center(_u.COLS)), 0, _u.INPUT_Y, ui.DIM_CYAN, paper)


# --- Setup main page -----------------------------------------------------------
# Two-line rows a finger can hit: the label small, the value under it. ui.py
# keeps its own row numbering (_settings_idx: its click handler and the
# "back to row N" jumps use it); on a 30-column screen that numbering spends
# rows 13 and 15 on the second halves of the two hashes, which this layout
# shows whole on one small-font line, so those two are never selected here.

# ui.SETUP_ORDER with Touch feedback (ui._SET_HAPTICS, this deck only) after
# the keyboard light: screen 1 is the two transports and the feel toggles,
# screen 2 what the deck does on its own and who you are.
SETUP_IDX = (0, 1, 3, 10, 9, 4, 5, _u._SET_HAPTICS, 6, 7, 8, 11, 2, 12, 14)
SETUP_ROWS = 8


def setup_row(ui):
    """The shown row of ui._settings_idx (an idx with no row of its own
    counts as the row before it)."""
    idx = ui._settings_idx
    if idx in SETUP_IDX:
        return SETUP_IDX.index(idx)
    r = 0
    for k in range(len(SETUP_IDX)):
        if SETUP_IDX[k] <= idx:
            r = k
    return r


def setup_step(ui, d):
    r = setup_row(ui)
    if 0 <= r + d < len(SETUP_IDX):
        r += d
    ui._settings_idx = SETUP_IDX[r]


def setup_items(ui):
    """(label, value, opens a sub-page, value in the small font), in
    SETUP_IDX order. The values are ui._draw_settings_main's."""
    wifi = ui._wifi_value(ip=False, width=27)
    v = ui._volume
    c = ui._lora_cfg
    return (
        ("WiFi", wifi, ui._backbone == "off", False),
        ("Backbone", ui._tcp_target or ui._tcp_default, True, False),
        ("LoRa", "paused (backbone)" if ui._tcp_enabled else "Online" if ui.lora_online else "OFFLINE - select to reset", False, False),
        ("LoRa cfg", "%dk SF%d BW%s" % (c["freq_khz"], c["sf"], c["bw"]), True, False),
        ("Radio stats", "view", True, False),
        ("Volume", "[" + "#" * v + "." * (10 - v) + "] " + str(v), False, False),
        ("Keyboard light", "ON" if ui._kbd_bl else "OFF", False, False),
        ("Touch feedback", "ON" if ui._haptics else "OFF", False, False),
        ("Announce", "AUTO" if ui._auto_announce else "manual", False, False),
        ("Sleep", ui._timeout_label(), False, False),
        ("Wake", ui._wake_label(), False, False),
        ("Time zone", _u._tz_label(ui._tz_min), False, False),
        ("Name", ui.node_name, True, False),
        ("Addr", ui.my_address or "?", bool(ui.my_lxma_uri), True),
        ("Id", ui.my_identity_hash or "?", False, True),
    )


def settings_page(ui):
    """Called before any Setup page draws. The sub-pages keep ui.py's layout,
    whose first row starts at y 26: when one replaces the main page, clear
    what this layout's header band left above that."""
    if ui._setup_up and ui._settings_page != _u._SET_MAIN:
        ui._setup_up = False
        ui.tft.fill_rect(0, TAB_Y, _u.SCREEN_W, _u.BODY_Y - TAB_Y, ui.BG_DARK)


def sub_header(ui, text):
    """A Setup sub-page's title row, as the same band the main page has:
    "< title" with a rule under it. Tapping it leaves the page -- the only
    way back a finger has, and on the text pages the only obvious one at
    all: Backspace edits there and this board has no Esc key."""
    ck = "H" + text
    if ui._cache[1] == ck:
        return False
    ui._cache[1] = ck
    tft = ui.tft
    W = _u.SCREEN_W
    tft.fill_rect(0, TAB_Y, W, TAB_H, ui.BG_DARK)
    s = text if text.startswith("<") else "< " + text      # some titles bring their own arrow
    if len(s) <= 29:
        tft.text(ui.font, ui._tb(s), 4, TAB_Y + 3, ui.NEON_CYAN, ui.BG_DARK)
    else:
        _sd(ui, s[:39], 4, TAB_Y + 5, ui.NEON_CYAN, ui.BG_DARK)   # too long for the main font
    tft.fill_rect(0, TAB_Y + TAB_H - 1, W, 1, ui.NEON_CYAN)
    return True


def draw_setup(ui):
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    if ui._cache[1] != "S<":
        ui._cache[1] = "S<"
        tft.fill_rect(0, TAB_Y, W, TAB_H, paper)
        tft.text(ui.font, "< Setup", 4, TAB_Y + 3, ink, paper)
        tft.fill_rect(0, TAB_Y, W, 1, ui.DIM_CYAN)
        tft.fill_rect(0, TAB_Y + TAB_H - 1, W, 1, ink)
        tft.fill_rect(0, TOOL_Y, W, 2, paper)          # the sub-pages' frame rail and arms end here
        ui._cache[SBAR_SLOT] = ''
    ui._setup_up = True
    items = setup_items(ui)
    n = len(items)
    sel = setup_row(ui)
    sc = ui._settings_scroll
    if sel < sc:
        sc = sel
    elif sel >= sc + SETUP_ROWS:
        sc = sel - SETUP_ROWS + 1
    sc = max(0, min(sc, n - SETUP_ROWS))
    ui._settings_scroll = sc
    width = _u.SBAR_X
    for i in range(SETUP_ROWS):
        y = LIST_Y + i * ROW_H
        label, value, sub, small = items[sc + i]
        on = sc + i == sel
        ck = ("\x01" if on else "") + label + "\x00" + value + ("\x02" if sub else "")
        if ui._cache[i + 2] == ck:
            continue
        ui._cache[i + 2] = ck
        bg = ui.SEL_BG if on else paper
        fg = paper if on else ink
        dim = paper if on else ui.DIM_CYAN
        tft.fill_rect(0, y, width, ROW_H - 1, bg)
        tft.fill_rect(0, y + ROW_H - 1, width, 1, ui.DIM_CYAN)
        _sd(ui, label, MARGIN, y + 3, dim, bg)
        if small:
            _sd(ui, value[:33], MARGIN, y + 17, fg, bg)
        elif value:
            tft.text(ui.font, ui._tb(value[:25 if sub else 27]), MARGIN, y + 15, fg, bg)
        if sub:
            ui._bitmap(_u._SUBPAGE, 222, y + (ROW_H - _u._SUBPAGE[1]) // 2, fg)
    ck = (n, sc)
    if ui._cache[SBAR_SLOT] != ck:
        ui._cache[SBAR_SLOT] = ck
        track = SETUP_ROWS * ROW_H
        tft.fill_rect(_u.SBAR_X, LIST_Y, W - _u.SBAR_X, track, paper)
        tft.fill_rect(_u.SBAR_X, LIST_Y + sc * track // n, _u.SBAR_W, max(6, track * SETUP_ROWS // n), ui.DIM_CYAN)
    if ui._cache[_u.FOOT_SLOT] != "\x03setup":
        ui._cache[_u.FOOT_SLOT] = "\x03setup"
        ui._draw_settings_bottom_bar(False)    # back only: rows act under the finger


# --- RRC: header band and the panel ------------------------------------------------
# rrc_ui.py keeps the panel's state and logic (what the rows are, the cursor,
# what a click does, its part cache); these only draw. The box and its five
# 32 px rows come from rrc_ui's PANEL_* constants, which take the Pro's values
# when this module is active.

def rrc_header(ui, left, right):
    """The hub console's and the room's title row as the band the other
    screens have: left in the main font, a note on the right in the small one."""
    ck = "R" + left + "\x01" + right
    if ui._cache[1] == ck:
        return
    ui._cache[1] = ck
    tft = ui.tft
    W = _u.SCREEN_W
    paper = ui.BG_DARK
    tft.fill_rect(0, TAB_Y, W, TAB_H, paper)
    right = right[:24]
    rx = 232 - len(right) * SW
    room = ((rx - 8) if right else 232) - 4
    tft.text(ui.font, ui._tb(_u._ascii(left)[:room // _u.CHAR_W]), 4, TAB_Y + 3, ui.NEON_CYAN, paper)
    if right:
        _sd(ui, right, rx, TAB_Y + 5, ui.DIM_CYAN, paper)
    tft.fill_rect(0, TAB_Y + TAB_H - 1, W, 1, ui.NEON_CYAN)


def draw_rrc_panel(ui):
    """The room picker or the member panel: one box, two-line rows."""
    import rrc_ui as R
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    band = ui.SEL_BG
    X = R.PANEL_X
    Y = R.PANEL_Y
    W = R.PANEL_W
    H = R.PANEL_H
    n_rows = R.PANEL_ROWS
    rooms = ui._rrc_panel_kind == "rooms"
    if rooms:
        rows = R._room_rows(ui)
        title = "#rooms"
        count = "%d rooms" % (len(rows) - 1)
        action = "join"
    else:
        rows = ui._rrc_roster
        title = R._hashed(ui._rrc_room)
        count = R._member_count(ui)
        action = "mention"
    key = (ui._rrc_panel_kind, title, count)
    if R._pc(ui, "chrome", key):
        ui._rrc_pc = {"chrome": key}       # the fill below wipes every other part
        tft.fill_rect(X, Y, W, H, paper)
        # The scrollback rows under the box are not redrawn while it is up;
        # clear what shows of them beside it.
        tft.fill_rect(0, Y, X, H, paper)
        tft.fill_rect(X + W, Y, _u.SCREEN_W - X - W, H, paper)
        for i in range(2):
            tft.fill_rect(X + i, Y + i, W - 2 * i, 1, ink)
            tft.fill_rect(X + i, Y + H - 1 - i, W - 2 * i, 1, ink)
            tft.fill_rect(X + i, Y + i, 1, H - 2 * i, ink)
            tft.fill_rect(X + W - 1 - i, Y + i, 1, H - 2 * i, ink)
        tft.fill_rect(X + 2, Y + 2, W - 4, 18, band)
        tft.text(ui.font, ui._tb(_u._ascii(title)[:14]), MARGIN, Y + 3, paper, band)
        _sd(ui, count, X + W - 8 - len(count) * SW, Y + 5, paper, band)
    msg = None
    if rooms and len(rows) == 1:
        msg = "hub lists no public rooms" if ui._rrc_list_seen else "asking hub..."
    top = ui._rrc_panel_scroll
    rw = W - 4 - 6                           # row width: inside the frame, left of the scroll bar
    for i in range(n_rows):
        y = Y + 22 + i * ROW_H
        idx = top + i
        row = None
        if idx < len(rows):
            row = rows[idx]
            on = idx == ui._rrc_panel_idx
            pk = (row, on)
        elif msg and i == 1:
            pk = ("msg", msg)
        else:
            pk = None
        if not R._pc(ui, i, pk):
            continue
        if pk is None or pk[0] == "msg":
            tft.fill_rect(X + 2, y, rw, ROW_H, paper)
            if pk is not None:
                tft.text(ui.font, ui._tb(msg[:25]), MARGIN, y + 8, ui.DIM_CYAN, paper)
            continue
        bg = band if on else paper
        fg = paper if on else ink
        dim = paper if on else ui.DIM_CYAN
        tft.fill_rect(X + 2, y, rw, ROW_H - 1, bg)
        tft.fill_rect(X + 2, y + ROW_H - 1, rw, 1, ui.DIM_CYAN)
        if rooms and row is None:
            tft.text(ui.font, R.JOIN_ROW[:25], MARGIN, y + 8, fg, bg)
        elif rooms:
            tft.text(ui.font, ui._tb(_u._ascii(R._hashed(row[0]))[:25]), MARGIN, y + 1, fg, bg)
            if row[1]:
                _sd(ui, _u._ascii(row[1])[:33], MARGIN, y + 18, dim, bg)
        else:
            src, nick = row
            tft.text(ui.font, ui._tb((_u._ascii(nick) if nick else "?")[:25]), MARGIN, y + 1, fg, bg)
            _sd(ui, src.hex()[:16], MARGIN, y + 18, dim, bg)
    if R._pc(ui, "sb", (len(rows), top)):
        ty = Y + 22
        th = n_rows * ROW_H
        tft.fill_rect(X + W - 7, ty, 3, th, paper)
        if len(rows) > n_rows:
            tft.fill_rect(X + W - 7, ty + th * top // len(rows), 3, max(6, th * n_rows // len(rows)), ink)
    if R._pc(ui, "foot", action):
        fy = Y + H - 24
        tft.fill_rect(X + 2, fy, W - 4, 22, band)
        tft.text(ui.font, "(BKSP)close", MARGIN, fy + 3, paper, band)
        s = "(ENT)" + action
        tft.text(ui.font, s, X + W - 8 - len(s) * _u.CHAR_W, fy + 3, paper, band)


# --- sleep screen ----------------------------------------------------------------
# E-ink keeps showing its last frame for free, so the sleeping deck says what
# is worth knowing without waking it: whose deck, since when, how much is
# unread, how much battery. Nothing here may look live when it is not -- hence
# "asleep since", not a clock.

SLEEP_BOX_Y = 166
SLEEP_BOX_H = 28


def _last_mid(ui):
    """Id of the newest message in the open chat, or -1."""
    h = ui.chat_history.get(ui.selected_peer) if ui.selected_peer is not None else None
    return h[-1][6] if h else -1


def _sleep_total(ui):
    """What is unread, as someone looking at a sleeping deck means it. The
    app's own count leaves out messages for the chat that is open -- they
    are on screen. Asleep they are not, so those that arrived since the
    sleep screen went up are added (the peer's, not mine)."""
    total = 0
    for v in ui.unread.values():
        total += v
    if ui.state != _u.STATE_NODES and ui.selected_peer is not None:
        since = getattr(ui, "_sleep_mid", -1)
        for m in ui.chat_history.get(ui.selected_peer, ()):
            if m[6] > since and not m[0]:
                total += 1
    return total


def _sleep_box(ui):
    """The unread count in its box, or the blank where it would be."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    total = _sleep_total(ui)
    tft.fill_rect(0, SLEEP_BOX_Y, W, SLEEP_BOX_H, paper)
    if total:
        s = "%d unread" % total
        w = len(s) * _u.CHAR_W + 24
        x = (W - w) // 2
        tft.fill_rect(x, SLEEP_BOX_Y, w, 2, ink)
        tft.fill_rect(x, SLEEP_BOX_Y + SLEEP_BOX_H - 2, w, 2, ink)
        tft.fill_rect(x, SLEEP_BOX_Y, 2, SLEEP_BOX_H, ink)
        tft.fill_rect(x + w - 2, SLEEP_BOX_Y, 2, SLEEP_BOX_H, ink)
        tft.text(ui.font, s, (W - len(s) * _u.CHAR_W) // 2, SLEEP_BOX_Y + 6, ink, paper)
    ui._sleep_shown = total


def draw_sleep(ui):
    """The sleep screen's content, on a panel ui._draw_sleep_screen has just
    cleared (it also owns the SPI hand-over and the full refresh)."""
    tft = ui.tft
    paper = ui.BG_DARK
    W = _u.SCREEN_W
    name = _u._ascii(ui.node_name)[:_u.COLS]
    tft.text(ui.font, ui._tb(name), (W - len(name) * _u.CHAR_W) // 2, 120, ui.NEON_CYAN, paper)
    if _u._clock_valid():
        s = "asleep since " + _u._fmt_clock()
        _sd(ui, s, (W - len(s) * SW) // 2, 142, ui.DIM_CYAN, paper)
    ui._sleep_mid = _last_mid(ui)      # what the open chat held when it went dark
    _sleep_box(ui)
    bv = ui.bat_v
    s = None
    if ui.ext_power:
        s = "USB %.2fV" % bv
    elif bv > 0:
        pct = int((bv - 3.3) / 0.9 * 100)
        s = "%d%% %.2fV" % (0 if pct < 0 else (100 if pct > 100 else pct), bv)
    if s:
        _sd(ui, s, (W - len(s) * SW) // 2, 302, ui.DIM_CYAN, paper)


def sleep_tick(ui):
    """Called from the GUI loop while the screen is off. A message that
    arrives and leaves the deck asleep (Wake: never, or an announce-only
    policy) updates the unread box: one small partial refresh."""
    if ui._screen_on or ui._bl is not None:
        return
    shown = getattr(ui, "_sleep_shown", None)
    if shown is None:
        return                       # no sleep screen of ours on the panel
    try:
        if _sleep_total(ui) == shown:
            return
        acquire = getattr(ui, "_spi_acquire", None)
        release = getattr(ui, "_spi_release", None)
        if acquire:
            acquire()
        try:
            _sleep_box(ui)
            ui._flush()
        finally:
            if release:
                release()
    except Exception:
        # This runs in the GUI task five times a second on a dark deck. A
        # failure must not take that task down (its restart repaints the
        # live screen on a sleeping panel): give the box up until the next
        # sleep screen instead.
        ui._sleep_shown = None


# --- the other lists: Lookup results, WiFi scan, shell menu ---------------------------
# Same two-line row as the node list and Setup: a finger-sized 32 px, the main
# line in the main font, a small line under it, the selected row inverted.

FIND_ROWS = 7          # between Lookup's title row (y 42) and its count row (y 282)
FIND_Y = 58
MENU_ROWS = 8


def _row2(ui, slot, y, top, sub, on):
    """One two-line list row, cached in ui._cache[slot]. top None = an empty slot."""
    if top is None:
        if ui._cache[slot] != "\x04-":
            ui._cache[slot] = "\x04-"
            ui.tft.fill_rect(0, y, _u.SBAR_X, ROW_H, ui.BG_DARK)
        return
    ck = "\x04" + ("\x01" if on else "") + top + "\x00" + sub
    if ui._cache[slot] == ck:
        return
    ui._cache[slot] = ck
    tft = ui.tft
    paper = ui.BG_DARK
    bg = ui.SEL_BG if on else paper
    tft.fill_rect(0, y, _u.SBAR_X, ROW_H - 1, bg)
    tft.fill_rect(0, y + ROW_H - 1, _u.SBAR_X, 1, ui.DIM_CYAN)
    tft.text(ui.font, ui._tb(top[:27]), MARGIN, y + 1, paper if on else ui.NEON_CYAN, bg)
    if sub:
        _sd(ui, sub[:36], MARGIN, y + 18, paper if on else ui.DIM_CYAN, bg)


def _lane(ui, key, y0, rows, total, top):
    """Scroll lane beside a two-line list; `key` is its cache slot."""
    ck = (y0, total, top)
    if ui._cache[key] == ck:
        return
    ui._cache[key] = ck
    track = rows * ROW_H
    ui.tft.fill_rect(_u.SBAR_X, y0, _u.SCREEN_W - _u.SBAR_X, track, ui.BG_DARK)
    if total > rows:
        ui.tft.fill_rect(_u.SBAR_X, y0 + top * track // total, _u.SBAR_W, max(6, track * rows // total), ui.DIM_CYAN)


def _drop_thin_rows(ui, first, last):
    """These slots hold ui.py's 16 px rows on this screen's other states
    (messages, "Scanning..."); the two-line rows have just painted over them,
    so they must redraw when that state comes back."""
    for i in range(first, last + 1):
        ui._cache[i] = ''


def draw_find_rows(ui, res):
    """Lookup results: the name over its hash and when it was last heard."""
    top = ui._find_scroll
    for i in range(FIND_ROWS):
        idx = top + i
        y = FIND_Y + i * ROW_H
        if idx >= len(res):
            _row2(ui, 3 + i, y, None, "", False)
            continue
        dest, name, ts = res[idx]
        _row2(ui, 3 + i, y, _u._ascii(name or "?"), dest.hex()[:8] + "  " + _u._age(ts), idx == ui._find_sel)
    # The lane's key lives in the first slot the message rows use beyond
    # these seven: a message state overwrites it (and paints over the lane),
    # so coming back redraws the thumb.
    _drop_thin_rows(ui, 3 + FIND_ROWS + 1, _u.BODY_ROWS - 1)
    _lane(ui, 3 + FIND_ROWS, FIND_Y, FIND_ROWS, len(res), top)


def find_count_row(ui, n, keys, y):
    """Lookup's "N heard" count and its key hints. ui.py draws them with its
    small font, which on this board is the main one: with a microphone the
    hints are 25 characters and ran over the count ("2490=listen")."""
    kx = _u.SBAR_X - 3 - len(keys) * SW
    room = (kx - 4) // SW - 1               # characters left of the hints, one blank between
    if len(n) > room:
        n = n.replace(" heard", "")         # the word goes before a digit does
    _sd(ui, n[:max(0, room)], 4, y + 2, ui.DIM_CYAN, ui.BG_DARK)
    _sd(ui, keys, kx, y + 2, ui.DIM_CYAN, ui.BG_DARK)


def draw_wifi_rows(ui):
    """WiFi scan: the network over its signal strength."""
    nets = ui._wifi_networks
    top = ui._settings_scroll
    sel = ui._settings_idx
    if sel < top:
        top = sel                       # e.g. back from the password page: row 0, old scroll
    elif sel >= top + MENU_ROWS:
        top = sel - MENU_ROWS + 1
    top = max(0, min(top, len(nets) - MENU_ROWS))
    ui._settings_scroll = top
    for i in range(MENU_ROWS):
        idx = top + i
        y = LIST_Y + i * ROW_H
        if idx >= len(nets):
            _row2(ui, 2 + i, y, None, "", False)
            continue
        ssid, rssi = nets[idx]
        _row2(ui, 2 + i, y, _u._ascii(ssid) or "(hidden)", str(rssi) + " dBm", idx == ui._settings_idx)
    _drop_thin_rows(ui, 2 + MENU_ROWS + 1, _u.BODY_ROWS)
    _lane(ui, 2 + MENU_ROWS, LIST_Y, MENU_ROWS, len(nets), top)


def shell_menu_top(ui):
    """First visible item of the shell menu. It moves only when the cursor
    leaves the window, and then by as little as brings it back: a tap sets
    the cursor to a row that is already on screen, so the rows never move
    under a finger (Font is tapped repeatedly, with Quit shell two rows on)."""
    n = len(_u._SHELL_CTRL_ITEMS)
    top = getattr(ui, "_menu_top", 0)
    sel = ui._shell_menu_idx
    if sel < top:
        top = sel
    elif sel >= top + MENU_ROWS:
        top = sel - MENU_ROWS + 1
    top = max(0, min(top, n - MENU_ROWS))
    ui._menu_top = top
    return top


def menu_armed(ui, idx):
    """Quit shell was tapped once on this showing of the menu and the cursor
    has not left it since. The arm names the row cache it was set against:
    opening or closing the menu swaps that list, which disarms it."""
    a = getattr(ui, "_menu_armed", None)
    return a is not None and a[0] == idx and a[1] is ui._cache and ui._shell_menu_idx == idx


def shell_menu_gone(ui):
    """The terminal is being drawn. If the menu was up, clear what its band
    and its last row left outside the terminal's rows."""
    if not getattr(ui, "_menu_up", False):
        return
    ui._menu_up = False
    ui._menu_armed = None
    sf = ui._shell_font
    bottom = _u.BODY_Y + (sf.rows * sf.h if sf else _u.BODY_ROWS * _u.CHAR_H)
    ui.tft.fill_rect(0, TAB_Y, _u.SCREEN_W, _u.BODY_Y - TAB_Y, ui.BG_DARK)
    if bottom < TOOL_Y:
        ui.tft.fill_rect(0, bottom, _u.SCREEN_W, TOOL_Y - bottom, ui.BG_DARK)


def _shell_item(ui, i):
    """(name, what it does or its current value) for menu item i."""
    label, kind, _ = _u._SHELL_CTRL_ITEMS[i]
    if kind == "font":
        sf = ui._shell_font
        return "Font", "%dx%d" % (sf.cols if sf else _u.COLS, sf.rows if sf else _u.BODY_ROWS)
    if kind == "mode":
        return label, "line" if ui._shell_line_mode else "char"
    if kind == "quit":
        return label, "tap again to quit" if menu_armed(ui, i) else "leave this session"
    p = label.find("  ")
    if p < 0:
        return label, ""
    return label[:p], label[p:].strip()


def draw_shell_menu(ui):
    ui._menu_up = True
    rrc_header(ui, "< Control keys", "")
    top = shell_menu_top(ui)
    n = len(_u._SHELL_CTRL_ITEMS)
    for i in range(MENU_ROWS):
        idx = top + i
        if idx >= n:
            _row2(ui, 2 + i, LIST_Y + i * ROW_H, None, "", False)
            continue
        name, what = _shell_item(ui, idx)
        _row2(ui, 2 + i, LIST_Y + i * ROW_H, name, what, idx == ui._shell_menu_idx)
    _lane(ui, 2 + MENU_ROWS, LIST_Y, MENU_ROWS, n, top)
    if ui._cache[_u.FOOT_SLOT] != "\x02menuP":
        ui._cache[_u.FOOT_SLOT] = "\x02menuP"
        ui._draw_hints((("ENT", "send"), ("BKSP", "close")))
