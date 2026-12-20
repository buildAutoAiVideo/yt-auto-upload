"""Layout 'batch': [kênh]/[Batch_xxx]/metadata.json liệt kê nhiều video.
Đọc và validate theo quy tắc trong phương án Mũm mĩm Audio (mục 3.2)."""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from .sources.base import Entry, SourceAdapter
from .config import ChannelCfg

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")

@dataclass
class BatchItem:
    batch: str
    file: str
    video: Optional[Entry]
    thumb: Optional[Entry]
    title: str
    description: str
    publish_at: Optional[datetime]
    meta: dict[str, Any] = field(default_factory=dict)     # tags, category_id, made_for_kids, privacy_status ...
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

@dataclass
class BatchResult:
    name: str
    folder: Entry
    items: list[BatchItem]
    errors: list[str] = field(default_factory=list)        # lỗi cấp batch (thiếu/sai metadata.json)

def _is_video(e: Entry) -> bool:
    return (e.mime or "").startswith("video/") or e.name.lower().endswith(VIDEO_EXT)

def _is_image(e: Entry) -> bool:
    return (e.mime or "").startswith("image/") or e.name.lower().endswith(IMAGE_EXT)

def read_batch(src: SourceAdapter, folder: Entry, ch: ChannelCfg, min_lead_minutes: int,
               now: datetime | None = None) -> Optional[BatchResult]:
    """None nếu thư mục không phải batch (không có metadata.json)."""
    entries = src.list(folder)
    files = {e.name.lower(): e for e in entries if not e.is_dir}
    meta_f = files.get(ch.batch.metadata_file.lower())
    if meta_f is None:
        return None
    res = BatchResult(folder.name, folder, [])
    try:
        data = json.loads(src.read_text(meta_f).lstrip("\ufeff"))
    except Exception as e:
        res.errors.append(f"{ch.batch.metadata_file} không phải JSON hợp lệ: {e}")
        return res
    if not isinstance(data, dict) or not isinstance(data.get("videos"), list) or not data["videos"]:
        res.errors.append("Thiếu danh sách 'videos'")
        return res
    if data.get("batch_name"):
        res.name = str(data["batch_name"])
    else:
        res.errors.append("Thiếu 'batch_name'")
        return res

    now = now or datetime.now(timezone.utc)
    earliest = now + timedelta(minutes=min_lead_minutes)
    seen: set[str] = set()
    for i, v in enumerate(data["videos"], 1):
        if not isinstance(v, dict):
            res.items.append(BatchItem(res.name, f"#{i}", None, None, "", "", None, errors=["Phần tử không phải object"]))
            continue
        fname = str(v.get("file", "")).strip()
        it = BatchItem(res.name, fname or f"#{i}", None, None, str(v.get("title", "")).strip(),
                       str(v.get("description", "")).strip(), None,
                       meta={k: v[k] for k in ("tags", "category_id", "made_for_kids", "privacy_status", "contains_synthetic_media") if k in v})
        E = it.errors.append
        # --- file video ---
        if not fname:
            E("Thiếu 'file'")
        elif fname.lower() in seen:
            E(f"Trùng file '{fname}' trong batch")
        else:
            seen.add(fname.lower())
            it.video = files.get(fname.lower())
            if it.video is None:
                E(f"Không thấy file video '{fname}'")
            elif not _is_video(it.video):
                E(f"'{fname}' không phải video (mime={it.video.mime})")
        # --- thumbnail ---
        tname = str(v.get("thumbnail", "")).strip()
        if tname:
            it.thumb = files.get(tname.lower())
            if it.thumb is None:
                E(f"Không thấy thumbnail '{tname}'")
            elif not _is_image(it.thumb):
                E(f"'{tname}' không phải ảnh")
            elif it.thumb.size and it.thumb.size > ch.batch.thumb_max_mb * 1024 * 1024:
                E(f"Thumbnail {it.thumb.size / 1048576:.1f}MB > {ch.batch.thumb_max_mb}MB")
        else:
            it.warnings.append("Không có thumbnail")
        # --- tiêu đề / mô tả ---
        if not it.title:
            E("Thiếu 'title'")
        elif any(c in it.title for c in "<>"):
            E("Tiêu đề chứa ký tự < hoặc > (YouTube không cho phép)")
        if not it.description:
            E("Thiếu 'description'")
        # --- lịch ---
        pa = v.get("publish_at")
        if pa:
            try:
                dt = datetime.fromisoformat(str(pa).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    E(f"publish_at '{pa}' thiếu múi giờ (vd +07:00)")
                elif dt < earliest:
                    E(f"publish_at {pa} đã qua hoặc quá sát (cần sau {min_lead_minutes} phút)")
                else:
                    it.publish_at = dt
            except ValueError:
                E(f"publish_at '{pa}' sai định dạng ISO 8601")
        elif ch.batch.require_publish_at:
            E("Thiếu 'publish_at'")
        priv = it.meta.get("privacy_status", "private")
        if priv != "private":
            E(f"privacy_status='{priv}' không hợp lệ: hẹn giờ bằng publishAt bắt buộc 'private'")
        # --- made_for_kids ---
        if "made_for_kids" not in v:
            if ch.batch.require_made_for_kids:
                E("Thiếu 'made_for_kids': phải khai đúng theo nội dung, không mặc định")
        elif not isinstance(v["made_for_kids"], bool):
            E("'made_for_kids' phải là true/false")
        if "contains_synthetic_media" in v and not isinstance(v["contains_synthetic_media"], bool):
            E("'contains_synthetic_media' phải là true/false")
        # --- tags ---
        tags = it.meta.get("tags")
        if tags is not None and (not isinstance(tags, list) or len(",".join(map(str, tags))) > 500):
            E("'tags' phải là mảng, tổng ≤ 500 ký tự")
        res.items.append(it)
    return res
