# Host tests for the T-Deck Pro's redesigned node list (ui_pro.py), against
# the real UI class with the Pro's geometry and a display that records every
# draw call. Run:
#   /opt/homebrew/bin/python3 tests/test_ui_pro.py

import os
import sys
import types
import time as _time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lib"))

_clock = [100000]
_time.ticks_ms = lambda: _clock[0]
_time.ticks_diff = lambda a, b: a - b
_time.ticks_add = lambda a, d: a + d
_time.sleep_ms = lambda ms: None
sys.modules.setdefault("uasyncio", types.ModuleType("uasyncio"))


class _Pin:
    IN = 0
    OUT = 1
    PULL_UP = 2
    IRQ_FALLING = 4

    def __init__(self, *a, **k):
        pass

    def irq(self, *a, **k):
        pass

    def value(self, *a):
        return 1


_machine = types.ModuleType("machine")
_machine.Pin = _Pin
sys.modules["machine"] = _machine

_geo = types.ModuleType("board_geometry")
_geo.SCREEN_W = 240
_geo.SCREEN_H = 320
sys.modules["board_geometry"] = _geo

import ui  # noqa: E402
import ui_pro  # noqa: E402

_failures = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s %s" % (name, detail))
        _failures.append(name)


class RecTFT:
    """Records what is drawn and where."""
    mono = True

    def __init__(self):
        self.calls = []

    def text(self, font, s, x, y, fg=None, bg=None):
        if isinstance(s, (bytes, bytearray)):
            s = bytes(s).decode("latin-1")
        self.calls.append(("text", s, x, y, fg, bg))

    def fill_rect(self, x, y, w, h, c):
        self.calls.append(("rect", x, y, w, h, c))

    def fill(self, c):
        self.calls.append(("fill", c))

    def blit_buffer(self, *a, **k):
        self.calls.append(("blit",))

    def __getattr__(self, name):
        return lambda *a, **k: None


class _FakeSmall:
    """Stands in for ui._SmallText(spleen_6x12): records instead of blitting."""
    w = 6
    h = 12

    def draw(self, tft, slots, x, y, fg, bg):
        tft.calls.append(("small", bytes(slots).decode("latin-1"), x, y, fg, bg))


def mkui():
    _clock[0] = 100000
    t = RecTFT()
    g = ui.UI(t, object(), lambda: b"\x00", node_name="t", trackball=False)
    g.state = ui.STATE_NODES
    g._screen_on = True
    g._state_change_ms = 0
    # On the Pro ui.py has NO small font: the shim's text() is 8 px only, so
    # ui.SW/SH are 8/16 and ui._sdraw draws the main font. ui_pro brings its
    # own 6x12 through a blit; record that by content. A stray ui._sdraw from
    # ui_pro is recorded as "big" so a test can see it.
    g._sdraw = lambda s, x, y, fg, bg: t.calls.append(("big", s, x, y, fg, bg))
    ui_pro._small = _FakeSmall()
    g._bitmap = lambda icon, x, y, c: t.calls.append(("icon", icon, x, y, c))
    return g, t


def peers(g, n, tab=None):
    for i in range(n):
        g.add_peer(bytes([i + 1]) * 16, "peer%02d" % i, hops=2)
    g.node_tab = ui.TAB_MSG if tab is None else tab
    g.selected_idx = 0
    g.node_scroll = 0
    g._cache = [''] * ui.CACHE_ROWS


def texts(t, kind="text"):
    return [c for c in t.calls if c[0] == kind]


def find(t, kind, s):
    for c in t.calls:
        if c[0] == kind and c[1] == s:
            return c
    return None


# --- Task 1: activation -------------------------------------------------------

def test_pro_layout_is_active_on_the_pro():
    print("activation")
    check("ui holds the Pro module", ui._pro is ui_pro)
    check("the list shows 5 MSG rows", ui.LIST_ROWS == 5 and ui_pro.LIST_ROWS == 5)
    check("the bands fit the 320 px panel cleanly",
          ui_pro.TAB_Y + ui_pro.TAB_H < ui_pro.NODE_Y
          and ui_pro.NODE_Y + 5 * ui_pro.MSG_ROW_H <= ui_pro.NODE_BOT
          and ui_pro.DOCK_Y < ui_pro.DOCK_PILL_Y
          and ui_pro.DOCK_PILL_Y + ui_pro.DOCK_PILL_H <= ui.SCREEN_H)
    g, t = mkui()
    check("a new UI has no sheet", g._sheet is None)


def test_list_window_follows_the_selection():
    g, t = mkui()
    peers(g, 14)
    g.selected_idx = 1
    g.node_scroll = 1
    for _ in range(8):
        g._scroll_down()
    check("8 steps down from row 1: selection 9", g.selected_idx == 9, str(g.selected_idx))
    check("the 5-row MSG window scrolls to 5", g.node_scroll == 5, str(g.node_scroll))
    for _ in range(10):
        g._scroll_up()
    check("back at the first real entry (skips hidden _NEW)", g.selected_idx == 1 and g.node_scroll == 1, "%d %d" % (g.selected_idx, g.node_scroll))


def test_l_opens_find():
    g, t = mkui()
    peers(g, 2)
    g.handle_key(b'l')
    check("l opens Find, like m", g._find is True)


def test_image_lists():
    man = open(os.path.join(ROOT, "tools/tdeck_manifest.py")).read()
    pro = man.split('_board == "tdeck_pro"')[1].split('elif _board')[0]
    check("ui_pro.py frozen for the Pro only",
          'freeze(_root, "ui_pro.py")' in pro and man.count('"ui_pro.py"') == 1)
    check("ui_pro.py in deploy_pro.sh", "ui_pro.py" in open(os.path.join(ROOT, "tools/deploy_pro.sh")).read())


# --- Task 2: rows ---------------------------------------------------------------

def msg_row_y(slot):
    return ui_pro.NODE_Y + slot * ui_pro.MSG_ROW_H


def dir_row_y(slot):
    return ui_pro.NODE_Y + slot * ui_pro.DIR_ROW_H


def test_a_row_with_no_announce_shows_no_age():
    print("no announce, no age")
    g, t = mkui()
    key = b"\xaa\xcf\x70\x98" + b"\x01" * 12
    g.add_nomad_node(key, name="nodeA", hops=3, seen=0)
    g.node_tab = ui.TAB_NET
    g.net_idx = g._node_keys.index(key)
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    small = [c[1] for c in texts(t, "small")]
    check("nothing where age used to be, shows reachability only", small == ["3 hops"], repr(small))
    t.calls.clear()
    g._sheet = ui.TAB_NET
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    small = [c[1] for c in texts(t, "small")]
    check("open sheet on 1-line NET row reveals short hash", small == ["aacf7098"], repr(small))


def test_rows_are_two_lines_at_32px():
    print("rows (Concept 3)")
    g, t = mkui()
    peers(g, 3)
    for i in range(3):
        g.add_chat_message(bytes([i + 1]) * 16, False, "msg %d" % i)
    g._cache = [''] * ui.CACHE_ROWS
    g.selected_idx = 1
    ui_pro.draw_rows(g)
    order = [k[0] - 1 for k in g._peer_keys[1:]]
    for slot, i in enumerate(order):
        c = find(t, "text", "peer%02d" % i)
        check("slot %d name at x 12, y %d" % (slot, msg_row_y(slot) + 5),
              c is not None and c[2] == ui_pro.PAD_X and c[3] == msg_row_y(slot) + 5, repr(c))
        h = find(t, "small", "msg %d" % i)
        check("slot %d last message on line 2, left" % slot, h is not None and h[2] == ui_pro.PAD_X and h[3] == msg_row_y(slot) + 24, repr(h))
    check("no horizontal Excel row rules drawn",
          not any(c[0] == "rect" and c[4] == 1 and c[3] >= 200 and c[5] not in (g.BG_DARK, g.SEL_BG) for c in t.calls))
    dots = [c for c in t.calls if c[0] == "rect" and c[3] == 3 and c[4] == 3]
    check("no repeating '...' kebab dots on rows", dots == [], str(len(dots)))


def test_selected_row_is_inverted():
    g, t = mkui()
    peers(g, 3)
    g.selected_idx = g._peer_keys.index(b"\x02" * 16)
    ui_pro.draw_rows(g)
    sel = find(t, "text", "peer01")
    oth = find(t, "text", "peer00")
    check("selected: paper text on floating rounded ink card", sel[4] == g.BG_DARK and sel[5] == g.SEL_BG, repr(sel))
    check("others: ink text on paper", oth[4] != g.BG_DARK and oth[5] == g.BG_DARK, repr(oth))
    card = [c for c in t.calls if c[0] == "rect" and c[1] == ui_pro.CARD_X and c[3] == ui_pro.CARD_W and c[5] == g.SEL_BG]
    check("inset rounded card has 6 px side margins", len(card) == 1, repr(card))


def test_margin_pill_and_star():
    g, t = mkui()
    peers(g, 4)
    k = g._peer_keys[1:]
    g.unread[k[0]] = 3
    g.unread[k[1]] = 12
    # Pin first two peers (pins sit at the top of _peer_keys)
    g.peers[k[0]]["fav"] = True
    g.peers[k[1]]["fav"] = True
    g.selected_idx = 4
    ui_pro.draw_rows(g)
    p3 = find(t, "small", "3")
    p12 = find(t, "small", "12")
    check("unread pills sit right-aligned on line 1",
          p3 is not None and p12 is not None and p3[2] > 200 and p12[2] > 200, repr((p3, p12)))
    check("the pill is inverse to its row", p3[4] == g.BG_DARK)
    check("PINNED and RECENT headers replace repeating stars",
          find(t, "small", "PINNED") is not None and find(t, "small", "RECENT") is not None)
    check("zero star icons drawn on rows",
          not [c for c in t.calls if c[0] == "icon" and c[1] is ui_pro._STAR])
    g.unread[k[0]] = 250
    g._cache = [''] * ui.CACHE_ROWS
    del t.calls[:]
    ui_pro.draw_rows(g)
    check("the count caps at 99", find(t, "small", "99") is not None and find(t, "small", "250") is None)


def test_rows_are_cached():
    g, t = mkui()
    peers(g, 3)
    g.selected_idx = 1
    ui_pro.draw_rows(g)
    del t.calls[:]
    ui_pro.draw_rows(g)
    check("nothing changed: nothing drawn", t.calls == [], repr(t.calls[:3]))
    g.selected_idx = 2
    ui_pro.draw_rows(g)
    drawn = sorted(set(c[3] for c in texts(t)))
    check("moving the selection redraws only the two touched rows",
          drawn == [msg_row_y(0) + 5, msg_row_y(1) + 5], repr(drawn))


def test_short_list_blanks_the_rest():
    g, t = mkui()
    peers(g, 6)
    g.selected_idx = 1
    ui_pro.draw_rows(g)
    for k in list(g._peer_keys)[3:]:
        del g.peers[k]
    g._peer_keys = g._peer_keys[:3]
    del t.calls[:]
    ui_pro.draw_rows(g)
    cleared = [c for c in t.calls if c[0] == "rect" and c[2] == ui_pro.NODE_Y and c[5] == g.BG_DARK and c[4] == ui_pro.NODE_BOT - ui_pro.NODE_Y]
    check("shorter list clears body once before drawing remaining rows", len(cleared) >= 1, repr(cleared))
    check("no stale names are redrawn below slot 1", all(c[3] < msg_row_y(2) for c in texts(t)))


def test_ping_status_on_the_selected_row():
    g, t = mkui()
    peers(g, 2)
    g.add_chat_message(b"\x02" * 16, False, "hello there")
    g.selected_idx = g._peer_keys.index(b"\x01" * 16)
    g._cache = [''] * ui.CACHE_ROWS
    g.ping_status = "ping 1.2s"
    ui_pro.draw_rows(g)
    c = find(t, "small", "ping 1.2s")
    check("ping result replaces the selected row's second line", c is not None and c[2] == ui_pro.PAD_X, repr(c))
    check("the other row still shows its message", any(x[1] == "hello there" for x in texts(t, "small")))


def test_empty_list_and_other_tabs():
    for tab in range(4):
        g, t = mkui()
        g.node_tab = tab
        g._cache = [''] * ui.CACHE_ROWS
        ui_pro.draw_rows(g)
        L = ui._EMPTY[tab]
        got = [c[1].strip() for c in texts(t)]
        check("tab %d: centred _EMPTY lines (no +New pseudo-row)" % tab, got == list(L), repr(got))
    g, t = mkui()
    g.add_shell_node(b"\x07" * 16, name="box", hops=1)
    g.node_tab = ui.TAB_SSH
    g.ssh_idx = 1
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    bn = find(t, "text", "box")
    bh = find(t, "small", "1 hop")
    check("the SSH tab draws airy 1-line rows (name + hops on same row)",
          bn is not None and bh is not None and bn[3] == dir_row_y(0) + 9 and bh[3] == dir_row_y(0) + 11, repr((bn, bh)))


def test_msg_line_two_is_the_last_message():
    g, t = mkui()
    peers(g, 2)
    k = b"\x01" * 16
    g.add_chat_message(k, False, "see you at nine")
    g.unread[k] = 2
    g.selected_idx = 2
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    c = find(t, "small", "see you at nine")
    check("MSG line 2 is the last message", c is not None and c[2] == ui_pro.PAD_X and c[3] == msg_row_y(0) + 24, repr(c))
    check("...and not the hash", find(t, "small", k.hex()[:8]) is None)
    check("no timestamps in MSG list (only unread pill + preview)",
          not any(x[1] == "now" for x in texts(t, "small")), repr(texts(t, "small")))


def test_net_line_two_is_hops():
    g, t = mkui()
    g.add_nomad_node(b"\x09" * 16, name="nodeA", hops=3)
    g.node_tab = ui.TAB_NET
    g.net_idx = 1
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    check("NET 1-line row shows 3 hops right-aligned", find(t, "small", "3 hops") is not None)


def test_open_sheet_shows_hash_and_route():
    g, t = mkui()
    key = b"\xaa\xcf\x70\x98" + b"\x01" * 12
    g.add_peer(key, "alice", hops=3)
    g.peers[key]["seen"] = _time.time() - 660
    g.node_tab = ui.TAB_MSG
    g.selected_idx = g._peer_keys.index(key)
    g._sheet = ui.TAB_MSG
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    c = find(t, "small", "aacf7098  3 hops 11min")
    check("an open sheet on MSG shows hash and route on line 2", c is not None, repr(texts(t, "small")))


def test_sheet_row_shows_ping_result():
    g, t = mkui()
    peers(g, 1)
    g.selected_idx = 1
    g.ping_status = "ping 1.2s"
    g._sheet = ui.TAB_MSG
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    check("ping beats the sheet line", find(t, "small", "ping 1.2s") is not None)


def test_new_row():
    # Concept 3 moves + New into the floating bottom dock pill (+ New · N heard)
    g, t = mkui()
    peers(g, 2)
    g._heard[ui.TAB_MSG].update(range(21))
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_toolbar(g)
    check("dock shows + New label", find(t, "text", "+ New") is not None)
    check("...and heard count inside the pill", find(t, "small", " \xfa 21 heard") is not None, repr(texts(t, "small")))
    check("dock shows Menu right pill", find(t, "small", "Menu") is not None)
    g._heard[ui.TAB_MSG].clear()
    del t.calls[:]
    ui_pro.draw_toolbar(g)
    check("with nothing heard dock shows clean + New only",
          find(t, "text", "+ New") is not None and not any("heard" in c[1] for c in texts(t, "small")))
    g._heard[ui.TAB_MSG].update(range(150))
    del t.calls[:]
    ui_pro.draw_toolbar(g)
    check("the heard count caps at 99+", find(t, "small", " \xfa 99+ heard") is not None)
    del t.calls[:]
    ui_pro.draw_toolbar(g)
    check("unchanged dock is cached", t.calls == [])
    g.node_tab = ui.TAB_NET
    del t.calls[:]
    ui_pro.draw_toolbar(g)
    check("NET dock says + Find", find(t, "text", "+ Find") is not None)


def test_one_real_row_has_no_empty_lines():
    for tab in range(4):
        g, t = mkui()
        peers(g, 1, tab)
        if tab == ui.TAB_NET:
            g.add_nomad_node(b"\x09" * 16, name="nodeA", hops=1)
        elif tab == ui.TAB_SSH:
            g.add_shell_node(b"\x07" * 16, name="box", hops=1)
        elif tab == ui.TAB_RRC:
            g._rrc_keys = [ui._NEW, b"\x05" * 16]
            g.rrc_hubs[b"\x05" * 16] = {"name": "hub", "hops": 1}
        g._cache = [''] * ui.CACHE_ROWS
        ui_pro.draw_rows(g)
        got = " ".join(c[1] for c in texts(t))
        check("tab %d: one real row draws no empty-tab lines" % tab,
              not any(l in got for l in ui._EMPTY[tab]), repr(got))


def test_only_new_row_draws_the_empty_lines():
    g, t = mkui()
    g._peer_keys = [ui._NEW]
    g.node_tab = ui.TAB_MSG
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_rows(g)
    L = ui._EMPTY[ui.TAB_MSG]
    check("empty tab shows the centred prompt",
          all(any(c[1].strip() == s for c in texts(t)) for s in L), repr([c[1] for c in texts(t)]))


def test_draw_node_list_uses_the_pro_rows():
    g, t = mkui()
    peers(g, 2)
    g.draw_node_list()
    check("ui.draw_node_list hands over", find(t, "text", "peer00") is not None and find(t, "text", "peer00")[3] == msg_row_y(1) + 5)
    sb = [c for c in t.calls if c[0] == "rect" and c[1] == ui.SBAR_X]
    check("a scroll lane is cleared beside the list", sb and sb[0][2] == ui_pro.NODE_Y and sb[0][4] == ui_pro.NODE_BOT - ui_pro.NODE_Y, repr(sb[:1]))


# --- Task 3: tab bar and dock ---------------------------------------------------

def test_tab_bar():
    print("tab bar / dock")
    g, t = mkui()
    peers(g, 3)
    g.unread[g._peer_keys[1]] = 1
    g.node_tab = ui.TAB_NET
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_tab_bar(g)
    check("no counts crammed into tabs", texts(t) == [], repr(texts(t)))
    icons = [c for c in t.calls if c[0] == "icon"]
    check("one icon per tab", len(icons) == 4)
    check("each icon sits in its own 60 px cell", [c[2] // 60 for c in icons] == [0, 1, 2, 3])
    check("active tab (NET) icon is paper on rounded ink pill", icons[1][4] == g.BG_DARK and icons[0][4] != g.BG_DARK, repr(icons))
    check("no full-width top or bottom borders on tab bar",
          not any(c[0] == "rect" and c[3] == 240 and c[4] == 1 and c[5] != g.BG_DARK for c in t.calls))
    del t.calls[:]
    ui_pro.draw_tab_bar(g)
    check("cached: an unchanged bar draws nothing", t.calls == [])
    g._draw_tab_bar()
    check("ui._draw_tab_bar hands over (still cached)", t.calls == [])


def test_toolbar():
    g, t = mkui()
    peers(g, 2)
    ui_pro.draw_toolbar(g)
    z = g._hint_zones
    check("two floating dock zones: + New (l) and Menu", [k for _, _, _, k in z] == [b'l', "menu"], repr(z))
    check("zones cover full width cleanly", z[0][1] == 0 and z[0][2] == z[1][1] and z[1][2] == 240, repr(z))
    check("zones belong to the node list", all(s == ui.STATE_NODES for s, _, _, _ in z))
    check("Menu label inside dock band",
          find(t, "small", "Menu") is not None and all(ui_pro.DOCK_Y <= c[3] < 320 for c in texts(t, "small")))
    del t.calls[:]
    ui_pro.draw_toolbar(g)
    check("cached", t.calls == [])


def test_no_body_frame_on_the_pro_list():
    g, t = mkui()
    peers(g, 2)
    g._draw_frame()
    check("the old body frame is not drawn over the tab bar and toolbar", t.calls == [], repr(t.calls[:2]))
    g.state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_RADIO
    g._draw_frame()
    check("other screens keep it (a Setup sub-page here; Setup's main page has its own rules too)", len(t.calls) > 0)


# --- Task 4: top bar --------------------------------------------------------------

def nav(g, t, clock="09:41", valid=True):
    ui._clock_valid = lambda: valid
    ui._fmt_clock = lambda: clock
    g._cache[0] = ''
    del t.calls[:]
    ui_pro.draw_navbar(g)
    return [c for c in texts(t, "small")]


def test_pro_band_two_slots():
    print("top bar: two slots")
    for state, link, lora, want_icons, want_text in (("up", True, False, [ui._WIFI], None), ("no_server", False, True, [ui._WIFI_BANG, ui._ANTENNA], "snr 7"),
                                                     ("no_server", True, True, [ui._WIFI_BANG], None), ("off", False, True, [ui._ANTENNA], "snr 7")):
        g, t = mkui()
        g.state = ui.STATE_NODES
        g.set_backbone_state(state, "home", "", link=link)
        g.lora_online = lora
        g.rssi, g.snr = (-80, 7) if lora else (None, 0)
        g.draw_navbar()
        icons = [c[1] for c in t.calls if c[0] == "icon"]
        check("band %s/%s icons" % (state, lora), icons == want_icons, repr(icons))
        small = [c[1] for c in texts(t, "small")]
        check("band %s/%s text" % (state, lora), (want_text in small) if want_text else not any(s.startswith("snr") for s in small), repr(small))


def test_navbar_clock_right_no_name():
    print("top bar")
    g, t = mkui()
    g.node_name = "MyDeck"
    g.bat_v = 3.9
    g.lora_online = True
    g.rssi = -80
    g.snr = 7
    s = nav(g, t)
    strs = [c[1] for c in s]
    check("voltage on the left", "3.9V" in strs)
    check("the node name is not drawn", not any("MyDeck" in x for x in strs), repr(strs))
    clk = [c for c in s if c[1] == "09:41"][0]
    check("the clock ends 4 px from the right edge",
          clk[2] + 5 * ui_pro.SW == ui.SCREEN_W - 4, repr(clk))
    snr = [c for c in s if c[1] == "snr 7"][0]
    check("radio state sits between the battery and the clock", 4 * ui.CHAR_W + 5 * ui_pro.SW < snr[2] < clk[2], repr(snr))
    s = nav(g, t, valid=False)
    check("no valid clock: dashes where it goes", [c[1] for c in s if c[2] == XC] == ["--:--"], repr([c[1] for c in s]))
    g.announce_flash = _clock[0]
    s = nav(g, t)
    fl = [c for c in s if ">>>" in c[1]]
    check("the announce flash sits left of the clock, past the radio group", len(fl) == 1 and fl[0][1] == ">>>" and fl[0][2] < snr[2], repr(fl))
    del t.calls[:]
    g.draw_navbar()
    check("ui.draw_navbar hands over and is cached", t.calls == [], repr(t.calls[:2]))


def _pro_hdr(state, link, lora=True, snr=7, **kw):
    g, t = mkui()
    g.set_backbone_state(state, "home", "", link=link)
    g.lora_online = lora
    g.rssi, g.snr = (-80, snr) if lora else (None, 0)
    for k, v in kw.items():
        setattr(g, k, v)
    s = nav(g, t)
    return g, t, [(c[1], c[2]) for c in s], dict((id(c[1]), c[2]) for c in t.calls if c[0] == "icon")


XC = ui.SCREEN_W - 4 - 5 * 6


def test_pro_header_lone_wifi():
    print("header: lone WiFi")
    g, t, tx, ic = _pro_hdr("up", True)
    check("fan next to the clock, no antenna", ic == {id(ui._WIFI): XC - 27}, repr(ic))
    check("clock at x_clock", ("09:41", XC) in tx, repr(tx))


def test_pro_header_lone_lora():
    print("header: lone LoRa")
    g, t, tx, ic = _pro_hdr("off", False)
    x = [x for s, x in tx if s == "snr 7"][0]
    check("snr ends 10 px before the clock", x + 5 * 6 == XC - 10, repr(tx))


def test_pro_header_both_icons():
    print("header: both icons")
    g, t, tx, ic = _pro_hdr("connecting", False)
    x = [x for s, x in tx if s == "snr 7"][0]
    check("fan at x_clock - 27", ic.get(id(ui._WIFI_BANG)) == XC - 27, repr(ic))
    check("text ends at x_clock - 37", x + 5 * 6 == XC - 37, repr(tx))


def test_pro_header_status_centred_icons_stay():
    print("header: status centred")
    g, t, tx, ic = _pro_hdr("off", False, transfer_progress=(3, 12))
    check("RX centred", ("RX 3/12", (ui.SCREEN_W - 7 * 6) // 2) in tx, repr(tx))
    check("antenna drawn, no snr", id(ui._ANTENNA) in ic and not any(s.startswith("snr") for s, _ in tx), repr((ic, tx)))


def test_pro_header_fail_centred():
    print("header: FAIL centred")
    g, t, tx, ic = _pro_hdr("off", False, lora=False)
    check("FAIL centred", ("FAIL", (ui.SCREEN_W - 4 * 6) // 2) in tx, repr(tx))
    check("antenna drawn, no snr", id(ui._ANTENNA) in ic and not any(s.startswith("snr") for s, _ in tx), repr((ic, tx)))


def test_pro_header_unsynced_clock_and_no_name():
    print("header: unsynced clock, no name")
    g, t = mkui()
    g.node_name = "MyDeck"
    g.lora_online = True
    s = nav(g, t, valid=False)
    check("dashes at x_clock", ("--:--", XC) in [(c[1], c[2]) for c in s], repr(s))
    check("no node name", not any("MyDeck" in c[1] for c in s))


def test_pro_header_long_status_drops_the_antenna():
    print("header: long status beside both icons")
    g, t, tx, ic = _pro_hdr("connecting", False, _audio_status="decode 12s audio")
    check("antenna not drawn, fan drawn", id(ui._ANTENNA) not in ic and id(ui._WIFI_BANG) in ic, repr(ic))
    check("status whole", ("[decode 12s audio]", (ui.SCREEN_W - 18 * 6) // 2) in tx, repr(tx))


def test_pro_header_reports_the_painted_audio_status():
    print("header: audio_status_shown follows the painted middle")
    g, t, tx, ic = _pro_hdr("off", False, _audio_status="playing")
    check("painted status reported", g.audio_status_shown(), repr(tx))
    g._audio_status = "decode 3s audio"
    check("a new status is not shown until painted", not g.audio_status_shown())
    nav(g, t)
    check("shown after the next paint", g.audio_status_shown())


def test_pro_header_announce_hides_during_status():
    print("header: announce")
    g, t, tx, ic = _pro_hdr("off", False, announce_flash=_clock[0])
    check("shown with no status", any(s == ">>>" for s, _ in tx), repr(tx))
    g, t, tx, ic = _pro_hdr("off", False, announce_flash=_clock[0], _audio_status="sending")
    check("hidden during a status", not any(s == ">>>" for s, _ in tx), repr(tx))


def test_pro_header_middle_repaints_without_the_battery():
    print("header: battery and middle caches stay apart")
    g, t = mkui()
    g.lora_online = True
    nav(g, t)
    del t.calls[:]
    g.snr = 3
    g.rssi = -90
    ui_pro.draw_navbar(g)
    check("a snr change does not repaint the battery", not [c for c in t.calls if c[0] == "rect" and c[1] == 1 and c[2] == 4], repr(t.calls[:3]))


# --- Task 5: the sheet ------------------------------------------------------------

def test_sheet_items_per_tab():
    print("sheet")
    g, t = mkui()
    peers(g, 3)
    check("MSG: open, pin/unpin, ping, delete",
          [i[0] for i in ui_pro.sheet_items(g)] == ["Open chat", "Pin / Unpin", "Ping", "Delete"])
    g.node_tab = ui.TAB_NET
    check("NET: open, pin/unpin, delete",
          [i[0] for i in ui_pro.sheet_items(g)] == ["Open page", "Pin / Unpin", "Delete"])
    g.node_tab = ui.TAB_SSH
    check("SSH", ui_pro.sheet_items(g)[0][0] == "Open shell")
    g.node_tab = ui.TAB_RRC
    check("RRC", ui_pro.sheet_items(g)[0][0] == "Open hub")
    ui_pro.menu_open(g)
    check("Menu sheet: Announce, Setup", [i[0] for i in ui_pro.sheet_items(g)] == ["Announce", "Setup"])


def test_sheet_open_draw_close():
    g, t = mkui()
    peers(g, 3)
    g.selected_idx = 1
    g.draw_node_list()
    check("opens on a list with rows", ui_pro.sheet_open(g) is True and g._sheet == ui.TAB_MSG and g.dirty)
    y0, n = ui_pro.sheet_rect(g)
    check("four 32 px items, bottom-aligned above the close strip", n == 4 and y0 == ui_pro.TOOL_Y - 4 * 32, "%d %d" % (y0, n))
    del t.calls[:]
    g.draw_node_list()
    labels = [c for c in texts(t) if c[1] in ("Open chat", "Pin / Unpin", "Ping", "Delete")]
    check("items drawn top to bottom at 32 px", [c[3] - (c[3] - y0) % 32 for c in labels] == [y0, y0 + 32, y0 + 64, y0 + 96], repr([c[3] for c in labels]))
    keys = [c[1] for c in texts(t, "small")]
    check("each item names its key", all(k in keys for k in ("Enter", "F", "P", "D")), repr(keys))
    check("the bottom line explains how to close", any("close" in k for k in keys))
    z = [k for _, _, _, k in g._hint_zones]
    check("the only footer zone left is close", z == [b'\x08'], repr(z))
    del t.calls[:]
    g.draw_node_list()
    check("cached while nothing changes", t.calls == [], repr(t.calls[:2]))
    check("close", ui_pro.sheet_close(g) is True and g._sheet is None)
    del t.calls[:]
    g.draw_node_list()
    check("the rows and floating dock come back",
          find(t, "small", "Menu") is not None and find(t, "text", "+ New") is not None)
    g2, t2 = mkui()
    check("refuses row sheet on an empty list", ui_pro.sheet_open(g2) is False and g2._sheet is None)
    check("menu sheet still opens on an empty list", ui_pro.menu_open(g2) is True and g2._sheet == "menu")
    ui_pro.sheet_close(g2)
    g2._find = True
    check("refuses while Find is open", ui_pro.sheet_open(g2) is False and ui_pro.menu_open(g2) is False)


def test_sheet_keeps_the_row_visible():
    g, t = mkui()
    peers(g, 14)
    g.selected_idx = 6
    g.node_scroll = 1
    ui_pro.sheet_open(g)
    y0, n = ui_pro.sheet_rect(g)
    items, _ = ui_pro._node_layout(g, y0)
    vis_idxs = [d[0] for k, _, _, d in items if k == "row"]
    check("the list scrolls so the selected row stays visible above the sheet",
          6 in vis_idxs, "vis %r scroll %d" % (vis_idxs, g.node_scroll))
    ui_pro.sheet_close(g)
    check("closing puts the scroll back", g.node_scroll == 1, str(g.node_scroll))
    g.selected_idx = 1
    ui_pro.sheet_open(g)
    check("a row already above the sheet does not scroll", g.node_scroll == 1)


def test_sheet_actions():
    g, t = mkui()
    peers(g, 3)
    g.selected_idx = 2
    seen = []
    clicks = []
    g.handle_key = lambda k: seen.append(bytes(k)) or True
    g.nav_event = lambda n: clicks.append(n)
    ui_pro.sheet_open(g)
    ui_pro.sheet_act(g, 0)
    check("Open is the click, with the sheet already closed", clicks == ["click"] and g._sheet is None, repr(clicks))
    for i, k in ((1, b'f'), (2, b'p'), (3, b'd')):
        ui_pro.sheet_open(g)
        ui_pro.sheet_act(g, i)
        check("item %d presses %r" % (i, k), seen[-1] == k and g._sheet is None, repr(seen))
    ui_pro.sheet_open(g)
    ui_pro.sheet_act(g, 9)
    check("an item index past the end just closes", g._sheet is None and len(seen) == 3)


def test_sheet_keys():
    g, t = mkui()
    peers(g, 3)
    g.selected_idx = 1
    fav = []
    g._favorite = lambda kind=None: fav.append(kind)
    ui_pro.sheet_open(g)
    g.handle_key(b'\x08')
    check("Backspace closes the sheet and does nothing else", g._sheet is None and g.state == ui.STATE_NODES)
    ui_pro.sheet_open(g)
    g.handle_key(b'f')
    check("F closes the sheet and still favourites the row", g._sheet is None and fav == ["peer"], repr(fav))
    ui_pro.sheet_open(g)
    g.nav_event("down")
    g.handle_trackball()
    check("an arrow closes the sheet and moves the selection", g._sheet is None and g.selected_idx == 2, str(g.selected_idx))
    ui_pro.sheet_open(g)
    g._switch_tab(ui.TAB_NET)
    g.draw_node_list()
    check("a tab switch drops the sheet", g._sheet is None)
    g._switch_tab(ui.TAB_MSG)
    ui_pro.sheet_open(g)
    g.state = ui.STATE_SETTINGS
    g.draw()
    check("leaving the list drops the sheet", g._sheet is None)



# --- review fixes -------------------------------------------------------------

def test_small_text_is_ui_pros_own_6x12():
    print("review: the Pro's small font")
    g, t = mkui()
    check("ui.py's own small font on the Pro is the 8x16 main font", g.SW == 8 and g.SH == 16, "%d %d" % (g.SW, g.SH))
    check("ui_pro measures with 6x12", ui_pro.SW == 6 and ui_pro.SH == 12)
    peers(g, 3)
    k = g._peer_keys[1:]
    g.peers[k[0]]["hops"] = 12
    g.peers[k[0]]["rssi"] = -102
    g.peers[k[0]]["seen"] = _time.time() - 50 * 60
    g.unread[k[1]] = 12
    g.draw_navbar()
    ui_pro.draw_node_list(g)
    g.selected_idx = 1
    ui_pro.sheet_open(g)
    ui_pro.draw_node_list(g)
    check("nothing in ui_pro goes through ui._sdraw", texts(t, "big") == [], repr(texts(t, "big")[:2]))
    sm = texts(t, "small")
    info = [c for c in sm if k[0].hex()[:8] in c[1]]
    check("the sheet line (hash + route) fits cleanly inside the card",
          len(info) == 1 and info[0][2] + len(info[0][1]) * ui_pro.SW <= ui_pro.RIGHT_X, repr(info))
    p12 = find(t, "small", "12")
    check("a two-digit unread pill stays inside the right edge",
          p12 is not None and p12[2] + 2 * ui_pro.SW + 5 <= ui_pro.RIGHT_X, repr(p12))
    a = find(t, "small", "tap outside to close")
    b = find(t, "small", "(BKSP)close")
    check("the sheet's footer texts do not overlap",
          a is not None and b is not None and a[2] + len(a[1]) * ui_pro.SW < b[2], repr((a, b)))


def _visible(g):
    ia = ui_pro.cur(g)[0]
    sel = getattr(g, ia)
    items, _ = ui_pro._node_layout(g, ui_pro.NODE_BOT)
    return sel in [d[0] for k, _, _, d in items if k == "row"]


def test_top_row_has_no_sheet():
    print("the + New row has no sheet")
    for tab in range(4):
        g, t = mkui()
        g.node_tab = tab
        check("empty tab %d: nothing to open a sheet on" % tab, ui_pro.sheet_open(g) is False and g._sheet is None)
    g, t = mkui()
    peers(g, 1)
    check("cursor on + New: no sheet", ui_pro.sheet_open(g) is False and g._sheet is None)
    g.selected_idx = 1
    check("cursor on a peer: the sheet opens", ui_pro.sheet_open(g) is True and g._sheet == ui.TAB_MSG)
    g.forget_routes()                      # an interface switch, under the open sheet
    ui_pro.draw_node_list(g)
    check("a link change leaves the row, so the sheet stays up", g._sheet == ui.TAB_MSG)
    g.delete_selected()
    ui_pro.draw_node_list(g)
    check("the list emptying under an open sheet closes it", g._sheet is None)


def test_selection_stays_in_the_window():
    print("review: the window follows the selection whoever moved it")
    g, t = mkui()
    peers(g, 12)
    g.node_scroll, g.selected_idx = 4, 11
    g.handle_key(b'd')
    ui_pro.draw_node_list(g)
    check("after a delete at the bottom", _visible(g), "%d %d" % (g.selected_idx, g.node_scroll))
    g, t = mkui()
    peers(g, 12)
    g.node_scroll, g.selected_idx = 1, 10
    ui_pro.draw_node_list(g)
    check("a selection below the window is scrolled to", _visible(g) and g.node_scroll == 6, str(g.node_scroll))
    g.node_scroll, g.selected_idx = 8, 2
    ui_pro.draw_node_list(g)
    check("a selection above the window is scrolled to", _visible(g) and g.node_scroll == 2, str(g.node_scroll))
    g.node_scroll, g.selected_idx = 10, 12
    ui_pro.draw_node_list(g)
    check("the window never runs past the end (keeps 5 full rows)", g.node_scroll == 8, str(g.node_scroll))
    g.node_scroll, g.selected_idx = 4, 6
    ui_pro.draw_node_list(g)
    check("a visible selection is left where it is", g.node_scroll == 4)
    g.selected_idx = 7
    ui_pro.sheet_open(g)
    sc = g.node_scroll
    ui_pro.draw_node_list(g)
    check("the sheet's own scroll is not fought", g.node_scroll == sc and g._sheet is not None)


def test_find_clears_the_toolbar_band():
    print("review: Find over the Pro list")
    g, t = mkui()
    peers(g, 3)
    ui_pro.draw_node_list(g)
    g.handle_key(b'l')
    del t.calls[:]
    ui_pro.draw_node_list(g)
    band = [c for c in t.calls if c[0] == "rect" and c[1] == 0 and c[2] <= ui_pro.TOOL_Y
            and c[2] + c[4] >= ui.INPUT_Y and c[3] == ui.SCREEN_W and c[5] == g.BG_DARK]
    check("opening Find clears the toolbar's rule and icon tops", len(band) >= 1, repr(t.calls[:6]))
    del t.calls[:]
    ui_pro.draw_node_list(g)
    band = [c for c in t.calls if c[0] == "rect" and c[2] == ui_pro.TOOL_Y]
    check("...once, not on every draw", band == [], repr(band))


def test_lane_repaint_reaches_the_panel_edge():
    g, t = mkui()
    peers(g, 12)
    ui_pro.draw_node_list(g)
    lane = [c for c in t.calls if c[0] == "rect" and c[1] == ui.SBAR_X and c[5] == g.BG_DARK]
    check("the lane's clear runs to x 239 (Find inks its selected row that far)",
          len(lane) == 1 and lane[0][1] + lane[0][3] == ui.SCREEN_W, repr(lane))


def test_icons_have_the_designs_proportions():
    print("review: icons")
    # The canvas draws tab icons in a 14 px square and toolbar / sheet icons
    # in an 11..13 px square. Hand-drawn 7 px tall ones looked squashed.
    for ic in ui._TAB_ICONS:
        check("tab icon %dx%d fills its square" % ic[:2], 12 <= ic[0] <= 14 and 11 <= ic[1] <= 14)
    for ic, label, key in ui_pro._TOOLS:
        check("%s icon %dx%d is square" % ((label,) + ic[:2]), ic[0] == 11 and 10 <= ic[1] <= 11)
    check("the row's star is 12x12", ui_pro._STAR[:2] == (12, 12))
    g, t = mkui()
    for tab in (0, 1, 2, 3):
        g.node_tab = tab
        for label, kl, key, ic in ui_pro.sheet_items(g):
            check("sheet icon for %s (%dx%d)" % ((label,) + ic[:2]), 11 <= ic[0] <= 14 and 9 <= ic[1] <= 14)
    g, t = mkui()
    peers(g, 2)
    ui_pro.draw_tab_bar(g)
    ui_pro.draw_toolbar(g)
    ic = [c for c in t.calls if c[0] == "icon"]
    check("tab icons stay inside the tab bar",
          all(ui_pro.NODE_TAB_Y < c[3] and c[3] + c[1][1] < ui_pro.NODE_Y for c in ic if c[3] < ui_pro.NODE_Y))
    check("toolbar icons stay inside the toolbar",
          all(ui_pro.TOOL_Y < c[3] and c[3] + c[1][1] <= ui.SCREEN_H for c in ic if c[3] >= ui_pro.TOOL_Y))

# --- piece B: chat ------------------------------------------------------------

PEER = b"\x07" * 16


def mkchat(name="Alex"):
    g, t = mkui()
    g.add_peer(PEER, name, hops=1)
    g.selected_peer = PEER
    g.state = ui.STATE_CHAT
    g.chat_scroll = 0
    g.chat_cursor = -1
    g._cache = [''] * ui.CACHE_ROWS
    ui._fmt_time = lambda ts: "09:%02d" % (int(ts) // 60 % 60)
    return g, t


def say(g, mine, text, at=0, status=0, image=None, audio=None):
    """Add a message stamped `at` seconds into the fake hour."""
    mid = g.add_chat_message(PEER, mine, text, status=status, image=image, audio=audio)
    h = g.chat_history[PEER]
    m = h[-1]
    h[-1] = (m[0], m[1], at, m[3], m[4], m[5], m[6])
    g._invalidate_chat_lines()
    return mid


def kinds(rows):
    return [r[0] for r in rows]


def test_chat_blocks():
    print("chat: blocks (Concept 3)")
    P = ui_pro
    g, t = mkchat()
    say(g, False, "got it, 73", at=60)
    r = g._build_chat_lines()
    check("one short message is one K_TEXT item with centered time header",
          kinds(r) == [P.K_TEXT] and r[0][2] == ("got it, 73",) and r[0][7] == "09:01", repr(r))
    g, t = mkchat()
    say(g, False, "hey, are you on the mesh tonight? asking for a friend", at=0)
    r = g._build_chat_lines()
    check("wrapping peer message keeps lines inside one item, no name prefix",
          kinds(r) == [P.K_TEXT] and len(r[0][2]) >= 2 and all(len(l) <= P.PEER_COLS for l in r[0][2]), repr(r))
    g, t = mkchat()
    say(g, False, "one", at=0)
    say(g, False, "two", at=30)
    r = g._build_chat_lines()
    check("same-sender burst: time only on first item, no turn flag on second",
          kinds(r) == [P.K_TEXT, P.K_TEXT] and r[0][7] == "09:00" and r[1][7] == "" and not (r[1][4] & P.F_TURN), repr(r))
    say(g, True, "yes", at=40)
    say(g, False, "ok", at=50)
    r = g._build_chat_lines()
    check("speaker switch sets F_TURN flag",
          bool(r[2][4] & P.F_TURN) and bool(r[3][4] & P.F_TURN) and r[2][1] is True, repr(r))
    g, t = mkchat()
    say(g, False, "one", at=0)
    say(g, False, "two", at=0 + P.BLOCK_GAP + 1)
    r = g._build_chat_lines()
    check("ten minutes of silence stamps a new centered time header",
          r[0][7] == "09:00" and r[1][7] == "09:10", repr(r))
    g, t = mkchat()
    say(g, False, "a\nb", at=0)
    r = g._build_chat_lines()
    check("typed line breaks are kept", r[0][2] == ("a", "b"), repr(r))
    g, t = mkchat()
    ui._fmt_time = lambda ts: ""
    say(g, False, "hi", at=0)
    check("no time header before the clock is set", g._build_chat_lines()[0][7] == "")


def test_chat_blocks_media_and_status():
    P = ui_pro
    g, t = mkchat()
    say(g, False, "[image 12k jpg] nice shot", at=0, image=b"jpg")
    r = g._build_chat_lines()
    check("image with text: compact K_IMG pill + K_TEXT item",
          kinds(r) == [P.K_IMG, P.K_TEXT] and r[0][5] == "12k" and r[1][2] == ("nice shot",), repr(r))
    g, t = mkchat()
    mid = say(g, True, "[voice 3s]", at=0, status=2, audio=b"c2")
    r = g._build_chat_lines()
    check("voice only, mine: single K_VOICE pill formatted as 0:03 with Delivered status",
          kinds(r) == [P.K_VOICE] and r[0][5] == "0:03" and r[0][6] == 2 and r[0][3] == mid, repr(r))
    g, t = mkchat()
    say(g, True, "first", at=0, status=2)
    say(g, True, "second", at=10, status=2)
    r = g._build_chat_lines()
    check("consecutive outgoing messages show delivery status only on the last item",
          r[0][6] == 0 and r[1][6] == 2, repr(r))
    g, t = mkchat()
    say(g, False, "[image 9k] [voice 2s]", at=0, image=b"j", audio=b"a")
    r = g._build_chat_lines()
    check("image and voice in one message: two single-row pills",
          kinds(r) == [P.K_IMG, P.K_VOICE] and r[0][5] == "9k" and r[1][5] == "0:02", repr(r))
    g, t = mkchat()
    say(g, False, "[image 12k", at=0, image=b"j")
    check("a marker with no closing bracket still makes a pill", kinds(g._build_chat_lines()) == [P.K_IMG])
    g, t = mkchat()
    say(g, False, "hello", at=0)
    a = g._build_chat_lines()
    check("the list is cached until invalidated", g._build_chat_lines() is a)


def test_chat_header_and_rows():
    print("chat: drawing (Concept 3)")
    P = ui_pro
    g, t = mkchat()
    say(g, False, "hey, are you on the mesh tonight?", at=0)
    say(g, True, "yes", at=30, status=2)
    ui_pro.draw_chat(g)
    hd = find(t, "text", "< Alex")
    check("header: '< name' in normal font, no top border",
          hd is not None and hd[2] == P.CHAT_PAD_X and 20 <= hd[3] < 43, repr(hd))
    hs = find(t, "small", PEER.hex()[:8])
    check("header: bare hash right-aligned (no brackets)",
          hs is not None and hs[2] + 8 * P.SW == P.CHAT_RIGHT_X, repr(hs))
    check("header: single inset hairline closes the band",
          any(c[0] == "rect" and c[1] == P.CHAT_PAD_X and c[2] == 43 and c[3] == 216 and c[4] == 1 for c in t.calls))
    check("zero vertical side rails drawn in chat body",
          not any(c[0] == "rect" and c[3] == 2 and c[4] >= 16 and c[1] in (0, 233) for c in t.calls))
    tm = find(t, "small", "09:00")
    check("centered quiet time header", tm is not None and 90 < tm[2] < 130, repr(tm))
    pt = next((c for c in texts(t) if c[1].startswith("hey, are you")), None)
    check("peer text on open paper at x=12", pt is not None and pt[2] == P.CHAT_PAD_X and pt[5] == g.BG_DARK, repr(pt))
    mt = find(t, "text", "yes")
    check("me text in right-aligned solid-ink bubble (paper on ink)",
          mt is not None and mt[2] > 150 and mt[4] == g.BG_DARK and mt[5] == g.NEON_CYAN, repr(mt))
    st = find(t, "small", "Delivered")
    check("single quiet Delivered label beneath outgoing turn", st is not None and st[2] > 150, repr(st))
    check("touch rects recorded as (y, h) tuples", len(g._chat_ys) == 2 and all(isinstance(x, tuple) for x in g._chat_ys), repr(g._chat_ys))
    check("nothing goes through ui._sdraw", texts(t, "big") == [])
    check("there is no bold text path", not hasattr(ui_pro, "_bold") and not hasattr(ui_pro, "_Bold"))
    del t.calls[:]
    ui_pro.draw_chat(g)
    check("a second draw of the same thread draws nothing", t.calls == [], repr(t.calls[:3]))


def test_chat_cursor_and_updates():
    P = ui_pro
    g, t = mkchat()
    mid = say(g, True, "first", at=0, status=1)
    say(g, False, "second", at=10)
    ui_pro.draw_chat(g)
    del t.calls[:]
    g.chat_cursor = 1
    ui_pro.draw_chat(g)
    check("moving cursor redraws only the focused item", find(t, "text", "second") is not None and find(t, "text", "first") is None)
    del t.calls[:]
    g.chat_cursor = -1
    ui_pro.draw_chat(g)
    del t.calls[:]
    h = g.chat_history[PEER]
    i = g._msg_index(h, mid)
    m = h[i]
    h[i] = (m[0], m[1], m[2], 2, m[4], m[5], m[6])
    g._invalidate_chat_lines()
    ui_pro.draw_chat(g)
    check("a status change redraws only its own item with Delivered",
          find(t, "small", "Delivered") is not None and find(t, "text", "second") is None)
    g, t = mkchat()
    for k in range(25):
        say(g, bool(k % 2), "line %d" % k, at=k)
    ui_pro.draw_chat(g)
    shown = [c[1] for c in texts(t) if c[1].startswith("line ")]
    check("long thread anchors at the bottom showing newest messages", len(shown) >= 5 and shown[-1] == "line 24", repr(shown[-3:]))
    check("scroll thumb drawn", any(c[0] == "rect" and c[1] == ui.SBAR_X and c[5] == g.DIM_CYAN for c in t.calls))
    g.chat_scroll = 99
    ui_pro.draw_chat(g)
    check("scroll clamps to chat_max_scroll", g.chat_scroll == g._chat_max_scroll() and g.chat_scroll > 0, str(g.chat_scroll))
    del t.calls[:]
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_chat(g)
    shown = [c[1] for c in texts(t) if c[1].startswith("line ")]
    check("oldest message reaches the top when fully scrolled", shown[0] == "line 0", repr(shown[:2]))


def test_no_body_frame_on_the_pro_chat():
    g, t = mkchat()
    say(g, False, "hi", at=0)
    g._prev_state = g.state
    g.draw()
    arms = [c for c in t.calls if c[0] == "rect" and c[3] == 1 and c[4] == 12]
    check("the body frame's corner arms are not drawn on the Pro chat", arms == [], repr(arms))


def test_chat_tiles():
    print("chat: media pills (Concept 3)")
    P = ui_pro
    g, t = mkchat()
    mid = say(g, False, "[image 12k jpg] nice", at=0, image=b"jpg")
    vid = say(g, True, "[voice 3s]", at=700, status=2, audio=b"c2")
    ui_pro.draw_chat(g)
    ti = find(t, "text", "Photo")
    cap = find(t, "small", "12k")
    check("peer photo pill: single-row outlined pill with Photo + 12k",
          ti is not None and cap is not None and ti[2] < 60 and ti[5] == g.BG_DARK, repr((ti, cap)))
    vt = find(t, "text", "0:03")
    check("me voice pill: right-aligned solid-ink pill with 0:03",
          vt is not None and vt[2] > 140 and vt[4] == g.BG_DARK and vt[5] == g.NEON_CYAN, repr(vt))
    check("no 'tap to play' boilerplate", not any("tap to" in c[1] for c in texts(t, "small")))
    check("image and audio maps recorded cleanly", g._visible_image_lines == {0: mid} and g._visible_audio_lines == {2: vid},
          repr((g._visible_image_lines, g._visible_audio_lines)))
    g.chat_cursor = 0
    opened = []
    g._enter_image_view = lambda m: opened.append(m)
    g._chat_open_cursor_media()
    check("Enter on focused photo pill opens the image", opened == [mid], repr(opened))
    g._image_cache.clear()
    del t.calls[:]
    ui_pro.draw_chat(g)
    check("expired photo degrades to borderless 'Photo expired' strikethrough",
          find(t, "small", "Photo expired") is not None and find(t, "text", "Photo") is None)
    # Test floating composer
    g.on_record_start = lambda: None
    g.cmd_buf = bytearray()
    g.chat_cursor = -1
    g._cache[ui.INPUT_SLOT] = ''
    del t.calls[:]
    g.draw_input()
    check("composer draws Message placeholder + Mic pill",
          find(t, "small", "Message") is not None and [k for _, _, _, k in g._hint_zones] == [b'0'])
    g.cmd_buf = bytearray(b"hello")
    g._cache[ui.INPUT_SLOT] = ''
    del t.calls[:]
    g.draw_input()
    check("typing swaps composer to draft + dedicated send pill",
          find(t, "text", "hello") is not None and [k for _, _, _, k in g._hint_zones] == ["send"])


def test_chat_tile_cut_by_the_window():
    P = ui_pro
    g, t = mkchat()
    mid = say(g, False, "[image 12k]", at=0, image=b"jpg")
    for k in range(12):
        say(g, True, "msg %d" % k, at=100 + k)
    ui_pro.draw_chat(g)
    check("photo scrolled above bottom window is not half-cut", mid not in g._visible_image_lines.values())
    g.chat_scroll = g._chat_max_scroll()
    del t.calls[:]
    ui_pro.draw_chat(g)
    check("scrolling up brings the whole clean photo pill into view",
          find(t, "text", "Photo") is not None and g._visible_image_lines == {0: mid}, repr(g._visible_image_lines))


def test_recording_screen():
    print("recording")
    P = ui_pro
    g, t = mkchat()
    g.state = ui.STATE_RECORDING
    g._rec_warming = False
    g._rec_warm_secs = 0
    g._cache = [''] * ui.CACHE_ROWS
    ui_pro.draw_recording(g)
    ti = find(t, "text", "* Recording *")
    check("title in the send half", ti is not None and 42 <= ti[3] < 70, repr(ti))
    s = find(t, "text", "tap to SEND")
    c = find(t, "text", "tap to CANCEL")
    check("send above the divider, cancel below", s is not None and c is not None and s[3] + 16 < P.REC_MID < c[3], repr((s, c)))
    check("the divider", any(x[0] == "rect" and x[2] == P.REC_MID and x[4] == 1 and x[3] > 200 for x in t.calls))
    disc = [x for x in t.calls if x[0] == "rect" and x[4] == 1 and x[2] < P.REC_MID and x[3] >= 50]
    check("a filled disc in the send half", len(disc) >= 8, str(len(disc)))
    f = [x for x in texts(t) if "BKSP=cancel" in x[1]]
    check("footer names the Pro's keys", len(f) == 1 and "Enter=send" in f[0][1] and "Esc" not in f[0][1] and f[0][3] == ui.INPUT_Y, repr(f))
    check("no stale footer zones", g._hint_zones == [])
    del t.calls[:]
    ui_pro.draw_recording(g)
    check("painted once: a second draw draws nothing", t.calls == [], repr(t.calls[:2]))
    g._rec_warming = True
    g._rec_warm_secs = 2
    ui_pro.draw_recording(g)
    check("warming: the title counts", find(t, "text", "Warming mic... 2s") is not None)
    check("warming: nothing to send yet", find(t, "text", "tap to SEND") is None and find(t, "text", "tap to CANCEL") is not None)
    del t.calls[:]
    g._rec_warm_secs = 3
    ui_pro.draw_recording(g)
    check("a new second redraws the title only", find(t, "text", "Warming mic... 3s") is not None and find(t, "text", "tap to CANCEL") is None)



def test_chat_status_does_not_reflow():
    print("review: chat reflow / widths")
    P = ui_pro
    for text in ("x" * n for n in range(8, 26)):
        shapes = []
        for st in (1, 2, 3, 4, 5, 0):
            g, t = mkchat()
            say(g, True, text, at=0, status=st)
            shapes.append(kinds(g._build_chat_lines()))
        if any(s != shapes[0] for s in shapes):
            check("a %d-char message keeps its items whatever its status" % len(text), False, repr(shapes))
            break
    else:
        check("my message keeps its items whatever its delivery status", True)
    g, t = mkchat()
    say(g, True, "w" * 60, at=0, status=2)
    r = [x for x in g._build_chat_lines() if x[0] == P.K_TEXT]
    check("my text wraps cleanly inside ME_COLS",
          max(len(ln) for x in r for ln in x[2]) == P.ME_COLS, repr(r))
    g, t = mkchat()
    say(g, False, "w" * 60, at=0)
    r = [x for x in g._build_chat_lines() if x[0] == P.K_TEXT]
    check("the peer's text wraps inside PEER_COLS",
          max(len(ln) for x in r for ln in x[2]) == P.PEER_COLS, repr(r))


# --- piece C: Setup -------------------------------------------------------------

def mksetup():
    g, t = mkui()
    g.state = ui.STATE_SETTINGS
    g._prev_state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_MAIN
    g._settings_idx = 0
    g._settings_scroll = 0
    g.node_name = "Pro"
    g.my_address = "93481a35" * 4
    g.my_identity_hash = "0123456789abcdef" * 2
    g.my_lxma_uri = "lxma://x"
    g.lora_online = True
    g._cache = [''] * ui.CACHE_ROWS
    return g, t


def srow_y(i):
    return ui_pro.LIST_Y + 32 * i


def test_setup_items():
    print("setup: rows")
    P = ui_pro
    g, t = mksetup()
    it = P.setup_items(g)
    check("fifteen rows, one per shown idx", len(it) == 15 == len(P.SETUP_IDX)
          and P.SETUP_IDX == (0, 1, 3, 10, 9, 4, 5, ui._SET_HAPTICS, 6, 7, 8, 11, 2, 12, 14))
    check("labels (transports, feel, behaviour, identity)",
          [x[0] for x in it] == ["WiFi", "Backbone", "LoRa", "LoRa cfg", "Radio stats", "Volume", "Keyboard light",
                                 "Touch feedback", "Announce", "Sleep", "Wake", "Time zone", "Name", "Addr", "Id"],
          repr([x[0] for x in it]))
    check("offline WiFi: 'off' and opens the scan", it[0][1] == "off" and it[0][2] is True, repr(it[0]))
    g._tcp_default = "d.example:4242"
    it = P.setup_items(g)
    check("Backbone shows the saved host, else the default, and always opens its form",
          it[1][1] == "d.example:4242" and it[1][2] is True, repr(it[1]))
    check("name and its marker", it[12][1] == "Pro" and it[12][2])
    check("LoRa online", it[2][1] == "Online" and not it[2][2])
    check("volume bar", it[5][1] == "[" + "#" * g._volume + "." * (10 - g._volume) + "] " + str(g._volume))
    check("sleep / wake / tz come from ui's own labels", it[9][1] == g._timeout_label() and it[10][1] == g._wake_label()
          and it[11][1] == ui._tz_label(g._tz_min))
    check("radio stats and LoRa cfg open pages", it[4][2] and it[3][2] and "SF" in it[3][1])
    check("the hashes are whole and small", it[13][1] == g.my_address and it[13][3] and it[14][1] == g.my_identity_hash and it[14][3])
    check("Addr opens its QR when there is a contact URI", it[13][2] is True and not it[14][2])
    g.set_backbone_state("up", "home", "10.0.0.7")
    g.lora_online = False
    g.my_lxma_uri = None
    it = P.setup_items(g)
    check("backbone up: the name alone (no ip on 30 columns), no marker (a tap disconnects)", it[0][1] == "home" and not it[0][2], repr(it[0]))
    g.set_backbone_state("no_network", "home", "")
    it = P.setup_items(g)
    check("AP lost under the link: 'no network', still no marker (the tap is the disconnect)", it[0][1] == "home, no network" and not it[0][2], repr(it[0]))
    g.set_backbone_state("no_server", "FRITZ!Box 7590 XY Extra", "")
    it = P.setup_items(g)
    check("a long name is cut so the state still fits the 27-column value", it[0][1].endswith(", no server") and len(it[0][1]) <= 27, repr(it[0]))
    g.lora_online = True
    g.set_backbone_state("up", "home", "", link=True)
    it = P.setup_items(g)
    check("LoRa row says paused while the backbone carries", it[2][1] == "paused (backbone)" and not it[2][2], repr(it[2]))
    g.set_backbone_state("up", "home", "10.0.0.7")       # back to the state the checks below assume
    g.lora_online = False
    g.set_backbone_state("up", "home", "")
    g._wifi_connecting = True
    it = P.setup_items(g)
    check("the Pro row too comes from the state alone", it[0][1] == "home", repr(it[0]))
    check("Backbone still offers its form", it[1][2] is True)
    check("LoRa offline says what selecting does", it[2][1].startswith("OFFLINE") and "reset" in it[2][1])
    check("no URI, no QR", not it[13][2])


def test_setup_step():
    P = ui_pro
    g, t = mksetup()
    seen = [0]
    for _ in range(20):
        g._settings_scroll_down()
        if g._settings_idx != seen[-1]:
            seen.append(g._settings_idx)
    check("down walks the shown rows, skipping the hash continuation rows, and stops", seen == list(P.SETUP_IDX), repr(seen))
    seen = [g._settings_idx]
    for _ in range(20):
        g._settings_scroll_up()
        if g._settings_idx != seen[-1]:
            seen.append(g._settings_idx)
    check("up walks them back", seen == list(reversed(P.SETUP_IDX)), repr(seen))
    g._settings_idx = 13
    check("an idx the Pro does not show counts as the row before it", P.SETUP_IDX[P.setup_row(g)] == 12)
    g._settings_scroll_down()
    check("...and steps on from there", g._settings_idx == 14)


def test_setup_draw():
    print("setup: drawing (Concept 3)")
    P = ui_pro
    g, t = mksetup()
    g._settings_idx = 0                    # Radio category (5 items, zero scroll)
    g.draw_settings()
    hd = find(t, "text", "< Setup")
    check("header in the band, normal font", hd is not None and hd[2] == P.PAD_X and 20 <= hd[3] < 44, repr(hd))
    check("3 category pills drawn (Radio, Device, ID)",
          find(t, "small", "Radio") is not None and find(t, "small", "Device") is not None and find(t, "small", "ID") is not None)
    check("no horizontal Excel row rules drawn",
          not any(c[0] == "rect" and c[4] == 1 and c[3] == ui.SBAR_X and c[2] >= P.SETUP_BODY_Y for c in t.calls))
    check("all 5 Radio labels drawn in normal font",
          all(find(t, "text", lbl) is not None for lbl in ("WiFi", "Backbone", "LoRa", "LoRa cfg", "Radio stats")))
    v = find(t, "small", "Online")
    check("short value sits on line 1 in small font", v is not None and v[2] > 150, repr(v))
    marks = sorted(c[3] // 1 for c in t.calls if c[0] == "icon" and c[1] is ui._SUBPAGE)
    check("sub-page markers on WiFi (offline), Backbone, LoRa cfg and Radio stats", len(marks) == 4, repr(marks))
    check("floating < Back pill drawn", find(t, "small", "< Back") is not None)
    check("no (CLICK)select hint: rows act under the finger",
          not any(c[0] == "text" and c[1] == "CLICK" for c in t.calls) and [z[3] for z in g._hint_zones] == [b'\x08'], repr(g._hint_zones))
    check("no body frame", [c for c in t.calls if c[0] == "rect" and c[3] == 1 and c[4] == 12] == [])
    check("nothing goes through ui._sdraw", texts(t, "big") == [])
    del t.calls[:]
    g.draw_settings()
    check("a second draw draws nothing", t.calls == [], repr(t.calls[:3]))
    # Switch to Device category and test single-row incremental redraw on Volume change
    g._settings_idx = 4
    g.draw_settings()
    check("Device tab shows Volume + toggles + sleep/wake/tz",
          find(t, "text", "Volume") is not None and find(t, "text", "Time zone") is not None)
    del t.calls[:]
    g._volume = (g._volume + 1) % 10
    g.draw_settings()
    ys = set(c[3] for c in texts(t)) | set(c[3] for c in texts(t, "small"))
    check("a changed value redraws only its row", ys and all(P.SETUP_BODY_Y <= y < P.SETUP_BODY_Y + 29 for y in ys), repr(sorted(ys)))


def test_setup_window_and_hashes():
    P = ui_pro
    g, t = mksetup()
    g._settings_idx = 14                   # ID category
    g.draw_settings()
    check("ID category selected for Id row", P.setup_cat(g) == 2 and g._setup_cat_scroll == 0)
    a = find(t, "small", g.my_address)
    i = find(t, "small", g.my_identity_hash)
    check("both hashes whole, on one small-font line each",
          a is not None and i is not None and a[2] == P.PAD_X and i[2] == P.PAD_X
          and a[2] + 32 * P.SW <= P.RIGHT_X, repr((a, i)))
    check("the Id row is the selected one", i[4] == g.BG_DARK and i[5] == g.SEL_BG)
    check("QR hint pill shown on ID tab when URI is present", find(t, "small", "Tap Addr to show QR") is not None)
    g._settings_idx = 3                    # LoRa -> switches back to Radio category
    g.draw_settings()
    check("selecting LoRa switches to Radio category", P.setup_cat(g) == 0 and g._setup_cat_scroll == 0)
    g._settings_idx = 12                   # Addr -> switches back to ID category
    g.draw_settings()
    check("a jump from a closing sub-page lands on ID category", P.setup_cat(g) == 2 and g._setup_cat_scroll == 0)


def test_setup_sub_page_round_trip():
    P = ui_pro
    g, t = mksetup()
    g.draw_settings()
    del t.calls[:]
    g._settings_page = ui._SET_RADIO
    g._settings_scroll = 0
    g._cache = [''] * ui.CACHE_ROWS
    g.draw()
    check("leaving for a sub-page clears the header band's top lines (the old page's rows start at y 26)",
          any(c[0] == "rect" and c[1] == 0 and c[2] <= 21 and c[2] + c[4] >= 26 and c[3] == 240 and c[5] == g.BG_DARK for c in t.calls))
    check("the sub-page has the body frame", len([c for c in t.calls if c[0] == "rect" and c[3] == 1 and c[4] == 12]) == 4)
    del t.calls[:]
    g._settings_page = ui._SET_MAIN
    g._settings_idx = 9
    g._cache = [''] * ui.CACHE_ROWS
    g.draw()
    check("coming back repaints the band", find(t, "text", "< Setup") is not None)
    check("...every Radio row", all(find(t, "text", lbl) is not None for lbl in ("WiFi", "Backbone", "LoRa", "LoRa cfg", "Radio stats")))
    check("...and clears the body/footer area cleanly", any(c[0] == "rect" and c[2] >= P.SETUP_BODY_BOT and c[3] == 240 and c[5] == g.BG_DARK for c in t.calls))


def test_setup_review_gaps():
    print("review: setup")
    P = ui_pro
    g, t = mksetup()
    g.draw()
    check("no body frame on the Pro's Setup main page (through the real draw())",
          [c for c in t.calls if c[0] == "rect" and c[3] == 1 and c[4] == 12] == [])
    g, t = mksetup()
    g.my_address = None
    g.my_identity_hash = None
    g.my_lxma_uri = None
    it = P.setup_items(g)
    check("before the identity loads the hash rows show '?'", it[13][1] == "?" and it[14][1] == "?")
    g._settings_idx = 14
    g.draw_settings()
    check("...and draw", find(t, "small", "?") is not None)
    g, t = mksetup()
    g._settings_idx = 11                 # Time zone, Device category
    g._setup_cat_scroll = 14
    g.draw_settings()
    check("an inherited scroll past the end is clamped", g._setup_cat_scroll == 0, str(g._setup_cat_scroll))
    g, t = mksetup()
    g._settings_idx = 3                  # LoRa
    g.draw_settings()
    del t.calls[:]
    g._settings_idx = 10                 # LoRa cfg
    g.draw_settings()
    drawn_lbls = [c[1] for c in texts(t)]
    check("moving the selection inside the window repaints only the two rows involved",
          sorted(drawn_lbls) == ["LoRa", "LoRa cfg"], repr(drawn_lbls))
    g, t = mksetup()
    g._tcp_enabled = True
    g._tcp_target = "rns.example.org:4242"
    g._wifi_connected = True
    g._kbd_bl = True
    g._auto_announce = True
    it = P.setup_items(g)
    check("Backbone host, light and announce follow the state", it[1][1] == "rns.example.org:4242" and it[1][2]
          and it[6][1] == "ON" and it[8][1] == "AUTO", repr(it[1:9]))
    c = g._lora_cfg
    check("LoRa cfg shows frequency, SF and bandwidth", it[3][1] == "%dk SF%d BW%s" % (c["freq_khz"], c["sf"], c["bw"]))


def test_setup_sub_pages_have_a_back_header():
    print("device pass: sub-page headers")
    P = ui_pro
    for page, title in ((ui._SET_NODE_NAME, "Node Name"), (ui._SET_TCP_HOST, "Backbone"),
                        (ui._SET_LORA_FREQ, "LoRa Frequency (kHz)"), (ui._SET_RADIO, None), (ui._SET_LORA, None),
                        (ui._SET_WIFI_SCAN, None)):
        g, t = mksetup()
        g._settings_page = page
        g.cmd_buf = bytearray(b"Pro")
        g.draw()
        hd = [c for c in texts(t) if c[1].startswith("< ") and 20 <= c[3] and c[3] + 16 <= 43]
        check("page %d has a '< title' header in the band" % page, len(hd) == 1 and hd[0][2] == P.PAD_X
              and (title is None or hd[0][1] == "< " + title), repr(hd))
        check("page %d: an inset hairline closes it" % page,
              any(c[0] == "rect" and c[1] == P.PAD_X and c[2] == 43 and c[3] == P.RIGHT_X - P.PAD_X and c[4] == 1 for c in t.calls))
        old = [c for c in texts(t) if c[3] == ui.BODY_Y and c[2] == 0]
        check("page %d: the old header row is not drawn under it" % page, old == [], repr(old))
        del t.calls[:]
        g.draw()
        check("page %d: the header is cached" % page, not any(c[0] == "text" and c[1].startswith("< ") for c in t.calls))
    g, t = mksetup()
    g._settings_page = ui._SET_WIFI_SCAN
    g._wifi_err = "wrong password, try again please"
    g.draw()
    hd = [c for c in texts(t, "small") if c[1].startswith("< ")]
    check("a header too long for the main font goes small and whole",
          len(hd) == 1 and P.PAD_X + len(hd[0][1]) * P.SW <= 240 and hd[0][1].endswith("(r)escan"), repr(hd))
    check("...and is not also drawn big", [c for c in texts(t) if c[1].startswith("< ")] == [])


def body_lines(t):
    return [c for c in texts(t) if ui_pro.LIST_Y <= c[3] < 298]


def test_setup_sub_pages_fit_30_columns():
    print("device pass: sub-pages on a 30-column screen")
    # These pages were laid out for the v1's 40 columns; on the Pro their
    # long lines ran off the right edge.
    g, t = mksetup()
    g._settings_page = ui._SET_WIFI_SCAN
    g._wifi_networks = [("A-rather-long-network-name-here", -67), ("home", -40)]
    g._settings_idx = 1
    g.draw()
    rows = body_lines(t)
    check("WiFi scan: every row fits", rows and all(c[2] + len(c[1].rstrip()) * 8 <= 240 for c in rows), repr([c[1] for c in rows]))
    check("WiFi scan: the signal strength is on screen", find(t, "small", "-67 dBm") is not None and find(t, "small", "-40 dBm") is not None)
    g, t = mksetup()
    g._settings_page = ui._SET_LORA
    g._lora_applying = ""
    g.draw()
    rows = body_lines(t)
    joined = " ".join(c[1].strip() for c in rows)
    check("LoRa cfg: every row fits", all(c[2] + len(c[1].rstrip()) * 8 <= 240 for c in rows), repr([c[1] for c in rows]))
    check("LoRa cfg: the access-code group and the Apply row are on the page",
          "Access code (optional)" in joined and "Net    none" in joined and "[ Apply & Save ]" in joined, joined)
    g._lora_applying = "failed"
    g._cache = [''] * ui.CACHE_ROWS
    del t.calls[:]
    g.draw()
    joined = " ".join(c[1].strip() for c in body_lines(t))
    check("LoRa cfg: a failed apply shows on the Apply row", "[ Apply FAILED ]" in joined, joined)
    hd = [c for c in texts(t) + texts(t, "small") if c[1].startswith("<")]
    check("a page title that already starts with '<' gets one arrow, not two", len(hd) == 1 and hd[0][1].startswith("< LoRa"), repr(hd))
    g, t = mksetup()
    g._settings_page = ui._SET_RADIO
    g.get_radio_stats = lambda: [("LoRa", "online"), ("RF", "868000kHz SF8 17dBm"), ("LBT", "12 waits 3 forced"),
                                 ("identities", "42"), ("sleep", "light 12 key 3 lora 9 timer 4 usb 0")]
    g.draw()
    rows = body_lines(t)
    joined = " ".join(c[1].strip() for c in rows)
    check("Radio stats: every row fits", all(c[2] + len(c[1].rstrip()) * 8 <= 240 for c in rows), repr([c[1] for c in rows]))
    check("Radio stats: nothing is cut off", "17dBm" in joined and "3 forced" in joined and "usb 0" in joined and "42" in joined, joined)
    check("Radio stats: short rows stay on one line", any(c[1].strip().startswith("LoRa") and "online" in c[1] for c in rows))
    check("Radio stats: the scroll range counts the wrapped rows", g._radio_rows == len(rows), "%d %d" % (g._radio_rows, len(rows)))
    g, t = mksetup()
    g._settings_page = ui._SET_WIFI_PASS
    g._wifi_ssid = "A-rather-long-network-name"
    g.draw()
    hd = [c for c in texts(t) + texts(t, "small") if c[1].startswith("< Connect")]
    check("WiFi password: the header shows the network name", len(hd) == 1 and "A-rather-long-network" in hd[0][1], repr(hd))


# --- piece D: RRC ---------------------------------------------------------------

def mkrrc(state=None):
    import rrc_ui
    g, t = mkui()
    g.state = ui.STATE_RRC_CHAT if state is None else state
    g._prev_state = g.state
    g._rrc_hub_name = "Varna Hub"
    g._rrc_status = ""
    g._rrc_room = "mesh"
    g._rrc_members = 7
    g._rrc_members_exact = True
    g._rrc_roster = [(bytes([0x93, 0x48, 0x1a, 0x35]) * 4, "alex"), (b"\xaa" * 16, None), (b"\xc0" * 16, "vesna")]
    g._rrc_rooms = [("mesh", "general LoRa chatter"), ("ops", ""), ("bg", "a topic that is far too long to fit on one small line")]
    g._rrc_list_seen = True
    g._rrc_panel = False
    g._rrc_panel_idx = 0
    g._rrc_panel_scroll = 0
    g._rrc_input = ""
    g._rrc_prompt = False
    g._cache = [''] * ui.CACHE_ROWS
    return g, t, rrc_ui


def prow_y(i):
    return 80 + 32 * i


def test_rrc_header_band():
    print("rrc: header band (Concept 3)")
    P = ui_pro
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_status = "connected"
    R.draw_rooms(g)
    hd = find(t, "text", "< Varna Hub")
    check("console: '< hub name' in the band, main font", hd is not None and hd[2] == P.PAD_X and 20 <= hd[3] < 43, repr(hd))
    st = find(t, "small", "connected")
    check("console: the status in the small font, right-aligned to RIGHT_X", st is not None and st[2] + 9 * P.SW == P.RIGHT_X and 20 <= st[3] < 43, repr(st))
    check("an inset hairline closes the band",
          any(c[0] == "rect" and c[1] == P.PAD_X and c[2] == 43 and c[3] == P.RIGHT_X - P.PAD_X and c[4] == 1 for c in t.calls))
    check("the old header row is not drawn", [c for c in texts(t) if c[3] == ui.BODY_Y] == [])
    check("floating hub dock shows # Rooms and Join",
          find(t, "text", "# Rooms") is not None and find(t, "small", "Join") is not None)
    del t.calls[:]
    R.draw_rooms(g)
    check("the band is cached", not any(c[0] == "text" and c[1].startswith("<") for c in t.calls))
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_hub_name = None
    g._rrc_status = "waiting for the hub to answer"
    R.draw_rooms(g)
    hd = [c for c in texts(t) if c[1].startswith("< ")]
    hdr_sm = [c for c in texts(t, "small") if c[3] < 43]
    check("before WELCOME the status has the band to itself", len(hd) == 1 and hd[0][1].startswith("< waiting for the hub") and hdr_sm == [], repr((hd, hdr_sm)))
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_hub_name = "A hub with a very long announced name"
    g._rrc_status = "rate limited"
    R.draw_rooms(g)
    hd = [c for c in texts(t) if c[1].startswith("< ")][0]
    st = find(t, "small", "rate limited")
    check("a long hub name is cut short of the status", st is not None and hd[2] + len(hd[1]) * 8 <= st[2] - 6, repr((hd, st)))
    g, t, R = mkrrc()
    R.draw_room(g)
    hd = find(t, "text", "< #mesh")
    ct = find(t, "small", "7 users")
    check("room: '#room' in the band and tappable member pill on the right",
          hd is not None and hd[2] == P.PAD_X and 20 <= hd[3] < 43 and ct is not None and ct[2] + 7 * P.SW < P.RIGHT_X, repr((hd, ct)))
    check("room composer draws floating Message #mesh placeholder", find(t, "small", "Message #mesh") is not None)


def test_rrc_panel_rooms():
    print("rrc: panel (Concept 3)")
    P = ui_pro
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_panel = True
    g._rrc_panel_kind = "rooms"
    g._rrc_panel_idx = 1
    R.draw_rooms(g)
    ti = find(t, "text", "< Rooms")
    check("calm full-width header '< Rooms' with public count",
          ti is not None and find(t, "small", "3 public") is not None, repr(ti))
    check("no modal box frame around the sheet",
          not any(c[0] == "rect" and c[1] == 8 and c[2] == 58 and c[3] == 224 for c in t.calls))
    n = find(t, "text", "#mesh")
    tp = find(t, "small", "general LoRa chatter")
    check("a room: '#name' over its topic in the small font",
          n is not None and n[2] == P.PAD_X and n[3] == P.RRC_PANEL_TOP + 5
          and tp is not None and tp[2] == P.PAD_X and tp[3] == P.RRC_PANEL_TOP + 24, repr((n, tp)))
    check("the selected row is inverted on a floating card", n[4] == g.BG_DARK and n[5] == g.SEL_BG and tp[5] == g.SEL_BG)
    o = find(t, "text", "#ops")
    check("a room with no topic shows its name only",
          o is not None and o[3] == P.RRC_PANEL_TOP + P.RRC_ROOM_ROW_H + 5
          and not any(c[3] == P.RRC_PANEL_TOP + P.RRC_ROOM_ROW_H + 24 for c in texts(t, "small")), repr(o))
    lt = [c for c in texts(t, "small") if c[3] == P.RRC_PANEL_TOP + 2 * P.RRC_ROOM_ROW_H + 24]
    check("a long topic fits cleanly inside the screen",
          len(lt) == 1 and lt[0][2] + len(lt[0][1]) * P.SW <= P.RIGHT_X, repr(lt))
    check("no Excel row rules drawn between rooms",
          not any(c[0] == "rect" and c[4] == 1 and c[3] == ui.SBAR_X and P.RRC_PANEL_TOP <= c[2] < P.RRC_PANEL_BOT for c in t.calls))
    check("bottom dock shows + Join room and Back pills",
          find(t, "text", "+ Join room") is not None and find(t, "small", "Back") is not None)
    del t.calls[:]
    R.draw_rooms(g)
    check("a second draw of the open panel draws nothing", t.calls == [], repr(t.calls[:3]))
    R.panel_scroll(g, 1)
    del t.calls[:]
    R.draw_rooms(g)
    drawn_rooms = sorted(c[1] for c in texts(t))
    check("moving the highlight repaints only the two rows involved", drawn_rooms == ["#mesh", "#ops"], repr(drawn_rooms))
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_rooms = []
    g._rrc_list_seen = False
    g._rrc_panel = True
    g._rrc_panel_kind = "rooms"
    R.draw_rooms(g)
    check("the empty picker says it is asking", any("Asking hub" in c[1] for c in texts(t)))


def test_rrc_panel_members():
    P = ui_pro
    g, t, R = mkrrc()
    g._rrc_panel = True
    g._rrc_panel_kind = "members"
    g._rrc_panel_idx = 0
    R.draw_room(g)
    check("header shows '< Members' and online count",
          find(t, "text", "< Members") is not None and find(t, "small", "3 online") is not None)
    a = find(t, "text", "alex")
    h = find(t, "small", "93481a35")
    check("a member: 1-line row with nick on left and hash8 on right",
          a is not None and a[2] == P.PAD_X and h is not None and h[2] + 8 * P.SW == P.RIGHT_X, repr((a, h)))
    q = find(t, "text", "?")
    check("a member who never spoke is '?'", q is not None, repr(q))
    check("bottom dock has < Back pill and tap to @mention hint",
          find(t, "small", "< Back") is not None and find(t, "small", "tap to @mention") is not None)
    g._rrc_roster = [(bytes([i]) * 16, "n%d" % i) for i in range(12)]
    g._rrc_pc = {}
    g._rrc_panel_idx = 7
    del t.calls[:]
    R.draw_room(g)
    check("quiet 2 px scroll thumb drawn when roster overflows",
          any(c[0] == "rect" and c[1] == ui.SBAR_X and c[3] == ui.SBAR_W and c[5] != g.BG_DARK for c in t.calls))
    check("nothing goes through ui._sdraw", texts(t, "big") == [])


def test_rrc_review_gaps():
    print("review: rrc")
    P = ui_pro
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_status = "rate limited - hold on"
    R.draw_rooms(g)
    check("the console status is shown whole (the band holds 24 small characters)", find(t, "small", "rate limited - hold on") is not None,
          repr(texts(t, "small")))
    g, t, R = mkrrc()
    g.node_name = "Milen"
    g.rrc_line("msg", "alex", "hello everyone")
    g.rrc_line("msg", "Milen", "copy that")
    R.draw_room(g)
    check("the room band starts with a back arrow, like the chat and Setup", find(t, "text", "< #mesh") is not None, repr(texts(t)[:3]))
    me_t = find(t, "text", "copy that")
    check("own RRC message draws in right-aligned solid-ink bubble",
          me_t is not None and me_t[2] > 100 and me_t[4] == g.BG_DARK and me_t[5] == g.NEON_CYAN, repr(me_t))
    g, t, R = mkrrc()
    g._rrc_room = "\u043c\u0435\u0448\x07"
    g._rrc_roster = [(b"\x01" * 6, "\u0432\u0435\u0441\u043d\u0430\x1b[31m"), (b"\x02" * 6, "x" * 60)]
    g._rrc_panel = True
    g._rrc_panel_kind = "members"
    g._rrc_panel_idx = 1
    R.draw_room(g)
    bad = [c for c in t.calls if c[0] in ("text", "small") and any(ord(ch) < 32 or ord(ch) > 255 for ch in c[1])]
    check("hub strings reach the display as glyph bytes: no control characters, nothing above one byte", bad == [], repr(bad[:2]))
    longn = [c for c in texts(t) if c[1].startswith("xxxx")]
    check("an over-long nick is cut cleanly left of hash8", len(longn) == 1 and longn[0][2] + len(longn[0][1]) * 8 < 180, repr(longn))
    check("the selected member row is inverted", longn[0][4] == g.BG_DARK and longn[0][5] == g.SEL_BG)
    h = find(t, "small", "01010101")
    check("hash8 shown cleanly on the right", h is not None, repr(texts(t, "small")))
    g, t, R = mkrrc(ui.STATE_RRC_ROOMS)
    g._rrc_rooms = []
    g._rrc_list_seen = True
    g._rrc_panel = True
    g._rrc_panel_kind = "rooms"
    R.draw_rooms(g)
    check("an answered, empty list says so", any("No public rooms listed" in c[1] for c in texts(t)))


# --- piece E: remaining headers, sleep screen ------------------------------------

def mkbrowser(title="CICADA forums", path="/page/index.mu"):
    g, t = mkui()
    g.state = ui.STATE_BROWSER
    g._prev_state = g.state
    g.browser_title = title
    g.browser_path = path
    g.browser_lines = []
    g.browser_scroll = 0
    g.browser_cursor = 0
    g._cache = [''] * ui.CACHE_ROWS
    return g, t


def test_browser_and_qr_bands():
    print("headers: browser, QR")
    P = ui_pro
    g, t = mkbrowser()
    g.draw_browser()
    hd = find(t, "text", "< CICADA forums")
    check("browser: '< title' in the band", hd is not None and hd[2] == P.PAD_X and 20 <= hd[3] < 43, repr(hd))
    pa = find(t, "small", "/page/index.mu")
    check("browser: the path small on the right", pa is not None and pa[2] + 14 * P.SW == P.RIGHT_X, repr(pa))
    check("browser: the old '> title' row is not drawn", [c for c in texts(t) if c[3] == ui.BODY_Y] == [])
    check("an inset hairline closes the band",
          any(c[0] == "rect" and c[1] == P.PAD_X and c[2] == 43 and c[3] == P.RIGHT_X - P.PAD_X and c[4] == 1 for c in t.calls))
    del t.calls[:]
    g.draw_browser()
    check("the band is cached", not any(c[0] == "text" and c[1].startswith("<") for c in t.calls))
    g, t = mkbrowser("A node with a really long title that goes on", "/page/boards/lora-and-antennas/thread-0042.mu")
    g.draw_browser()
    pa = [c for c in texts(t, "small") if c[1].startswith("...")]
    hd = [c for c in texts(t) if c[1].startswith("< A node")]
    check("a long path keeps its tail", len(pa) == 1 and pa[0][1].endswith("0042.mu") and len(pa[0][1]) == 16, repr(pa))
    check("a long title stops short of the path", len(hd) == 1 and hd[0][2] + len(hd[0][1]) * 8 <= pa[0][2] - 6, repr(hd))
    g, t = mksetup()
    g._settings_page = ui._SET_QR
    g._qr = ("lxma://x", bytes(49 * 49))
    g.draw()
    hd = [c for c in texts(t) if c[1].startswith("< Scan")]
    check("QR page: its title in the band", len(hd) == 1 and hd[0][2] == P.PAD_X and 20 <= hd[0][3] < 43, repr(hd))
    check("QR page: not also at the old position", [c for c in texts(t) if c[3] == ui.BODY_Y] == [])
    del t.calls[:]
    g.draw()
    check("QR page: painted once", not any(c[0] == "text" and c[1].startswith("< Scan") for c in t.calls))


class _Flushes:
    def __init__(self):
        self.n = []

    def __call__(self, force_full=False, user=False):
        self.n.append(force_full)


def mksleep(unread=0, bat=4.0, clock=True):
    g, t = mkui()
    g.node_name = "Varna-Pro"
    g._bl = None
    g._screen_on = True
    g.bat_v = bat
    g.update_battery()      # as battery_loop does: no board hook here, so the voltage rule sets ext_power
    g.unread = {b"a" * 16: unread} if unread else {}
    ui._clock_valid = lambda: clock
    ui._fmt_clock = lambda: "09:41"
    g._panel_flush = _Flushes()
    return g, t


def test_pro_usb_comes_from_the_charger_not_the_voltage():
    print("USB: from the board's VBUS sense, not a 4.3 V rule the gauge never reaches")
    # The Pro's BQ27220 reads the CELL: ~4.2 V at most while charging, so the old
    # bat_v >= 4.3 rule (true on the v1, whose ADC reads the supply rail) never fired.
    g, t = mkui()
    g.on_battery = lambda: 4.18
    g.on_usb_power = lambda: True
    g.update_battery()
    check("cable in: ext_power", g.ext_power is True)
    check("cable in: the top bar says USB", g._nav_state()[0] == "USB", repr(g._nav_state()[0]))
    g.on_usb_power = lambda: False
    g.update_battery()
    check("cable out: the voltage again", g._nav_state()[0] == "4.2V", repr(g._nav_state()[0]))

    def boom():
        raise OSError("i2c")

    g.on_usb_power = boom
    g.on_battery = lambda: 4.35
    g.update_battery()
    check("a failed VBUS read falls back to the voltage rule", g.ext_power is True)
    g.on_usb_power = None
    g.on_battery = lambda: 4.1
    g.update_battery()
    check("no hook: the voltage rule (v1 behaviour)", g.ext_power is False and g._nav_state()[0] == "4.1V")
    g, t = mksleep(bat=4.18)
    g.on_usb_power = lambda: True
    g.update_battery()
    g.sleep_screen()
    check("sleep screen on a cable says USB at a charging cell voltage",
          find(t, "small", "USB 4.18V") is not None, repr(texts(t, "small")))


def test_sleep_screen():
    print("sleep screen")
    P = ui_pro
    g, t = mksleep(unread=3)
    g.sleep_screen()
    check("the whole panel is cleared", ("fill", g.BG_DARK) in t.calls)
    nm = find(t, "text", "Varna-Pro")
    check("the node name, centred", nm is not None and nm[2] == (240 - 9 * 8) // 2 and 100 < nm[3] < 140, repr(nm))
    since = find(t, "small", "asleep since 09:41")
    check("'asleep since HH:MM' in the small font, not a clock that looks live",
          since is not None and since[2] == (240 - 18 * P.SW) // 2 and nm[3] < since[3] < nm[3] + 40, repr(since))
    un = find(t, "text", "3 unread")
    check("the unread count, centred under it", un is not None and un[2] == (240 - 8 * 8) // 2 and un[3] > since[3], repr(un))
    box = [c for c in t.calls if c[0] == "rect" and c[4] == 2 and un[3] - 8 <= c[2] <= un[3] + 20 and c[5] != g.BG_DARK]
    check("...in a 2 px box", len(box) == 2 and box[0][3] == box[1][3] > 8 * 8, repr(box))
    bt = find(t, "small", "77% 4.00V")
    check("battery percent and voltage on the bottom line", bt is not None and bt[3] >= 296 and bt[2] == (240 - 9 * P.SW) // 2, repr(bt))
    words = " ".join(c[1] for c in t.calls if c[0] in ("text", "small"))
    check("no 'sleeping', no 'press any key', no frame", "sleeping" not in words and "press" not in words
          and not any(c[0] == "rect" and c[3] >= 200 and c[4] >= 200 and c[5] != g.BG_DARK for c in t.calls), words)
    check("a full refresh was asked for", g._panel_flush.n == [True], repr(g._panel_flush.n))
    check("the screen is off", g._screen_on is False)
    g, t = mksleep(unread=0, bat=4.9, clock=False)
    g.sleep_screen()
    check("nothing unread: no box", not any("unread" in c[1] for c in t.calls if c[0] == "text")
          and not any(c[0] == "rect" and c[4] == 2 and c[5] != g.BG_DARK for c in t.calls))
    check("clock not set: no 'asleep since'", not any("asleep" in c[1] for c in texts(t, "small")))
    check("on a cable it says USB", find(t, "small", "USB 4.90V") is not None, repr(texts(t, "small")))
    g, t = mksleep(bat=0.0)
    g.sleep_screen()
    check("no battery reading: no battery line", texts(t, "small") == [c for c in texts(t, "small") if "asleep" in c[1]])
    g, t = mksleep(unread=120, bat=3.2)
    g.sleep_screen()
    check("a flat pack reads 0%, a big count fits", find(t, "small", "0% 3.20V") is not None and find(t, "text", "120 unread") is not None)


def test_sleep_tick():
    P = ui_pro
    g, t = mksleep(unread=1)
    g.sleep_screen()
    del t.calls[:]
    del g._panel_flush.n[:]
    P.sleep_tick(g)
    check("nothing changed: the tick draws nothing", t.calls == [] and g._panel_flush.n == [])
    g.unread[b"b" * 16] = 2
    acq = []
    g._spi_acquire = lambda: acq.append("a")
    g._spi_release = lambda: acq.append("r")
    P.sleep_tick(g)
    check("a message arrived while asleep: the box shows the new total", find(t, "text", "3 unread") is not None, repr(texts(t)))
    check("...as a partial refresh, inside the display hand-over", g._panel_flush.n == [False] and acq == ["a", "r"], repr((g._panel_flush.n, acq)))
    check("...and nothing else is redrawn", find(t, "text", "Varna-Pro") is None and ("fill", g.BG_DARK) not in t.calls)
    del t.calls[:]
    P.sleep_tick(g)
    check("once", t.calls == [])
    g.unread.clear()
    P.sleep_tick(g)
    check("read elsewhere: the box goes away", not any("unread" in c[1] for c in texts(t))
          and any(c[0] == "rect" and c[5] == g.BG_DARK for c in t.calls))
    g, t = mksleep(unread=1)
    g.sleep_screen()
    g._screen_on = True                     # woken: the live screen is up again
    g.unread[b"c" * 16] = 5
    del t.calls[:]
    P.sleep_tick(g)
    check("the tick does nothing while the screen is on", t.calls == [])
    g, t = mksleep(unread=1)
    g.sleep_screen()
    g._bl = object()
    g.unread[b"c" * 16] = 5
    del t.calls[:]
    P.sleep_tick(g)
    check("...or on a panel with a backlight (it shows nothing when off)", t.calls == [])


def test_sleep_review():
    print("review: sleep")
    P = ui_pro
    # The app does not count a message as unread when its chat is the open
    # one -- but asleep, nobody is reading it.
    g, t = mksleep()
    X = b"x" * 16
    g.add_peer(X, "Alex")
    g.selected_peer = X
    g.state = ui.STATE_CHAT
    g.add_chat_message(X, False, "before sleep")
    g.sleep_screen()
    check("asleep in a chat with nothing new: no box", not any("unread" in c[1] for c in texts(t)))
    del t.calls[:]
    g.add_chat_message(X, True, "my own, queued earlier")
    P.sleep_tick(g)
    check("my own message is not unread", t.calls == [], repr(t.calls[:2]))
    g.add_chat_message(X, False, "are you there?")
    g.add_chat_message(X, False, "hello?")
    P.sleep_tick(g)
    check("messages from the open chat's peer while asleep reach the box", find(t, "text", "2 unread") is not None, repr(texts(t)))
    check("...without touching the app's own unread counts", g.unread.get(X, 0) == 0)
    g, t = mksleep(unread=2)
    g.selected_peer = X
    g.state = ui.STATE_NODES
    g.add_peer(X, "Alex")
    g.sleep_screen()
    del t.calls[:]
    g.add_chat_message(X, False, "hi")
    P.sleep_tick(g)
    check("on the node list a message is counted once (the app already counts it)", find(t, "text", "3 unread") is not None, repr(texts(t)))
    g, t = mksleep(unread=1)
    g.sleep_screen()
    g.unread[b"z" * 16] = None              # must never happen; must never kill the GUI task
    try:
        P.sleep_tick(g)
        ok = True
    except Exception:
        ok = False
    check("a tick that fails does not raise into the GUI loop", ok)
    g.unread = {b"z" * 16: 4}
    del t.calls[:]
    P.sleep_tick(g)
    check("...and stops drawing until the next sleep screen", t.calls == [])
    g, t = mksleep()
    g.state = ui.STATE_IMAGE
    g._image_drawn = True
    g.sleep_screen()
    g.wake_screen(force=True, why="key")
    check("waking in the image viewer redraws the image (the sleep screen was left on the panel)", g._image_drawn is False)
    g, t = mksleep(bat=4.25)
    g.sleep_screen()
    check("the percentage stops at 100", find(t, "small", "100% 4.25V") is not None, repr(texts(t, "small")))
    g, t = mksleep(bat=-1.0)
    g.sleep_screen()
    check("a negative reading shows no battery line", not any("V" in c[1] for c in texts(t, "small") if "asleep" not in c[1]))


# --- piece F: Lookup, WiFi scan, shell menu ----------------------------------------

def mkfind(n=10, q=""):
    g, t = mkui()
    peers(g, 2)
    snap = [(bytes([0x40 + i]) * 16, "node%02d" % i, 1700000000) for i in range(n)]
    g.on_contact_snapshot = lambda tab: snap
    g._find_open()
    for ch in q.encode():
        g.handle_key(bytes([ch]))
    g._cache = [''] * ui.CACHE_ROWS
    return g, t


def frow_y(i):
    return ui_pro.FIND_Y + ui_pro.FIND_ROW_H * i


def test_find_rows():
    print("lists: Lookup (Concept 3)")
    P = ui_pro
    g, t = mkfind()
    check("five airy 44 px rows fit cleanly above the floating search pill",
          g._find_rows() == 5 == P.FIND_ROWS and frow_y(5) == 270)
    g._find_sel = 1
    g._draw_find()
    ti = find(t, "text", "< New chat")
    check("header says '< New chat' with heard count on the right, no Find",
          ti is not None and find(t, "small", "12 heard") is not None, repr(ti))
    names = [c for c in texts(t) if c[1].startswith("node")]
    check("names in the main font on 44 px cards at x=12",
          [(c[1], c[2], c[3]) for c in names] == [("node%02d" % i, P.PAD_X, frow_y(i) + 5) for i in range(5)],
          repr(names[:2]))
    sub = [c for c in texts(t, "small") if c[1] == "40404040"]
    check("hash8 under the name, small", len(sub) == 1 and sub[0][2] == P.PAD_X and sub[0][3] == frow_y(0) + 24, repr(sub))
    check("the selected row is inverted on a floating rounded card",
          names[1][4] == g.BG_DARK and names[1][5] == g.SEL_BG and names[0][5] == g.BG_DARK)
    check("no horizontal Excel rules drawn between rows",
          not any(c[0] == "rect" and c[4] == 1 and c[3] == ui.SBAR_X and frow_y(0) <= c[2] < P.DOCK_Y for c in t.calls))
    check("floating search pill placeholder drawn", find(t, "small", "Search name or hash") is not None)
    check("nothing goes through ui._sdraw in the rows", not any(frow_y(0) <= c[3] < P.DOCK_Y for c in texts(t, "big")))
    del t.calls[:]
    g._draw_find()
    check("cached", t.calls == [], repr(t.calls[:3]))
    for _ in range(8):
        g._find_move(1)
    check("the window follows the cursor over five rows", g._find_sel == 9 and g._find_scroll == 5, "%d %d" % (g._find_sel, g._find_scroll))
    g, t = mkfind(1)
    g._draw_find()
    n = len(g._find_res)                  # 1 heard + 2 already listed = 3
    blank = sorted(c[2] for c in t.calls if c[0] == "rect" and c[4] == P.FIND_ROW_H and c[5] == g.BG_DARK and frow_y(0) <= c[2] < P.DOCK_Y)
    check("slots past the end are blanked", n == 3 and frow_y(3) in blank and frow_y(4) in blank, "%d %r" % (n, blank))
    g, t = mkfind(10)
    g._draw_find()
    for ch in b"zzz":
        g.handle_key(bytes([ch]))
    del t.calls[:]
    g._draw_find()
    msg = [c for c in texts(t) if P.FIND_Y <= c[3] < P.DOCK_Y and c[1].strip()]
    check("no match: centered message drawn and results body cleared",
          len(msg) >= 1 and any(c[0] == "rect" and c[3] == 240 and c[4] >= 220 and c[5] == g.BG_DARK for c in t.calls), repr(msg))
    for _ in range(3):
        g.handle_key(b"\x08")
    del t.calls[:]
    g._draw_find()
    back = [c for c in texts(t) if c[1].startswith("node")]
    check("back to results: all five rows repaint", len(back) == 5, str(len(back)))


def wrow_y(i):
    return 42 + 32 * i


def test_wifi_rows():
    print("lists: WiFi scan (Concept 3)")
    P = ui_pro
    g, t = mksetup()
    g._settings_page = ui._SET_WIFI_SCAN
    g._wifi_networks = [("net%02d" % i, -40 - i) for i in range(12)]
    g._wifi_scanning = False
    g._settings_idx = 2
    g._settings_scroll = 0
    g.draw()
    names = [c for c in texts(t) if c[1].startswith("net")]
    check("eight networks, names in the main font on zero-border 32 px rows",
          [(c[1], c[2], c[3]) for c in names] == [("net%02d" % i, P.PAD_X, wrow_y(i) + 2) for i in range(8)], repr(names[:2]))
    sig = find(t, "small", "-42 dBm")
    check("signal under the name, small", sig is not None and sig[2] == P.PAD_X and sig[3] == wrow_y(2) + 18, repr(sig))
    check("the selected row is inverted", names[2][5] == g.SEL_BG and names[0][5] == g.BG_DARK)
    for _ in range(7):
        g._settings_scroll_down()
    check("the window follows the cursor over eight rows", g._settings_idx == 9 and g._settings_scroll == 2,
          "%d %d" % (g._settings_idx, g._settings_scroll))
    g._wifi_networks = []
    g._wifi_scanning = True
    g._settings_idx = 0
    g._settings_scroll = 0
    g._cache = [''] * ui.CACHE_ROWS
    del t.calls[:]
    g.draw()
    check("scanning: the old message page", any("Scanning" in c[1] for c in texts(t)))
    g._wifi_networks = [("home", -40)]
    g._wifi_scanning = False
    g._cache = [''] * ui.CACHE_ROWS
    del t.calls[:]
    g.draw()
    blank = sorted(c[2] for c in t.calls if c[0] == "rect" and c[4] == 32 and c[5] == g.BG_DARK and c[1] == 0 and c[2] >= wrow_y(1))
    check("a short list blanks the other seven slots", blank == [wrow_y(i) for i in range(1, 8)], repr(blank))
    bar = [c[1] for c in texts(t) if c[3] == ui.INPUT_Y]
    check("the footer names ENT, not CLICK, on a board with no trackball", "ENT" in bar and "CLICK" not in bar, repr(bar))


def test_shell_menu():
    print("lists: shell menu (Concept 3)")
    P = ui_pro
    g, t = mkui()
    g.state = ui.STATE_SHELL
    g._prev_state = g.state
    g._shell_menu = True
    g._shell_menu_idx = 0
    g._shell_line_mode = True
    g._cache = [''] * ui.CACHE_ROWS
    g.draw_shell()
    hd = find(t, "text", "< Control keys")
    check("a '< Control keys' band, no mention of a trackball", hd is not None and 20 <= hd[3] < 43
          and not any("trackball" in c[1] for c in texts(t)), repr(hd))
    n0 = find(t, "text", "Ctrl-C")
    d0 = find(t, "small", "interrupt")
    check("1-line row: name on left, description right-aligned in small font",
          n0 is not None and n0[2] == P.PAD_X and n0[3] == P.CTRL_MENU_Y + 7
          and d0 is not None and d0[2] + len("interrupt") * P.SW == P.RIGHT_X, repr((n0, d0)))
    check("the cursor row is inverted", n0[5] == g.SEL_BG)
    shown = [c[1] for c in texts(t) if c[2] == P.PAD_X and P.CTRL_MENU_Y <= c[3] < P.SHELL_DOCK_Y]
    check("seven of the eleven items show on airy 30 px rows",
          shown == ["Ctrl-C", "Ctrl-D", "Ctrl-Z", "Tab", "Up", "Down", "Esc"], repr(shown))
    check("floating < Back pill drawn at bottom", find(t, "small", "< Back") is not None)
    del t.calls[:]
    g.draw_shell()
    check("cached", t.calls == [], repr(t.calls[:2]))
    check("window: top of the list", P.shell_menu_top(g) == 0)
    g._shell_menu_idx = 6
    check("window: stays put while the cursor is inside it", P.shell_menu_top(g) == 0)
    g._shell_menu_idx = 10
    check("window: the last item pulls it to the end", P.shell_menu_top(g) == 4)
    g._shell_menu_idx = 5
    check("window: and it stays there while the cursor is inside it (rows must not move under a tap)", P.shell_menu_top(g) == 4)
    g._shell_menu_idx = 1
    check("window: a cursor above it pulls it up", P.shell_menu_top(g) == 1)
    g._shell_menu_idx = 9
    del t.calls[:]
    g.draw_shell()
    q = find(t, "text", "Quit shell")
    f = [c for c in texts(t, "small") if "x" in c[1] and c[1][0].isdigit()]
    check("scrolled: Quit shell is on screen and selected, Font shows the grid", q is not None and q[5] == g.SEL_BG and len(f) == 1, repr((q, f)))
    check("mode row says which mode when scrolled into view", find(t, "small", "line") is not None)


def test_lists_review():
    print("review: lists")
    P = ui_pro
    g, t = mkui()
    g.state = ui.STATE_SHELL
    g._prev_state = g.state
    g._shell_dest = b"\xaa" * 16
    g.shell_nodes[g._shell_dest] = {"name": "pi@meshbox", "hops": 1, "seen": 0}
    g._shell_menu_open()
    g._shell_line_mode = True
    g.draw()
    ys = [c[3] for c in texts(t) if c[2] == P.PAD_X and P.CTRL_MENU_Y <= c[3] < P.SHELL_DOCK_Y]
    check("all seven menu rows on the 30 px pitch", ys == [P.CTRL_MENU_Y + i * P.CTRL_ROW_H + 7 for i in range(P.CTRL_MENU_ROWS)], repr(ys))
    g._shell_menu_close()
    del t.calls[:]
    g.draw()
    check("closing the menu paints Concept 3 live terminal header + dock",
          find(t, "text", "< pi@meshbox") is not None and find(t, "small", "Keys") is not None and find(t, "small", "Quit") is not None)
    del t.calls[:]
    g.draw()
    check("live shell header and dock are cached on second draw",
          find(t, "text", "< pi@meshbox") is None and find(t, "small", "Keys") is None)
    g, t = mkui()
    g.state = ui.STATE_SHELL
    g._prev_state = g.state
    g._shell_menu_open()
    g._shell_menu_idx = 9
    g._menu_armed = (9, g._cache)
    g.draw()
    check("an armed Quit shell says 'tap again to quit'", find(t, "small", "tap again to quit") is not None, repr(texts(t, "small")))
    g, t = mkfind(10)
    g._prev_state = g.state
    g.draw()
    del t.calls[:]
    g.draw()
    drew = [c for c in t.calls if c[0] in ("text", "small", "rect", "icon")]
    check("Lookup with results: a second full draw draws nothing (the lane and the tab bar do not fight over a slot)", drew == [], repr(drew[:3]))
    for ch in b"zzz":
        g.handle_key(bytes([ch]))
    g.draw()
    for _ in range(3):
        g.handle_key(b"\x08")
    del t.calls[:]
    g.draw()
    thumb = [c for c in t.calls if c[0] == "rect" and c[1] == ui.SBAR_X and c[5] == g.DIM_CYAN and c[4] > 1]
    check("results -> no match -> results: the scroll thumb is back", len(thumb) == 1, repr(thumb))
    g, t = mksetup()
    g._settings_page = ui._SET_WIFI_SCAN
    g._wifi_networks = [("net%02d" % i, -40 - i) for i in range(12)]
    g._settings_idx = 0
    g._settings_scroll = 3               # what backing out of the password page leaves
    g.draw()
    check("WiFi: a selection above the window is scrolled to", g._settings_scroll == 0 and find(t, "text", "net00") is not None, str(g._settings_scroll))
    g, t = mksetup()
    g._settings_page = ui._SET_RADIO
    g.draw()
    bar = [c[1] for c in texts(t) if c[3] == ui.INPUT_Y]
    check("Radio stats has nothing to select: its footer offers only back", "ENT" not in bar and "BKSP" in bar, repr(bar))


def test_find_count_row_fits():
    print("device pass: Lookup count row")
    P = ui_pro
    g, t = mkfind(10)
    g._find_snap = [(bytes([i % 250]) * 16, "n", 0) for i in range(2490)]
    g.on_listen_start = lambda: None
    g._cache = [''] * ui.CACHE_ROWS
    g._draw_find()
    hd = find(t, "text", "< New chat")
    cnt = find(t, "small", "2490 heard")
    check("large heard count sits in the Concept 3 header clear of title",
          hd is not None and cnt is not None and hd[2] + len(hd[1]) * 8 < cnt[2] and cnt[2] + len(cnt[1]) * P.SW <= P.RIGHT_X, repr((hd, cnt)))
    check("Mic listen pill registered when on_listen_start is set",
          any(z[3] == "find_listen" for z in g._hint_zones), repr(g._hint_zones))
    y = ui.BODY_Y + (ui.BODY_ROWS - 1) * ui.CHAR_H
    for n in ("1600/3200 heard", "16000/32000 heard", "123456/1234567 heard"):
        del t.calls[:]
        P.find_count_row(g, n, "0=listen Ent=add Bsp=back", y)
        sm = texts(t, "small")
        check("a searched count (%s) still clears the hints" % n,
              len(sm) == 2 and sm[0][2] + len(sm[0][1]) * P.SW < sm[1][2] and sm[0][1][0].isdigit()
              and sm[1][1] == "0=listen Ent=add Bsp=back", repr(sm))

def test_setup_touch_feedback_row():
    print("setup: touch feedback")
    P = ui_pro
    g, t = mksetup()
    check("off until the user turns it on", g._haptics is False)
    it = P.setup_items(g)
    k = P.SETUP_IDX.index(ui._SET_HAPTICS)
    check("its row sits under Keyboard light", it[k - 1][0] == "Keyboard light" and it[k][0] == "Touch feedback", repr(it[k]))
    check("...and says OFF", it[k][1] == "OFF")
    saved = []
    g.on_haptics = lambda on: saved.append(on)
    g._settings_idx = ui._SET_HAPTICS
    check("the row is its own row, not the one before it", P.setup_row(g) == k)
    g.handle_key(b'\r')
    check("Enter turns it on and hands the choice to be saved", g._haptics is True and saved == [True], repr(saved))
    check("the row says ON", P.setup_items(g)[k][1] == "ON")
    g.handle_key(b'\r')
    check("and off again", g._haptics is False and saved == [True, False])
    g._settings_idx = 13
    check("a hash continuation idx still counts as the Addr row", P.SETUP_IDX[P.setup_row(g)] == 12)


if __name__ == "__main__":
    test_setup_touch_feedback_row()
    test_pro_layout_is_active_on_the_pro()
    test_list_window_follows_the_selection()
    test_l_opens_find()
    test_image_lists()
    test_rows_are_two_lines_at_32px()
    test_selected_row_is_inverted()
    test_margin_pill_and_star()
    test_rows_are_cached()
    test_short_list_blanks_the_rest()
    test_ping_status_on_the_selected_row()
    test_empty_list_and_other_tabs()
    test_msg_line_two_is_the_last_message()
    test_net_line_two_is_hops()
    test_open_sheet_shows_hash_and_route()
    test_sheet_row_shows_ping_result()
    test_new_row()
    test_top_row_has_no_sheet()
    test_only_new_row_draws_the_empty_lines()
    test_one_real_row_has_no_empty_lines()
    test_draw_node_list_uses_the_pro_rows()
    test_tab_bar()
    test_toolbar()
    test_no_body_frame_on_the_pro_list()
    test_pro_band_two_slots()
    test_navbar_clock_right_no_name()
    test_pro_header_lone_wifi()
    test_pro_header_lone_lora()
    test_pro_header_both_icons()
    test_pro_header_status_centred_icons_stay()
    test_pro_header_fail_centred()
    test_pro_header_unsynced_clock_and_no_name()
    test_pro_header_long_status_drops_the_antenna()
    test_pro_header_reports_the_painted_audio_status()
    test_pro_header_announce_hides_during_status()
    test_pro_header_middle_repaints_without_the_battery()
    test_sheet_items_per_tab()
    test_sheet_open_draw_close()
    test_sheet_keeps_the_row_visible()
    test_sheet_actions()
    test_sheet_keys()
    test_small_text_is_ui_pros_own_6x12()
    test_selection_stays_in_the_window()
    test_find_clears_the_toolbar_band()
    test_lane_repaint_reaches_the_panel_edge()
    test_icons_have_the_designs_proportions()
    test_chat_blocks()
    test_chat_blocks_media_and_status()
    test_chat_header_and_rows()
    test_chat_cursor_and_updates()
    test_no_body_frame_on_the_pro_chat()
    test_chat_tiles()
    test_chat_tile_cut_by_the_window()
    test_recording_screen()
    test_chat_status_does_not_reflow()
    test_setup_items()
    test_setup_step()
    test_setup_draw()
    test_setup_window_and_hashes()
    test_setup_sub_page_round_trip()
    test_setup_review_gaps()
    test_setup_sub_pages_have_a_back_header()
    test_setup_sub_pages_fit_30_columns()
    test_rrc_header_band()
    test_rrc_panel_rooms()
    test_rrc_panel_members()
    test_rrc_review_gaps()
    test_browser_and_qr_bands()
    test_pro_usb_comes_from_the_charger_not_the_voltage()
    test_sleep_screen()
    test_sleep_tick()
    test_sleep_review()
    test_find_rows()
    test_wifi_rows()
    test_shell_menu()
    test_lists_review()
    test_find_count_row_fits()
    test_a_row_with_no_announce_shows_no_age()
    print()
    if _failures:
        print("%d FAILED: %s" % (len(_failures), ", ".join(_failures)))
        sys.exit(1)
    print("all passed")
