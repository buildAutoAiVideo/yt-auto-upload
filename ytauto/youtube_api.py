"""Đọc dữ liệu YouTube (verify lịch, đối soát) dùng chung cho cả 2 uploader.
Kênh uploader=studio vẫn có thể verify nếu đã chạy `ytauto auth <kenh>`."""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Any, Optional
from .google_auth import get_credentials

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube"]          # 'youtube' bao gồm quyền đọc (videos.list, channels.list)

def service(cfg, channel: str, interactive: bool = False):
    """Trả về client YouTube, None nếu kênh chưa có token."""
    tok = cfg.path(cfg.settings.google.tokens_dir) / f"{channel}.json"
    if not tok.exists() and not interactive:
        return None
    from googleapiclient.discovery import build
    creds = get_credentials(cfg, channel, SCOPES, interactive=interactive)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)

def get_videos(svc, ids: list[str]) -> dict[str, dict[str, Any]]:
    """videos.list theo lô 50 id, 1 unit mỗi lô."""
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        r = svc.videos().list(part="status,snippet,processingDetails", id=",".join(ids[i:i + 50]),
                              maxResults=50).execute()
        out.update({it["id"]: it for it in r.get("items", [])})
    return out

def recent_uploads(svc, limit: int = 50) -> list[dict[str, Any]]:
    """Video mới upload của kênh qua playlist 'uploads' (khoảng 2 unit). Không dùng search.list (100 unit)."""
    ch = svc.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    r = svc.playlistItems().list(part="snippet", playlistId=pl, maxResults=min(limit, 50)).execute()
    return [{"id": it["snippet"]["resourceId"]["videoId"], "title": it["snippet"]["title"],
             "at": datetime.fromisoformat(it["snippet"]["publishedAt"].replace("Z", "+00:00"))}
            for it in r.get("items", [])]

def find_uploaded(svc, title: str, started_at: Optional[datetime]) -> Optional[str]:
    """Tìm video trùng tiêu đề, upload sau thời điểm bắt đầu phiên (trừ 10 phút dự phòng)."""
    lo = (started_at - timedelta(minutes=10)) if started_at else None
    for v in recent_uploads(svc):
        if v["title"].strip() == title.strip() and (lo is None or v["at"] >= lo):
            return v["id"]
    return None

def evaluate(item: Optional[dict], expected_publish: datetime) -> tuple[str, str]:
    """So trạng thái thực tế với kỳ vọng → (status mới, thông điệp)."""
    if item is None:
        return "FAILED", "Không thấy video trên YouTube (đã bị xóa?)"
    st = item.get("status", {})
    up, priv = st.get("uploadStatus"), st.get("privacyStatus")
    if up in ("failed", "rejected"):
        return "FAILED", f"YouTube {up}: {st.get('failureReason') or st.get('rejectionReason')}"
    if priv == "public":
        return "PUBLISHED", "Đã public"
    pa = st.get("publishAt")
    if priv == "private" and pa:
        actual = datetime.fromisoformat(pa.replace("Z", "+00:00"))
        if abs((actual - expected_publish).total_seconds()) <= 60:
            return "SCHEDULED", f"Lịch {actual.isoformat()} ✓ (uploadStatus={up})"
        return "FAILED", f"Lịch lệch: YouTube={actual.isoformat()} ≠ kỳ vọng {expected_publish.isoformat()}"
    if priv == "private" and not pa:
        return "FAILED", "Video private nhưng không có publishAt (project API chưa audit, hoặc lịch bị bỏ)"
    return "UPLOADED", f"privacy={priv}, chưa xác định lịch"
