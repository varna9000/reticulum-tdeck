# tdeck_node._show_audio_status: set the navbar's audio status and wait until the
# panel shows it before the caller starts work that starves the GUI task (the
# playback thread, the codec2 decode). Lifted out of tdeck_node.py (it starts
# hardware at import) and run against a fake gui.
#
# Run:  python3 tests/test_audio_status.py

import ast
import asyncio
import os
import sys
import time as _time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_time.ticks_ms = lambda: int(_time.monotonic() * 1000)
_time.ticks_diff = lambda a, b: a - b
_uasyncio = types.ModuleType("uasyncio")
_uasyncio.sleep_ms = lambda ms: asyncio.sleep(ms / 1000)
sys.modules["uasyncio"] = _uasyncio


class _Pin:
    IN = 0; OUT = 1; PULL_UP = 2; IRQ_FALLING = 4; IRQ_RISING = 8
    def __init__(self, *a, **k): pass
    def irq(self, *a, **k): pass
    def value(self, *a): return 1


_m = types.ModuleType("machine")
_m.Pin = _Pin
sys.modules.setdefault("machine", _m)


def _lifted_names(*names):
    with open(os.path.join(ROOT, "tdeck_node.py")) as f:
        tree = ast.parse(f.read())
    keep = []
    for n in tree.body:
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name in names:
            keep.append(n)
    assert len(keep) == len(names), (names, [n.name for n in keep])
    return compile(ast.Module(body=keep, type_ignores=[]), "tdeck_node.py", "exec")


def _lifted():
    return _lifted_names("_show_audio_status")


class Gui:
    def __init__(self, screen_on=True, paint_after=None):
        self._screen_on = screen_on
        self._audio_status = None
        self._nav_mid_cache = "x"
        self.dirty = False
        self.user = 0
        self.painted = None
        self.paint_after = paint_after          # polls until the "gui_loop" paints

    def note_user_input(self):
        self.user += 1

    def audio_status_shown(self):
        if self.paint_after is not None:
            self.paint_after -= 1
            if self.paint_after <= 0:
                self.painted = self._audio_status
        return self.painted == self._audio_status


def _run(gui, text, timeout_ms=3000):
    g = {"gui": gui, "time": _time}
    exec(_lifted(), g)
    t0 = _time.monotonic()
    asyncio.run(g["_show_audio_status"](text, timeout_ms))
    return _time.monotonic() - t0


def test_waits_until_the_status_is_painted():
    gui = Gui(paint_after=5)
    dt = _run(gui, "playing")
    assert gui._audio_status == "playing" and gui.painted == "playing"
    assert gui.dirty and gui._nav_mid_cache == "" and gui.user == 1
    assert dt < 1.0, dt


def test_screen_off_does_not_wait():
    gui = Gui(screen_on=False)
    dt = _run(gui, "playing")
    assert gui._audio_status == "playing" and dt < 0.05, dt


def test_gives_up_after_the_timeout():
    gui = Gui(paint_after=10 ** 9)
    dt = _run(gui, "playing", timeout_ms=200)
    assert 0.15 < dt < 1.0, dt


def test_stop_audio_play_interrupts_async_playback():
    """stop_audio_play() interrupts _play_audio early and clears state; when
    idle (e.g. during 'sending'), it returns False without setting _audio_stop."""
    import gc
    gui = Gui(paint_after=1)
    chunks_played = []

    class FakeSound:
        async def play_pcm_async(self, pcm_bytes, should_stop=None):
            for off in range(0, len(pcm_bytes), 1024):
                if should_stop is not None and should_stop():
                    return True
                chunks_played.append(min(1024, len(pcm_bytes) - off))
                await asyncio.sleep(0.01)
                if len(chunks_played) == 2:
                    assert ns["stop_audio_play"]() is True
            return False

    pcm = bytes(1024 * 20)  # 20 chunks (~1.3 s)
    audio_data = b"codec2-blob"
    ns = {
        "gui": gui, "time": _time, "gc": gc, "DEBUG": 0,
        "sound": FakeSound(), "_codec2_mod": None,
        "_pcm_cache": {id(audio_data): pcm},
        "_audio_playing": False, "_audio_stop": False,
    }
    exec(_lifted_names("_show_audio_status", "stop_audio_play", "_play_audio"), ns)
    assert ns["stop_audio_play"]() is False
    assert ns["_audio_stop"] is False
    asyncio.run(ns["_play_audio"](audio_data, 9))
    assert len(chunks_played) == 2, chunks_played
    assert ns["_audio_playing"] is False and ns["_audio_stop"] is False
    assert gui._audio_status is None and gui._playing_mid is None and gui.dirty is True


def test_sound_play_pcm_async_stop_and_complete():
    """Sound.play_pcm_async streams in chunks, calls stop_tx on cancel, restores
    BLOCKING mode via irq(None) on normal completion, and blocks tones while active."""
    sys.path.insert(0, ROOT)
    if "micropython" not in sys.modules:
        mp = types.ModuleType("micropython")
        mp.viper = lambda f: f
        sys.modules["micropython"] = mp

    written = []
    events = []

    class FakeI2S:
        TX = 1; RX = 0; MONO = 0; STEREO = 1
        def __init__(self, *a, **k):
            events.append("new")
        def init(self, *a, **k):
            events.append("reinit")
        def write(self, b):
            written.append(len(b))
            return len(b)
        def irq(self, fn):
            events.append(("irq", fn))

    sys.modules["machine"].I2S = FakeI2S

    class FakeStreamWriter:
        def __init__(self, s, e=None):
            self.s = s
            self.out_buf = b""
        async def drain(self):
            if self.out_buf:
                self.s.write(self.out_buf)
                self.out_buf = b""
            await asyncio.sleep(0)

    _uasyncio.StreamWriter = FakeStreamWriter

    import sound
    s = sound.Sound()
    s.init()
    s.volume = 10  # skip viper scaling

    # 1. Cancel after 3 chunks -> stop_tx() reinits I2S immediately
    stop = [False]
    async def run_cancel():
        async def trigger():
            while len(written) < 3:
                await asyncio.sleep(0)
            # Tones are suppressed while voice playback owns I2S
            n_before = len(written)
            s.play_rx()
            assert len(written) == n_before
            stop[0] = True
        t = asyncio.create_task(trigger())
        res = await s.play_pcm_async(bytes(1024 * 10), lambda: stop[0])
        await t
        return res

    assert asyncio.run(run_cancel()) is True
    assert len(written) == 3, written
    assert "reinit" in events, events
    assert s._playing_pcm is False

    # 2. Complete normally -> irq(None) restores BLOCKING mode without reinit
    written.clear()
    events.clear()
    res = asyncio.run(s.play_pcm_async(bytes(320), lambda: False))  # 20ms clip
    assert res is False
    assert ("irq", None) in events and "reinit" not in events, events
    assert s._playing_pcm is False
    # Tones work again after playback finishes
    s.play_tx()
    assert len(written) == 2, written


def test_trackball_click_stops_audio_without_acting_underneath():
    """Clicking the trackball while audio is playing stops playback and does
    not open a chat/image or restart the voice message."""
    sys.path.insert(0, ROOT)
    import ui

    class FakeTFT:
        def text(self, *a, **k): pass
        def fill_rect(self, *a, **k): pass
        def fill(self, *a, **k): pass

    g = ui.UI(FakeTFT(), object(), lambda: b"\x00", node_name="t", trackball=True)
    stops = []
    plays = []
    g.on_audio_stop = lambda: stops.append(1) or True
    g.on_audio_play = lambda d, m: plays.append((d, m))

    # Playing while in STATE_CHAT on a voice line: click stops, does NOT re-play
    dh = bytes.fromhex("aa" * 16)
    g.add_peer(dh, "alice")
    mid = g.add_chat_message(dh, False, "[voice 10s]", audio=b"aud", audio_mode=9)
    g.state = ui.STATE_CHAT
    g.selected_peer = dh
    g.chat_cursor = 0
    g._visible_audio_lines = {0: mid}
    g._audio_status = "playing"
    g._irq_click = 1
    assert g.handle_trackball() is True
    assert stops == [1] and plays == [], (stops, plays)

    # Playing while on STATE_NODES: click stops and stays on STATE_NODES
    g.state = ui.STATE_NODES
    g.selected_idx = 1
    g._irq_click = 1
    assert g.handle_trackball() is True
    assert stops == [1, 1] and g.state == ui.STATE_NODES, (stops, g.state)

    # Enter on empty composer while playing also stops instead of re-playing
    g.state = ui.STATE_CHAT
    g._chat_open_cursor_media()
    assert stops == [1, 1, 1] and plays == [], (stops, plays)


def test_pro_stop_tile_and_navbar_tap_stop():
    """On T-Deck Pro, the playing voice tile shows 'tap to stop' + stop icon,
    and tapping the top navbar stops playback from any screen."""
    sys.path.insert(0, ROOT)
    import ui
    import ui_pro as P
    import touch_ui

    texts = []

    class RecTFT:
        def text(self, font, s, *a, **k):
            texts.append(s if isinstance(s, str) else bytes(s).decode("latin-1"))
        def fill_rect(self, *a, **k): pass
        def fill(self, *a, **k): pass

    g = ui.UI(RecTFT(), object(), lambda: b"\x00", node_name="t", trackball=False)
    stops = []
    g.on_audio_stop = lambda: stops.append(1) or True
    dh = bytes.fromhex("bb" * 16)
    g.add_peer(dh, "bob")
    mid = g.add_chat_message(dh, False, "[voice 12s]", audio=b"aud", audio_mode=9)
    g.state = ui.STATE_CHAT
    g.selected_peer = dh
    g._audio_status = "playing"
    g._playing_mid = (dh, mid)

    # Render playing voice pill via _draw_chat_item
    item = (P.K_VOICE, False, (), mid, P.F_VOICE, "0:12", 0, "")
    P._draw_chat_item(g, item, 100, hl=False, expired=False, playing=True)
    assert any("Playing" in t for t in texts), texts

    # Tapping the navbar (y < NAV_H) while playing stops playback from any screen
    g.state = ui.STATE_NODES
    assert touch_ui._tap(g, 120, 8) is True
    assert stops == [1], stops


if __name__ == "__main__":
    failed = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            try:
                v()
                print("ok  ", k)
            except Exception as e:
                failed += 1
                print("FAIL", k, type(e).__name__, e)
    print("\n%s" % ("all ok" if not failed else "%d FAILED" % failed))
    sys.exit(1 if failed else 0)
