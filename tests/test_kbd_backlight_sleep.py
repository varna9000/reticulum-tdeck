# The keyboard backlight follows the screen's sleep and wake on every board.
#
# On the T-Deck v1 / Plus, sleeping the screen cuts both the display backlight
# and the keyboard light instead of leaving the keys lit in the dark. On the
# T-Deck Pro, whose e-ink panel holds the last frame with no power, the
# keyboard light is also the visible sign the deck is awake and the largest
# discretionary draw on the board.
#
# Two things have to stay true. The user's preference is the master: an
# explicit OFF is never overridden by a wake. And the sleep/wake path must not
# reach the persisting callback, or every idle timeout rewrites settings.json.
#
# Run:  python3 tests/test_kbd_backlight_sleep.py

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

    def __init__(self, *a, **k):
        self._v = 0

    def irq(self, *a, **k):
        pass

    def value(self, *a):
        if a:
            self._v = a[0]
        return self._v


_machine = types.ModuleType("machine")
_machine.Pin = _Pin
sys.modules["machine"] = _machine

import ui

_failures = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s %s" % (name, detail))
        _failures.append(name)


class FakeTFT:
    def text(self, *a, **k):
        pass

    def fill_rect(self, *a, **k):
        pass

    def fill(self, *a, **k):
        pass


class Deck:
    """A UI plus a record of what reached each backlight callback."""

    def __init__(self, display_backlight):
        self.drives = []   # transient sleep/wake drives
        self.saves = []    # preference changes, which write settings.json
        self.lit = False
        self.gui = ui.UI(FakeTFT(), object(), lambda: b"\x00",
                         node_name="t", trackball=False)
        self.gui.set_backlight(_Pin() if display_backlight else None)
        self.gui.on_kbd_backlight = self._save
        self.gui.on_kbd_backlight_drive = self._drive

    def _drive(self, on):
        self.drives.append(bool(on))
        self.lit = bool(on)
        return True

    def _save(self, on):
        self.saves.append(bool(on))
        self.lit = bool(on)
        return True


def test_light_follows_sleep_without_a_display_backlight():
    print("the light follows the screen where nothing else shows it")
    d = Deck(display_backlight=False)
    d.gui.set_kbd_backlight_pref(True)
    check("turning it on lights it", d.lit is True)

    d.gui.sleep_screen()
    check("sleep puts the light out", d.lit is False, str(d.drives))
    check("sleep does not touch the preference", d.gui._kbd_bl is True)

    d.gui.wake_screen()
    check("wake brings it back", d.lit is True, str(d.drives))


def test_an_explicit_off_survives_a_wake():
    """The preference is the master. A deck whose owner turned the light off
    must not have it lit by every keypress."""
    print("an explicit off stays off")
    d = Deck(display_backlight=False)
    check("starts off", d.gui._kbd_bl is False)

    d.gui.sleep_screen()
    d.gui.wake_screen()
    check("wake leaves an off light off", d.lit is False, str(d.drives))
    check("wake drove nothing at all", d.drives == [], str(d.drives))


def test_sleep_never_writes_settings():
    """on_kbd_backlight persists to settings.json. Routing sleep and wake
    through it would rewrite flash on every inactivity timeout and every
    keypress that wakes the deck."""
    print("sleeping does not rewrite settings.json")
    d = Deck(display_backlight=False)
    d.gui.set_kbd_backlight_pref(True)
    saves_after_pref = len(d.saves)

    for _ in range(5):
        d.gui.sleep_screen()
        d.gui.wake_screen()

    check("the preference was saved once", saves_after_pref == 1, str(d.saves))
    check("five sleep/wake cycles saved nothing more",
          len(d.saves) == saves_after_pref, str(d.saves))
    check("but they did drive the hardware", len(d.drives) == 10, str(d.drives))


def test_a_board_with_a_display_backlight_follows_sleep_too():
    """The v1 / Plus also puts its keyboard light out when the screen sleeps,
    and brings it back on wake without rewriting settings.json."""
    print("a board with a display backlight also follows sleep and wake")
    d = Deck(display_backlight=True)
    d.gui.set_kbd_backlight_pref(True)
    saves_after_pref = len(d.saves)
    d.drives = []

    d.gui.sleep_screen()
    check("sleep puts the keyboard light out", d.lit is False, str(d.drives))
    check("sleep keeps the preference on", d.gui._kbd_bl is True)
    d.gui.wake_screen()
    check("wake brings the keyboard light back", d.lit is True, str(d.drives))
    check("sleep/wake drove off then on", d.drives == [False, True], str(d.drives))
    check("sleep/wake never rewrote settings.json", len(d.saves) == saves_after_pref, str(d.saves))

    # Lock goes through sleep_screen() too.
    d.drives = []
    d.gui.lock()
    check("lock puts the keyboard light out", d.lit is False, str(d.drives))
    d.gui.unlock()
    check("unlock brings the keyboard light back", d.lit is True, str(d.drives))


def test_toggling_off_while_awake_puts_it_out():
    print("the settings toggle still works")
    d = Deck(display_backlight=False)
    d.gui.set_kbd_backlight_pref(True)
    d.gui.set_kbd_backlight_pref(False)
    check("off means off", d.lit is False)
    check("and the state agrees with the preference",
          d.gui._kbd_bl is False and d.gui._kbd_bl_lit is False)

    d.gui.wake_screen()
    check("a later wake does not resurrect it", d.lit is False)


def test_alt_b_goes_through_the_preference():
    """Alt+B used to toggle the pin inside the keyboard driver, which is behind
    the UI's back: Settings kept showing the old value, nothing was persisted,
    and once the light started tracking the screen's sleep the two fought. It
    routes through the preference now, so one keystroke moves everything."""
    print("alt+b keeps the setting, the state and the hardware together")
    d = Deck(display_backlight=False)

    d.gui.toggle_kbd_backlight()
    check("alt+b lights it", d.lit is True)
    check("the setting agrees", d.gui._kbd_bl is True)
    check("and it was persisted", d.saves == [True], str(d.saves))

    d.gui.sleep_screen()
    check("an alt+b light still goes out on sleep", d.lit is False)
    d.gui.wake_screen()
    check("and comes back on wake", d.lit is True)

    d.gui.toggle_kbd_backlight()
    check("alt+b again puts it out", d.lit is False)
    check("the setting followed", d.gui._kbd_bl is False)
    d.gui.wake_screen()
    check("and a later wake does not resurrect it", d.lit is False)


def test_a_refused_drive_leaves_the_state_honest():
    """set_kbd_backlight returns False when the write failed. The UI must not
    then claim the light is lit, or it will never retry."""
    print("a failed drive is not recorded as success")
    d = Deck(display_backlight=False)
    d.gui.set_kbd_backlight_pref(True)
    d.gui.on_kbd_backlight_drive = lambda on: False

    d.gui.sleep_screen()
    check("a refused drive leaves _kbd_bl_lit true", d.gui._kbd_bl_lit is True)


def test_boot_restore_drives_the_saved_preference_either_way():
    """Issue #10: the keyboard MCU keeps its own backlight state across an
    S3 restart, and M5Launcher leaves it lit. Boot must therefore always
    write the saved preference to the hardware -- an OFF included -- not
    assume the keyboard powers up dark."""
    print("boot restore writes the preference to the keyboard, on or off")
    d = Deck(display_backlight=True)
    d.lit = True                       # what the launcher left behind
    check("restoring OFF returns True", d.gui.restore_kbd_backlight(False) is True)
    check("restoring OFF puts the light out", d.lit is False, str(d.drives))
    check("restoring OFF drove exactly one write", d.drives == [False], str(d.drives))
    check("preference is off", d.gui._kbd_bl is False)
    check("hardware state is off", d.gui._kbd_bl_lit is False)
    check("boot restore never rewrites settings.json", d.saves == [], str(d.saves))

    d = Deck(display_backlight=True)
    check("restoring ON lights it", d.gui.restore_kbd_backlight(True) is True and d.lit is True)
    check("preference and state are on", d.gui._kbd_bl is True and d.gui._kbd_bl_lit is True)
    check("still no settings write", d.saves == [], str(d.saves))


def test_boot_restore_refused_write_leaves_state_honest():
    """A pre-2023 keyboard ignores the command and the board returns False.
    The UI must not then claim the light matches the preference."""
    print("a refused boot restore is not recorded as success")
    d = Deck(display_backlight=True)
    d.gui.on_kbd_backlight_drive = lambda on: False
    check("returns False", d.gui.restore_kbd_backlight(True) is False)
    check("state untouched", d.gui._kbd_bl is False and d.gui._kbd_bl_lit is False)


def test_sleep_shows_a_sleep_screen_without_a_display_backlight():
    """An e-ink panel keeps its last frame when the deck sleeps, so the deck
    looks awake and the waking key press looks ignored. Without a backlight
    to switch off, sleep paints a sleep screen with a full refresh, and the
    wake redraw is forced full to replace it cleanly."""
    print("sleep screen on a panel without a backlight")

    class Panel(FakeTFT):
        def __init__(self):
            self.texts = []
            self.flushes = []

        def text(self, font, s, x, y, fg, bg=None):
            self.texts.append(s if isinstance(s, str) else bytes(s).decode("latin-1"))

        def flush(self, force_full=False, user=False):
            self.flushes.append(force_full)

    d = Deck(display_backlight=False)
    d.gui.tft = p = Panel()
    d.gui._panel_flush = p.flush
    d.gui.node_name = "milen"
    d.gui._screen_on = True
    spi = []
    d.gui._spi_acquire = lambda: spi.append("acquire")
    d.gui._spi_release = lambda: spi.append("release")
    d.gui.sleep_screen()
    check("the sleep screen names the node", "milen" in p.texts, str(p.texts))
    check("and says how to wake it", "press any key" in p.texts, str(p.texts))
    check("it is pushed with one full refresh", p.flushes == [True], str(p.flushes))
    check("inside the SPI window", spi == ["acquire", "release"], str(spi))
    d.gui.wake_screen()
    check("waking marks the next redraw dirty and full",
          d.gui.dirty and d.gui._force_full_flush is True)

    lit = Deck(display_backlight=True)
    lit.gui.tft = q = Panel()
    lit.gui._panel_flush = None
    lit.gui._screen_on = True
    lit.gui.sleep_screen()
    check("a board with a backlight just switches it off", q.texts == [], str(q.texts))


if __name__ == "__main__":
    test_sleep_shows_a_sleep_screen_without_a_display_backlight()
    test_light_follows_sleep_without_a_display_backlight()
    test_an_explicit_off_survives_a_wake()
    test_sleep_never_writes_settings()
    test_a_board_with_a_display_backlight_follows_sleep_too()
    test_toggling_off_while_awake_puts_it_out()
    test_alt_b_goes_through_the_preference()
    test_a_refused_drive_leaves_the_state_honest()
    test_boot_restore_drives_the_saved_preference_either_way()
    test_boot_restore_refused_write_leaves_state_honest()
    print()
    if _failures:
        print("%d FAILED: %s" % (len(_failures), ", ".join(_failures)))
        sys.exit(1)
    print("all passed")
