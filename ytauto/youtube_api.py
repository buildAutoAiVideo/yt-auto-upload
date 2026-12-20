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
    r = svc.playlistItems().list(part="snippet,status", playlistId=pl, maxResults=min(limit, 50)).execute()
    return [{"id": it["snippet"]["resourceId"]["videoId"], "title": it["snippet"]["title"],
             "privacy": (it.get("status") or {}).get("privacyStatus"),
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
        return "FAILED", ("YouTube không trả về video này (có thể đã bị xóa/từ chối, hoặc bị khóa do project chưa audit). "
                          "Mở job → nút 'Chẩn đoán YouTube' để biết chính xác")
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


def diagnose(svc, video_id: str | None) -> list[tuple[str, str, str]]:
    """Chẩn đoán trực tiếp với YouTube. Trả về [(level ok|warn|error|info, mục, nội dung)]."""
    out = []
    # 1. token thuộc kênh nào + trạng thái xác minh
    try:
        ch = svc.channels().list(part="snippet,status,contentDetails", mine=True).execute().get("items", [])
    except Exception as e:
        return [("error", "Token", f"Không gọi được YouTube bằng token này: {e}")]
    if not ch:
        return [("error", "Token", "Token không gắn với kênh YouTube nào (tài khoản chưa tạo kênh / chọn nhầm tài khoản)")]
    c = ch[0]; st = c.get("status", {})
    out.append(("info", "Kênh của token", f"{c['snippet']['title']} ({c['id']})"))
    lu = st.get("longUploadsStatus")
    if lu == "disallowed":
        out.append(("error", "Tính năng kênh", "longUploadsStatus=disallowed: kênh bị hạn chế tính năng (video dài, thumbnail). "
                    "Xem Studio → Cài đặt → Kênh → Điều kiện sử dụng tính năng"))
    else:
        # API không phản ánh chính xác cấp 'tính năng bậc trung' → chỉ báo thông tin, không kết luận
        out.append(("info", "Tính năng kênh", f"longUploadsStatus={lu}. API không cho biết chắc kênh đã bật tính năng bậc trung "
                    "(thumbnail tùy chỉnh) hay chưa → xem Studio → Cài đặt → Kênh → Điều kiện sử dụng tính năng"))
    if not video_id:
        return out
    # 2. video theo id
    try:
        items = svc.videos().list(part="status,snippet,processingDetails,contentDetails", id=video_id).execute().get("items", [])
    except Exception as e:
        items = None; out.append(("error", "Video", f"Lỗi videos.list: {e}"))
    if items:
        v = items[0]; s = v["status"]; p = v.get("processingDetails", {})
        out.append(("ok", "Video", f"Còn tồn tại trên kênh {v['snippet'].get('channelTitle')} · \"{v['snippet']['title']}\""))
        out.append(("info", "Trạng thái", f"uploadStatus={s.get('uploadStatus')} · privacyStatus={s.get('privacyStatus')} · "
                    f"publishAt={s.get('publishAt') or '—'} · xử lý={p.get('processingStatus', '—')}"))
        if s.get("uploadStatus") in ("rejected", "failed", "deleted"):
            out.append(("error", "Lý do", f"{s.get('uploadStatus')}: {s.get('rejectionReason') or s.get('failureReason')}"))
        if s.get("privacyStatus") == "private" and not s.get("publishAt"):
            out.append(("error", "Lịch", "Video private nhưng KHÔNG có publishAt → thường do project API chưa qua audit "
                        "(video bị khóa private). Kiểm tra Studio → Content"))
    elif items == []:
        # 3. có trong playlist uploads không
        found = None
        try:
            for u in recent_uploads(svc, 50):
                if u["id"] == video_id:
                    found = u
        except Exception:
            pass
        if found and found["title"] in ("Deleted video", "Video đã bị xóa"):
            out.append(("error", "Video", f"YouTube đã GỠ video (trong playlist uploads chỉ còn '{found['title']}'). "
                        "Thường do vi phạm chính sách / bản quyền / spam. Xem chuông thông báo trong Studio, mục "
                        "Vi phạm nguyên tắc / Bản quyền và Gmail của kênh"))
        elif found:
            out.append(("info", "Trong playlist uploads", f"Tiêu đề: \"{found['title']}\" · privacy: {found.get('privacy') or '—'} · "
                        f"thêm lúc {found['at'].strftime('%d/%m %H:%M')} UTC"))
            out.append(("info", "Mở trực tiếp", f"https://studio.youtube.com/video/{video_id}/edit (đang ở đúng kênh)"))
            out.append(("error", "Video", "Có trong danh sách uploads của kênh nhưng token KHÔNG đọc/sửa được video. "
                        "Thường do project Google Cloud CHƯA QUA AUDIT YouTube API: video bị khóa Private, không hẹn giờ được, "
                        "đặt thumbnail bị 'forbidden'. Xử lý: chuyển kênh sang uploader Studio, hoặc nộp form "
                        "'YouTube API Services – Audit and Quota Extension'. Kiểm tra Studio → Nội dung (biểu tượng khóa)"))
        else:
            out.append(("error", "Video", f"Không còn trên kênh {c['snippet']['title']}: YouTube đã xóa hoặc từ chối video "
                        "(trùng lặp, bản quyền, vi phạm chính sách, hoặc tài khoản/project bị hạn chế). "
                        "Kiểm tra Studio → Content và email từ YouTube"))
    return out
