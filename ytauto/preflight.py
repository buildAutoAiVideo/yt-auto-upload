"""Kiểm tra job trước khi upload: video, thumbnail, tiêu đề, mô tả, tags, giờ đăng, đăng nhập."""
from __future__ import annotations
import socket, struct
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

OK, WARN, ERR = "ok", "warn", "error"
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp")
THUMB_EXT = (".jpg", ".jpeg", ".png", ".gif", ".bmp")          # YouTube nhận JPG, GIF, PNG, BMP
THUMB_MAX = 2 * 1024 * 1024

@dataclass
class Check:
    group: str
    level: str          # ok | warn | error
    message: str

@dataclass
class Report:
    job_id: int
    checks: list[Check] = field(default_factory=list)
    thumb_bytes: bytes | None = None
    thumb_mime: str = "image/jpeg"
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def add(self, group, level, msg):
        self.checks.append(Check(group, level, msg))

    @property
    def level(self) -> str:
        lv = {c.level for c in self.checks}
        return ERR if ERR in lv else WARN if WARN in lv else OK

    @property
    def errors(self) -> list[str]:
        return [f"{c.group}: {c.message}" for c in self.checks if c.level == ERR]

def image_size(b: bytes) -> tuple[int, int] | None:
    """Đọc kích thước ảnh từ header (JPEG/PNG/GIF/WEBP/BMP), không cần Pillow."""
    try:
        if b[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", b[16:24])
        if b[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", b[6:10])
        if b[:2] == b"BM":
            w, h = struct.unpack("<ii", b[18:26]); return w, abs(h)
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            if b[12:16] == b"VP8X":
                return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
            if b[12:16] == b"VP8 ":
                w, h = struct.unpack("<HH", b[26:30]); return w & 0x3FFF, h & 0x3FFF
            if b[12:16] == b"VP8L":
                bits = int.from_bytes(b[21:25], "little"); return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if b[:2] == b"\xff\xd8":
            i = 2
            while i < len(b) - 9:
                if b[i] != 0xFF:
                    i += 1; continue
                marker = b[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", b[i + 5:i + 9]); return w, h
                i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    except Exception:
        return None
    return None

def _mime_of(b: bytes) -> str:
    if b[:8] == b"\x89PNG\r\n\x1a\n": return "image/png"
    if b[:4] == b"RIFF": return "image/webp"
    if b[:3] == b"GIF": return "image/gif"
    if b[:2] == b"BM": return "image/bmp"
    return "image/jpeg"

def check_job(cfg, job, src=None, with_thumb_bytes: bool = True) -> Report:
    r = Report(job.id)
    ch = cfg.channels.get(job.channel)
    meta = job.meta

    # ---------- kênh & đăng nhập
    if ch is None:
        r.add("Kênh", ERR, f"Không còn kênh '{job.channel}' trong config/channels"); return r
    r.add("Kênh", OK if ch.enabled else WARN, f"{ch.channel_name} · uploader {ch.uploader}" + ("" if ch.enabled else " · kênh đang TẮT"))
    if ch.uploader == "api":
        tok = cfg.path(cfg.settings.google.tokens_dir) / f"{ch.name}.json"
        r.add("Đăng nhập", OK if tok.exists() else ERR,
              "Có token API" if tok.exists() else f"Chưa có token API, chạy: ytauto auth {ch.name}")
    else:
        b = cfg.settings.browser
        if b.mode == "cdp":
            u = urlparse(b.cdp_url)
            try:
                socket.create_connection((u.hostname or "127.0.0.1", u.port or 9222), timeout=1).close()
                r.add("Đăng nhập", OK, f"Trình duyệt CDP đang mở ({b.cdp_url})")
            except OSError:
                r.add("Đăng nhập", ERR, f"Không kết nối được trình duyệt {b.cdp_url}. Mở bằng start-coccoc-cdp.bat trước khi upload")
        else:
            prof = cfg.path(b.user_data_dir)
            ok = prof.exists() and any(prof.iterdir())
            r.add("Đăng nhập", OK if ok else ERR,
                  "Có profile trình duyệt (đã ytauto login)" if ok else "Chưa có profile trình duyệt, chạy: ytauto login")
        if not ch.studio_channel_id:
            r.add("Đăng nhập", WARN, "Chưa điền Studio channel ID: sẽ upload vào kênh đang mở trong Studio")

    if src is None:
        from .sources import make_source
        try:
            src = make_source(cfg, ch)
        except Exception as e:
            r.add("Nguồn", ERR, f"Không mở được nguồn: {e}"); return r

    # ---------- video
    try:
        vi = src.info(job.video_ref)
    except Exception as e:
        vi = {"exists": False, "error": str(e)}
    if not vi.get("exists"):
        r.add("Video", ERR, vi.get("error") or f"Không thấy file {job.video_name}")
    else:
        size = vi.get("size", 0)
        lv, msg = OK, f"{job.video_name} · {size / 1048576:.1f}MB"
        if vi.get("readable") is False:
            lv, msg = ERR, (vi.get("error") or "Không đọc/tải được file") + " (Drive for desktop: bật Available offline)"
        elif size == 0:
            lv, msg = ERR, f"{job.video_name}: file rỗng (0 byte) hoặc chưa đồng bộ xong"
        elif not job.video_name.lower().endswith(VIDEO_EXT) and not (vi.get("mime") or "").startswith("video/"):
            lv, msg = WARN, f"{job.video_name}: đuôi file không phải video phổ biến"
        elif size > 256 * 1024 ** 3:
            lv, msg = ERR, "Video > 256GB, YouTube không nhận"
        r.add("Video", lv, msg)

    # ---------- thumbnail
    if not job.thumb_ref:
        r.add("Thumbnail", WARN, "Không có thumbnail, YouTube sẽ tự chọn ảnh")
    else:
        try:
            ti = src.info(job.thumb_ref)
        except Exception as e:
            ti = {"exists": False, "error": str(e)}
        if not ti.get("exists"):
            r.add("Thumbnail", ERR, ti.get("error") or f"Không thấy {job.thumb_name}")
        else:
            size = ti.get("size", 0)
            if not job.thumb_name.lower().endswith(THUMB_EXT):
                r.add("Thumbnail", ERR, f"{job.thumb_name}: YouTube chỉ nhận JPG, PNG, GIF, BMP")
            if size > THUMB_MAX:
                r.add("Thumbnail", ERR, f"{job.thumb_name}: {size / 1048576:.2f}MB > 2MB (YouTube từ chối). Nén lại ảnh")
            elif size == 0:
                r.add("Thumbnail", ERR, f"{job.thumb_name}: file rỗng")
            wh = (ti.get("width"), ti.get("height")) if ti.get("width") else None
            if with_thumb_bytes and size and size <= THUMB_MAX + 1024 * 1024:
                try:
                    r.thumb_bytes = src.read_bytes(job.thumb_ref)
                    r.thumb_mime = _mime_of(r.thumb_bytes)
                    wh = wh or image_size(r.thumb_bytes)
                except Exception as e:
                    r.add("Thumbnail", WARN, f"Không đọc được ảnh để xem trước: {e}")
            if wh:
                w, h = wh
                ratio = w / h if h else 0
                lv = OK
                notes = [f"{w}×{h}px", f"{size / 1024:.0f}KB"]
                if w < 640:
                    lv = WARN; notes.append("rộng < 640px (YouTube khuyến nghị 1280×720)")
                if abs(ratio - 16 / 9) > 0.05:
                    lv = WARN; notes.append(f"tỉ lệ {ratio:.2f}, không phải 16:9 (sẽ có viền đen)")
                if not any(c.group == "Thumbnail" and c.level == ERR for c in r.checks):
                    r.add("Thumbnail", lv, f"{job.thumb_name} · " + " · ".join(notes))
            elif not any(c.group == "Thumbnail" for c in r.checks):
                r.add("Thumbnail", OK, f"{job.thumb_name} · {size / 1024:.0f}KB")
            if ch.uploader == "api":
                r.add("Thumbnail", OK, "Lưu ý: kênh phải xác minh số điện thoại mới đặt được thumbnail")

    # ---------- tiêu đề / mô tả / tags
    t = job.title or ""
    if not t.strip():
        r.add("Tiêu đề", ERR, "Tiêu đề trống")
    elif len(t) > 100:
        r.add("Tiêu đề", ERR, f"{len(t)} ký tự > 100")
    elif "<" in t or ">" in t:
        r.add("Tiêu đề", ERR, "Chứa ký tự < hoặc > (YouTube cấm)")
    else:
        r.add("Tiêu đề", OK, f"{len(t)}/100 ký tự")
    d = job.description or ""
    nb = len(d.encode("utf-8"))
    if nb > 5000:
        r.add("Mô tả", ERR, f"{nb} byte > 5000 byte (tiếng Việt có dấu tốn 2–3 byte/ký tự)")
    elif "<" in d or ">" in d:
        r.add("Mô tả", ERR, "Chứa ký tự < hoặc > (YouTube cấm)")
    else:
        r.add("Mô tả", OK if d.strip() else WARN, f"{nb}/5000 byte" if d.strip() else "Mô tả trống")
    tags = meta.get("tags") or ch.tags
    tl = sum(len(x) + (2 if " " in x else 0) for x in tags) + max(0, len(tags) - 1)
    r.add("Tags", ERR if tl > 500 else OK, f"{len(tags)} tag · {tl}/500 ký tự")

    # ---------- giờ đăng
    now = datetime.now(timezone.utc)
    pub = job.publish_dt
    from zoneinfo import ZoneInfo
    local = pub.astimezone(ZoneInfo(cfg.settings.timezone)).strftime("%d/%m/%Y %H:%M")
    if job.status in ("PENDING", "FAILED", "VALIDATION_FAILED"):
        if pub < now + timedelta(minutes=5):
            r.add("Giờ đăng", WARN, f"{local}: đã qua hoặc quá sát giờ → khi upload sẽ dời sang ngày hôm sau. Đặt giờ mới nếu muốn")
        else:
            r.add("Giờ đăng", OK, f"{local} (còn {int((pub - now).total_seconds() // 60)} phút)")
    else:
        r.add("Giờ đăng", OK, local)

    # ---------- khác
    ai = bool(meta.get("contains_synthetic_media", ch.contains_synthetic_media))
    kids = bool(meta.get("made_for_kids", ch.made_for_kids))
    r.add("Khai báo", OK, f"Dùng AI: {'Có' if ai else 'Không'} · Dành cho trẻ em: {'Có' if kids else 'Không'}")
    if job.video_id:
        r.add("YouTube", WARN if job.status in ("PENDING", "FAILED") else OK,
              f"Đã có video youtu.be/{job.video_id}: tool sẽ không upload lại")
    return r
