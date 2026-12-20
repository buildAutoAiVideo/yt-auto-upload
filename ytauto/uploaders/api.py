"""Upload qua YouTube Data API v3.
- Resumable upload, lưu resumable_uri ngay sau chunk đầu → restart thì TIẾP TỤC phiên cũ, không tạo video mới.
- Lưu videoId ngay khi YouTube trả về.
- Theo dõi quota trong DB."""
from __future__ import annotations
import json, random, time
from datetime import timezone
from ..errors import DailyLimitError, QuotaError
from .. import youtube_api
from .base import Uploader, UploadRequest

COST = {"insert": 1600, "thumb": 50, "playlist": 50}
RETRY_STATUS = {500, 502, 503, 504}

class ResumeResult:
    def __init__(self, video_id=None, progress=None, expired=False):
        self.video_id, self.progress, self.expired = video_id, progress, expired

class ApiUploader(Uploader):
    def __init__(self, cfg, store):
        self.cfg, self.store = cfg, store
        self._svc: dict[str, object] = {}

    def service(self, channel: str):
        if channel not in self._svc:
            svc = youtube_api.service(self.cfg, channel)
            if svc is None:
                raise RuntimeError(f"Kênh '{channel}' chưa có token API, chạy: ytauto auth {channel}")
            self._svc[channel] = svc
        return self._svc[channel]

    def _need(self, units: int) -> None:
        used, cap = self.store.quota_used(), self.cfg.settings.google.daily_quota
        if used + units > cap:
            raise QuotaError(f"Quota còn {cap - used}/{cap}, cần {units}. Reset lúc 0h giờ Pacific (~15h VN).")

    @staticmethod
    def _reason(e) -> str:
        try:
            return json.loads(e.content)["error"]["errors"][0]["reason"]
        except Exception:
            return ""

    def _raise_mapped(self, e):
        r = self._reason(e)
        if r in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
            raise QuotaError(r) from e
        if r == "uploadLimitExceeded":
            raise DailyLimitError(r) from e
        raise e

    # ---- hỏi trạng thái phiên resumable cũ: PUT rỗng, Content-Range: bytes */size ----
    def query_session(self, channel: str, uri: str, size: int) -> ResumeResult:
        from google.auth.transport.requests import AuthorizedSession
        creds = self.service(channel)._http.credentials
        r = AuthorizedSession(creds).put(uri, headers={"Content-Range": f"bytes */{size}", "Content-Length": "0"})
        if r.status_code in (200, 201):
            return ResumeResult(video_id=r.json().get("id"))
        if r.status_code == 308:
            rng = r.headers.get("Range")                       # "bytes=0-12345"
            return ResumeResult(progress=int(rng.split("-")[1]) + 1 if rng else 0)
        if r.status_code in (404, 410):
            return ResumeResult(expired=True)                   # phiên hết hạn và chưa hoàn tất → chưa tạo video
        raise RuntimeError(f"Không xác định được phiên resumable: HTTP {r.status_code} {r.text[:200]}")

    def upload(self, req: UploadRequest, log=print) -> str:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
        stage = req.on_stage or (lambda *a: None)
        yt = self.service(req.channel)
        size = req.video.stat().st_size
        body = {
            "snippet": {"title": req.title, "description": req.description,
                        "tags": req.tags, "categoryId": req.category_id},
            "status": {"privacyStatus": "private",
                       "publishAt": req.publish_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                       "selfDeclaredMadeForKids": req.made_for_kids,
                       "containsSyntheticMedia": req.contains_synthetic_media},
        }
        media = MediaFileUpload(str(req.video), chunksize=16 * 1024 * 1024, resumable=True)
        insert = yt.videos().insert(part="snippet,status", body=body, media_body=media)

        vid = None
        if req.resume_uri:                                      # ---- tiếp tục phiên cũ ----
            rr = self.query_session(req.channel, req.resume_uri, size)
            if rr.video_id:
                vid = rr.video_id
                stage("UPLOAD", "SUCCESS", f"Phiên cũ đã hoàn tất, videoId={vid}")
                log(f"  phiên cũ đã xong, videoId={vid}")
            elif rr.progress is not None:
                insert.resumable_uri, insert.resumable_progress = req.resume_uri, rr.progress
                stage("UPLOAD", "STARTED", f"Tiếp tục phiên cũ từ byte {rr.progress}/{size}")
                log(f"  tiếp tục phiên cũ từ {rr.progress / size:.0%}")
            else:
                stage("UPLOAD", "INFO", "Phiên cũ hết hạn, chưa tạo video → upload mới")
        if vid is None and not insert.resumable_uri:
            need = COST["insert"] + (COST["thumb"] if req.thumb else 0) + (COST["playlist"] if req.playlist_id else 0)
            self._need(need)
            self.store.add_quota(COST["insert"], "videos.insert")   # bị trừ kể cả khi lỗi giữa chừng
            stage("UPLOAD", "STARTED", f"videos.insert {size / 1048576:.0f}MB")

        prog = req.on_progress or (lambda *a, **k: None)
        prog("Upload lên YouTube (API)", 0, size)
        resp, retry, last, saved_uri = None, 0, -1, bool(req.resume_uri)
        while vid is None and resp is None:
            try:
                st, resp = insert.next_chunk()
                if insert.resumable_uri and not saved_uri and req.on_resumable:
                    req.on_resumable(insert.resumable_uri); saved_uri = True
                if st:
                    prog("Upload lên YouTube (API)", st.resumable_progress, size)
                    if int(st.progress() * 10) != last:
                        last = int(st.progress() * 10)
                        log(f"  ⬆ upload {st.progress():.0%} ({st.resumable_progress / 1048576:.0f}/{size / 1048576:.0f}MB)")
            except HttpError as e:
                if e.resp.status in RETRY_STATUS and retry < 8:
                    retry += 1; w = min(2 ** retry, 64)
                    log(f"  ⚠ YouTube lỗi {e.resp.status}, thử lại lần {retry}/8 sau {w}s")
                    prog("Chờ thử lại", detail=f"lỗi {e.resp.status}, lần {retry}/8")
                    time.sleep(w + random.random()); continue
                self._raise_mapped(e)
            except (ConnectionError, TimeoutError, OSError) as e:
                if retry < 8:
                    retry += 1; w = min(2 ** retry, 64)
                    log(f"  ⚠ mất kết nối ({type(e).__name__}), tiếp tục phiên upload sau {w}s (lần {retry}/8)")
                    prog("Chờ mạng", detail=f"lần {retry}/8")
                    time.sleep(w); continue
                raise
        vid = vid or resp["id"]
        if req.on_video_id:
            req.on_video_id(vid)                                # lưu NGAY, trước thumbnail/playlist
        stage("UPLOAD", "SUCCESS", f"videoId={vid}")
        log(f"  videoId={vid}")

        if req.thumb:
            prog("Đặt thumbnail")
            self.set_thumbnail(req.channel, vid, req.thumb, stage, log)
        if req.playlist_id:
            try:
                yt.playlistItems().insert(part="snippet", body={"snippet": {
                    "playlistId": req.playlist_id, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
                self.store.add_quota(COST["playlist"], "playlistItems.insert")
                stage("PLAYLIST", "SUCCESS", req.playlist_id)
            except HttpError as e:
                stage("PLAYLIST", "FAILED", self._reason(e) or str(e.resp.status))
        return vid

    def set_thumbnail(self, channel, vid, thumb, stage=lambda *a: None, log=print) -> bool:
        """Retry độc lập, không upload lại video."""
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
        for i in range(3):
            try:
                self.service(channel).thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
                self.store.add_quota(COST["thumb"], "thumbnails.set")
                stage("THUMBNAIL", "SUCCESS", thumb.name); return True
            except HttpError as e:
                msg = self._reason(e) or str(e.resp.status)
                if msg == "forbidden" or e.resp.status == 403:
                    msg = ("forbidden: không sửa được video. Thường do project API chưa qua audit (video bị khóa Private), "
                           "hoặc kênh chưa bật tính năng bậc trung. Video vẫn đã upload, bấm 'Chẩn đoán YouTube'")
                if e.resp.status in RETRY_STATUS and i < 2:
                    time.sleep(5 * (i + 1)); continue
                stage("THUMBNAIL", "FAILED", msg); log(f"  ⚠ thumbnail lỗi ({msg}), video vẫn đã upload")
                return False
