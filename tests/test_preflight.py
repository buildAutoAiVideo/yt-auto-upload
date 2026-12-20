import json, struct, zlib
from datetime import datetime, timedelta, timezone
from ytauto.config import load_config
from ytauto.store import Store
from ytauto.scanner import collect_candidates, enqueue
from ytauto.preflight import check_job, image_size
from tests.test_core import proj  # noqa: F401

def png(w, h):
    raw = b"".join(b"\x00" + b"\x00" * (w * 3) for _ in range(h))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")

def test_image_size():
    assert image_size(png(1280, 720)) == (1280, 720)
    jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xc0\x00\x11\x08\x02\xd0\x05\x00\x03"
    assert image_size(jpg + b"\x00" * 20) == (1280, 720)

def test_preflight_detects_problems(proj):
    cfg = load_config(proj); st = Store(cfg.path(cfg.settings.db_path)); ch = cfg.channel("enigmas")
    cands = [c for c in collect_candidates(cfg, st, ch) if c.selectable]
    # thumbnail 1: ảnh thật nhưng tỉ lệ 4:3 nhỏ
    from pathlib import Path
    Path(cands[0].thumb.ref).write_bytes(png(400, 300))
    t = datetime.now(timezone.utc) + timedelta(days=2)
    [jid] = enqueue(cfg, st, ch, [(cands[0], t)])
    j = st.get(jid)
    rep = check_job(cfg, j)
    groups = {c.group: c for c in rep.checks}
    assert groups["Thumbnail"].level == "warn" and "400×300" in groups["Thumbnail"].message
    assert rep.thumb_bytes and groups["Video"].level == "ok"
    assert any(c.group == "Đăng nhập" and c.level == "error" for c in rep.checks)   # chưa ytauto login
    # tiêu đề quá dài, mô tả có '<', thumbnail > 2MB, video bị xóa
    st.update(jid, title="x" * 120, description="a < b")
    Path(j.thumb_ref).write_bytes(b"\xff\xd8" + b"0" * (2 * 1024 * 1024 + 10))
    Path(j.video_ref).unlink()
    rep = check_job(cfg, st.get(jid))
    errs = " | ".join(rep.errors)
    for frag in ("Tiêu đề: 120 ký tự", "Mô tả: Chứa ký tự <", "> 2MB", "Video: Không còn file"):
        assert frag in errs, frag
