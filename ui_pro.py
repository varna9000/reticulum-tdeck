# The T-Deck Pro's own node list, floating dock, calm chat, and chrome.
# Drawing functions over the UI instance, the way rrc_ui.py works; ui.py hands
# over to these on a portrait panel and the T-Deck v1's image does not contain
# this file at all.
#
# Everything is laid out in native pixels for the 240x320 1-bit e-paper panel:
#
#   Node list (Concept 3 — Calm Cards / Pocket Reader):
#     y   0..19   top bar      live battery | radio state | clock (borderless)
#     y  20..41   icon tabs    four 60 px borderless cells; active rounded pill
#     y  42..49   paper air    8 px breathing space
#     y  50..274  list         zero-border PINNED / RECENT rows (44 px MSG, 34 px NET/RNSH/RRC)
#     y 276..319  dock         two floating rounded pills: [+ New · N heard] [Menu]
#
#   Setup / Find / WiFi / Shell menu / RRC panel keep the shared 32 px rows
#   (LIST_Y = 42, ROW_H = 32, TOOL_Y = 298).
#
# The panel is 1-bit: ink or paper only, no bold, no row gridlines.

# Constants first: ui.py imports this module at its very end and reads
# LIST_ROWS, and this module imports ui back just below.
LIST_ROWS = 5
ROW_H = 32         # shared 32 px rows for Setup, Find, WiFi, Shell menu, RRC panel, sheets
LIST_Y = 42
TAB_Y = 20
TAB_H = 22
TOOL_Y = 298
TOOL_H = 22
MARGIN = 16        # left margin for Setup / Find / WiFi / Shell menu rows
INFO_R = 212       # right-hand text end for sheets / Setup
SW = 6             # this module's small font: spleen 6x12, see _sd()
SH = 12
SHEET_SLOT = 10    # ui._cache slot for the sheet
SBAR_SLOT = 11     # ...and for the scroll lane

# Concept 3 node list & floating dock geometry
NODE_TAB_Y = 24    # 4 px extra breathing air below the 20 px navbar
NODE_Y = 54        # 8 px air below tabs (24+22=46..53); 54..274 = 220 px exact (5x44 MSG)
NODE_BOT = 274
DOCK_Y = 276
DOCK_PILL_Y = 282
DOCK_PILL_H = 30
DOCK_NEW_X = 12
DOCK_NEW_W = 166
DOCK_MENU_X = 186
DOCK_MENU_W = 42
MSG_ROW_H = 44
DIR_ROW_H = 34
SEC_H = 15
SEC_GAP = 8
PAD_X = 12
RIGHT_X = 228
CARD_X = 6
CARD_W = 228       # x 6..233 (6 px side margins)
INFO_COLS = 22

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


def _rrect_fill(tft, x, y, w, h, c, r=2):
    """Filled rectangle with soft 1-bit chamfered corners (r=1 or r=2)."""
    if r >= 2 and w >= 6 and h >= 6:
        tft.fill_rect(x + 2, y, w - 4, 1, c)
        tft.fill_rect(x + 1, y + 1, w - 2, 1, c)
        tft.fill_rect(x, y + 2, w, h - 4, c)
        tft.fill_rect(x + 1, y + h - 2, w - 2, 1, c)
        tft.fill_rect(x + 2, y + h - 1, w - 4, 1, c)
    elif w >= 3 and h >= 3:
        tft.fill_rect(x + 1, y, w - 2, 1, c)
        tft.fill_rect(x, y + 1, w, h - 2, c)
        tft.fill_rect(x + 1, y + h - 1, w - 2, 1, c)
    else:
        tft.fill_rect(x, y, w, h, c)


def _rrect_outline(tft, x, y, w, h, c, r=2):
    """1 px outlined rectangle with soft 1-bit chamfered corners."""
    if r >= 2 and w >= 6 and h >= 6:
        tft.fill_rect(x + 2, y, w - 4, 1, c)
        tft.fill_rect(x + 2, y + h - 1, w - 4, 1, c)
        tft.fill_rect(x, y + 2, 1, h - 4, c)
        tft.fill_rect(x + w - 1, y + 2, 1, h - 4, c)
        tft.fill_rect(x + 1, y + 1, 1, 1, c)
        tft.fill_rect(x + w - 2, y + 1, 1, 1, c)
        tft.fill_rect(x + 1, y + h - 2, 1, 1, c)
        tft.fill_rect(x + w - 2, y + h - 2, 1, 1, c)
    elif w >= 3 and h >= 3:
        tft.fill_rect(x + 1, y, w - 2, 1, c)
        tft.fill_rect(x + 1, y + h - 1, w - 2, 1, c)
        tft.fill_rect(x, y + 1, 1, h - 2, c)
        tft.fill_rect(x + w - 1, y + 1, 1, h - 2, c)
    else:
        tft.fill_rect(x, y, w, h, c)


def _info(entry):
    """Hops, RSSI and last-seen: shown when inspecting a row via its sheet."""
    hops = _u._hops(entry["hops"]) + " " if entry.get("hops") else ""
    age = _u._seen_age(entry)
    rs = entry.get("rssi")
    if rs is not None:
        long = hops + str(rs) + "dB " + age
        if len(long) <= INFO_COLS:
            return long
    return (hops + age)[:INFO_COLS]


def _reach_label(entry):
    """Quiet single-line reachability cue for NET / RNSH / RRC rows."""
    h = entry.get("hops")
    if h is None:
        return ""
    if h == 0:
        return "direct"
    return _u._hops(h)


def _node_items(ui):
    """Real entries on the current tab (skipping _NEW, which lives in the dock),
    along with whether any are pinned and any are unpinned."""
    ia, sa, keys, table, _, _ = cur(ui)
    real = []
    has_fav = False
    has_other = False
    for idx in range(len(keys)):
        k = keys[idx]
        if k == _u._NEW:
            continue
        e = table.get(k)
        fav = bool(e and e.get("fav") == True)
        if fav:
            has_fav = True
        else:
            has_other = True
        real.append((idx, k, fav))
    return real, has_fav, has_other


def _node_layout(ui, max_y=NODE_BOT):
    """Build visible layout items [(kind, y, h, data), ...] starting from the
    tab's scroll index (first real entry shown), fitting strictly within
    [NODE_Y, max_y]. kind is 'hdr' (data=label) or 'row' (data=(orig_idx, key, fav))."""
    ia, sa, keys, table, _, _ = cur(ui)
    msg = ui.node_tab == _u.TAB_MSG
    rh = MSG_ROW_H if msg else DIR_ROW_H
    real, has_fav, has_other = _node_items(ui)
    if not real:
        return [], 0
    scroll = getattr(ui, sa)
    # Find starting offset inside `real` whose orig_idx >= scroll.
    start = 0
    for i in range(len(real)):
        if real[i][0] >= scroll:
            start = i
            break
    else:
        start = len(real) - 1
    out = []
    y = NODE_Y
    shown_rows = 0
    prev_fav = None
    for i in range(start, len(real)):
        orig_idx, key, fav = real[i]
        if has_fav:
            if i == 0 and fav:
                if y + SEC_H + rh > max_y:
                    break
                out.append(("hdr", y, SEC_H, "PINNED"))
                y += SEC_H
                prev_fav = True
            elif not fav and (prev_fav is True or (i == start and has_fav)):
                gap = SEC_GAP if out else 0
                if y + gap + SEC_H + rh > max_y:
                    break
                y += gap
                out.append(("hdr", y, SEC_H, "RECENT" if msg else "NEARBY"))
                y += SEC_H
                prev_fav = False
        if y + rh > max_y:
            break
        out.append(("row", y, rh, (orig_idx, key, fav)))
        y += rh
        shown_rows += 1
        prev_fav = fav
    return out, len(real)


def _clamp(ui, max_y=NODE_BOT):
    """Keep selection on a real entry (skipping hidden _NEW when entries exist)
    and keep the selected row inside [NODE_Y, max_y]."""
    ia, sa, keys, table, _, _ = cur(ui)
    real, has_fav, has_other = _node_items(ui)
    if not real:
        setattr(ui, ia, 0)
        setattr(ui, sa, 0)
        return
    sel = getattr(ui, ia)
    first_idx = real[0][0]
    last_idx = real[-1][0]
    if sel < first_idx:
        sel = first_idx
        setattr(ui, ia, sel)
    elif sel > last_idx:
        sel = last_idx
        setattr(ui, ia, sel)
    sc = getattr(ui, sa)
    if sc < first_idx:
        sc = first_idx
    if sel < sc:
        sc = sel
    setattr(ui, sa, sc)
    # Advance scroll until `sel` is included in the visible layout.
    while True:
        items, _ = _node_layout(ui, max_y)
        vis_idxs = [d[0] for kind, _, _, d in items if kind == "row"]
        if not vis_idxs or sel in vis_idxs or sc >= sel:
            break
        nxt = sc + 1
        for orig_idx, _, _ in real:
            if orig_idx > sc:
                nxt = orig_idx
                break
        if nxt == sc:
            break
        sc = nxt
        setattr(ui, sa, sc)
    # Never leave trailing empty space at the bottom when earlier items can
    # also fit in [NODE_Y, max_y] without pushing `sel` off screen.
    while sc > first_idx:
        prev = first_idx
        for orig_idx, _, _ in real:
            if orig_idx < sc:
                prev = orig_idx
            else:
                break
        setattr(ui, sa, prev)
        items, _ = _node_layout(ui, max_y)
        vis_idxs = [d[0] for kind, _, _, d in items if kind == "row"]
        if last_idx in vis_idxs and sel in vis_idxs:
            sc = prev
        else:
            setattr(ui, sa, sc)
            break


def list_step(ui, delta):
    """Keyboard up/down on the Pro node list: moves across real entries only
    (skipping hidden _NEW) and clamps the variable-height window cleanly."""
    ia, sa, keys, table, _, _ = cur(ui)
    real, _, _ = _node_items(ui)
    if not real:
        return
    sel = getattr(ui, ia)
    pos = 0
    for i in range(len(real)):
        if real[i][0] == sel:
            pos = i
            break
        if real[i][0] > sel:
            pos = i
            break
    else:
        pos = len(real) - 1
    npos = max(0, min(len(real) - 1, pos + delta))
    setattr(ui, ia, real[npos][0])
    _clamp(ui)


def _draw_unread_pill(ui, n, y, sel):
    """Rounded unread pill right-aligned to RIGHT_X on MSG line 1."""
    s = str(min(n, 99))
    pw = len(s) * SW + 10
    px = RIGHT_X - pw
    fill = ui.BG_DARK if sel else ui.NEON_CYAN
    txt = ui.NEON_CYAN if sel else ui.BG_DARK
    _rrect_fill(ui.tft, px, y, pw, 14, fill, 2)
    _sd(ui, s, px + 5, y + 1, txt, fill)
    return px


def draw_rows(ui, max_y=NODE_BOT):
    """Concept 3 zero-border node list: quiet PINNED / RECENT (or NEARBY)
    headers, 44 px 2-line MSG rows, 34 px 1-line NET/RNSH/RRC rows, floating
    rounded selection cards, and zero row dividers or kebabs."""
    ia, sa, keys, table, _, _ = cur(ui)
    msg = ui.node_tab == _u.TAB_MSG
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    width = _u.SBAR_X
    sel_idx = getattr(ui, ia)
    ping = ui.ping_status if msg else None
    items, total_real = _node_layout(ui, max_y)

    # Empty tab: centred prompt pointing naturally to the + New dock pill.
    if total_real == 0:
        ui._pro_row_rects = []
        ek = ("E", ui.node_tab, max_y)
        if ui._cache[2] != ek:
            tft.fill_rect(0, NODE_Y, width, max_y - NODE_Y, paper)
            # Clear the air band below tabs too (in case Find left pixels)
            tft.fill_rect(0, NODE_TAB_Y + TAB_H, _u.SCREEN_W, NODE_Y - (NODE_TAB_Y + TAB_H), paper)
            L = _u._EMPTY[ui.node_tab]
            cy = NODE_Y + max(16, (max_y - NODE_Y - 56) // 2)
            tft.text(ui.font, ui._tb(L[0].center(_u.COLS)), 0, cy, ink, paper)
            tft.text(ui.font, ui._tb(L[1].center(_u.COLS)), 0, cy + 20, dim, paper)
            tft.text(ui.font, ui._tb(L[2].center(_u.COLS)), 0, cy + 36, dim, paper)
            ui._cache[2] = ek
            for ci in range(3, 10):
                ui._cache[ci] = "-"
            ui._pro_list_geom = None
        return

    # Track exact item geometry so cursor moves redraw ONLY the two touched
    # rows, while scroll / tab / section changes cleanly wipe the body once.
    geom = (ui.node_tab, max_y, tuple((kind, y, h) for kind, y, h, _ in items))
    geom_changed = getattr(ui, "_pro_list_geom", None) != geom
    if geom_changed:
        ui._pro_list_geom = geom
        tft.fill_rect(0, NODE_TAB_Y + TAB_H, _u.SCREEN_W, NODE_Y - (NODE_TAB_Y + TAB_H), paper)
        tft.fill_rect(0, NODE_Y, width, max_y - NODE_Y, paper)
        for ci in range(2, 10):
            ui._cache[ci] = ""

    rects = []
    for i, (kind, y, h, data) in enumerate(items):
        ci = 2 + i
        if kind == "hdr":
            ck = ("H", y, data)
            if ui._cache[ci] != ck:
                ui._cache[ci] = ck
                tft.fill_rect(0, y, width, h, paper)
                _sd(ui, data, PAD_X, y + 1, dim, paper)
            continue

        orig_idx, key, fav = data
        rects.append((y, h, orig_idx))
        sel = orig_idx == sel_idx
        e = table[key]
        if msg:
            name, pv, _ = ui._chat_cols(key)
            uc = ui.unread.get(key, 0)
            if sel and ping:
                pv = ping
            elif sel and ui._sheet == ui.node_tab:
                pv = key.hex()[:8] + "  " + _info(e)
            ck = ("M", y, sel, name, pv[:35], uc)
            if ui._cache[ci] == ck:
                continue
            ui._cache[ci] = ck
            tft.fill_rect(0, y, width, h, paper)
            if sel:
                _rrect_fill(tft, CARD_X, y + 2, CARD_W, h - 4, ui.SEL_BG, 2)
                fg, bg, sfg = paper, ui.SEL_BG, paper
            else:
                fg, bg, sfg = ink, paper, dim
            right_lim = RIGHT_X
            if uc:
                right_lim = _draw_unread_pill(ui, uc, y + 6, sel) - 8
            max_n = max(4, (right_lim - PAD_X) // _u.CHAR_W)
            dname = name[:max_n] if len(name) <= max_n else name[:max_n - 1] + "~"
            tft.text(ui.font, ui._tb(dname), PAD_X, y + 5, fg, bg)
            if pv:
                _sd(ui, pv[:35], PAD_X, y + 24, sfg, bg)
        else:
            name = _u._ascii(e.get("name") or "?")
            rtxt = key.hex()[:8] if (sel and ui._sheet == ui.node_tab) else _reach_label(e)
            ck = ("D", y, sel, name, rtxt)
            if ui._cache[ci] == ck:
                continue
            ui._cache[ci] = ck
            tft.fill_rect(0, y, width, h, paper)
            if sel:
                _rrect_fill(tft, CARD_X, y + 2, CARD_W, h - 4, ui.SEL_BG, 2)
                fg, bg, sfg = paper, ui.SEL_BG, paper
            else:
                fg, bg, sfg = ink, paper, dim
            right_lim = RIGHT_X
            if rtxt:
                rx = RIGHT_X - len(rtxt) * SW
                _sd(ui, rtxt, rx, y + 11, sfg, bg)
                right_lim = rx - 8
            max_n = max(4, (right_lim - PAD_X) // _u.CHAR_W)
            dname = name[:max_n] if len(name) <= max_n else name[:max_n - 1] + "~"
            tft.text(ui.font, ui._tb(dname), PAD_X, y + 9, fg, bg)

    for ci in range(2 + len(items), 10):
        ui._cache[ci] = "-"
    ui._pro_row_rects = rects


def _scrollbar(ui, max_y=NODE_BOT):
    """Quiet 2 px floating scroll thumb (no track) when list overflows."""
    ia, sa, keys, table, _, _ = cur(ui)
    items, total = _node_layout(ui, max_y)
    vis = sum(1 for k, _, _, _ in items if k == "row")
    first_pos = 0
    if vis:
        first_orig = [d[0] for k, _, _, d in items if k == "row"][0]
        real, _, _ = _node_items(ui)
        for i in range(len(real)):
            if real[i][0] == first_orig:
                first_pos = i
                break
    track = max(0, max_y - NODE_Y)
    ck = (total, vis, first_pos, max_y)
    if ui._cache[SBAR_SLOT] == ck:
        return
    ui._cache[SBAR_SLOT] = ck
    ui.tft.fill_rect(_u.SBAR_X, NODE_Y, _u.SCREEN_W - _u.SBAR_X, track, ui.BG_DARK)
    if total > vis and vis > 0 and track > 8:
        h = max(10, track * vis // total)
        top = NODE_Y + first_pos * (track - h) // max(1, total - vis)
        ui.tft.fill_rect(_u.SBAR_X, top, _u.SBAR_W, h, ui.DIM_CYAN)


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


_DOCK_NEW = ("+ New", "+ Find", "+ Host", "+ Hub")   # by TAB_*


def draw_tab_bar(ui):
    """Concept 3 borderless icon tabs: 4 centred 14x14 icons, soft rounded
    ink pill on the active tab, quiet unread dot on MSG when inactive, zero
    top/bottom borders and zero counts."""
    has_unread = any(ui.unread.values())
    ck = "C3T" + str(ui.node_tab) + ("U" if has_unread else "") + ("F" if ui._find else "")
    if ui._cache[1] == ck:
        return
    ui._cache[1] = ck
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    cw = _u.SCREEN_W // 4
    ty = TAB_Y if ui._find else NODE_TAB_Y
    tft.fill_rect(0, TAB_Y, _u.SCREEN_W, (TAB_H if ui._find else (NODE_TAB_Y - TAB_Y + TAB_H)), paper)
    for i in range(4):
        act = i == ui.node_tab
        cx = i * cw + cw // 2
        if act:
            _rrect_fill(tft, cx - 20, ty, 40, TAB_H, ui.SEL_BG, 2)
        ic = _u._TAB_ICONS[i]
        ui._bitmap(ic, cx - ic[0] // 2, ty + (TAB_H - ic[1]) // 2, paper if act else ink)
        if i == _u.TAB_MSG and not act and has_unread:
            _rrect_fill(tft, cx + 10, ty + 2, 4, 4, ink, 1)


def draw_toolbar(ui):
    """Concept 3 floating thumb dock: [+ New · N heard] left pill and [Menu]
    right pill, or the close strip while a bottom sheet is up."""
    sheet = ui._sheet is not None
    heard = len(ui._heard[ui.node_tab]) if not sheet else 0
    ck = "\x03sheet" if sheet else ("\x03dock" + str(ui.node_tab) + ":" + str(min(heard, 100)))
    if ui._cache[_u.FOOT_SLOT] == ck:
        return
    ui._cache[_u.FOOT_SLOT] = ck
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    ui._hint_zones = []
    if sheet:
        tft.fill_rect(0, TOOL_Y, _u.SCREEN_W, TOOL_H, paper)
        tft.fill_rect(0, TOOL_Y, _u.SCREEN_W, 1, ui.DIM_CYAN)
        ty = TOOL_Y + 1 + (TOOL_H - 1 - SH) // 2
        _sd(ui, "tap outside to close", 12, ty, ui.DIM_CYAN, paper)
        s = "(BKSP)close"
        x = RIGHT_X - len(s) * SW
        _sd(ui, s, x, ty, ink, paper)
        ui._hint_zones.append((ui.state, x, _u.SCREEN_W, b'\x08'))
        return
    tft.fill_rect(0, DOCK_Y, _u.SCREEN_W, _u.SCREEN_H - DOCK_Y, paper)
    # Left pill: + New · N heard (opens Lookup / Find)
    _rrect_outline(tft, DOCK_NEW_X, DOCK_PILL_Y, DOCK_NEW_W, DOCK_PILL_H, ink, 2)
    lbl = _DOCK_NEW[ui.node_tab]
    if heard > 0:
        sub = " \xfa " + ("99+" if heard >= 100 else str(heard)) + " heard"
        tw = len(lbl) * _u.CHAR_W + len(sub) * SW
        sx = DOCK_NEW_X + (DOCK_NEW_W - tw) // 2
        tft.text(ui.font, lbl, sx, DOCK_PILL_Y + 7, ink, paper)
        _sd(ui, sub, sx + len(lbl) * _u.CHAR_W, DOCK_PILL_Y + 9, ui.DIM_CYAN, paper)
    else:
        sx = DOCK_NEW_X + (DOCK_NEW_W - len(lbl) * _u.CHAR_W) // 2
        tft.text(ui.font, lbl, sx, DOCK_PILL_Y + 7, ink, paper)
    # Right pill: Menu (opens compact Announce / Setup sheet)
    _rrect_outline(tft, DOCK_MENU_X, DOCK_PILL_Y, DOCK_MENU_W, DOCK_PILL_H, ink, 2)
    mx = DOCK_MENU_X + (DOCK_MENU_W - 4 * SW) // 2
    _sd(ui, "Menu", mx, DOCK_PILL_Y + 9, ink, paper)
    ui._hint_zones.append((ui.state, 0, DOCK_MENU_X - 4, b'l'))
    ui._hint_zones.append((ui.state, DOCK_MENU_X - 4, _u.SCREEN_W, "menu"))


def draw_node_list(ui):
    if ui._find:
        ui._sheet = None
        if ui._tools_up:
            ui._tools_up = False
            ui._cache[_u.FOOT_SLOT] = ''
            ui._pro_list_geom = None
            ui.tft.fill_rect(0, TAB_Y, _u.SCREEN_W, _u.SCREEN_H - TAB_Y, ui.BG_DARK)
        draw_find(ui)
        return
    draw_tab_bar(ui)
    if ui._sheet not in (None, "menu") and (ui._sheet != ui.node_tab or ui._selected_key() in (None, _u._NEW)):
        sheet_close(ui)              # the tab changed or the list emptied under it
    ui._tools_up = True
    if ui._sheet is not None:
        y0, _ = sheet_rect(ui)
        _clamp(ui, y0)
        draw_rows(ui, y0)
        _scrollbar(ui, y0)
        draw_sheet(ui)
    else:
        _clamp(ui, NODE_BOT)
        draw_rows(ui, NODE_BOT)
        _scrollbar(ui, NODE_BOT)
    draw_toolbar(ui)


def draw_navbar(ui):
    """Battery left, the clock right with WiFi, LoRa and the announce flash
    packed leftwards from it, sending / RX / FAIL centred. Ink only. The
    battery and the middle keep separate caches so a voltage change does not
    repaint the middle on e-ink."""
    tft = ui.tft
    W = _u.SCREEN_W
    NAV_H = _u.NAV_H
    bat, bl, clock, status, fan, ant, text, ann = ui._nav_state()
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
    mid_key = ("W" if fan is _u._WIFI else "B" if fan else "") + ("A" if ant else "") + t + "|" + mid + "|" + clock + (">" if ann else "")
    if ui._cache[0] == '':
        ui._nav_bat_cache = ''
        ui._nav_mid_cache = ''
        tft.fill_rect(0, 0, W, NAV_H, hb)
    left_end = 4 * _u.CHAR_W + 5 * SW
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
        if ann and not status:
            _sd(ui, ">>>", ax - 10 - 3 * SW, ny, ink, hb)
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
    if ui._sheet == "menu":
        return (("Announce", "A", b'a', _u._ANTENNA),
                ("Setup", "S", b's', _GEAR))
    items = [(_OPEN[ui.node_tab], "Enter", None, _u._TAB_ICONS[ui.node_tab]),
             ("Pin / Unpin", "F", b'f', _FAV)]
    if ui.node_tab == _u.TAB_MSG:
        items.append(("Ping", "P", b'p', _PING))
    items.append(("Delete", "D", b'd', _TRASH))
    return tuple(items)


def sheet_rect(ui):
    """(top y, item count): the sheet sits cleanly above the close strip."""
    n = len(sheet_items(ui))
    return TOOL_Y - n * ROW_H, n


def menu_open(ui):
    """Open the compact bottom Menu sheet (Announce / Setup)."""
    if ui.state != _u.STATE_NODES or ui._find:
        return False
    ui._sheet = "menu"
    ui._sheet_scroll = getattr(ui, cur(ui)[1])
    ui._pro_list_geom = None
    ui._cache[SHEET_SLOT] = ''
    ui._cache[_u.FOOT_SLOT] = ''
    ui._cache[SBAR_SLOT] = ''
    ui.dirty = True
    return True


def sheet_open(ui):
    ia, sa, keys, table, show_unread, empty = cur(ui)
    if ui.state != _u.STATE_NODES or ui._find or not keys:
        return False
    sel = getattr(ui, ia)
    if not (0 <= sel < len(keys)) or keys[sel] == _u._NEW:
        return False
    ui._sheet = ui.node_tab
    ui._sheet_scroll = getattr(ui, sa)
    y0, _ = sheet_rect(ui)
    _clamp(ui, y0)
    ui._pro_list_geom = None
    ui._cache[SHEET_SLOT] = ''
    ui._cache[_u.FOOT_SLOT] = ''
    ui._cache[SBAR_SLOT] = ''
    ui.dirty = True
    return True


def sheet_close(ui):
    if ui._sheet is None:
        return False
    tab = ui._sheet
    ui._sheet = None
    if tab == ui.node_tab:
        setattr(ui, cur(ui)[1], ui._sheet_scroll)
    ui._pro_list_geom = None
    for i in range(2, 10):
        ui._cache[i] = ''
    ui._cache[SHEET_SLOT] = ''
    ui._cache[_u.FOOT_SLOT] = ''
    ui._cache[SBAR_SLOT] = ''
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
    """A key while a sheet is up: it always closes. Backspace / Esc are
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
    tft.fill_rect(0, y0, _u.SCREEN_W, n * ROW_H, paper)
    tft.fill_rect(0, y0, _u.SCREEN_W, 2, ink)
    for i in range(n):
        label, klabel, key, icon = items[i]
        y = y0 + i * ROW_H
        ui._bitmap(icon, 16, y + (ROW_H - icon[1]) // 2, ink)
        tft.text(ui.font, label, 38, y + 8, ink, paper)
        _sd(ui, klabel, RIGHT_X - len(klabel) * SW, y + 10, ui.DIM_CYAN, paper)


# --- chat (Concept 3 — Calm Pocket-Reader Chat) ----------------------------------
# Zero vertical side rails, zero repeated sender names, centered quiet time on
# new blocks, open-paper Peer text + 26 px outlined media pills on the left,
# solid-ink rounded Me bubbles + 26 px solid-ink media pills on the right, and
# a single quiet delivery status beneath the final outgoing message of a turn.
#
# Each item in chat_lines(ui) is a real message item (never a dead header row):
#   (kind, mine, content, mid, flags, cap, status, time_hdr)

K_TEXT = 0
K_IMG = 1
K_VOICE = 2
F_IMG = 2
F_VOICE = 4
F_TURN = 8          # speaker switched from previous item (12 px turn air)
CHAT_HDR_Y = 20
CHAT_HDR_H = 24     # y 20..43, single inset hairline at y 43
CHAT_Y = 46
CHAT_BOT = 279
CHAT_H = 234        # y 46..279
CHAT_INPUT_Y = 280
CHAT_PAD_X = 12
CHAT_RIGHT_X = 228
CHAT_BURST_GAP = 5  # px between consecutive items from same sender
CHAT_TURN_GAP = 12  # px between speaker turns
CHAT_TIME_H = 18    # centered 6x12 time + 6 px paper below
CHAT_STATUS_H = 14  # 2 px air + 12 px 6x12 status below outgoing turn
CHAT_PILL_H = 26
CHAT_EXP_H = 14
PEER_COLS = 24      # 192 px on open paper (x 12..203)
ME_COLS = 20        # 160 px text + 20 px bubble pad = 180 px (x 48..227)
BLOCK_GAP = 600     # seconds of silence that open a new time block

_STATUS_TXT = {1: "Sending...", 2: "Delivered", 3: "Failed", 4: "Relayed", 5: "Sent"}

# Minimal 1-bit glyphs for single-row 26 px media pills and composer send arrow
_PIC10 = _u._icon((
    "##########", "#........#", "#.##.....#", "#.##..#..#", "#....###.#",
    "#..#.####.", "#.#######.", "#.#######.", "#........#", "##########"))
_PLAY7 = _u._icon((
    "##.....", "####...", "######.", "#######", "######.", "####...", "##....."))
_STOP8 = _u._icon((
    "########", "########", "########", "########", "########", "########", "########", "########"))
_UP_ARROW = _u._icon((
    "....##....", "...####...", "..######..", ".########.", "####..####",
    "...####...", "...####...", "...####...", "...####...", "...####..."))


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


def _fmt_dur(cap):
    """Format '[voice 5s]' -> '0:05', '[voice 75s]' -> '1:15', or pass through."""
    c = (cap or "").strip()
    if not c:
        return "Voice"
    tok = c.split(" ")[0]
    if ":" in tok:
        return tok[:8]
    if tok.endswith("s") and tok[:-1].isdigit():
        sec = int(tok[:-1])
        return "%d:%02d" % (sec // 60, sec % 60)
    return tok[:8]


def _fmt_size(cap):
    """Compact size token for Photo pill: '14k jpg' -> '14k'."""
    c = (cap or "").strip()
    if not c:
        return ""
    return c.split(" ")[0][:6]


def chat_lines(ui):
    """Build Concept 3 variable-height chat items for the open DM thread."""
    msgs = ui.chat_history.get(ui.selected_peer, [])
    items = []
    prev_mine = None
    prev_ts = None
    for m in msgs:
        mine = bool(m[0])
        ts = m[2]
        st = m[3] if (mine and m[3] in _STATUS_TXT) else 0
        mid = m[6]
        text, caps = _markers(m[1]) if (m[4] or m[5]) else (m[1], {})
        need_time = (prev_ts is None) or (ts - prev_ts > BLOCK_GAP)
        tm = _u._fmt_time(ts) if need_time else ""
        turn = (prev_mine is not None) and (mine != prev_mine)

        # If a new message continues the same outgoing block, move the quiet
        # delivery status off the earlier non-failed item onto the newest one.
        if mine and not turn and not need_time and items:
            last = items[-1]
            if last[1] and last[6] and last[6] != 3:
                items[-1] = (last[0], last[1], last[2], last[3], last[4], last[5], 0, last[7])

        first_of_msg = True
        start_idx = len(items)
        if m[4]:
            fl = F_IMG | (F_TURN if (first_of_msg and turn) else 0)
            items.append((K_IMG, mine, (), mid, fl, _fmt_size(caps.get("image", "")), 0, tm if first_of_msg else ""))
            first_of_msg = False
        if m[5]:
            fl = F_VOICE | (F_TURN if (first_of_msg and turn) else 0)
            items.append((K_VOICE, mine, (), mid, fl, _fmt_dur(caps.get("voice", "")), 0, tm if first_of_msg else ""))
            first_of_msg = False
        if text:
            w = ME_COLS if mine else PEER_COLS
            wlines = []
            for para in text.replace("\r", "").split("\n"):
                wlines.extend(ui._wrap_text(para, w))
            # Split very long essays into 6-line chunks so every part fits inside CHAT_H.
            for k in range(0, len(wlines), 6):
                chunk = tuple(wlines[k:k + 6])
                fl = F_TURN if (first_of_msg and turn) else 0
                items.append((K_TEXT, mine, chunk, mid, fl, "", 0, tm if first_of_msg else ""))
                first_of_msg = False
        if st and len(items) > start_idx:
            r = items[-1]
            items[-1] = (r[0], r[1], r[2], r[3], r[4], r[5], st, r[7])
        prev_mine = mine
        prev_ts = ts
    return items


def _item_expired(ui, item):
    if len(item) < 8:
        return False
    kind = item[0]
    if kind == K_IMG:
        return not ui._has_image(ui.selected_peer, item[3])
    if kind == K_VOICE:
        return not ui._has_audio(ui.selected_peer, item[3])
    return False


def _item_core_h(item, expired):
    if len(item) < 8:
        return _u.CHAR_H
    kind = item[0]
    if kind == K_TEXT:
        n = max(1, len(item[2]))
        base = 16 + (n - 1) * 18
        return (base + 10) if item[1] else base
    return CHAT_EXP_H if expired else CHAT_PILL_H


def _item_total_h(ui, item):
    if len(item) < 8:
        return _u.CHAR_H
    exp = _item_expired(ui, item)
    h = _item_core_h(item, exp)
    if item[7]:
        h += CHAT_TIME_H
    if item[6]:
        h += CHAT_STATUS_H
    return h


def _item_gap(item, is_top):
    if is_top or len(item) < 8:
        return 0
    if item[7] or (item[4] & F_TURN):
        return CHAT_TURN_GAP
    return CHAT_BURST_GAP


def _fit_up(ui, items, end):
    """First item index of the window ending before `end` inside CHAT_H."""
    h = 0
    s = end
    while s > 0:
        cand = items[s - 1]
        ih = _item_total_h(ui, cand)
        gap_below = _item_gap(items[s], False) if s < end else 0
        if h + ih + gap_below > CHAT_H:
            if s == end:
                s -= 1       # always keep at least one item visible
            break
        h += ih + gap_below
        s -= 1
    return s


def chat_max_scroll(ui):
    """How far up the thread scrolls: until its oldest item is at the top."""
    items = ui._build_chat_lines()
    h = 0
    n = 0
    for k in range(len(items)):
        cost = _item_total_h(ui, items[k]) + _item_gap(items[k], k == 0)
        if h + cost > CHAT_H:
            if n == 0:
                n = 1
            break
        h += cost
        n = k + 1
    return max(0, len(items) - n)


def _draw_focus_frame(tft, x, y, w, h, ink):
    """Clean 2 px outer focus frame for keyboard cursor on both paper & ink items."""
    fx = max(1, x - 3)
    fy = max(CHAT_Y, y - 3)
    fw = min(_u.SBAR_X - fx, w + 6)
    fh = min(CHAT_BOT - fy, h + 6)
    _rrect_outline(tft, fx, fy, fw, fh, ink, 2)
    _rrect_outline(tft, fx + 1, fy + 1, fw - 2, fh - 2, ink, 2)


def _draw_chat_item(ui, item, y, hl, expired, playing):
    """Draw one Concept 3 chat item at top `y`. Returns (core_y, core_h) for touch."""
    kind, mine, content, mid, flags, cap, status, tm = item
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    CW = _u.CHAR_W

    cy = y
    if tm:
        tx = (_u.SCREEN_W - len(tm) * SW) // 2
        _sd(ui, tm, tx, cy, dim, paper)
        cy += CHAT_TIME_H

    core_h = _item_core_h(item, expired)
    if kind == K_TEXT:
        if mine:
            max_len = max((len(l) for l in content), default=1)
            bw = min(CHAT_RIGHT_X - 40, max_len * CW + 20)
            bx = CHAT_RIGHT_X - bw
            _rrect_fill(tft, bx, cy, bw, core_h, ink, 2)
            for li, ln in enumerate(content):
                tft.text(ui.font, ui._tb(ln), bx + 10, cy + 5 + li * 18, paper, ink)
            if hl:
                _draw_focus_frame(tft, bx, cy, bw, core_h, ink)
        else:
            max_len = max((len(l) for l in content), default=1)
            bw = max_len * CW
            bx = CHAT_PAD_X
            for li, ln in enumerate(content):
                tft.text(ui.font, ui._tb(ln), bx, cy + li * 18, ui.BODY_FG, paper)
            if hl:
                _draw_focus_frame(tft, bx - 2, cy, bw + 4, core_h, ink)
    elif expired:
        lbl = "Photo expired" if kind == K_IMG else "Voice expired"
        tw = len(lbl) * SW
        bx = (CHAT_RIGHT_X - tw) if mine else CHAT_PAD_X
        _sd(ui, lbl, bx, cy + 1, dim, paper)
        # Strikethrough over "Photo" / "Voice" (5 chars = 30 px)
        tft.fill_rect(bx, cy + 6, 30, 1, dim)
        if hl:
            _draw_focus_frame(tft, bx - 2, cy, tw + 4, core_h, ink)
    elif kind == K_IMG:
        # Single-row 26 px rounded pill: [pic10] Photo [14k]
        size_w = (len(cap) * SW + 6) if cap else 0
        pw = max(84, 26 + 5 * CW + size_w + 10)
        bx = (CHAT_RIGHT_X - pw) if mine else CHAT_PAD_X
        if mine:
            _rrect_fill(tft, bx, cy, pw, core_h, ink, 2)
            fg, bg = paper, ink
        else:
            _rrect_outline(tft, bx, cy, pw, core_h, ink, 2)
            fg, bg = ink, paper
        ui._bitmap(_PIC10, bx + 10, cy + 8, fg)
        tft.text(ui.font, "Photo", bx + 26, cy + 5, fg, bg)
        if cap:
            _sd(ui, cap, bx + 26 + 5 * CW + 6, cy + 7, fg, bg)
        if hl:
            _draw_focus_frame(tft, bx, cy, pw, core_h, ink)
    else:
        # Voice single-row 26 px rounded pill: [play7] 0:05  (or [stop8] Playing)
        vtxt = "Playing" if playing else (cap or "Voice")
        pw = max(84, 34 + len(vtxt) * CW + 12)
        bx = (CHAT_RIGHT_X - pw) if mine else CHAT_PAD_X
        solid = mine or playing
        if solid:
            _rrect_fill(tft, bx, cy, pw, core_h, ink, 2)
            if mine and playing:
                # Clear visual distinction when an outgoing voice note plays
                _rrect_outline(tft, bx + 2, cy + 2, pw - 4, core_h - 4, paper, 1)
            fg, bg = paper, ink
        else:
            _rrect_outline(tft, bx, cy, pw, core_h, ink, 2)
            fg, bg = ink, paper
        if playing:
            ui._bitmap(_STOP8, bx + 12, cy + 9, fg)
        else:
            ui._bitmap(_PLAY7, bx + 12, cy + 9, fg)
        tft.text(ui.font, ui._tb(vtxt), bx + 27, cy + 5, fg, bg)
        if hl:
            _draw_focus_frame(tft, bx, cy, pw, core_h, ink)

    if status and status in _STATUS_TXT:
        stxt = _STATUS_TXT[status]
        _sd(ui, stxt, CHAT_RIGHT_X - 2 - len(stxt) * SW, cy + core_h + 2, dim, paper)

    return cy, core_h


def draw_chat(ui):
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    peer = ui.peers.get(ui.selected_peer)
    pname = _u._ascii(peer.get("name") or "?")[:17] if peer else "?"
    phash = ui.selected_peer.hex()[:8]
    ck = "C3C" + pname + phash
    if ui._cache[1] != ck:
        ui._cache[1] = ck
        tft.fill_rect(0, CHAT_HDR_Y, W, CHAT_HDR_H, paper)
        tft.text(ui.font, ui._tb("< " + pname), CHAT_PAD_X, CHAT_HDR_Y + 4, ink, paper)
        _sd(ui, phash, CHAT_RIGHT_X - len(phash) * SW, CHAT_HDR_Y + 6, ui.DIM_CYAN, paper)
        # Single quiet inset hairline (no top border!)
        tft.fill_rect(CHAT_PAD_X, CHAT_HDR_Y + CHAT_HDR_H - 1, CHAT_RIGHT_X - CHAT_PAD_X, 1, ink)
        # Clear breathing strip above body
        tft.fill_rect(0, CHAT_HDR_Y + CHAT_HDR_H, W, CHAT_Y - (CHAT_HDR_Y + CHAT_HDR_H), paper)
        ui._pro_chat_geom = None

    items = ui._build_chat_lines()
    total = len(items)
    max_scroll = chat_max_scroll(ui)
    if ui.chat_scroll > max_scroll:
        ui.chat_scroll = max_scroll
    view_end = max(0, total - ui.chat_scroll)
    visible = items[_fit_up(ui, items, view_end):view_end]
    ui._chat_nvis = len(visible) or 1
    if ui.chat_cursor >= len(visible):
        ui.chat_cursor = len(visible) - 1

    # Pre-calculate exact (y, total_h, expired, playing) for every visible item.
    layout = []
    y = CHAT_Y
    for i, it in enumerate(visible):
        gap = _item_gap(it, i == 0)
        y += gap
        exp = _item_expired(ui, it)
        play = (it[0] == K_VOICE and not exp and bool(ui._audio_status and ui._playing_mid == (ui.selected_peer, it[3])))
        th = _item_total_h(ui, it)
        layout.append((y, th, exp, play))
        y += th

    geom = (ui.selected_peer, tuple((ly, lh) for ly, lh, _, _ in layout))
    if getattr(ui, "_pro_chat_geom", None) != geom:
        ui._pro_chat_geom = geom
        tft.fill_rect(0, CHAT_Y, _u.SBAR_X, CHAT_H, paper)
        for ci in range(2, 18):
            ui._cache[ci] = ""

    vimg = {}
    vaud = {}
    vmsg = {}
    ys = []
    for i, it in enumerate(visible):
        ly, lh, exp, play = layout[i]
        vmsg[i] = it[3]
        if it[0] == K_IMG:
            vimg[i] = it[3]
        elif it[0] == K_VOICE:
            vaud[i] = it[3]
        hl = (i == ui.chat_cursor)
        core_y = ly + (CHAT_TIME_H if it[7] else 0)
        core_h = _item_core_h(it, exp)
        ys.append((core_y, core_h))

        ci = 2 + i
        if ci < 18:
            ck = (it[0], it[1], it[2], it[3], it[5], it[6], it[7], hl, exp, play, ly)
            if ui._cache[ci] == ck:
                continue
            ui._cache[ci] = ck
        # Clear item band (plus 3 px halo for focus frame cleanup) without touching neighbours
        clr_y = max(CHAT_Y, ly - 3)
        clr_h = min(CHAT_BOT, ly + lh + 3) - clr_y
        tft.fill_rect(0, clr_y, _u.SBAR_X, clr_h, paper)
        _draw_chat_item(ui, it, ly, hl, exp, play)

    for ci in range(2 + len(visible), 18):
        ui._cache[ci] = "-"

    ui._chat_ys = ys
    ui._visible_image_lines = vimg
    ui._visible_audio_lines = vaud
    ui._visible_msg_lines = vmsg

    # Quiet floating 2 px scroll thumb
    nvis = len(visible)
    if total > nvis and nvis > 0:
        bar_h = max(10, CHAT_H * nvis // total)
        bar_y = CHAT_Y + (max_scroll - ui.chat_scroll) * (CHAT_H - bar_h) // max(1, max_scroll)
        sk = (bar_y, bar_h)
    else:
        sk = None
    if ui._cache[_u.FOOT_SLOT] != sk:
        ui._cache[_u.FOOT_SLOT] = sk
        tft.fill_rect(_u.SBAR_X, CHAT_Y, W - _u.SBAR_X, CHAT_H, paper)
        if sk is not None:
            tft.fill_rect(_u.SBAR_X, sk[0], _u.SBAR_W, sk[1], ui.DIM_CYAN)


def draw_chat_input(ui):
    """Concept 3 floating composer at y 280..319: optional [Mic] pill + rounded
    [Message] pill (with inverted [^] send pill when typing).

    Fast-paths incremental typing: when chrome (mic/empty/on_img) is unchanged
    and the user is typing/backspacing, only the 16 px text interior is cleared
    and redrawn (2 calls instead of ~45, minimal dirty rect for e-ink)."""
    inp = ui.cmd_buf.decode()
    has_mic = ui.on_record_start is not None
    on_img = (not inp) and ui.chat_cursor >= 0 and ui.chat_cursor in ui._visible_image_lines
    prev = ui._cache[_u.INPUT_SLOT]
    ck = ("CI", inp, has_mic, on_img)
    if prev == ck:
        return
    ui._cache[_u.INPUT_SLOT] = ck

    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    py = 284
    ph = 30
    ix, iw = (48, 180) if has_mic else (12, 216)

    # Incremental typing fast path: chrome already painted in active-draft mode
    if (inp and isinstance(prev, tuple) and len(prev) == 4 and prev[0] == "CI"
            and bool(prev[1]) and prev[2] == has_mic):
        sx = ix + iw - 28
        tx = ix + 10
        tw = sx - tx - 2
        tft.fill_rect(tx, py + 7, tw, _u.CHAR_H, paper)
        max_cols = (tw - 2) // _u.CHAR_W
        vis = inp[-max_cols:] if len(inp) > max_cols else inp
        tft.text(ui.font, ui._tb(vis), tx, py + 7, ink, paper)
        return

    tft.fill_rect(0, CHAT_INPUT_Y, W, _u.SCREEN_H - CHAT_INPUT_Y, paper)
    ui._hint_zones = []

    if has_mic:
        _rrect_outline(tft, 12, py, 30, ph, ink, 2)
        ui._bitmap(_u._MIC, 12 + (30 - _u._MIC[0]) // 2, py + (ph - _u._MIC[1]) // 2, ink)
        if not inp:
            ui._hint_zones.append((ui.state, 0, 45, b'0'))

    _rrect_outline(tft, ix, py, iw, ph, ink, 2)
    if inp:
        # Solid-ink rounded send pill inside right end of input pill
        sx = ix + iw - 28
        _rrect_fill(tft, sx, py + 2, 26, ph - 4, ink, 2)
        ui._bitmap(_UP_ARROW, sx + 8, py + 10, paper)
        ui._hint_zones.append((ui.state, sx - 4, W, "send"))
        max_cols = (sx - (ix + 10) - 4) // _u.CHAR_W
        vis = inp[-max_cols:] if len(inp) > max_cols else inp
        tft.text(ui.font, ui._tb(vis), ix + 10, py + 7, ink, paper)
    else:
        _sd(ui, "Message", ix + 10, py + 9, ui.DIM_CYAN, paper)
        if on_img:
            hint = "(ENT)view"
            hx = ix + iw - 8 - len(hint) * SW
            _sd(ui, hint, hx, py + 9, ink, paper)
            ui._hint_zones.append((ui.state, hx - 4, W, "click"))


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


# --- Setup main page (Concept 3 — 3-Pill Category Setup: Radio | Device | ID) --
# Categories derive directly from ui._settings_idx so keyboard Up/Down still
# walks every setting in SETUP_IDX order seamlessly, while tapping the 3 rounded
# pills jumps straight to Radio (5 items, zero scroll), Device (7-8 items), or
# ID (3 items + QR hint, zero scroll).

SETUP_IDX = (0, 1, 3, 10, 9, 4, 5, _u._SET_HAPTICS, 6, 7, 8, 11, 2, 12, 14)
_SETUP_IDX_SD = (0, 1, 3, 10, 9, 4, 5, _u._SET_HAPTICS, 6, 7, 8, 11, _u._SET_SD_CHATS, 2, 12, 14)
SETUP_ROWS = 7
SETUP_CAT_Y = 44
SETUP_CAT_H = 22
SETUP_BODY_Y = 74
SETUP_BODY_BOT = 282
SETUP_BACK_Y = 286
_SETUP_CATS = (("Radio", 12, 66), ("Device", 84, 74), ("ID", 164, 64))


def setup_idx(ui):
    return _SETUP_IDX_SD if getattr(ui, "_sd_present", False) else SETUP_IDX


def setup_row(ui):
    """The shown row of ui._settings_idx (an idx with no row of its own
    counts as the row before it)."""
    idxs = setup_idx(ui)
    idx = ui._settings_idx
    if idx in idxs:
        return idxs.index(idx)
    r = 0
    for k in range(len(idxs)):
        if idxs[k] <= idx:
            r = k
    return r


def setup_cat_bounds(ui):
    """Inclusive-exclusive (start, end) slice in setup_idx(ui) for each of the
    3 categories: Radio (0..5), Device (5..n-3), ID (n-3..n)."""
    n = len(setup_idx(ui))
    return ((0, 5), (5, n - 3), (n - 3, n))


def setup_cat(ui):
    """Active category index (0=Radio, 1=Device, 2=ID) from current selection."""
    r = setup_row(ui)
    bounds = setup_cat_bounds(ui)
    for c in range(3):
        if bounds[c][0] <= r < bounds[c][1]:
            return c
    return 0


def setup_select_cat(ui, cat):
    """Jump to the first item of category `cat` (0=Radio, 1=Device, 2=ID)."""
    bounds = setup_cat_bounds(ui)
    if not (0 <= cat < 3):
        return False
    idxs = setup_idx(ui)
    ui._settings_idx = idxs[bounds[cat][0]]
    ui._settings_scroll = 0
    ui._setup_armed = -1
    ui._pro_setup_geom = None
    ui.dirty = True
    return True


def setup_step(ui, d):
    idxs = setup_idx(ui)
    r = setup_row(ui)
    if 0 <= r + d < len(idxs):
        r += d
    ui._settings_idx = idxs[r]


def setup_items(ui):
    """(label, value, opens a sub-page, value in the small font), in
    setup_idx(ui) order. The values are ui._draw_settings_main's."""
    wifi = ui._wifi_value(ip=False, width=27)
    v = ui._volume
    c = ui._lora_cfg
    head = (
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
    )
    sd = (("Save chats to SD", "ON" if ui._save_chats_sd else "OFF", False, False),) if getattr(ui, "_sd_present", False) else ()
    tail = (
        ("Name", ui.node_name, True, False),
        ("Addr", ui.my_address or "?", bool(ui.my_lxma_uri), True),
        ("Id", ui.my_identity_hash or "?", False, True),
    )
    return head + sd + tail


def settings_page(ui):
    """Called before any Setup page draws. The sub-pages keep ui.py's layout,
    whose first row starts at y 26: when one replaces the main page, clear
    what this layout's header band left above that."""
    if ui._setup_up and ui._settings_page != _u._SET_MAIN:
        ui._setup_up = False
        ui._pro_setup_geom = None
        ui.tft.fill_rect(0, TAB_Y, _u.SCREEN_W, _u.BODY_Y - TAB_Y, ui.BG_DARK)


def sub_header(ui, text):
    """A Setup sub-page's title row in Concept 3 style: borderless top,
    '< title' at x=12, single inset hairline at y=43."""
    ck = "H3" + text
    if ui._cache[1] == ck:
        return False
    ui._cache[1] = ck
    tft = ui.tft
    W = _u.SCREEN_W
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    tft.fill_rect(0, CHAT_HDR_Y, W, CHAT_HDR_H, paper)
    s = text if text.startswith("<") else "< " + text
    if len(s) <= 27:
        tft.text(ui.font, ui._tb(s), PAD_X, CHAT_HDR_Y + 4, ink, paper)
    else:
        _sd(ui, s[:36], PAD_X, CHAT_HDR_Y + 6, ink, paper)
    tft.fill_rect(PAD_X, CHAT_HDR_Y + CHAT_HDR_H - 1, RIGHT_X - PAD_X, 1, ink)
    return True


def _draw_toggle_pill(ui, txt, rx, y, sel):
    """Crisp 1-bit rounded toggle pill: solid ink for ON/AUTO, outlined for OFF/manual."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    on = txt in ("ON", "AUTO")
    pw = len(txt) * SW + 12
    px = rx - pw
    if on:
        fill = paper if sel else ink
        fg = ink if sel else paper
        _rrect_fill(tft, px, y, pw, 16, fill, 2)
        _sd(ui, txt, px + 6, y + 2, fg, fill)
    else:
        fg = paper if sel else ink
        bg = ui.SEL_BG if sel else paper
        _rrect_outline(tft, px, y, pw, 16, fg, 2)
        _sd(ui, txt, px + 6, y + 2, fg, bg)
    return px


def _draw_vol_bar(ui, vol, rx, y, sel):
    """Minimal 10-step visual volume bar + digit right-aligned to rx."""
    tft = ui.tft
    fg = ui.BG_DARK if sel else ui.NEON_CYAN
    bg = ui.SEL_BG if sel else ui.BG_DARK
    ds = str(vol)
    dx = rx - len(ds) * SW
    _sd(ui, ds, dx, y + 1, fg, bg)
    bx = dx - 6 - 56
    _rrect_outline(tft, bx, y + 3, 56, 8, fg, 1)
    fw = 52 * vol // 10
    if fw > 0:
        tft.fill_rect(bx + 2, y + 5, fw, 4, fg)
    return bx


def _setup_is_long(label, value, small):
    if small or label in ("Backbone", "LoRa cfg"):
        return True
    if label == "WiFi" and len(value) > 12:
        return True
    if label == "LoRa" and len(value) > 10:
        return True
    return False


def _setup_row_h(cat, item):
    label, value, sub, small = item
    if cat == 1:
        return 29
    return 44 if _setup_is_long(label, value, small) else 36


def setup_row_rects(ui):
    """Compute (vis_rows, rects, cat, sc, n) for the active Setup category."""
    cat = setup_cat(ui)
    items = setup_items(ui)
    idxs = setup_idx(ui)
    c0, c1 = setup_cat_bounds(ui)[cat]
    cat_items = items[c0:c1]
    cat_idxs = idxs[c0:c1]
    n = len(cat_items)
    sel_local = setup_row(ui) - c0
    sc = getattr(ui, "_setup_cat_scroll", 0)
    if sc < 0 or sc >= n:
        sc = 0
    if sel_local < sc:
        sc = sel_local
    while sc < sel_local:
        y_chk = SETUP_BODY_Y
        fit = 0
        for k in range(sc, n):
            rh = _setup_row_h(cat, cat_items[k])
            if y_chk + rh > SETUP_BODY_BOT:
                break
            y_chk += rh
            fit += 1
        if sel_local < sc + fit:
            break
        sc += 1
    while sc > 0:
        y_chk = SETUP_BODY_Y
        fit = 0
        for k in range(sc - 1, n):
            rh = _setup_row_h(cat, cat_items[k])
            if y_chk + rh > SETUP_BODY_BOT:
                break
            y_chk += rh
            fit += 1
        if sc - 1 + fit >= n:
            sc -= 1
        else:
            break
    vis = []
    rects = []
    y = SETUP_BODY_Y
    for k in range(sc, n):
        rh = _setup_row_h(cat, cat_items[k])
        if y + rh > SETUP_BODY_BOT:
            break
        vis.append((k, y, rh))
        rects.append((y, rh, cat_idxs[k]))
        y += rh
    return vis, rects, cat, sc, n, c0, sel_local, cat_items, cat_idxs


def draw_setup(ui):
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    W = _u.SCREEN_W
    vis, rects, cat, sc, n, c0, sel_local, cat_items, cat_idxs = setup_row_rects(ui)
    ui._setup_cat_scroll = sc
    ui._settings_scroll = c0 + sc

    # Header + 3 category pills (cached in slot 1)
    hck = "S3:" + str(cat)
    if ui._cache[1] != hck:
        ui._cache[1] = hck
        tft.fill_rect(0, TAB_Y, W, SETUP_BODY_Y - TAB_Y, paper)
        tft.text(ui.font, "< Setup", PAD_X, TAB_Y + 3, ink, paper)
        for ci_cat, (clbl, px, pw) in enumerate(_SETUP_CATS):
            act = ci_cat == cat
            if act:
                _rrect_fill(tft, px, SETUP_CAT_Y, pw, SETUP_CAT_H, ui.SEL_BG, 2)
                fg, bg = paper, ui.SEL_BG
            else:
                _rrect_outline(tft, px, SETUP_CAT_Y, pw, SETUP_CAT_H, ink, 2)
                fg, bg = ink, paper
            tx = px + (pw - len(clbl) * SW) // 2
            _sd(ui, clbl, tx, SETUP_CAT_Y + 5, fg, bg)
        ui._pro_setup_geom = None
        ui._cache[SBAR_SLOT] = ''
    ui._setup_up = True

    qr_hint = (cat == 2 and bool(ui.my_lxma_uri))
    geom = (cat, sc, qr_hint, tuple((ly, rh) for _, ly, rh in vis))
    if getattr(ui, "_pro_setup_geom", None) != geom:
        ui._pro_setup_geom = geom
        tft.fill_rect(0, SETUP_BODY_Y, _u.SBAR_X, SETUP_BODY_BOT - SETUP_BODY_Y, paper)
        for slot in range(2, 10):
            ui._cache[slot] = ''
        if qr_hint:
            _rrect_outline(tft, PAD_X, 224, RIGHT_X - PAD_X, 30, ink, 2)
            s = "Tap Addr to show QR"
            _sd(ui, s, PAD_X + (RIGHT_X - PAD_X - len(s) * SW) // 2, 233, dim, paper)

    for i, (k, ly, rh) in enumerate(vis):
        label, value, sub, small = cat_items[k]
        sidx = cat_idxs[k]
        on = (k == sel_local)
        ck = ("SR", cat, ly, on, label, value, sub, small, ui._volume if label == "Volume" else -1)
        if ui._cache[2 + i] == ck:
            continue
        ui._cache[2 + i] = ck
        tft.fill_rect(0, ly, _u.SBAR_X, rh, paper)
        if on:
            _rrect_fill(tft, CARD_X, ly + 1, CARD_W, rh - 2, ui.SEL_BG, 2)
            fg, bg, sfg = paper, ui.SEL_BG, paper
        else:
            fg, bg, sfg = ink, paper, dim

        if _setup_is_long(label, value, small) and cat != 1:
            tft.text(ui.font, ui._tb(label), PAD_X, ly + 4, fg, bg)
            if sub:
                ui._bitmap(_u._SUBPAGE, 222, ly + 8, fg)
            _sd(ui, value[:34], PAD_X, ly + 24, sfg, bg)
        else:
            ty = ly + (rh - _u.CHAR_H) // 2
            tft.text(ui.font, ui._tb(label), PAD_X, ty, fg, bg)
            rx = RIGHT_X
            if sub:
                ui._bitmap(_u._SUBPAGE, 222, ly + (rh - _u._SUBPAGE[1]) // 2, fg)
                rx = 214
            if value in ("ON", "OFF", "AUTO", "manual"):
                _draw_toggle_pill(ui, value, rx, ly + (rh - 16) // 2, on)
            elif label == "Volume":
                _draw_vol_bar(ui, ui._volume, rx, ly + (rh - 14) // 2, on)
            elif label != "Radio stats" and value:
                vtxt = value[:18]
                _sd(ui, vtxt, rx - len(vtxt) * SW, ty + 2, sfg, bg)

    for slot in range(2 + len(vis), 10):
        ui._cache[slot] = '-'
    ui._setup_row_rects = rects

    # Quiet floating 2 px scroll thumb (only when category overflows)
    sb_ck = (cat, n, len(vis), sc)
    if ui._cache[SBAR_SLOT] != sb_ck:
        ui._cache[SBAR_SLOT] = sb_ck
        track = SETUP_BODY_BOT - SETUP_BODY_Y
        tft.fill_rect(_u.SBAR_X, SETUP_BODY_Y, W - _u.SBAR_X, track, paper)
        if n > len(vis) and len(vis) > 0:
            sh = max(12, track * len(vis) // n)
            sy = SETUP_BODY_Y + sc * (track - sh) // max(1, n - len(vis))
            tft.fill_rect(_u.SBAR_X, sy, _u.SBAR_W, sh, dim)

    # Bottom floating < Back pill
    if ui._cache[_u.FOOT_SLOT] != "\x03setup3":
        ui._cache[_u.FOOT_SLOT] = "\x03setup3"
        tft.fill_rect(0, SETUP_BODY_BOT, W, _u.SCREEN_H - SETUP_BODY_BOT, paper)
        _rrect_outline(tft, PAD_X, SETUP_BACK_Y, 72, 26, ink, 2)
        _sd(ui, "< Back", PAD_X + (72 - 6 * SW) // 2, SETUP_BACK_Y + 7, ink, paper)
        ui._hint_zones = [(ui.state, 0, 92, b'\x08')]


# --- RRC (Concept 3 — Calm Hub Console, Group Chat, Room & Member Sheets) --------
# rrc_ui.py keeps state, key handling and client callbacks; these functions
# draw the Pro's borderless inset-hairline headers, open-paper hub prose,
# group chat with solid-ink own bubbles, calm full-width room/member sheets,
# and floating rounded bottom docks/composers.

RRC_BODY_Y = 46
RRC_BODY_BOT = 278
RRC_DOCK_Y = 280
RRC_ROOM_ROW_H = 44
RRC_MEM_ROW_H = 34
RRC_PANEL_TOP = 52
RRC_PANEL_BOT = 276
BROWSER_PAD_X = 8
BROWSER_COLS = 28
BROWSER_Y = 48
BROWSER_ROWS = 14
BROWSER_DOCK_Y = 280

_TRI_UP = _u._icon((
    "...#...",
    "..###..",
    ".#####.",
    "#######",
))
_TRI_DN = _u._icon((
    "#######",
    ".#####.",
    "..###..",
    "...#...",
))
_RELOAD_IC = _u._icon((
    "...#####...",
    "..##...##..",
    ".##.....#..",
    ".#......##.",
    ".#....####.",
    ".#.........",
    ".#.......#.",
    ".##.....##.",
    "..##...##..",
    "...#####...",
))


def draw_dotted_underline(tft, x, y, w, c):
    """Subtle 1 px dotted underline under an unfocused NomadNet link span."""
    for dx in range(0, w, 2):
        tft.fill_rect(x + dx, y, 1, 1, c)


def draw_browser_footer(ui, pos, on_link):
    """Concept 3 Option 1B browser dock (y=280..319):
    [< Back]  [▲ Link ▼ -> ▲ 2/4 ▼]  [↻ Reload -> solid Open]."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    st = ui.browser_status
    nlinks = len(ui.browser_links)
    ck = ("BF1B", st or "", pos, on_link, nlinks > 0)
    if ui._cache[_u.FOOT_SLOT] == ck:
        return
    ui._cache[_u.FOOT_SLOT] = ck
    tft.fill_rect(0, BROWSER_DOCK_Y, W, _u.SCREEN_H - BROWSER_DOCK_Y, paper)
    ui._hint_zones = []
    py, ph = 284, 30
    if st:
        _rrect_outline(tft, PAD_X, py, RIGHT_X - PAD_X, ph, ink, 2)
        s = st[:32]
        _sd(ui, s, PAD_X + (RIGHT_X - PAD_X - len(s) * SW) // 2, py + 9, ink, paper)
        if getattr(ui, "_browser_status_until", 0):
            ui._hint_zones.append((ui.state, 0, W, "browser_dismiss"))
        return
    # Left: [< Back] (60 px)
    _rrect_outline(tft, 12, py, 60, ph, ink, 2)
    _sd(ui, "< Back", 12 + (60 - 6 * SW) // 2, py + 9, ink, paper)
    ui._hint_zones.append((ui.state, 0, 75, b'\x08'))
    # Middle: [▲ Link ▼] / [▲ 2/4 ▼] (80 px), shown when page has links
    if nlinks > 0:
        mx, mw = 78, 80
        _rrect_outline(tft, mx, py, mw, ph, ink, 2)
        ui._bitmap(_TRI_UP, mx + 8, py + 13, ink)
        mid = pos.strip() if (on_link and pos) else "Link"
        _sd(ui, mid, mx + (mw - len(mid) * SW) // 2, py + 9, ink, paper)
        ui._bitmap(_TRI_DN, mx + mw - 15, py + 13, ink)
        ui._hint_zones.append((ui.state, 75, mx + mw // 2, b'p'))
        ui._hint_zones.append((ui.state, mx + mw // 2, 161, b'n'))
    # Right: [↻ Reload] outlined -> [Open] solid-ink (64 px)
    rx, rw = 164, 64
    if on_link:
        _rrect_fill(tft, rx, py, rw, ph, ui.SEL_BG, 2)
        lbl = "Open"
        tft.text(ui.font, lbl, rx + (rw - len(lbl) * _u.CHAR_W) // 2, py + 7, paper, ui.SEL_BG)
        ui._hint_zones.append((ui.state, 161, W, "click"))
    else:
        _rrect_outline(tft, rx, py, rw, ph, ink, 2)
        ui._bitmap(_RELOAD_IC, rx + 6, py + 10, ink)
        _sd(ui, "Reload", rx + 21, py + 9, ink, paper)
        ui._hint_zones.append((ui.state, 161, W, b'r'))


def rrc_header(ui, left, right, pill_right=False):
    """Concept 3 header band: borderless top, '< title' at x=12, optional
    quiet note or tappable rounded pill on the right, single inset hairline at y=43."""
    ck = ("R3", left, right, pill_right)
    if ui._cache[1] == ck:
        return
    ui._cache[1] = ck
    tft = ui.tft
    W = _u.SCREEN_W
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    tft.fill_rect(0, CHAT_HDR_Y, W, CHAT_HDR_H, paper)
    right = (right or "")[:(18 if pill_right else 24)]
    if right and pill_right:
        pw = len(right) * SW + 14
        px = RIGHT_X - pw
        _rrect_outline(tft, px, CHAT_HDR_Y + 2, pw, 18, ink, 2)
        _sd(ui, right, px + 7, CHAT_HDR_Y + 5, ink, paper)
        room = px - PAD_X - 8
    elif right:
        rx = RIGHT_X - len(right) * SW
        _sd(ui, right, rx, CHAT_HDR_Y + 6, ui.DIM_CYAN, paper)
        room = rx - PAD_X - 8
    else:
        room = RIGHT_X - PAD_X
    tft.text(ui.font, ui._tb(_u._ascii(left)[:max(1, room // _u.CHAR_W)]), PAD_X, CHAT_HDR_Y + 4, ink, paper)
    tft.fill_rect(PAD_X, CHAT_HDR_Y + CHAT_HDR_H - 1, RIGHT_X - PAD_X, 1, ink)


def draw_rrc_hub(ui):
    """Concept 3 Hub Console body + floating [# Rooms · N] [Join] dock."""
    import rrc_ui as R
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    W = _u.SCREEN_W

    if ui._rrc_panel:
        draw_rrc_panel(ui)
        return

    if ui._rrc_hub_name:
        rrc_header(ui, "< " + ui._rrc_hub_name, ui._rrc_status or "")
    else:
        rrc_header(ui, "< " + (ui._rrc_status or "connecting..."), "")

    # Open-paper hub prose wrapped cleanly to 27 cols inside 12 px margins
    rows = (RRC_BODY_BOT - RRC_BODY_Y) // _u.CHAR_H
    flat = []
    for _k, _nick, _txt in ui._rrc_lines:
        _body = _txt
        if _k == "msg" and _nick:
            _body = _nick + "> " + _txt
        elif _k == "action" and _nick:
            _body = "* " + _nick + " " + _txt
        for _para in _body.split("\n"):
            flat.extend(ui._wrap_text(_u._ascii_keep_spacing(_para), 27))
    start = max(0, len(flat) - rows - ui._rrc_scroll_chat)
    lines = flat[start:start + rows]
    for i in range(rows):
        y = RRC_BODY_Y + 2 + i * _u.CHAR_H
        txt = lines[i] if i < len(lines) else ""
        ck = ("RH", y, txt)
        if ui._cache[2 + i] == ck:
            continue
        ui._cache[2 + i] = ck
        tft.fill_rect(0, y, _u.SBAR_X, _u.CHAR_H, paper)
        if txt:
            tft.text(ui.font, ui._tb(txt), PAD_X, y, ink, paper)

    # Clear strip above dock
    draw_rrc_hub_dock(ui)


def draw_rrc_hub_dock(ui):
    """Floating bottom dock on Hub Console: [# Rooms · N] [Join], or #room prompt."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    if ui._rrc_prompt:
        ui._cache[_u.FOOT_SLOT] = ''
        tft.fill_rect(0, RRC_DOCK_Y, W, _u.SCREEN_H - RRC_DOCK_Y, paper)
        _rrect_outline(tft, PAD_X, 284, RIGHT_X - PAD_X, 30, ink, 2)
        sx = RIGHT_X - 28
        _rrect_fill(tft, sx, 286, 26, 26, ink, 2)
        ui._bitmap(_UP_ARROW, sx + 8, 294, paper)
        inp = "#" + ui._rrc_input
        max_cols = (sx - (PAD_X + 10) - 4) // _u.CHAR_W
        vis = inp[-max_cols:] if len(inp) > max_cols else inp
        tft.text(ui.font, ui._tb(vis), PAD_X + 10, 291, ink, paper)
        ui._hint_zones = [(ui.state, sx - 4, W, "rrc_send")]
        return

    nrooms = len(ui._rrc_rooms)
    ck = ("\x03rrc_hub", nrooms)
    if ui._cache[_u.FOOT_SLOT] == ck:
        return
    ui._cache[_u.FOOT_SLOT] = ck
    tft.fill_rect(0, RRC_DOCK_Y, W, _u.SCREEN_H - RRC_DOCK_Y, paper)
    # Left pill: # Rooms · N
    _rrect_outline(tft, 12, 282, 152, 30, ink, 2)
    a = "# Rooms"
    if nrooms > 0:
        b = " \xfa " + str(nrooms)
        tw = len(a) * _u.CHAR_W + len(b) * SW
        sx = 12 + (152 - tw) // 2
        tft.text(ui.font, a, sx, 289, ink, paper)
        _sd(ui, b, sx + len(a) * _u.CHAR_W, 291, ui.DIM_CYAN, paper)
    else:
        sx = 12 + (152 - len(a) * _u.CHAR_W) // 2
        tft.text(ui.font, a, sx, 289, ink, paper)
    # Right pill: Join
    _rrect_outline(tft, 170, 282, 58, 30, ink, 2)
    _sd(ui, "Join", 170 + (58 - 4 * SW) // 2, 291, ink, paper)
    ui._hint_zones = [
        (ui.state, 0, 166, "click"),
        (ui.state, 166, W, "rrc_join_prompt"),
    ]


def _rrc_chat_items(ui):
    """Build Concept 3 visual items from ui._rrc_lines:
    (kind, mine, nick_hdr, lines_tuple, turn_gap)."""
    items = []
    prev_nick = None
    my_name = ui.node_name or ""
    for kind, nick, text in ui._rrc_lines:
        clean = _u._ascii_keep_spacing(text) if hasattr(_u, "_ascii_keep_spacing") else _u._ascii(text)
        if kind == "msg":
            mine = bool(nick and (nick == my_name or nick == "me"))
            w = ME_COLS if mine else PEER_COLS
            wlines = []
            for para in clean.split("\n"):
                wlines.extend(ui._wrap_text(para, w))
            show_nick = "" if (mine or nick == prev_nick) else (_u._ascii(nick or "?")[:18])
            turn = (prev_nick is not None) and (nick != prev_nick)
            for k in range(0, max(1, len(wlines)), 5):
                chunk = tuple(wlines[k:k + 5]) or ("",)
                items.append(("msg", mine, show_nick if k == 0 else "", chunk, turn if k == 0 else False))
            prev_nick = nick
        else:
            lbl = ("* " + _u._ascii(nick) + " " + clean) if (kind == "action" and nick) else clean
            wlines = ui._wrap_text(lbl, 34) or [""]
            items.append(("evt", False, "", tuple(wlines[:3]), prev_nick is not None))
            prev_nick = None
    return items


def _rrc_item_h(it):
    kind, mine, nick_hdr, lines, _ = it
    if kind == "evt":
        return len(lines) * 14
    n = max(1, len(lines))
    if mine:
        return 10 + 16 + (n - 1) * 18
    return (13 if nick_hdr else 0) + 16 + (n - 1) * 18


def draw_rrc_room(ui):
    """Concept 3 RRC Room Chat: tappable [N users] pill header, quiet peer nicks
    above open-paper text, right-aligned solid-ink own bubbles, floating composer."""
    import rrc_ui as R
    if ui._rrc_panel:
        draw_rrc_panel(ui)
        return

    room = R._hashed(ui._rrc_room)
    count = R._member_count(ui)
    rrc_header(ui, "< " + room, count, pill_right=True)

    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    W = _u.SCREEN_W
    CW = _u.CHAR_W

    items = _rrc_chat_items(ui)
    total = len(items)
    # Scroll is measured in items from the bottom
    body_h = RRC_BODY_BOT - RRC_BODY_Y
    # Compute max_scroll
    h = 0
    top_fit = 0
    for k in range(total):
        gap = (10 if items[k][4] else 5) if k else 0
        ih = _rrc_item_h(items[k])
        if h + gap + ih > body_h:
            if top_fit == 0:
                top_fit = 1
            break
        h += gap + ih
        top_fit = k + 1
    max_sc = max(0, total - top_fit)
    if ui._rrc_scroll_chat > max_sc:
        ui._rrc_scroll_chat = max_sc
    end = max(0, total - ui._rrc_scroll_chat)

    # Fit up from `end`
    s = end
    used = 0
    while s > 0:
        ih = _rrc_item_h(items[s - 1])
        gap_below = (10 if items[s][4] else 5) if s < end else 0
        if used + ih + gap_below > body_h:
            if s == end:
                s -= 1
            break
        used += ih + gap_below
        s -= 1
    vis = items[s:end]

    ck_body = (ui._rrc_room, s, end, tuple(vis))
    if getattr(ui, "_pro_rrc_body_ck", None) != ck_body:
        ui._pro_rrc_body_ck = ck_body
        tft.fill_rect(0, RRC_BODY_Y, W, body_h, paper)
        y = RRC_BODY_Y + 4
        for idx, it in enumerate(vis):
            kind, mine, nick_hdr, lines, turn = it
            if idx:
                y += 10 if turn else 5
            if kind == "evt":
                for ln in lines:
                    tx = (W - len(ln) * SW) // 2
                    _sd(ui, ln, tx, y, dim, paper)
                    y += 14
            elif mine:
                max_len = max((len(l) for l in lines), default=1)
                bw = min(CHAT_RIGHT_X - 40, max_len * CW + 20)
                bh = 10 + 16 + (len(lines) - 1) * 18
                bx = CHAT_RIGHT_X - bw
                _rrect_fill(tft, bx, y, bw, bh, ink, 2)
                for li, ln in enumerate(lines):
                    tft.text(ui.font, ui._tb(ln), bx + 10, y + 5 + li * 18, paper, ink)
                y += bh
            else:
                if nick_hdr:
                    _sd(ui, nick_hdr, PAD_X, y, dim, paper)
                    y += 13
                for li, ln in enumerate(lines):
                    tft.text(ui.font, ui._tb(ln), PAD_X, y + li * 18, ui.BODY_FG, paper)
                y += 16 + (len(lines) - 1) * 18
        if total > len(vis) and len(vis) > 0:
            sh = max(10, body_h * len(vis) // total)
            sy = RRC_BODY_Y + (max_sc - ui._rrc_scroll_chat) * (body_h - sh) // max(1, max_sc)
            tft.fill_rect(_u.SBAR_X, sy, _u.SBAR_W, sh, dim)

    draw_rrc_composer(ui, room)


def draw_rrc_composer(ui, room):
    """Concept 3 floating rounded composer pill for RRC room chat.
    Fast-paths incremental typing to redraw only the 16 px text interior."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W
    inp = ui._rrc_input
    prev = ui._cache[_u.FOOT_SLOT]
    ck = ("RC", room, inp)
    if prev == ck:
        return
    ui._cache[_u.FOOT_SLOT] = ck
    if (inp and isinstance(prev, tuple) and len(prev) == 3 and prev[0] == "RC"
            and prev[1] == room and bool(prev[2])):
        sx = RIGHT_X - 28
        tx = PAD_X + 10
        tw = sx - tx - 2
        tft.fill_rect(tx, 291, tw, _u.CHAR_H, paper)
        max_cols = (tw - 2) // _u.CHAR_W
        vis = inp[-max_cols:] if len(inp) > max_cols else inp
        tft.text(ui.font, ui._tb(vis), tx, 291, ink, paper)
        return
    tft.fill_rect(0, RRC_DOCK_Y, W, _u.SCREEN_H - RRC_DOCK_Y, paper)
    _rrect_outline(tft, PAD_X, 284, RIGHT_X - PAD_X, 30, ink, 2)
    if inp:
        sx = RIGHT_X - 28
        _rrect_fill(tft, sx, 286, 26, 26, ink, 2)
        ui._bitmap(_UP_ARROW, sx + 8, 294, paper)
        max_cols = (sx - (PAD_X + 10) - 4) // _u.CHAR_W
        vis = inp[-max_cols:] if len(inp) > max_cols else inp
        tft.text(ui.font, ui._tb(vis), PAD_X + 10, 291, ink, paper)
        ui._hint_zones = [(ui.state, sx - 4, W, "rrc_send")]
    else:
        ph = ("Message " + room)[:30]
        _sd(ui, ph, PAD_X + 10, 293, ui.DIM_CYAN, paper)
        ui._hint_zones = []


def rrc_panel_rects(ui):
    """Compute (entries, rects, rh, max_vis, top) for the active Concept 3 RRC panel."""
    import rrc_ui as R
    rooms = ui._rrc_panel_kind == "rooms"
    if rooms:
        all_rows = R._room_rows(ui)
        entries = [(i, all_rows[i]) for i in range(1, len(all_rows))]
        rh = RRC_ROOM_ROW_H
    else:
        entries = [(i, ui._rrc_roster[i]) for i in range(len(ui._rrc_roster))]
        rh = RRC_MEM_ROW_H
    max_vis = (RRC_PANEL_BOT - RRC_PANEL_TOP) // rh
    n = len(entries)
    pos = 0
    for k, (orig_i, _) in enumerate(entries):
        if orig_i == ui._rrc_panel_idx:
            pos = k
            break
    top = ui._rrc_panel_scroll
    if pos < top:
        top = pos
    elif pos >= top + max_vis:
        top = pos - max_vis + 1
    top = max(0, min(top, max(0, n - max_vis)))
    vis = entries[top:top + max_vis]
    rects = [(RRC_PANEL_TOP + i * rh, rh, orig_i) for i, (orig_i, _) in enumerate(vis)]
    return entries, rects, rh, max_vis, top


def draw_rrc_panel(ui):
    """Concept 3 calm full-width Room Picker or Member Roster (zero modal box,
    zero black bars, zero Excel gridlines)."""
    import rrc_ui as R
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    W = _u.SCREEN_W
    rooms = ui._rrc_panel_kind == "rooms"

    if rooms and ui._rrc_rooms and ui._rrc_panel_idx == 0:
        ui._rrc_panel_idx = 1

    entries, rects, rh, max_vis, top = rrc_panel_rects(ui)
    n = len(entries)
    ui._rrc_panel_scroll = top

    if rooms:
        title = "< Rooms"
        count = "%d public" % n
    else:
        title = "< Members"
        count = "%d online" % n

    rrc_header(ui, title, count)

    msg = None
    if rooms and n == 0:
        msg = "No public rooms listed." if ui._rrc_list_seen else "Asking hub..."
    elif not rooms and n == 0:
        msg = "No members listed."

    key = (ui._rrc_panel_kind, count, top, n, msg)
    if R._pc(ui, "chrome", key):
        ui._rrc_pc = {"chrome": key}
        ui._pro_rrc_body_ck = None
        tft.fill_rect(0, CHAT_HDR_Y + CHAT_HDR_H, W, _u.SCREEN_H - (CHAT_HDR_Y + CHAT_HDR_H), paper)

    if msg:
        if R._pc(ui, "empty", msg):
            tft.text(ui.font, ui._tb(msg.center(_u.COLS)), 0, 140, dim, paper)
    else:
        vis = entries[top:top + max_vis]
        for i, (orig_i, row) in enumerate(vis):
            y = RRC_PANEL_TOP + i * rh
            on = (orig_i == ui._rrc_panel_idx)
            pk = (orig_i, row, on)
            if not R._pc(ui, i, pk):
                continue
            tft.fill_rect(0, y, _u.SBAR_X, rh, paper)
            if on:
                _rrect_fill(tft, CARD_X, y + 2, CARD_W, rh - 4, ui.SEL_BG, 2)
                fg, bg, sfg = paper, ui.SEL_BG, paper
            else:
                fg, bg, sfg = ink, paper, dim
            if rooms:
                tft.text(ui.font, ui._tb(_u._ascii(R._hashed(row[0]))[:26]), PAD_X, y + 5, fg, bg)
                if row[1]:
                    _sd(ui, _u._ascii(row[1])[:35], PAD_X, y + 24, sfg, bg)
            else:
                src, nick = row
                h8 = src.hex()[:8]
                rx = RIGHT_X - len(h8) * SW
                _sd(ui, h8, rx, y + 11, sfg, bg)
                max_n = max(4, (rx - 8 - PAD_X) // _u.CHAR_W)
                nm = (_u._ascii(nick) if nick else "?")[:max_n]
                tft.text(ui.font, ui._tb(nm), PAD_X, y + 9, fg, bg)

        if R._pc(ui, "sb", (n, top, max_vis)):
            track = RRC_PANEL_BOT - RRC_PANEL_TOP
            tft.fill_rect(_u.SBAR_X, RRC_PANEL_TOP, W - _u.SBAR_X, track, paper)
            if n > max_vis:
                sh = max(12, track * max_vis // n)
                sy = RRC_PANEL_TOP + top * (track - sh) // max(1, n - max_vis)
                tft.fill_rect(_u.SBAR_X, sy, _u.SBAR_W, sh, dim)

    ui._rrc_panel_rects = rects

    # Floating bottom dock for panel
    if R._pc(ui, "foot", rooms):
        tft.fill_rect(0, RRC_DOCK_Y, W, _u.SCREEN_H - RRC_DOCK_Y, paper)
        if rooms:
            _rrect_outline(tft, 12, 282, 162, 30, ink, 2)
            j = "+ Join room"
            tft.text(ui.font, j, 12 + (162 - len(j) * _u.CHAR_W) // 2, 289, ink, paper)
            _rrect_outline(tft, 180, 282, 48, 30, ink, 2)
            _sd(ui, "Back", 180 + (48 - 4 * SW) // 2, 291, ink, paper)
            ui._hint_zones = [
                (ui.state, 0, 176, "rrc_join_prompt"),
                (ui.state, 176, W, b'\x08'),
            ]
        else:
            _rrect_outline(tft, PAD_X, 284, 72, 28, ink, 2)
            _sd(ui, "< Back", PAD_X + (72 - 6 * SW) // 2, 292, ink, paper)
            hint = "tap to @mention"
            _sd(ui, hint, RIGHT_X - len(hint) * SW, 292, dim, paper)
            ui._hint_zones = [(ui.state, 0, 92, b'\x08')]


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


# --- the other lists: Concept 3 Lookup (heard/new nodes) & WiFi scan ------------------

FIND_ROWS = 5
FIND_Y = 50
FIND_ROW_H = 44
FIND_BOT = FIND_Y + FIND_ROWS * FIND_ROW_H
_FIND_HDR = ("< New chat", "< New node", "< New shell", "< New hub")
MENU_ROWS = 8


def _row2(ui, slot, y, top, sub, on):
    """Concept 3 zero-border two-line list row (WiFi scan), cached in ui._cache[slot]."""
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
    tft.fill_rect(0, y, _u.SBAR_X, ROW_H, paper)
    if on:
        _rrect_fill(tft, CARD_X, y + 1, CARD_W, ROW_H - 2, ui.SEL_BG, 2)
        fg, bg, sfg = paper, ui.SEL_BG, paper
    else:
        fg, bg, sfg = ui.NEON_CYAN, paper, ui.DIM_CYAN
    tft.text(ui.font, ui._tb(top[:26]), PAD_X, y + 2, fg, bg)
    if sub:
        _sd(ui, sub[:34], PAD_X, y + 18, sfg, bg)


def _lane(ui, key, y0, rows, total, top, row_h=ROW_H):
    """Quiet floating 2 px scroll thumb beside a list; `key` is its cache slot."""
    ck = (y0, total, top, row_h)
    if ui._cache[key] == ck:
        return
    ui._cache[key] = ck
    track = rows * row_h
    ui.tft.fill_rect(_u.SBAR_X, y0, _u.SCREEN_W - _u.SBAR_X, track, ui.BG_DARK)
    if total > rows:
        sh = max(12, track * rows // total)
        sy = y0 + top * (track - sh) // max(1, total - rows)
        ui.tft.fill_rect(_u.SBAR_X, sy, _u.SBAR_W, sh, ui.DIM_CYAN)


def _drop_thin_rows(ui, first, last):
    """These slots hold ui.py's 16 px rows on this screen's other states
    (messages, "Scanning..."); the two-line rows have just painted over them,
    so they must redraw when that state comes back."""
    for i in range(first, last + 1):
        ui._cache[i] = ''


def draw_find_rows(ui, res):
    """Concept 3 calm 44 px heard-node cards: name + right age, hash8 below,
    zero Excel rules, floating rounded selection card."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    top = ui._find_scroll
    for i in range(FIND_ROWS):
        idx = top + i
        y = FIND_Y + i * FIND_ROW_H
        slot = 3 + i
        if idx >= len(res):
            if ui._cache[slot] != "\x05-":
                ui._cache[slot] = "\x05-"
                tft.fill_rect(0, y, _u.SBAR_X, FIND_ROW_H, paper)
            continue
        dest, name, ts = res[idx]
        nm = _u._ascii(name or "?")
        h8 = dest.hex()[:8]
        age = _u._age(ts) if ts else ""
        on = (idx == ui._find_sel)
        ck = ("FR", y, on, nm, h8, age)
        if ui._cache[slot] == ck:
            continue
        ui._cache[slot] = ck
        tft.fill_rect(0, y, _u.SBAR_X, FIND_ROW_H, paper)
        if on:
            _rrect_fill(tft, CARD_X, y + 2, CARD_W, FIND_ROW_H - 4, ui.SEL_BG, 2)
            fg, bg, sfg = paper, ui.SEL_BG, paper
        else:
            fg, bg, sfg = ink, paper, dim
        if age:
            ax = RIGHT_X - len(age) * SW
            _sd(ui, age, ax, y + 7, sfg, bg)
            max_n = max(4, (ax - 8 - PAD_X) // _u.CHAR_W)
        else:
            max_n = (RIGHT_X - PAD_X) // _u.CHAR_W
        tft.text(ui.font, ui._tb(nm[:max_n]), PAD_X, y + 5, fg, bg)
        _sd(ui, h8, PAD_X, y + 24, sfg, bg)
    _drop_thin_rows(ui, 3 + FIND_ROWS + 1, _u.BODY_ROWS - 1)
    _lane(ui, 3 + FIND_ROWS, FIND_Y, FIND_ROWS, len(res), top, FIND_ROW_H)


def draw_find(ui):
    """Concept 3 Lookup / New Node screen: '< New chat' + 'N heard' inset-hairline
    header, airy 44 px zero-border heard-node cards, floating search pill dock."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    W = _u.SCREEN_W
    q = ui._find_q
    ql = q.lower()
    res = ui._find_res
    n_snap = len(ui._find_snap)

    if ui._find_listen == "on":
        right = "listening"
    elif q:
        right = "%d/%d heard" % (len(res), n_snap)
    else:
        right = "%d heard" % n_snap
    rrc_header(ui, _FIND_HDR[ui.node_tab], right)

    lines = None
    if ui._find_listen == "on":
        res = ()
        lines = ui._FIND_LISTEN + ("", "digits heard: %d" % ui._listen_digits)
    elif ui._find_listen == "failed":
        res = ()
        lines = ui._FIND_NOTHING
    elif not res:
        lines = (ui._FIND_NOT_HEARD if len(ql) == 32 and all(c in _u._HEX for c in ql)
                 else ui._FIND_NO_MATCH if q or ui._find_snap else ui._FIND_EMPTY)

    mode = "res" if res else ("msg", lines)
    if getattr(ui, "_pro_find_mode", None) != mode or ui._cache[2] == '':
        ui._pro_find_mode = mode
        ui._cache[2] = "FM"
        tft.fill_rect(0, CHAT_HDR_Y + CHAT_HDR_H, W, DOCK_Y - (CHAT_HDR_Y + CHAT_HDR_H), paper)
        for slot in range(3, 3 + FIND_ROWS + 2):
            ui._cache[slot] = ''

    if res:
        draw_find_rows(ui, res)
    else:
        # Centered calm status message on open paper
        msg = []
        for ln in lines:
            if not ln:
                msg.append("")
                continue
            msg.extend(ui._wrap_text(ln, 26))
        total_h = len(msg) * 18
        y0 = FIND_Y + max(0, (DOCK_Y - FIND_Y - total_h) // 2)
        for i, ln in enumerate(msg):
            if ln:
                if i == 0:
                    tft.text(ui.font, ui._tb(ln), (W - len(ln) * _u.CHAR_W) // 2, y0 + i * 18, ink, paper)
                else:
                    _sd(ui, ln, (W - len(ln) * SW) // 2, y0 + i * 18 + 2, dim, paper)

    # Floating bottom search pill dock (y=280..319)
    can_pick = bool(res) or (len(ql) == 32 and all(c in _u._HEX for c in ql))
    has_mic = (ui.on_listen_start is not None) and (not q) and (ui._find_listen != "on")
    fck = ("FD", q, ui._find_listen, has_mic, can_pick)
    if ui._cache[_u.FOOT_SLOT] != fck:
        ui._cache[_u.FOOT_SLOT] = fck
        tft.fill_rect(0, DOCK_Y, W, _u.SCREEN_H - DOCK_Y, paper)
        ui._hint_zones = []
        py, ph = 284, 30
        if has_mic:
            _rrect_outline(tft, 12, py, 30, ph, ink, 2)
            ui._bitmap(_u._MIC, 12 + (30 - _u._MIC[0]) // 2, py + (ph - _u._MIC[1]) // 2, ink)
            ui._hint_zones.append((ui.state, 0, 45, "find_listen"))
            ix, iw = 48, 180
        else:
            ix, iw = 12, 216
        _rrect_outline(tft, ix, py, iw, ph, ink, 2)
        if ui._find_listen == "on":
            s = "Tap here to stop"
            _sd(ui, s, ix + (iw - len(s) * SW) // 2, py + 9, dim, paper)
            ui._hint_zones.append((ui.state, 0, W, "find_listen_stop"))
        elif q:
            if can_pick:
                sx = ix + iw - 28
                _rrect_fill(tft, sx, py + 2, 26, ph - 4, ink, 2)
                ui._bitmap(_UP_ARROW, sx + 8, py + 10, paper)
                ui._hint_zones.append((ui.state, sx - 4, W, "find_pick"))
                max_cols = (sx - (ix + 10) - 4) // _u.CHAR_W
            else:
                max_cols = (iw - 16) // _u.CHAR_W
            vis = q[-max_cols:] if len(q) > max_cols else q
            tft.text(ui.font, ui._tb(vis), ix + 10, py + 7, ink, paper)
        else:
            ph_txt = "Search name or hash"
            _sd(ui, ph_txt, ix + 10, py + 9, dim, paper)


def find_count_row(ui, n, keys, y):
    """Lookup's "N heard" count and its key hints (kept for tests/compat)."""
    kx = _u.SBAR_X - 3 - len(keys) * SW
    room = (kx - 4) // SW - 1
    if len(n) > room:
        n = n.replace(" heard", "")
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


SHELL_BODY_Y = 48
SHELL_DOCK_Y = 280
CTRL_MENU_Y = 52
CTRL_ROW_H = 30
CTRL_MENU_ROWS = 7


def _shell_host_label(ui):
    k = getattr(ui, "_shell_dest", None)
    if k and k in ui.shell_nodes:
        nm = _u._ascii(ui.shell_nodes[k].get("name") or "")
        if nm:
            return nm[:16]
    if k:
        return k.hex()[:8]
    return "Shell"


def _shell_font_tag(ui):
    sf = ui._shell_font
    if sf:
        return "%dx%d" % (sf.w, sf.h)
    return "8x16"


def shell_body_rows(ui):
    """How many terminal rows fit between the Concept 3 header and thumb dock."""
    sf = ui._shell_font
    rh = sf.h if sf else _u.CHAR_H
    avail = (SHELL_DOCK_Y - SHELL_BODY_Y) // rh
    return min(sf.rows, avail) if sf else avail


def draw_shell_chrome(ui):
    """Concept 3 terminal header: '< host' + right grid size + inset hairline."""
    sf = ui._shell_font
    cols = sf.cols if sf else _u.COLS
    rows = shell_body_rows(ui)
    rrc_header(ui, "< " + _shell_host_label(ui), "%dx%d" % (cols, rows))
    if getattr(ui, "_shell_band_cleared", None) != rows:
        ui._shell_band_cleared = rows
        ui.tft.fill_rect(0, CHAT_HDR_Y + CHAT_HDR_H, _u.SCREEN_W, SHELL_BODY_Y - (CHAT_HDR_Y + CHAT_HDR_H), ui.BG_DARK)
        rh = sf.h if sf else _u.CHAR_H
        bot = SHELL_BODY_Y + rows * rh
        if bot < SHELL_DOCK_Y:
            ui.tft.fill_rect(0, bot, _u.SCREEN_W, SHELL_DOCK_Y - bot, ui.BG_DARK)


def draw_shell_dock(ui):
    """Concept 3 floating thumb dock on the live terminal: [Keys] [6x12] [Quit],
    or a clean rounded input pill while typing in line mode / transient status."""
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    W = _u.SCREEN_W

    if ui._shell_status:
        foot = ui._shell_status[:26]
        fkey = ("SS", foot)
        if ui._cache[_u.FOOT_SLOT] != fkey:
            ui._cache[_u.FOOT_SLOT] = fkey
            ui._hint_zones = []
            tft.fill_rect(0, SHELL_DOCK_Y, W, _u.SCREEN_H - SHELL_DOCK_Y, paper)
            _rrect_outline(tft, PAD_X, 284, RIGHT_X - PAD_X, 28, ink, 2)
            _sd(ui, foot, PAD_X + (RIGHT_X - PAD_X - len(foot) * SW) // 2, 292, ink, paper)
        return

    if ui._shell_line_mode and ui._shell_input:
        ui._cache[_u.FOOT_SLOT] = ''
        tft.fill_rect(0, SHELL_DOCK_Y, W, _u.SCREEN_H - SHELL_DOCK_Y, paper)
        _rrect_outline(tft, PAD_X, 284, RIGHT_X - PAD_X, 28, ink, 2)
        sx = RIGHT_X - 26
        _rrect_fill(tft, sx, 286, 24, 24, ink, 2)
        ui._bitmap(_UP_ARROW, sx + 7, 293, paper)
        inp = ui._safe_decode(ui._shell_input)
        max_cols = (sx - (PAD_X + 10) - 4) // _u.CHAR_W
        vis = inp[-max_cols:] if len(inp) > max_cols else inp
        tft.text(ui.font, ui._tb(vis), PAD_X + 10, 290, ink, paper)
        ui._hint_zones = [(ui.state, sx - 4, W, "shell_send")]
        return

    ftag = _shell_font_tag(ui)
    armed = getattr(ui, "_shell_quit_armed", False)
    fkey = ("SD", ftag, armed, ui._shell_view)
    if ui._cache[_u.FOOT_SLOT] == fkey:
        return
    ui._cache[_u.FOOT_SLOT] = fkey
    tft.fill_rect(0, SHELL_DOCK_Y, W, _u.SCREEN_H - SHELL_DOCK_Y, paper)
    # [ Keys ]
    _rrect_outline(tft, 12, 284, 76, 28, ink, 2)
    _sd(ui, "Keys", 12 + (76 - 4 * SW) // 2, 292, ink, paper)
    # [ 6x12 ] (font cycle)
    _rrect_outline(tft, 94, 284, 64, 28, ink, 2)
    _sd(ui, ftag, 94 + (64 - len(ftag) * SW) // 2, 292, ink, paper)
    # [ Quit ] (turns solid ink "Quit?" on first tap)
    qlbl = "Quit?" if armed else "Quit"
    if armed:
        _rrect_fill(tft, 164, 284, 64, 28, ui.SEL_BG, 2)
        _sd(ui, qlbl, 164 + (64 - len(qlbl) * SW) // 2, 292, paper, ui.SEL_BG)
    else:
        _rrect_outline(tft, 164, 284, 64, 28, ink, 2)
        _sd(ui, qlbl, 164 + (64 - len(qlbl) * SW) // 2, 292, ink, paper)
    ui._hint_zones = [
        (ui.state, 0, 91, "click"),
        (ui.state, 91, 161, "shell_font"),
        (ui.state, 161, W, "shell_quit"),
    ]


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
    elif sel >= top + CTRL_MENU_ROWS:
        top = sel - CTRL_MENU_ROWS + 1
    top = max(0, min(top, max(0, n - CTRL_MENU_ROWS)))
    ui._menu_top = top
    return top


def menu_armed(ui, idx):
    """Quit shell was tapped once on this showing of the menu and the cursor
    has not left it since. The arm names the row cache it was set against:
    opening or closing the menu swaps that list, which disarms it."""
    a = getattr(ui, "_menu_armed", None)
    return a is not None and a[0] == idx and a[1] is ui._cache and ui._shell_menu_idx == idx


def shell_menu_gone(ui):
    """The terminal is being drawn. If the menu was up, clear the menu area
    and force the terminal chrome + rows to repaint cleanly."""
    if not getattr(ui, "_menu_up", False):
        return
    ui._menu_up = False
    ui._menu_armed = None
    ui._shell_band_cleared = None
    ui._pro_menu_geom = None
    ui.tft.fill_rect(0, CHAT_HDR_Y, _u.SCREEN_W, _u.SCREEN_H - CHAT_HDR_Y, ui.BG_DARK)


def _shell_item(ui, i):
    """(name, what it does or its current value) for menu item i."""
    label, kind, _ = _u._SHELL_CTRL_ITEMS[i]
    if kind == "font":
        sf = ui._shell_font
        return "Font", "%dx%d" % (sf.cols if sf else _u.COLS, shell_body_rows(ui))
    if kind == "mode":
        return label, "line" if ui._shell_line_mode else "char"
    if kind == "quit":
        return label, "tap again to quit" if menu_armed(ui, i) else "leave session"
    p = label.find("  ")
    if p < 0:
        return label, ""
    return label[:p], label[p:].strip()


def draw_shell_menu(ui):
    """Concept 3 zero-border Control Menu: airy 30 px 1-line rows, floating
    rounded selection card, quiet scroll thumb, floating < Back pill."""
    ui._menu_up = True
    ui._shell_quit_armed = False
    rrc_header(ui, "< Control keys", "")
    tft = ui.tft
    paper = ui.BG_DARK
    ink = ui.NEON_CYAN
    dim = ui.DIM_CYAN
    top = shell_menu_top(ui)
    n = len(_u._SHELL_CTRL_ITEMS)

    geom = (top, n)
    if getattr(ui, "_pro_menu_geom", None) != geom:
        ui._pro_menu_geom = geom
        tft.fill_rect(0, CHAT_HDR_Y + CHAT_HDR_H, _u.SCREEN_W, SHELL_DOCK_Y - (CHAT_HDR_Y + CHAT_HDR_H), paper)
        for slot in range(2, 2 + CTRL_MENU_ROWS + 2):
            ui._cache[slot] = ''

    rects = []
    for i in range(CTRL_MENU_ROWS):
        idx = top + i
        y = CTRL_MENU_Y + i * CTRL_ROW_H
        if idx >= n:
            ui._cache[2 + i] = '-'
            continue
        rects.append((y, CTRL_ROW_H, idx))
        name, what = _shell_item(ui, idx)
        on = (idx == ui._shell_menu_idx)
        ck = ("CM", y, on, name, what)
        if ui._cache[2 + i] == ck:
            continue
        ui._cache[2 + i] = ck
        tft.fill_rect(0, y, _u.SBAR_X, CTRL_ROW_H, paper)
        if on:
            _rrect_fill(tft, CARD_X, y + 1, CARD_W, CTRL_ROW_H - 2, ui.SEL_BG, 2)
            fg, bg, sfg = paper, ui.SEL_BG, paper
        else:
            fg, bg, sfg = ink, paper, dim
        tft.text(ui.font, ui._tb(name[:18]), PAD_X, y + 7, fg, bg)
        if what:
            wtxt = what[:18]
            _sd(ui, wtxt, RIGHT_X - len(wtxt) * SW, y + 9, sfg, bg)

    ui._menu_row_rects = rects

    # Quiet floating 2 px scroll thumb
    sb_ck = ("CMSB", n, top)
    if ui._cache[2 + CTRL_MENU_ROWS] != sb_ck:
        ui._cache[2 + CTRL_MENU_ROWS] = sb_ck
        track = CTRL_MENU_ROWS * CTRL_ROW_H
        tft.fill_rect(_u.SBAR_X, CTRL_MENU_Y, _u.SCREEN_W - _u.SBAR_X, track, paper)
        if n > CTRL_MENU_ROWS:
            sh = max(12, track * CTRL_MENU_ROWS // n)
            sy = CTRL_MENU_Y + top * (track - sh) // max(1, n - CTRL_MENU_ROWS)
            tft.fill_rect(_u.SBAR_X, sy, _u.SBAR_W, sh, dim)

    # Bottom floating < Back pill
    if ui._cache[_u.FOOT_SLOT] != "\x02menuP3":
        ui._cache[_u.FOOT_SLOT] = "\x02menuP3"
        tft.fill_rect(0, SHELL_DOCK_Y, _u.SCREEN_W, _u.SCREEN_H - SHELL_DOCK_Y, paper)
        _rrect_outline(tft, PAD_X, 284, 72, 28, ink, 2)
        _sd(ui, "< Back", PAD_X + (72 - 6 * SW) // 2, 292, ink, paper)
        ui._hint_zones = [(ui.state, 0, 92, b'\x08')]
