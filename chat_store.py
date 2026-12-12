# Optional SD-card conversation persistence (/sd/rns_chats/<32hex>.jsonl)
# with lazy-loaded binary media (/sd/rns_chats/media/<id>.img / .aud).
#
# Designed for LilyGO T-Deck (v1 / Plus / Pro) on a shared SPI1 bus:
#   - SDMount handles probing, mounting VfsFat at /sd, and unmounting into
#     CMD0 idle when the setting is OFF (minimising standby current).
#   - ChatStore keeps UI/RX/TX paths O(1) and SPI-free via a debounced async
#     flush queue that coalesces status transitions in RAM (pending -> sent ->
#     delivered collapses into a single FAT32 write), batches by peer, skips
#     busy windows (voice recording, touch drag, e-ink refresh, audio playback),
#     and compacts overgrown JSONL files using FatFS-safe .tmp replacement.
#   - Images (JPEG/WebP) and voice clips (Codec2) are saved as separate binary
#     files under /sd/rns_chats/media/ and lazy-loaded on click, so boot stays
#     fast (~30 ms) with zero extra RAM. Aged-out or deleted conversations
#     automatically remove their media files.
#   - Pure Python + standard os/json so it runs identically on MicroPython and
#     under CPython host unit tests against a temp directory.

import json
import os
import time

# Delivery status constants matching ui.py (terminal states persisted on patch)
_STATUS_DELIVERED = 3
_STATUS_FAILED = 4


def _default_ticks_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _default_ticks_diff(a, b):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(a, b)
    return a - b


def _is_hex32(s):
    if len(s) != 32:
        return False
    for c in s:
        if c not in "0123456789abcdefABCDEF":
            return False
    return True


def _path_exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _remove_quiet(path):
    try:
        os.remove(path)
    except OSError:
        pass


# Mixed-endian GPT partition type GUIDs (16 bytes as stored on disk).
_GPT_EFI_GUID = b"\x28\x73\x2a\xc1\x1f\xf8\xd2\x11\xba\x4b\x00\xa0\xc9\x3e\xc9\x3b"
_GPT_BASIC_DATA_GUID = b"\xa2\xa0\xd0\xeb\xe5\xb9\x33\x44\x87\xc0\x68\xb6\xb7\x26\x99\xc7"


class _PartitionBlockDev:
    """Block-device slice mapping LBA 0..count-1 onto a GPT partition offset.

    MicroPython's FatFS builds without FF_USE_GPT and only parses MBR tables,
    so cards formatted by macOS Disk Utility (GPT + 200 MB EFI + FAT32 data
    partition) fail os.mount(os.VfsFat(card), '/sd') with ENODEV. Wrapping the
    data partition's LBA range lets VfsFat mount it directly with zero extra
    overhead per read/write.
    """

    def __init__(self, dev, start_lba, sector_count):
        self._dev = dev
        self._off = start_lba
        self._cnt = sector_count

    def readblocks(self, block_num, buf, off=None):
        if off is not None:
            return self._dev.readblocks(block_num + self._off, buf, off)
        return self._dev.readblocks(block_num + self._off, buf)

    def writeblocks(self, block_num, buf, off=None):
        if off is not None:
            return self._dev.writeblocks(block_num + self._off, buf, off)
        return self._dev.writeblocks(block_num + self._off, buf)

    def ioctl(self, op, arg):
        if op == 4:
            return self._cnt
        return self._dev.ioctl(op, arg)


def _find_gpt_fat_partition(card):
    """If `card` carries a GPT table, return (start_lba, sector_count) of the
    first non-EFI FAT16/FAT32 data partition, else None."""
    buf = bytearray(512)
    try:
        card.readblocks(1, buf)
    except Exception:
        return None
    if bytes(buf[0:8]) != b"EFI PART":
        return None
    part_lba = int.from_bytes(buf[72:80], "little")
    num_parts = min(int.from_bytes(buf[80:84], "little"), 16)
    part_sz = int.from_bytes(buf[84:88], "little")
    if part_sz != 128 or part_lba < 2 or num_parts <= 0:
        return None
    total_sectors = getattr(card, "sectors", 0) or card.ioctl(4, 0)
    vbr = bytearray(512)
    fallback = None
    cur_sec = -1
    for i in range(num_parts):
        sec = part_lba + (i // 4)
        if sec != cur_sec:
            try:
                card.readblocks(sec, buf)
            except Exception:
                return fallback
            cur_sec = sec
        o = (i % 4) * 128
        guid = bytes(buf[o:o + 16])
        if guid == b"\x00" * 16 or guid == _GPT_EFI_GUID:
            continue
        first_lba = int.from_bytes(buf[o + 32:o + 40], "little")
        last_lba = int.from_bytes(buf[o + 40:o + 48], "little")
        if first_lba <= 0 or last_lba < first_lba:
            continue
        if total_sectors and last_lba >= total_sectors:
            continue
        try:
            card.readblocks(first_lba, vbr)
        except Exception:
            continue
        if vbr[510] != 0x55 or vbr[511] != 0xAA:
            continue
        if b"FAT" not in bytes(vbr[54:62]) and b"FAT" not in bytes(vbr[82:90]):
            continue
        span = (first_lba, last_lba - first_lba + 1)
        if guid == _GPT_BASIC_DATA_GUID:
            return span
        if fallback is None:
            fallback = span
    return fallback


class SDMount:
    """Manages microSD detection, VfsFat mounting, and CMD0 idle handoff."""

    def __init__(self, spi, cs, acquire, release, mount_point="/sd",
                 baudrate=10_000_000):
        self.spi = spi
        self.cs = cs
        self.acquire = acquire
        self.release = release
        self.mount_point = mount_point
        self.baudrate = baudrate
        self.present = False
        self.mounted = False
        self._card = None

    def probe_and_mount(self, keep_mounted=True):
        """Probe once at boot. Sets `present = True` only if a card answers AND
        mounts as a readable FAT filesystem. If `keep_mounted` is False, unmounts
        and puts the card into CMD0 idle to minimise standby draw."""
        if not self.mount():
            self.present = False
            return False
        self.present = True
        if not keep_mounted:
            self.unmount_and_idle()
        return True

    def mount(self):
        """Init the SD card and mount VfsFat at `mount_point` (MBR or GPT)."""
        if self.mounted:
            return True
        try:
            import sdcard
            try:
                import uos as _uos
            except ImportError:
                import os as _uos
            card = sdcard.SDCard(
                self.spi, self.cs,
                baudrate=self.baudrate,
                acquire=self.acquire,
                release=self.release,
            )
            self._card = card
            try:
                vfs = _uos.VfsFat(card)
                _uos.mount(vfs, self.mount_point)
            except OSError:
                part = _find_gpt_fat_partition(card)
                if part is None:
                    raise
                vfs = _uos.VfsFat(_PartitionBlockDev(card, part[0], part[1]))
                _uos.mount(vfs, self.mount_point)
            # Verify readable root directory (rejects unformatted cards)
            _uos.listdir(self.mount_point)
            self.mounted = True
            return True
        except Exception:
            self.unmount_and_idle()
            return False

    def unmount_and_idle(self):
        """Unmount /sd and send CMD0 + trailing idle clocks so the card enters
        its lowest-power standby state."""
        try:
            try:
                import uos as _uos
            except ImportError:
                import os as _uos
            _uos.umount(self.mount_point)
        except Exception:
            pass
        card = self._card
        self._card = None
        self.mounted = False
        if card is not None:
            try:
                card.idle()
            except Exception:
                pass


class ChatStore:
    """Append-only JSONL conversation store with debounced async flushing
    and lazy-loaded binary media attachments."""

    def __init__(self, base_dir="/sd/rns_chats", max_peers=64, max_history=30,
                 debounce_ms=1500, flush_threshold=8, on_error=None,
                 ticks_ms=None, ticks_diff=None):
        self.base_dir = base_dir.rstrip("/")
        self.media_dir = self.base_dir + "/media"
        self.max_peers = max_peers
        self.max_history = max_history
        self.debounce_ms = debounce_ms
        self.flush_threshold = flush_threshold
        self.on_error = on_error
        self._ticks_ms = ticks_ms or _default_ticks_ms
        self._ticks_diff = ticks_diff or _default_ticks_diff

        self.enabled = False
        self._dir_ready = False
        self._media_dir_ready = False
        self._pending = []
        self._last_enq_ms = 0
        self._flush_now = False
        self._saved_names = {}   # dest_hash -> last name persisted
        self._line_counts = {}   # dest_hash -> approx line count in .jsonl
        self._media_refs = {}    # (dest_hash, mid) -> (filename, kind, audio_mode)

    def _path(self, dest_hash, ext=".jsonl"):
        return self.base_dir + "/" + dest_hash.hex() + ext

    def _media_path(self, filename):
        return self.media_dir + "/" + filename

    def _ensure_dir(self):
        if self._dir_ready:
            return
        try:
            os.mkdir(self.base_dir)
        except OSError:
            # May already exist; verify with stat so real I/O errors surface
            os.stat(self.base_dir)
        self._dir_ready = True

    def _ensure_media_dir(self):
        self._ensure_dir()
        if self._media_dir_ready:
            return
        try:
            os.mkdir(self.media_dir)
        except OSError:
            os.stat(self.media_dir)
        self._media_dir_ready = True

    def reset_mount_state(self):
        """Call when /sd is unmounted so a remount (or card swap) re-verifies
        directories."""
        self._dir_ready = False
        self._media_dir_ready = False
        self._flush_now = False

    def _fail(self, exc):
        self.enabled = False
        self.reset_mount_state()
        self._pending.clear()
        if self.on_error is not None:
            try:
                self.on_error(exc)
            except Exception:
                pass

    # --- Enqueue API (O(1), zero SPI, safe on UI/RX/TX paths) --------------

    def enqueue_message(self, dest_hash, peer_name, mid, is_mine, text, ts,
                        status=0, has_image=False, has_audio=False,
                        image=None, audio=None, audio_mode=None):
        if not self.enabled or not dest_hash:
            return
        if peer_name and peer_name != "?" and self._saved_names.get(dest_hash) != peer_name:
            self._saved_names[dest_hash] = peer_name
            self._pending.append(("meta", dest_hash, peer_name))
        self._pending.append([
            "msg", dest_hash, int(mid), 1 if is_mine else 0,
            text or "", int(ts or 0), int(status or 0),
            1 if has_image else 0, 1 if has_audio else 0,
            image, audio, audio_mode,
        ])
        self._last_enq_ms = self._ticks_ms()

    def enqueue_status(self, dest_hash, mid, status):
        if not self.enabled or not dest_hash:
            return
        mid = int(mid)
        status = int(status)
        # Coalesce in RAM if the message has not hit SD yet (3 writes -> 1).
        for i in range(len(self._pending) - 1, -1, -1):
            op = self._pending[i]
            if op[0] == "msg" and op[1] == dest_hash and op[2] == mid:
                op[6] = status
                self._last_enq_ms = self._ticks_ms()
                return
        # Once already flushed, only record terminal states to spare SD writes.
        if status in (_STATUS_DELIVERED, _STATUS_FAILED):
            self._pending.append(("st", dest_hash, mid, status))
            self._last_enq_ms = self._ticks_ms()

    def enqueue_name(self, dest_hash, name):
        """Record a display name change only for peers with a saved chat."""
        if not self.enabled or not dest_hash or not name or name == "?":
            return
        if self._saved_names.get(dest_hash) == name:
            return
        known = dest_hash in self._line_counts
        if not known:
            for op in self._pending:
                if op[0] == "msg" and op[1] == dest_hash:
                    known = True
                    break
        if not known:
            return
        self._saved_names[dest_hash] = name
        self._pending.append(("meta", dest_hash, name))
        self._last_enq_ms = self._ticks_ms()

    def enqueue_delete(self, dest_hash):
        if not dest_hash:
            return
        self._pending = [op for op in self._pending if op[1] != dest_hash]
        self._saved_names.pop(dest_hash, None)
        self._line_counts.pop(dest_hash, None)
        for k in [k for k in self._media_refs if k[0] == dest_hash]:
            self._media_refs.pop(k, None)
        if self.enabled:
            self._pending.append(("del", dest_hash))
            self._flush_now = True
            self._last_enq_ms = self._ticks_ms()

    def request_flush(self):
        if self._pending:
            self._flush_now = True

    def has_pending(self):
        return bool(self._pending)

    def flush_due(self, now_ms=None):
        if not self.enabled or not self._pending:
            return False
        if self._flush_now or len(self._pending) >= self.flush_threshold:
            return True
        if now_ms is None:
            now_ms = self._ticks_ms()
        return self._ticks_diff(now_ms, self._last_enq_ms) >= self.debounce_ms

    # --- Lazy media API ----------------------------------------------------

    def register_media(self, dest_hash, mid, media_ref):
        """Map a boot-loaded (dest_hash, mid) to its SD media_ref tuple
        (filename, kind, audio_mode)."""
        if media_ref is not None:
            self._media_refs[(dest_hash, int(mid))] = media_ref

    def _pending_media(self, dest_hash, mid):
        for i in range(len(self._pending) - 1, -1, -1):
            op = self._pending[i]
            if op[0] == "msg" and op[1] == dest_hash and op[2] == mid:
                if op[9] is not None:
                    return ("img", op[9], None)
                if op[10] is not None:
                    return ("aud", op[10], op[11])
                return None
        return None

    def has_media(self, dest_hash, mid):
        """O(1) RAM check (zero SPI): True when SD (or pending flush queue)
        holds the media blob."""
        if not self.enabled:
            return False
        mid = int(mid)
        if (dest_hash, mid) in self._media_refs:
            return True
        return self._pending_media(dest_hash, mid) is not None

    def load_media(self, dest_hash, mid):
        """Lazy-load one image or voice blob from SD (or pending queue if not
        yet flushed). Returns (kind, bytes, audio_mode) or None."""
        if not self.enabled:
            return None
        mid = int(mid)
        pend = self._pending_media(dest_hash, mid)
        if pend is not None:
            return pend
        key = (dest_hash, mid)
        ref = self._media_refs.get(key)
        if ref is None:
            return None
        fn, kind, audio_mode = ref
        try:
            with open(self._media_path(fn), "rb") as f:
                data = f.read()
            return (kind, data, audio_mode)
        except OSError as e:
            if not _path_exists(self.base_dir):
                self._fail(e)
            else:
                self._media_refs.pop(key, None)
            return None

    # --- Disk I/O ----------------------------------------------------------

    def _save_media_blob(self, dest_hash, ts, mid, kind, data):
        self._ensure_media_dir()
        stem = "%s_%d_%d" % (dest_hash[:8].hex(), int(ts or 0), int(mid))
        ext = ".img" if kind == "img" else ".aud"
        fn = stem + ext
        n = 1
        while _path_exists(self._media_path(fn)):
            fn = "%s_%d%s" % (stem, n, ext)
            n += 1
        with open(self._media_path(fn), "wb") as f:
            f.write(data)
        return fn

    def _delete_peer_media(self, dest_hash):
        p = self._path(dest_hash, ".jsonl")
        if _path_exists(p):
            try:
                _, _, _, all_mfs = self._parse_file(p)
                for fn in all_mfs:
                    _remove_quiet(self._media_path(fn))
            except OSError:
                pass

    def _encode_op(self, op):
        kind = op[0]
        if kind == "meta":
            return json.dumps({"t": "m", "n": op[2]}) + "\n"
        if kind == "msg":
            dh, mid = op[1], op[2]
            rec = {
                "t": "c", "i": mid, "o": op[3], "x": op[4],
                "k": op[5], "s": op[6], "p": op[7], "a": op[8],
            }
            if op[9] is not None:       # image bytes
                fn = self._save_media_blob(dh, op[5], mid, "img", op[9])
                rec["mf"] = fn
                self._media_refs[(dh, mid)] = (fn, "img", None)
            elif op[10] is not None:    # audio bytes
                fn = self._save_media_blob(dh, op[5], mid, "aud", op[10])
                rec["mf"] = fn
                if op[11] is not None:
                    rec["am"] = op[11]
                self._media_refs[(dh, mid)] = (fn, "aud", op[11])
            return json.dumps(rec) + "\n"
        if kind == "st":
            return json.dumps({"t": "s", "i": op[2], "s": op[3]}) + "\n"
        return ""

    def _write_compacted(self, dest_hash, name, msgs, old_mfs=None):
        """Rewrite <hex>.jsonl via <hex>.tmp (FatFS rename fails on EEXIST)
        and remove any aged-out media blobs no longer referenced. Preserves
        each message's id when present so in-flight status patches still match."""
        tmp = self._path(dest_hash, ".tmp")
        dst = self._path(dest_hash, ".jsonl")
        lines = 0
        kept_mfs = set()
        with open(tmp, "w") as f:
            if name and name != "?":
                f.write(json.dumps({"t": "m", "n": name}) + "\n")
                lines += 1
            for seq, m in enumerate(msgs):
                # m = (is_mine, text, ts, status, has_image, has_audio, media_ref[, mid])
                mid = int(m[7]) if len(m) > 7 else seq
                rec = {
                    "t": "c", "i": mid, "o": 1 if m[0] else 0, "x": m[1],
                    "k": int(m[2] or 0), "s": int(m[3] or 0),
                    "p": 1 if m[4] else 0, "a": 1 if m[5] else 0,
                }
                mref = m[6] if len(m) > 6 else None
                if mref is not None:
                    rec["mf"] = mref[0]
                    kept_mfs.add(mref[0])
                    if mref[1] == "aud" and mref[2] is not None:
                        rec["am"] = mref[2]
                f.write(json.dumps(rec) + "\n")
                lines += 1
        _remove_quiet(dst)
        os.rename(tmp, dst)
        if old_mfs:
            for fn in old_mfs:
                if fn not in kept_mfs:
                    _remove_quiet(self._media_path(fn))
                    for k in [k for k, v in self._media_refs.items() if k[0] == dest_hash and v[0] == fn]:
                        self._media_refs.pop(k, None)
        self._line_counts[dest_hash] = lines
        if name and name != "?":
            self._saved_names[dest_hash] = name

    def _parse_file(self, path):
        """Stream-parse one .jsonl file.
        Returns (name, msgs, total_lines, all_mfs) where each msg is
        (is_mine, text, ts, status, has_image, has_audio, media_ref, seq_id)."""
        name = None
        msgs = []   # [is_mine, text, ts, status, has_image, has_audio, media_ref, seq_id]
        total_lines = 0
        all_mfs = set()
        with open(path, "r") as f:
            for line in f:
                total_lines += 1
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue  # truncated or corrupt line (e.g. battery pull)
                if not isinstance(rec, dict):
                    continue
                t = rec.get("t")
                if t == "m":
                    n = rec.get("n")
                    if isinstance(n, str) and n:
                        name = n
                elif t == "c":
                    has_img = bool(rec.get("p"))
                    has_aud = bool(rec.get("a"))
                    mf = rec.get("mf")
                    mref = None
                    if isinstance(mf, str) and mf:
                        all_mfs.add(mf)
                        if has_img:
                            mref = (mf, "img", None)
                        elif has_aud:
                            mref = (mf, "aud", rec.get("am"))
                    msgs.append([
                        bool(rec.get("o")),
                        rec.get("x") or "",
                        int(rec.get("k") or 0),
                        int(rec.get("s") or 0),
                        has_img,
                        has_aud,
                        mref,
                        int(rec.get("i") or 0),
                    ])
                    if len(msgs) > self.max_history:
                        del msgs[0]
                elif t == "s":
                    sid = int(rec.get("i") or 0)
                    st = int(rec.get("s") or 0)
                    # Scan backwards: a status patch belongs to the most recent
                    # message with that per-boot id.
                    for i in range(len(msgs) - 1, -1, -1):
                        if msgs[i][7] == sid:
                            msgs[i][3] = st
                            break
        clean = [(m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7]) for m in msgs]
        return name, clean, total_lines, all_mfs

    def flush(self):
        """Flush all pending operations grouped by peer. Returns True on success."""
        if not self.enabled or not self._pending:
            self._flush_now = False
            return True
        ops = self._pending
        self._pending = []
        self._flush_now = False
        try:
            self._ensure_dir()
            grouped = {}
            order = []
            deletes = []
            for op in ops:
                dh = op[1]
                if op[0] == "del":
                    deletes.append(dh)
                    grouped.pop(dh, None)
                else:
                    if dh not in grouped:
                        grouped[dh] = []
                        order.append(dh)
                    grouped[dh].append(op)
            for dh in deletes:
                self._delete_peer_media(dh)
                _remove_quiet(self._path(dh, ".jsonl"))
                _remove_quiet(self._path(dh, ".tmp"))
            compact_limit = self.max_history * 2
            for dh in order:
                batch = grouped.get(dh)
                if not batch:
                    continue
                p = self._path(dh, ".jsonl")
                with open(p, "a") as f:
                    for op in batch:
                        s = self._encode_op(op)
                        if s:
                            f.write(s)
                cnt = self._line_counts.get(dh, 0) + len(batch)
                self._line_counts[dh] = cnt
                if cnt > compact_limit:
                    name, msgs, _, all_mfs = self._parse_file(p)
                    if msgs:
                        self._write_compacted(dh, name, msgs, old_mfs=all_mfs)
            return True
        except OSError as e:
            self._fail(e)
            return False

    def flush_all(self, peers, chat_history, image_cache=None, audio_cache=None):
        """Persist all current in-RAM conversations and any cached media blobs
        (used when toggling ON mid-session). Preserves any pre-existing on-disk
        history for peers that were not loaded at boot. Returns True on success."""
        if not self.enabled:
            return False
        self._pending.clear()
        self._flush_now = False
        try:
            self._ensure_dir()
            for dh, hist in chat_history.items():
                if not hist:
                    continue
                pe = peers.get(dh)
                name = pe.get("name") if pe else None
                prior = []
                old_mfs = None
                p = self._path(dh, ".jsonl")
                if dh not in self._line_counts and _path_exists(p):
                    old_name, old_msgs, _, old_mfs = self._parse_file(p)
                    if not name or name == "?":
                        name = old_name
                    prior = old_msgs
                msgs = list(prior)
                for m in hist[-self.max_history:]:
                    mid = m[6]
                    mref = self._media_refs.get((dh, mid))
                    if mref is None:
                        if m[4] and image_cache is not None and (dh, mid) in image_cache:
                            fn = self._save_media_blob(dh, m[2], mid, "img", image_cache[(dh, mid)])
                            mref = (fn, "img", None)
                            self._media_refs[(dh, mid)] = mref
                        elif m[5] and audio_cache is not None and (dh, mid) in audio_cache:
                            aud_bytes, aud_mode = audio_cache[(dh, mid)]
                            fn = self._save_media_blob(dh, m[2], mid, "aud", aud_bytes)
                            mref = (fn, "aud", aud_mode)
                            self._media_refs[(dh, mid)] = mref
                    msgs.append((m[0], m[1], m[2], m[3], m[4], m[5], mref, mid))
                if len(msgs) > self.max_history:
                    msgs = msgs[-self.max_history:]
                self._write_compacted(dh, name, msgs, old_mfs=old_mfs)
            return True
        except OSError as e:
            self._fail(e)
            return False

    def load_all(self):
        """Load all saved conversations from base_dir (without reading media
        blobs into RAM).

        Returns [(dest_hash, name, last_ts, messages), ...] sorted by last_ts
        descending, capped at max_peers. Each message is
        (is_mine, text, ts, status, has_image, has_audio, media_ref).
        """
        self._saved_names.clear()
        self._line_counts.clear()
        self._media_refs.clear()
        if not _path_exists(self.base_dir):
            return []
        try:
            entries = os.listdir(self.base_dir)
        except OSError as e:
            self._fail(e)
            return []

        # Crash recovery for FatFS .tmp compaction files
        entry_set = set(entries)
        for fn in list(entries):
            if fn.endswith(".tmp"):
                stem = fn[:-4]
                dst_fn = stem + ".jsonl"
                tmp_p = self.base_dir + "/" + fn
                dst_p = self.base_dir + "/" + dst_fn
                if _is_hex32(stem):
                    if dst_fn not in entry_set:
                        try:
                            os.rename(tmp_p, dst_p)
                            entry_set.add(dst_fn)
                        except OSError:
                            pass
                    else:
                        _remove_quiet(tmp_p)

        compact_limit = self.max_history * 2
        loaded = []
        for fn in sorted(entry_set):
            if not fn.endswith(".jsonl"):
                continue
            stem = fn[:-6]
            if not _is_hex32(stem):
                continue
            dh = bytes.fromhex(stem)
            path = self.base_dir + "/" + fn
            try:
                name, msgs, total_lines, all_mfs = self._parse_file(path)
            except OSError:
                continue
            if not msgs:
                continue
            if total_lines > compact_limit:
                try:
                    self._write_compacted(dh, name, msgs, old_mfs=all_mfs)
                except OSError:
                    self._line_counts[dh] = total_lines
            else:
                self._line_counts[dh] = total_lines
            if name and name != "?":
                self._saved_names[dh] = name
            last_ts = msgs[-1][2]
            pub = [(m[0], m[1], m[2], m[3], m[4], m[5], m[6]) for m in msgs]
            loaded.append((dh, name, last_ts, pub))

        loaded.sort(key=lambda item: (item[2], item[0]), reverse=True)
        if len(loaded) > self.max_peers:
            loaded = loaded[:self.max_peers]
        return loaded

    async def flush_loop(self, is_busy=None, poll_ms=250):
        """Cooperative background task that flushes debounced SD writes only
        when real-time UX paths (recording, touch drag, e-ink flush, audio)
        are idle."""
        try:
            import uasyncio as asyncio
        except ImportError:
            import asyncio
        while True:
            await asyncio.sleep_ms(poll_ms) if hasattr(asyncio, "sleep_ms") else await asyncio.sleep(poll_ms / 1000.0)
            if self.flush_due():
                if is_busy is not None and is_busy():
                    continue
                self.flush()
