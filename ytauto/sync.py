"""Đối soát (UPLOAD_UNKNOWN) và xác minh lịch (UPLOADED/SCHEDULED → SCHEDULED/PUBLISHED)."""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone
from . import youtube_api
from .store import Store, utcnow

class Syncer:
    def __init__(self, cfg, store: Store, log=print):
        self.cfg, self.store, self.log = cfg, store, log
        self._svc: dict[str, object] = {}

    def svc(self, channel: str):
        if channel not in self._svc:
            try:
                self._svc[channel] = youtube_api.service(self.cfg, channel)
            except Exception as e:
                self.log(f"  ⚠ {channel}: không mở được API ({e})"); self._svc[channel] = None
        return self._svc[channel]

    # ---------------- đối soát ----------------
    def reconcile(self) -> dict[str, int]:
        stat = defaultdict(int)
        for j in self.store.list("UPLOAD_UNKNOWN", limit=10000):
            ch = self.cfg.channels.get(j.channel)
            h = lambda st, msg: self.store.add_history(j.id, "RECONCILE", st, msg)
            if j.video_id:                                        # đã có videoId → chỉ cần verify
                self.store.update(j.id, status="UPLOADED", error=None); h("SUCCESS", f"Có sẵn videoId={j.video_id}")
                stat["uploaded"] += 1; continue
            if ch and ch.uploader == "api" and j.resumable_uri:   # hỏi phiên resumable
                try:
                    from .uploaders.api import ApiUploader
                    from .sources import make_source
                    size = make_source(self.cfg, ch).materialize(j.video_ref, j.video_name).stat().st_size
                    rr = ApiUploader(self.cfg, self.store).query_session(ch.name, j.resumable_uri, size)
                    if rr.video_id:
                        self.store.update(j.id, status="UPLOADED", video_id=rr.video_id, error=None)
                        h("SUCCESS", f"Phiên đã hoàn tất, videoId={rr.video_id}"); stat["uploaded"] += 1; continue
                    if rr.progress is not None:
                        self.store.update(j.id, status="PENDING", error=None)
                        h("INFO", f"Phiên còn sống ({rr.progress} byte) → PENDING, sẽ upload tiếp"); stat["resume"] += 1; continue
                    self.store.update(j.id, resumable_uri=None)
                except Exception as e:
                    h("FAILED", f"Không hỏi được phiên: {e}")
            svc = self.svc(j.channel)
            if svc is None:
                h("INFO", "Kênh chưa có token API → cần kiểm tra tay: ytauto resolve")
                stat["manual"] += 1; continue
            try:
                started = datetime.fromisoformat(j.upload_started_at) if j.upload_started_at else None
                vid = youtube_api.find_uploaded(svc, j.title, started)
                self.store.add_quota(2, "reconcile")
            except Exception as e:
                h("FAILED", str(e)); stat["error"] += 1; continue
            if vid:
                self.store.update(j.id, status="UPLOADED", video_id=vid, error=None)
                h("SUCCESS", f"Tìm thấy trên kênh: {vid}"); stat["uploaded"] += 1
            else:
                self.store.update(j.id, status="PENDING", resumable_uri=None, error=None)
                h("SUCCESS", "Không có trên kênh → PENDING (upload lại an toàn)"); stat["pending"] += 1
        return dict(stat)

    # ---------------- xác minh ----------------
    def verify(self, job_ids: list[int] | None = None) -> dict[str, int]:
        jobs = [self.store.get(i) for i in job_ids] if job_ids else \
               self.store.list("UPLOADED", limit=10000) + self.store.list("SCHEDULED", limit=10000)
        by_ch = defaultdict(list)
        for j in jobs:
            if j and j.video_id:
                by_ch[j.channel].append(j)
        stat = defaultdict(int)
        now = datetime.now(timezone.utc)
        for ch_name, js in by_ch.items():
            svc = self.svc(ch_name)
            if svc is None:
                stat["no_token"] += len(js); continue
            # SCHEDULED chưa tới giờ phát hành thì không cần gọi lại (tiết kiệm quota)
            js = [j for j in js if j.status == "UPLOADED" or j.publish_dt <= now]
            if not js:
                continue
            items = youtube_api.get_videos(svc, [j.video_id for j in js])
            self.store.add_quota((len(js) + 49) // 50, "videos.list")
            for j in js:
                new, msg = youtube_api.evaluate(items.get(j.video_id), j.publish_dt)
                if new == j.status:
                    continue
                self.store.update(j.id, status=new, verified_at=utcnow(), error=None if new != "FAILED" else msg)
                self.store.add_history(j.id, "VERIFY" if new != "PUBLISHED" else "PUBLISH",
                                       "FAILED" if new == "FAILED" else "SUCCESS", msg)
                self.log(f"  #{j.id} {j.status} → {new}: {msg}")
                stat[new] += 1
        return dict(stat)
