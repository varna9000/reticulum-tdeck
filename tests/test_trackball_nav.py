# Host-side tests for Issue #21: trackball sensitivity/filtering, Settings
# inline edit mode, main-screen tab hotkeys, and NomadNet browser horizontal
# navigation.
# Run:  python3 tests/test_trackball_nav.py

import os
import sys
import types
import time as _time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_time.ticks_ms = lambda: int(_time.time() * 1000)
_time.ticks_diff = lambda a, b: a - b
_time.sleep_ms = lambda ms: None
sys.modules.setdefault("uasyncio", types.ModuleType("uasyncio"))


class _Pin:
    IN = 0
    OUT = 1
    PULL_UP = 2
    IRQ_FALLING = 4
    IRQ_RISING = 8

    def __init__(self, *a, **k):
        self.v = 1

    def irq(self, *a, **k):
        pass

    def value(self, *a):
        return self.v


_machine = types.ModuleType("machine")
_machine.Pin = _Pin
sys.modules["machine"] = _machine

import ui
import micron


class FakeTFT:
    def __init__(self):
        self.calls = []

    def text(self, font, s, x, y, fg, bg=None):
        if isinstance(s, str):
            s.encode("ascii")
        assert 0 <= x <= 320 and 0 <= y <= 240, (x, y)
        self.calls.append(("text", s, x, y, fg, bg))

    def fill_rect(self, x, y, w, h, c):
        assert 0 <= x <= 320 and 0 <= y <= 240, (x, y)
        self.calls.append(("rect", x, y, w, h, c))

    def fill(self, c):
        self.calls.append(("fill", c))

    def blit_buffer(self, buf, x, y, w, h):
        assert 0 <= x <= 320 and 0 <= y <= 240, (x, y)
        self.calls.append(("blit", x, y, w, h))


def _mkui(trackball=True):
    tft = FakeTFT()
    g = ui.UI(tft, object(), lambda: b"\x00", node_name="t",
              trackball=trackball)
    g._screen_on = True
    return g, tft


def _texts(tft):
    out = []
    for c in tft.calls:
        if c[0] == "text":
            s = c[1]
            out.append(s.decode("latin-1") if isinstance(s, (bytes, bytearray)) else s)
    return out


def _with_clock(start_ms, fn):
    clock = [start_ms]
    real = _time.ticks_ms
    _time.ticks_ms = lambda: clock[0]
    try:
        return fn(clock)
    finally:
        _time.ticks_ms = real


# --- 1. Hardware trackball ISR filtering ----------------------------------


def test_vertical_requires_threshold_and_absorbs_single_stray_pulse():
    g, _ = _mkui()
    p = _Pin()

    def run(clock):
        # Single stray pulse does nothing
        g._irq_handler_up(p)
        assert g._irq_up == 0
        # A second stray pulse after the window expires still does nothing
        clock[0] += ui._TB_V_WINDOW_MS + 50
        g._irq_handler_up(p)
        assert g._irq_up == 0
        # Bounce within debounce window does not count as the 2nd pulse
        clock[0] += ui._TB_DEBOUNCE_MS - 5
        g._irq_handler_up(p)
        assert g._irq_up == 0
        # Real 2nd pulse within window emits 1 step
        clock[0] += ui._TB_DEBOUNCE_MS + 10
        g._irq_handler_up(p)
        assert g._irq_up == 1
        # Direction reversal restarts count
        clock[0] += 40
        g._irq_handler_down(p)
        assert g._irq_down == 0
        clock[0] += 40
        g._irq_handler_down(p)
        assert g._irq_down == 1

    _with_clock(10000, run)


def test_horizontal_requires_deliberate_roll_and_cools_down():
    g, _ = _mkui()
    p = _Pin()

    def run(clock):
        # 1, 2, 3 pulses do not trigger
        for _ in range(ui._TB_H_THRESHOLD - 1):
            g._irq_handler_right(p)
            clock[0] += 40
        assert g._irq_right == 0
        # 4th pulse triggers 1 horizontal event
        g._irq_handler_right(p)
        assert g._irq_right == 1
        # Trailing pulses during cooldown do not double-trigger
        for _ in range(ui._TB_H_THRESHOLD + 2):
            clock[0] += 30
            g._irq_handler_right(p)
        assert g._irq_right == 1
        # After cooldown expires, a fresh deliberate roll triggers again
        clock[0] += ui._TB_H_COOLDOWN_MS + 10
        for _ in range(ui._TB_H_THRESHOLD):
            g._irq_handler_left(p)
            clock[0] += 40
        assert g._irq_left == 1

    _with_clock(10000, run)


def test_vertical_scrolling_locks_out_stray_horizontal_pulses():
    g, _ = _mkui()
    p = _Pin()

    def run(clock):
        # Emit one vertical step (2 pulses)
        g._irq_handler_down(p)
        clock[0] += 40
        g._irq_handler_down(p)
        assert g._irq_down == 1
        # Even a burst of horizontal pulses during vertical lockout is ignored
        for _ in range(ui._TB_H_THRESHOLD + 2):
            clock[0] += 35
            g._irq_handler_left(p)
        assert g._irq_left == 0
        # After lockout expires, deliberate horizontal roll works
        clock[0] += ui._TB_V_LOCKOUT_MS + 10
        for _ in range(ui._TB_H_THRESHOLD):
            g._irq_handler_left(p)
            clock[0] += 40
        assert g._irq_left == 1

    _with_clock(10000, run)


def test_single_stray_vertical_pulse_does_not_kill_deliberate_horizontal_roll():
    g, _ = _mkui()
    p = _Pin()

    def run(clock):
        # Start deliberate roll right
        g._irq_handler_right(p)
        clock[0] += 40
        g._irq_handler_right(p)
        # 1 stray vertical pulse mid-roll (below V threshold) must not abort H
        clock[0] += 40
        g._irq_handler_up(p)
        assert g._irq_up == 0
        # Remaining H pulses complete the gesture and clear the stray V count
        for _ in range(ui._TB_H_THRESHOLD - 2):
            clock[0] += 40
            g._irq_handler_right(p)
        assert g._irq_right == 1
        assert g._irq_v_count == 0

    _with_clock(10000, run)


def test_click_suppresses_ball_nudge_during_press_and_settle():
    g, _ = _mkui()
    p = _Pin()
    cp = _Pin()

    def run(clock):
        # Press click
        cp.v = 0
        g._irq_handler_click(cp)
        # Movement while button held is ignored
        for _ in range(4):
            clock[0] += 35
            g._irq_handler_down(p)
        assert g._irq_down == 0
        # Release click -> short click recorded
        clock[0] += 35
        cp.v = 1
        g._irq_handler_click(cp)
        assert g._irq_click == 1
        # Movement during post-click settle window is ignored
        clock[0] += 40
        g._irq_handler_down(p)
        clock[0] += 40
        g._irq_handler_down(p)
        assert g._irq_down == 0
        # After settle window, movement works normally
        clock[0] += ui._TB_CLICK_SETTLE_MS + 10
        g._irq_handler_down(p)
        clock[0] += 40
        g._irq_handler_down(p)
        assert g._irq_down == 1

    _with_clock(10000, run)


# --- 2. Settings inline edit mode (Issue #21 Point 1) ---------------------


def test_settings_ignores_left_right_while_browsing_on_trackball():
    g, _ = _mkui(trackball=True)
    g.state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_MAIN
    saved = []
    g.on_volume = lambda v: saved.append(("vol", v))
    g.on_screen_timeout = lambda ms: saved.append(("sleep", ms))
    g.on_wake_mode = lambda m: saved.append(("wake", m))
    g.on_tz = lambda m: saved.append(("tz", m))

    v0, s0, w0, tz0 = g._volume, g._screen_timeout_ms, g._wake_mode, g._tz_min
    for idx in (4, 7, 8, 11):
        g._settings_idx = idx
        g._irq_left = 1
        g.handle_trackball()
        g._irq_right = 1
        g.handle_trackball()
    assert (g._volume, g._screen_timeout_ms, g._wake_mode, g._tz_min) == (v0, s0, w0, tz0)
    assert saved == []

    # Same on LoRa config form and TCP form
    g._settings_page = ui._SET_LORA
    g._lora_edit = dict(g._lora_cfg)
    orig_lora = dict(g._lora_edit)
    for fi in range(5):
        g._lora_field = fi
        g._irq_right = 1
        g.handle_trackball()
    assert g._lora_edit == orig_lora

    g._settings_page = ui._SET_TCP_HOST
    g._tcp_edit = g._tcp_seed()
    orig_ifac = g._tcp_edit["ifac_size"]
    g._tcp_field = 4
    g._irq_right = 1
    g.handle_trackball()
    assert g._tcp_edit["ifac_size"] == orig_ifac


def test_settings_main_click_edits_and_accepts_or_cancels():
    g, tft = _mkui(trackball=True)
    g.state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_MAIN
    g._settings_idx = 4  # Volume
    g._volume = 5
    saved = []
    g.on_volume = lambda v: saved.append(v)

    # Click enters edit mode (does not change value or persist yet)
    g._irq_click = 1
    g.handle_trackball()
    assert g._settings_editing is True
    assert g._volume == 5
    assert saved == []

    # Draw while editing shows <...> around value and (CLICK)ok / (BKSP)cancel
    tft.calls = []
    g.draw()
    txts = _texts(tft)
    assert any("<[#####.....] 5>" in t for t in txts), txts
    assert any("ok" in t for t in txts) and any("cancel" in t for t in txts), txts

    # Up/right steps volume up, down/left steps volume down (preview only)
    g._irq_up = 2
    g.handle_trackball()
    assert g._volume == 7
    assert g._settings_idx == 4       # did NOT scroll away from Volume row
    assert saved == []                # not persisted until accepted

    g._irq_left = 1
    g.handle_trackball()
    assert g._volume == 6

    # Backspace cancels and restores original value without exiting Settings
    g.handle_key(b"\x08")
    assert g._settings_editing is False
    assert g._volume == 5
    assert g.state == ui.STATE_SETTINGS
    assert saved == []

    # Re-enter edit mode, adjust, and click to accept
    g._irq_click = 1
    g.handle_trackball()
    g._irq_right = 1
    g.handle_trackball()
    assert g._volume == 6
    g._irq_click = 1
    g.handle_trackball()
    assert g._settings_editing is False
    assert g._volume == 6
    assert saved == [6]


def test_settings_sleep_wake_tz_edit_cancel_and_accept():
    g, _ = _mkui(trackball=True)
    g.state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_MAIN

    # Time zone cancel restores _TZ too
    tz_saved = []
    g.on_tz = lambda m: tz_saved.append(m)
    g.set_tz(120)
    g._settings_idx = 11
    g.handle_key(b"\r")
    assert g._settings_editing
    g._irq_up = 2
    g.handle_trackball()
    assert g._tz_min == 180
    g.handle_key(b"\x08")
    assert not g._settings_editing
    assert g._tz_min == 120
    assert ui._TZ == 120 * 60
    assert tz_saved == []

    # Accept persists
    g.handle_key(b"\r")
    g._irq_down = 1
    g.handle_trackball()
    g.handle_key(b"\r")
    assert not g._settings_editing
    assert g._tz_min == 90
    assert tz_saved == [90]

    # Sleep timeout
    sleep_saved = []
    g.on_screen_timeout = lambda ms: sleep_saved.append(ms)
    g._settings_idx = 7
    s0 = g._screen_timeout_ms
    g.handle_key(b"\r")
    g._irq_up = 1
    g.handle_trackball()
    assert g._screen_timeout_ms != s0 and sleep_saved == []
    g.handle_key(b"\r")
    assert sleep_saved == [g._screen_timeout_ms]

    # Wake mode
    wake_saved = []
    g.on_wake_mode = lambda m: wake_saved.append(m)
    g._settings_idx = 8
    g._wake_mode = 0
    g.handle_key(b"\r")
    g._irq_up = 1
    g.handle_trackball()
    g.handle_key(b"\x08")
    assert g._wake_mode == 0 and wake_saved == []


def test_settings_lora_inline_edit_and_cancel():
    g, tft = _mkui(trackball=True)
    g.set_lora_config({"freq_khz": 868800, "bw": 125, "sf": 8,
                       "coding_rate": 5, "tx_power": 14})
    g.state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_MAIN
    g._settings_idx = 10
    g.handle_key(b"\r")
    assert g._settings_page == ui._SET_LORA

    # Select SF (field 2), click to enter edit mode
    g._lora_field = 2
    g._irq_click = 1
    g.handle_trackball()
    assert g._settings_editing is True

    # Draw while editing wraps value in <...>
    tft.calls = []
    g.draw()
    txts = _texts(tft)
    assert any("SF     <8>" in t for t in txts), txts

    # Step up twice -> SF 10, then Backspace cancels back to 8 without leaving LoRa page
    g._irq_up = 2
    g.handle_trackball()
    assert g._lora_edit["sf"] == 10
    g.handle_key(b"\x08")
    assert g._settings_editing is False
    assert g._settings_page == ui._SET_LORA
    assert g._lora_edit["sf"] == 8

    # Click to edit again, step to 9, click to accept
    g._irq_click = 1
    g.handle_trackball()
    g._irq_up = 1
    g.handle_trackball()
    g._irq_click = 1
    g.handle_trackball()
    assert g._settings_editing is False
    assert g._lora_edit["sf"] == 9


def test_pro_without_trackball_keeps_direct_left_right_and_click():
    g, _ = _mkui(trackball=False)
    g.state = ui.STATE_SETTINGS
    g._settings_page = ui._SET_MAIN
    g._settings_idx = 4
    g._volume = 5
    # Pro alt+F (nav_event right) still steps directly
    g.nav_event("right")
    g.handle_trackball()
    assert g._volume == 6 and not g._settings_editing
    # Pro Enter/tap still cycles directly without entering edit mode
    g.handle_key(b"\r")
    assert g._volume == 7 and not g._settings_editing


# --- 3. Main screen tab hotkeys & Lookup guard (Issue #21 Point 2) --------


def test_node_screen_space_and_number_keys_switch_tabs():
    g, _ = _mkui()
    assert g.node_tab == ui.TAB_MSG
    # Space cycles forward through all 4 tabs
    g.handle_key(b" ")
    assert g.node_tab == ui.TAB_NET
    g.handle_key(b" ")
    assert g.node_tab == ui.TAB_SSH
    g.handle_key(b" ")
    assert g.node_tab == ui.TAB_RRC
    g.handle_key(b" ")
    assert g.node_tab == ui.TAB_MSG
    # 1-4 jump directly
    g.handle_key(b"3")
    assert g.node_tab == ui.TAB_SSH
    g.handle_key(b"2")
    assert g.node_tab == ui.TAB_NET
    g.handle_key(b"4")
    assert g.node_tab == ui.TAB_RRC
    g.handle_key(b"1")
    assert g.node_tab == ui.TAB_MSG


def test_lookup_mode_keeps_space_digits_and_blocks_trackball_tab_switch():
    g, _ = _mkui()
    g._switch_tab(ui.TAB_NET)
    g.handle_key(b"m")
    assert g._find is True
    # Space and digits type into Lookup query instead of switching tabs
    g.handle_key(b"1")
    g.handle_key(b" ")
    assert g.node_tab == ui.TAB_NET
    assert g._find_q == "1 "
    # Trackball left/right does not drop out of Lookup
    g._irq_left = 1
    g.handle_trackball()
    assert g._find is True
    assert g.node_tab == ui.TAB_NET


# --- 4. NomadNet browser horizontal navigation (Issue #21 Point 3) --------


def test_browser_multi_link_row_navigates_left_right_and_with_n_p():
    g, tft = _mkui()
    page = (
        "Header\n"
        "`[Home`:/page/index.mu] `[Board`:/page/board.mu] `[Files`:/page/files.mu]\n"
        "`[About`:/page/about.mu]\n"
    )
    lines, links = micron.render(page, 40)
    g.show_page("n", "/page/index.mu", lines, links)
    followed = []
    g.on_browse_follow = lambda url: followed.append(url)
    backs = []
    g.on_browse_back = lambda: backs.append(1) or True

    # Move cursor down to row 1 (the 3-link nav bar)
    g._scroll_down()  # row 0
    g._scroll_down()  # row 1
    g.draw()
    assert g._browser_link_rows[1] == 0

    # Roll right selects Board (link 1), then Files (link 2), clamping at Files
    g._irq_right = 1
    g.handle_trackball()
    g.draw()
    assert g._browser_link_rows[1] == 1
    g._browser_follow_cursor()
    assert followed[-1] == ":/page/board.mu"

    g._irq_right = 1
    g.handle_trackball()
    g.draw()
    assert g._browser_link_rows[1] == 2
    # Rolling right past last link on the row clamps (does not jump page)
    g._irq_right = 1
    g.handle_trackball()
    assert g._browser_link_sub == 2 and g.browser_scroll == 0
    g._browser_follow_cursor()
    assert followed[-1] == ":/page/files.mu"

    # Rolling left moves back to Board, then Home, never going back a page
    g._irq_left = 1
    g.handle_trackball()
    assert g._browser_link_sub == 1
    g._irq_left = 1
    g.handle_trackball()
    assert g._browser_link_sub == 0
    g._irq_left = 1
    g.handle_trackball()
    assert g._browser_link_sub == 0 and backs == []

    # n / p step across all links on the multi-link row and into the next row
    g._jump_next_link()
    assert g.browser_cursor == 1 and g._browser_link_sub == 1
    g._jump_next_link()
    assert g.browser_cursor == 1 and g._browser_link_sub == 2
    g._jump_next_link()
    assert g.browser_cursor == 2 and g._browser_link_sub == 0
    g._browser_follow_cursor()
    assert followed[-1] == ":/page/about.mu"

    # p steps back to the rightmost link on the previous row (Files)
    g._jump_prev_link()
    assert g.browser_cursor == 1 and g._browser_link_sub == 2


def _run():
    import traceback
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS  " + name)
        except Exception as e:
            failed += 1
            print("FAIL  " + name + "  ->  " + repr(e))
            traceback.print_exc()
    print("\n%d/%d passed" % (len(tests) - failed, len(tests)))
    return failed


if __name__ == "__main__":
    sys.exit(1 if _run() else 0)
