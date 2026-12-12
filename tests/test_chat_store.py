# Host unit tests for chat_store.py and SD Setup/boot integration in ui.py / ui_pro.py.
#
# Run: python3 tests/test_chat_store.py

import os
import shutil
import sys
import tempfile
import types
import time as _time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_now_ms = [10000]
_time.ticks_ms = lambda: _now_ms[0]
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

import chat_store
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


def _make_store(tmpdir, **kw):
    st = chat_store.ChatStore(
        base_dir=os.path.join(tmpdir, "rns_chats"),
        ticks_ms=lambda: _now_ms[0],
        ticks_diff=lambda a, b: a - b,
        **kw
    )
    st.enabled = True
    return st


def test_coalescing_and_roundtrip():
    print("coalescing status updates in RAM and reloading conversations")
    tmp = tempfile.mkdtemp()
    try:
        st = _make_store(tmp, debounce_ms=1500)
        alice = bytes.fromhex("a1" * 16)
        bob = bytes.fromhex("b2" * 16)

        st.enqueue_message(alice, "alice", 1, True, "hi alice", 1000, status=0)
        st.enqueue_status(alice, 1, 2)  # sent — coalesced in queue
        st.enqueue_status(alice, 1, 3)  # delivered — coalesced in queue
        check("not due before debounce", not st.flush_due(_now_ms[0] + 500))
        check("due after debounce", st.flush_due(_now_ms[0] + 1600))
        check("flush succeeds", st.flush() is True)
        check("queue drained", not st.has_pending())

        # File should have exactly 2 lines (1 meta + 1 msg with status 3)
        p = os.path.join(tmp, "rns_chats", alice.hex() + ".jsonl")
        with open(p) as f:
            lines = f.readlines()
        check("status coalesced into single write (2 lines total)", len(lines) == 2, repr(lines))

        # Post-flush terminal status update + second peer
        st.enqueue_message(bob, "bob", 2, True, "yo bob", 2000, status=2)
        st.flush()
        st.enqueue_status(bob, 2, 1)  # transient — ignored after flush
        check("transient post-flush status ignored", not st.has_pending())
        st.enqueue_status(bob, 2, 4)  # failed — persisted
        st.enqueue_name(bob, "bob-new")
        # Name update for an unknown peer must NOT create a file
        stranger = bytes.fromhex("cc" * 16)
        st.enqueue_name(stranger, "stranger")
        st.flush()
        check("no file created for unchatted peer",
              not os.path.exists(os.path.join(tmp, "rns_chats", stranger.hex() + ".jsonl")))

        # Simulated reboot: fresh store loads all conversations sorted newest-first
        st2 = _make_store(tmp)
        loaded = st2.load_all()
        check("two conversations loaded", len(loaded) == 2, repr(loaded))
        check("newest conversation (bob) is first", loaded[0][0] == bob and loaded[0][1] == "bob-new")
        check("bob's post-flush status updated to failed (4)", loaded[0][3][0][3] == 4)
        check("alice loaded with coalesced status delivered (3)",
              loaded[1][0] == alice and loaded[1][1] == "alice" and loaded[1][3][0][3] == 3)
    finally:
        shutil.rmtree(tmp)


def test_corrupt_tail_and_compaction_and_tmp_recovery():
    print("corrupt tail recovery, compaction, and FatFS .tmp crash recovery")
    tmp = tempfile.mkdtemp()
    try:
        st = _make_store(tmp, max_history=5)
        dh = bytes.fromhex("d4" * 16)
        # Write 12 messages (exceeds 2 * max_history = 10 -> triggers compaction)
        for i in range(12):
            st.enqueue_message(dh, "dave", i, i % 2 == 0, "msg %d" % i, 1000 + i, status=3)
        st.flush()
        p = os.path.join(tmp, "rns_chats", dh.hex() + ".jsonl")
        with open(p) as f:
            lines = f.readlines()
        check("compacted to meta + 5 messages (6 lines)", len(lines) == 6, str(len(lines)))

        # Append a torn/truncated JSON line (simulated power loss mid-write)
        with open(p, "a") as f:
            f.write('{"t":"c","i":99,"x":"cut off\n')

        st2 = _make_store(tmp, max_history=5)
        loaded = st2.load_all()
        check("corrupt last line skipped cleanly",
              len(loaded) == 1 and len(loaded[0][3]) == 5 and loaded[0][3][-1][1] == "msg 11",
              repr(loaded))

        # Orphan .tmp recovery (as if power cut between remove(jsonl) and rename(tmp, jsonl))
        tmp_p = os.path.join(tmp, "rns_chats", dh.hex() + ".tmp")
        os.rename(p, tmp_p)
        st3 = _make_store(tmp, max_history=5)
        loaded3 = st3.load_all()
        check("orphan .tmp recovered into .jsonl on boot",
              len(loaded3) == 1 and os.path.exists(p) and not os.path.exists(tmp_p),
              repr(loaded3))
    finally:
        shutil.rmtree(tmp)


def test_delete_and_flush_all_and_oserror():
    print("delete removes SD file, flush_all persists RAM chats, OSError degrades cleanly")
    tmp = tempfile.mkdtemp()
    try:
        st = _make_store(tmp)
        dh = bytes.fromhex("e5" * 16)
        # Simulate toggle OFF -> ON mid-session with in-RAM chats
        peers = {dh: {"name": "eve", "fav": False}}
        hist = {dh: [(True, "hello", 5000, 3, False, False, 0),
                     (False, "back", 5005, 0, False, False, 1)]}
        check("flush_all succeeds", st.flush_all(peers, hist) is True)
        p = os.path.join(tmp, "rns_chats", dh.hex() + ".jsonl")
        check("file created by flush_all", os.path.exists(p))

        # Delete removes file
        st.enqueue_delete(dh)
        check("delete triggers immediate flush_due", st.flush_due())
        st.flush()
        check("file deleted from SD", not os.path.exists(p))

        # OSError isolation
        errs = []
        bad = chat_store.ChatStore(base_dir=os.path.join(tmp, "no_such_mount/sub/rns_chats"),
                                   on_error=lambda e: errs.append(e))
        bad.enabled = True
        bad.enqueue_message(dh, "eve", 1, True, "test", 100)
        check("OSError returns False without raising", bad.flush() is False)
        check("store disabled after OSError", bad.enabled is False and not bad.has_pending())
        check("on_error called once", len(errs) == 1, repr(errs))
    finally:
        shutil.rmtree(tmp)


def test_ui_setup_row_and_boot_node_list_reload():
    print("UI Setup SD toggle visibility (v1) and boot reload into MSG node list")
    tmp = tempfile.mkdtemp()
    try:
        st = _make_store(tmp)
        gui = ui.UI(FakeTFT(), object(), lambda: b"\x00", node_name="me", trackball=True)

        # Without SD: row is hidden and _setup_order() == SETUP_ORDER
        check("no SD: _setup_order equals SETUP_ORDER", gui._setup_order() == ui.SETUP_ORDER)
        check("no SD: _SET_SD_CHATS absent", ui._SET_SD_CHATS not in gui._setup_order())

        # With SD: row appears and toggles via Enter
        saved_pref = []
        gui.set_sd_available(True)
        gui.on_save_chats_sd = lambda v: (saved_pref.append(v), True)[1]
        check("with SD: _SET_SD_CHATS present", ui._SET_SD_CHATS in gui._setup_order())

        gui.state = ui.STATE_SETTINGS
        gui._settings_page = ui._SET_MAIN
        gui._settings_idx = ui._SET_SD_CHATS
        gui.handle_key(b"\r")
        check("Enter toggles _save_chats_sd ON", gui._save_chats_sd is True and saved_pref == [True])
        gui.handle_key(b"\r")
        check("second Enter toggles OFF", gui._save_chats_sd is False and saved_pref == [True, False])

        # Removing SD while selected on SD row moves selection off the hidden row
        gui.set_sd_available(False)
        check("hiding SD moves cursor off _SET_SD_CHATS", gui._settings_idx != ui._SET_SD_CHATS)

        # Wire callbacks, send messages, sleep flush, then simulate reboot into fresh UI
        gui.set_sd_available(True)
        gui.on_chat_message = st.enqueue_message
        gui.on_message_status = st.enqueue_status
        gui.on_peer_name = st.enqueue_name
        gui.on_screen_sleep = lambda: st.flush()

        fav_peer = bytes.fromhex("11" * 16)
        p_old = bytes.fromhex("22" * 16)
        p_new = bytes.fromhex("33" * 16)
        gui.add_peer(fav_peer, "pinned", seen=0, fav=True)
        gui.add_peer(p_old, "older", seen=100)
        gui.add_peer(p_new, "newer", seen=200)
        m1 = gui.add_chat_message(p_old, True, "from old", status=0)
        gui.update_message_status(p_old, m1, 3)
        gui.add_chat_message(fav_peer, False, "from fav")
        gui.add_chat_message(p_new, False, "from new")
        # Make timestamps distinct on disk by flushing with explicit timestamps
        for op in st._pending:
            if op[0] == "msg":
                op[5] = {p_old: 1000, fav_peer: 1500, p_new: 2000}[op[1]]
        gui.sleep_screen()  # triggers on_screen_sleep -> flush()
        check("sleep_screen flushed pending SD queue", not st.has_pending())

        # Simulated reboot: fresh UI with fav_peer loaded from favorites, then SD reload
        gui2 = ui.UI(FakeTFT(), object(), lambda: b"\x00", node_name="me", trackball=True)
        gui2.add_peer(fav_peer, "pinned", seen=0, fav=True)
        st_boot = _make_store(tmp)
        convos = st_boot.load_all()
        for dh, name, _ts, msgs in reversed(convos):
            if dh not in gui2.peers:
                gui2.add_peer(dh, name, seen=0)
            gui2.load_chat_history(dh, msgs)
        gui2._cursor_home()

        check("all three peers restored in node list",
              fav_peer in gui2.peers and p_old in gui2.peers and p_new in gui2.peers)
        check("order is [_NEW, fav_peer, p_new, p_old]",
              gui2._peer_keys == [ui._NEW, fav_peer, p_new, p_old], repr(gui2._peer_keys))
        check("loaded peers have seen == 0",
              gui2.peers[p_new]["seen"] == 0 and gui2.peers[p_old]["seen"] == 0)
        check("no phantom unread badges on reload", gui2.unread == {}, repr(gui2.unread))
        check("chat history restored for every peer",
              len(gui2.chat_history[p_old]) == 1 and gui2.chat_history[p_old][0][3] == 3
              and gui2.chat_history[p_new][0][1] == "from new"
              and gui2.chat_history[fav_peer][0][1] == "from fav")
    finally:
        shutil.rmtree(tmp)


def test_pro_setup_sd_row_visibility():
    print("Pro Setup (ui_pro) SD toggle visibility")
    import ui_pro as P
    gui = ui.UI(FakeTFT(), object(), lambda: b"\x00", node_name="me", trackball=False)
    check("Pro without SD keeps 15 rows", len(P.setup_items(gui)) == 15 and len(P.setup_idx(gui)) == 15)
    gui.set_sd_available(True)
    items = P.setup_items(gui)
    idxs = P.setup_idx(gui)
    check("Pro with SD has 16 rows", len(items) == 16 and len(idxs) == 16)
    k = idxs.index(ui._SET_SD_CHATS)
    check("Pro SD row label & OFF value", items[k][0] == "Save chats to SD" and items[k][1] == "OFF", repr(items[k]))
    gui._save_chats_sd = True
    check("Pro SD row reflects ON", P.setup_items(gui)[k][1] == "ON")


def test_media_lazy_load_eviction_compaction_and_delete():
    print("image & voice persistence, lazy reload after reboot, compaction & delete cleanup")
    tmp = tempfile.mkdtemp()
    try:
        st = _make_store(tmp, max_history=4)
        gui = ui.UI(FakeTFT(), object(), lambda: b"\x00", node_name="me", trackball=True)
        gui.on_chat_message = st.enqueue_message
        gui.on_has_media = st.has_media
        gui.on_load_media = st.load_media

        dh = bytes.fromhex("77" * 16)
        gui.add_peer(dh, "media-peer", seen=100)
        img1 = b"\xff\xd8\xff\xe0FAKEJPEG1"
        img2 = b"\xff\xd8\xff\xe0FAKEJPEG2"
        aud1 = b"\x01\x02\x03CODEC2VOICE"

        m_img1 = gui.add_chat_message(dh, False, "[image 1k] photo", image=img1)
        m_aud1 = gui.add_chat_message(dh, True, "[voice 3s]", status=3, audio=aud1, audio_mode=9)
        m_img2 = gui.add_chat_message(dh, False, "[image 2k] second", image=img2)
        check("flush saves media files", st.flush() is True)
        media_dir = os.path.join(tmp, "rns_chats", "media")
        check("3 media blobs written to media/", len(os.listdir(media_dir)) == 3, repr(os.listdir(media_dir)))

        # Simulate LRU eviction of img1 from RAM mid-session: still viewable via SD!
        gui._image_cache.pop((dh, m_img1), None)
        check("evicted image still reported available via SD", gui._has_image(dh, m_img1) is True)
        gui.selected_peer = dh
        gui._enter_image_view(m_img1)
        check("lazy-loaded evicted image into viewer", gui._viewing_image == img1 and gui.state == ui.STATE_IMAGE)

        # Simulate reboot into fresh UI + fresh ChatStore
        st2 = _make_store(tmp, max_history=4)
        gui2 = ui.UI(FakeTFT(), object(), lambda: b"\x00", node_name="me", trackball=True)
        gui2.on_has_media = st2.has_media
        gui2.on_load_media = st2.load_media
        played = []
        gui2.on_audio_play = lambda data, mode: played.append((data, mode))

        convos = st2.load_all()
        check("reboot loaded 1 convo with 3 messages", len(convos) == 1 and len(convos[0][3]) == 3)
        for peer, name, _ts, msgs in reversed(convos):
            gui2.add_peer(peer, name, seen=0)
            gui2.load_chat_history(peer, msgs, on_media=st2.register_media)

        # Boot must NOT eagerly load media into RAM
        check("RAM image/audio caches empty right after boot",
              gui2._image_cache == {} and gui2._audio_cache == {})
        reloaded_mids = [m[6] for m in gui2.chat_history[dh]]
        rm_img1, rm_aud1, rm_img2 = reloaded_mids
        check("all reloaded media marked non-expired",
              gui2._has_image(dh, rm_img1) and gui2._has_audio(dh, rm_aud1) and gui2._has_image(dh, rm_img2))

        # Lazy-load image on view
        gui2.selected_peer = dh
        gui2._enter_image_view(rm_img2)
        check("lazy-loaded image matches original bytes", gui2._viewing_image == img2)

        # Lazy-load voice on play
        gui2.state = ui.STATE_CHAT
        gui2.chat_cursor = 0
        gui2._visible_image_lines = {}
        gui2._visible_audio_lines = {0: rm_aud1}
        gui2._chat_open_cursor_media()
        check("lazy-loaded voice played with exact bytes and mode",
              played == [(aud1, 9)], repr(played))

        # Compaction: add 6 text messages so img1 & aud1 age out past max_history=4
        for k in range(6):
            st2.enqueue_message(dh, "media-peer", 100 + k, True, "text %d" % k, 5000 + k, status=3)
        st2.flush()
        check("compaction deleted aged-out media files", len(os.listdir(media_dir)) == 0,
              repr(os.listdir(media_dir)))

        # Test flush_all with RAM media + delete cleanup
        dh2 = bytes.fromhex("88" * 16)
        peers = {dh2: {"name": "ram-peer", "fav": False}}
        hist = {dh2: [(False, "[image 1k]", 6000, 0, True, False, 0),
                      (True, "[voice 2s]", 6001, 3, False, True, 1)]}
        st2.flush_all(peers, hist, image_cache={(dh2, 0): img1}, audio_cache={(dh2, 1): (aud1, 8)})
        check("flush_all wrote 2 RAM media blobs to SD", len(os.listdir(media_dir)) == 2,
              repr(os.listdir(media_dir)))
        st2.enqueue_delete(dh2)
        st2.flush()
        check("deleting peer removed its media files too", len(os.listdir(media_dir)) == 0,
              repr(os.listdir(media_dir)))
    finally:
        shutil.rmtree(tmp)


def test_review_regressions():
    print("code-review regressions: mid-session compaction status patch, boot-OFF merge, pre-flush media")
    tmp = tempfile.mkdtemp()
    try:
        # 1. Mid-session compaction must preserve mid so a later status patch still matches
        st = _make_store(tmp, max_history=4)
        dh = bytes.fromhex("55" * 16)
        for i in range(9):  # > 2 * max_history -> triggers mid-session compaction on flush
            st.enqueue_message(dh, "alice", 40 + i, True, "m%d" % i, 1000 + i, status=2)
        st.flush()
        # Delivery proof arrives AFTER compaction for the last message (mid=48)
        st.enqueue_status(dh, 48, 3)
        st.flush()
        st_chk = _make_store(tmp, max_history=4)
        loaded = st_chk.load_all()
        check("post-compaction status patch survived reboot",
              loaded[0][3][-1][1] == "m8" and loaded[0][3][-1][3] == 3, repr(loaded[0][3][-1]))

        # 2. Boot with toggle OFF, chat 1 new msg in RAM, then toggle ON -> must NOT wipe old SD msgs
        st_off = _make_store(tmp, max_history=4)  # fresh store (nothing loaded -> _line_counts empty)
        peers = {dh: {"name": "alice", "fav": False}}
        ram_hist = {dh: [(True, "brand new after boot-off", 2000, 3, False, False, 0)]}
        st_off.flush_all(peers, ram_hist)
        st_after = _make_store(tmp, max_history=4)
        merged = st_after.load_all()[0][3]
        texts = [m[1] for m in merged]
        check("flush_all merged prior SD history with new RAM msg",
              "m8" in texts and texts[-1] == "brand new after boot-off", repr(texts))

        # 3. Pre-flush LRU eviction: media still in _pending is reported available & loadable
        st_p = _make_store(tmp, max_history=10)
        p2 = bytes.fromhex("66" * 16)
        blob = b"\xff\xd8PENDING_JPEG"
        st_p.enqueue_message(p2, "bob", 7, False, "[image 1k]", 3000, has_image=True, image=blob)
        # Note: NOT flushed yet!
        check("pending media reported available by has_media()", st_p.has_media(p2, 7) is True)
        check("pending media returned by load_media()", st_p.load_media(p2, 7) == ("img", blob, None))
    finally:
        shutil.rmtree(tmp)


def test_gpt_fat_partition_detection_and_slice():
    """macOS Disk Utility formats SD cards with GPT (EFI + Basic Data FAT32).
    _find_gpt_fat_partition skips the EFI System Partition and returns the
    Basic Data FAT32 span; _PartitionBlockDev shifts LBA reads/writes."""
    class FakeBlockDev:
        def __init__(self, sectors_map, total=8000000):
            self.sectors = total
            self._m = sectors_map
            self.writes = []
        def readblocks(self, n, buf, off=None):
            data = self._m.get(n, b"\x00" * len(buf))
            buf[:] = data[:len(buf)]
        def writeblocks(self, n, buf, off=None):
            self.writes.append((n, bytes(buf)))
        def ioctl(self, op, arg):
            return self.sectors if op == 4 else 512

    hdr = bytearray(512)
    hdr[0:8] = b"EFI PART"
    hdr[72:80] = (2).to_bytes(8, "little")
    hdr[80:84] = (128).to_bytes(4, "little")
    hdr[84:88] = (128).to_bytes(4, "little")

    entries = bytearray(512)
    # Entry 0: EFI System Partition (must be skipped even though it is FAT32)
    entries[0:16] = chat_store._GPT_EFI_GUID
    entries[32:40] = (40).to_bytes(8, "little")
    entries[40:48] = (409639).to_bytes(8, "little")
    # Entry 1: Microsoft Basic Data FAT32 partition
    entries[128:144] = chat_store._GPT_BASIC_DATA_GUID
    entries[128 + 32:128 + 40] = (411648).to_bytes(8, "little")
    entries[128 + 40:128 + 48] = (7624703).to_bytes(8, "little")

    vbr = bytearray(512)
    vbr[82:90] = b"FAT32   "
    vbr[510] = 0x55
    vbr[511] = 0xAA

    dev = FakeBlockDev({1: bytes(hdr), 2: bytes(entries), 40: bytes(vbr), 411648: bytes(vbr)})
    span = chat_store._find_gpt_fat_partition(dev)
    check("GPT skips EFI and selects Basic Data FAT32",
          span == (411648, 7624703 - 411648 + 1), repr(span))

    pdev = chat_store._PartitionBlockDev(dev, span[0], span[1])
    buf = bytearray(512)
    pdev.readblocks(0, buf)
    check("PartitionBlockDev shifts readblocks by start_lba",
          buf[82:90] == b"FAT32   ")
    pdev.writeblocks(5, b"X" * 512)
    check("PartitionBlockDev shifts writeblocks by start_lba",
          dev.writes == [(411653, b"X" * 512)], repr(dev.writes))
    check("PartitionBlockDev ioctl(4) returns partition sector count",
          pdev.ioctl(4, 0) == span[1])

    # Non-GPT card returns None cleanly
    check("non-GPT card returns None",
          chat_store._find_gpt_fat_partition(FakeBlockDev({})) is None)


if __name__ == "__main__":
    test_coalescing_and_roundtrip()
    test_corrupt_tail_and_compaction_and_tmp_recovery()
    test_delete_and_flush_all_and_oserror()
    test_ui_setup_row_and_boot_node_list_reload()
    test_pro_setup_sd_row_visibility()
    test_media_lazy_load_eviction_compaction_and_delete()
    test_review_regressions()
    test_gpt_fat_partition_detection_and_slice()
    print()
    if _failures:
        print("%d FAILED: %s" % (len(_failures), ", ".join(_failures)))
        sys.exit(1)
    print("all chat_store tests passed")
