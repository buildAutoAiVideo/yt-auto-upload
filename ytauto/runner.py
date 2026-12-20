"""Xử lý hàng đợi: chọn uploader theo kênh, retry, giới hạn ngày, quota."""
from __future__ import annotations
import logging, random, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from .config import Config
from .errors import DailyLimitError, QuotaError
from .notify import telegram
from .sources import make_source
from .store import Store
from .uploaders import UploadRequest, make_uploader
from .progress import TRACKER, fmt_bytes, fmt_secs

def setup_logging(cfg: Config) -> logging.Logger:
    d = cfg.path(cfg.settings.logs_dir); d.mkdir(parents=True, exist_ok=True)
    lg = logging.getLogger("ytauto")
    if not lg.handlers:
        lg.setLevel(logging.INFO)
        fh = logging.FileHandler(d / "ytauto.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        lg.addHandler(fh)
    return lg

class Runner:
    def __init__(self, cfg: Config, store: Store, echo=print, should_stop=lambda: False):
        self.cfg, self.store, self.echo, self.should_stop = cfg, store, echo, should_stop
        self.lg = setup_logging(cfg)
        self.uploaders: dict[str, object] = {}
        self.sources: dict[str, object] = {}

    def log(self, msg: str):
        self.echo(msg); self.lg.info(msg)

    def _uploader(self, kind: str):
        if kind not in self.uploaders:
            self.uploaders[kind] = make_uploader(kind, self.cfg, self.store)
        return self.uploaders[kind]

    def _source(self, ch):
        if ch.name not in self.sources:
            self.sources[ch.name] = make_source(self.cfg, ch)
        return self.sources[ch.name]

    def close(self):
        for u in self.uploaders.values():
            try: u.close()
            except Exception: pass

    def run(self, max_jobs: int | None = None, only_channel: str | None = None) -> int:
        from .sync import Syncer
        rc, s = self.cfg.settings.run, self.cfg.settings
        stuck = self.store.reset_stuck()
        if stuck:
            self.log(f"⚠ {len(stuck)} job bị ngắt giữa lúc upload → UPLOAD_UNKNOWN, đang đối soát…")
        syncer = Syncer(self.cfg, self.store, self.log)
        if self.store.list("UPLOAD_UNKNOWN", limit=1):
            self.log(f"  reconcile: {syncer.reconcile()}")
        blocked: set[str] = {n for n, c in self.cfg.channels.items() if not c.enabled or (only_channel and n != only_channel)}
        blocked |= {n for n in self.cfg.channels if n not in blocked and self._limit_reached(n)}
        api_blocked, done, uploaded_ids = False, 0, []
        limit = max_jobs or rc.max_per_run
        waiting = [j for j in self.store.list("PENDING", limit=1000) if j.channel not in blocked]
        failed = [j for j in self.store.list("FAILED", limit=1000) if j.retries <= rc.max_retries and not j.video_id]
        z = ZoneInfo(s.timezone)
        self.log(f"📋 Hàng đợi: {len(waiting)} chờ, {len(failed)} lỗi sẽ thử lại · tối đa {limit} video lượt này")
        if blocked:
            self.log(f"   Kênh tạm dừng lượt này: {', '.join(sorted(blocked))} (tắt / đủ giới hạn ngày / ngoài phạm vi)")
        now_utc = datetime.now(timezone.utc)
        for j in waiting[:10]:
            late = j.publish_dt < now_utc + timedelta(minutes=5)
            self.log(f"   • #{j.id} [{j.channel}] đăng {j.publish_dt.astimezone(z):%d/%m %H:%M}"
                     + ("  ⚠ ĐÃ QUA GIỜ → sẽ dời sang ngày mai" if late else "") + f" · {j.title[:60]}")
        try:
            while done < limit:
                if self.should_stop():
                    self.log("⏹ Dừng theo yêu cầu"); break
                job = self.store.next_runnable(rc.max_retries, blocked)
                if not job:
                    break
                if job.channel not in self.cfg.channels:
                    self.store.update(job.id, status="SKIPPED", error="Kênh không còn trong config"); continue
                ch = self.cfg.channels[job.channel]
                if ch.uploader == "api" and api_blocked:
                    blocked.add(ch.name); continue
                ok = self._process(job, ch, s)
                if ok == "BLOCK":
                    blocked.add(ch.name)
                elif ok == "QUOTA":
                    api_blocked = True; blocked.add(ch.name)
                elif ok:
                    done += 1; uploaded_ids.append(job.id)
                    if self._limit_reached(ch.name):
                        blocked.add(ch.name); self.log(f"  {ch.name}: đủ {ch.daily_limit} video hôm nay")
                if done < limit and ok:
                    time.sleep(rc.gap_sec + random.uniform(0, 30))
        finally:
            self.close()
        if uploaded_ids:
            self.log("🔎 Xác minh lịch phát hành…")
            try:
                self.log(f"  verify: {syncer.verify(uploaded_ids) or 'không có kênh nào có token API để verify'}")
            except Exception as e:
                self.log(f"  ⚠ verify lỗi: {e} (chạy lại: ytauto sync)")
        return done

    def _process(self, job, ch, s):
        """Trả về True (xong), False (lỗi), 'BLOCK' (giới hạn kênh), 'QUOTA'."""
        H = lambda action, st, msg="": self.store.add_history(job.id, action, st, msg)
        pub = job.publish_dt
        min_pub = datetime.now(timezone.utc) + timedelta(minutes=5)
        if pub < min_pub:
            while pub < min_pub:
                pub += timedelta(days=1)
            self.store.update(job.id, publish_at=pub.isoformat())
            H("SCHEDULE", "INFO", f"Giờ đăng đã qua → dời sang {pub.isoformat()}")
            self.log(f"  ↪ #{job.id} giờ đăng đã qua, dời sang {pub.astimezone(ZoneInfo(s.timezone)):%d/%m %H:%M}")

        self.log(f"▶ #{job.id} [{ch.name}/{ch.uploader}] {job.title}")
        self.log(f"   giờ đăng {pub.astimezone(ZoneInfo(s.timezone)):%d/%m/%Y %H:%M} · nguồn {ch.source.type}")
        pr = TRACKER.start(job.id, job.title)
        t_job = time.time()
        meta = job.meta
        src = self._source(ch)
        # ---- KIỂM TRA TRƯỚC ----
        from .preflight import check_job
        try:
            rep = check_job(self.cfg, job, src, with_thumb_bytes=False)
            if rep.errors:
                err = "Kiểm tra trước: " + " | ".join(rep.errors)
                self.store.update(job.id, status="FAILED", error=err[:500], retries=job.retries + 1)
                H("PREFLIGHT", "FAILED", " | ".join(rep.errors))
                self.log(f"❌ #{job.id} không upload vì: " + " | ".join(rep.errors))
                TRACKER.finish(job.id)
                return False
            warns = [f"{c.group}: {c.message}" for c in rep.checks if c.level == "warn"]
            H("PREFLIGHT", "SUCCESS", ("Cảnh báo: " + " | ".join(warns)) if warns else "OK")
            for w in warns:
                self.log(f"  ⚠ {w}")
        except Exception as e:
            self.log(f"  ⚠ không chạy được bước kiểm tra trước: {e}")
        # ---- DOWNLOAD ----
        self.store.update(job.id, status="DOWNLOADING", error=None)
        try:
            H("DOWNLOAD", "STARTED")
            pr.set_step("Tải video từ Drive" if ch.source.type == "gdrive" else "Kiểm tra file")
            t0, last_log = time.time(), [0.0]
            def dl_prog(done, total):
                pr.bytes(done, total)
                if time.time() - last_log[0] > 15:
                    last_log[0] = time.time(); self.log(f"  ⬇ {pr.summary()}")
            video = src.materialize(job.video_ref, job.video_name, progress=dl_prog)
            thumb = src.materialize(job.thumb_ref, job.thumb_name) if job.thumb_ref else None
            sz = Path(video).stat().st_size
            dt = time.time() - t0
            msg = f"{fmt_bytes(sz)} trong {fmt_secs(dt)}" + (f" ({fmt_bytes(sz / dt)}/s)" if dt > 1 else "")
            H("DOWNLOAD", "SUCCESS", msg); self.log(f"  ✓ file sẵn sàng: {msg}")
        except Exception as e:
            self.store.update(job.id, status="FAILED", error=f"Tải file: {e}"[:500], retries=job.retries + 1)
            H("DOWNLOAD", "FAILED", str(e)); self.log(f"❌ #{job.id} tải file lỗi: {e}")
            TRACKER.finish(job.id)
            return False
        # ---- UPLOAD ----
        self.store.update(job.id, status="UPLOADING",
                          upload_started_at=job.upload_started_at if job.resumable_uri else datetime.now(timezone.utc).isoformat())
        up = self._uploader(ch.uploader)
        req = UploadRequest(
            channel=ch.name, studio_channel_id=ch.studio_channel_id, video=Path(video),
            thumb=Path(thumb) if thumb else None, title=job.title, description=job.description, publish_at=pub,
            made_for_kids=bool(meta.get("made_for_kids", ch.made_for_kids)),
            contains_synthetic_media=bool(meta.get("contains_synthetic_media", ch.contains_synthetic_media)),
            category_id=str(meta.get("category_id", ch.category_id)),
            tags=meta.get("tags") or ch.tags, playlist_id=ch.playlist_id,
            resume_uri=job.resumable_uri,
            on_resumable=lambda uri: self.store.update(job.id, resumable_uri=uri),
            on_video_id=lambda vid: self.store.update(job.id, video_id=vid),
            on_stage=lambda a, st, m: H(a, st, m),
            on_progress=lambda step, done=None, total=None, detail="": (
                (pr.step != step and pr.set_step(step, detail)),
                (pr.bytes(done, total) if done is not None and total else setattr(pr, "detail", detail))))
        t_up = time.time()
        try:
            vid = up.upload(req, log=self.log)
            self.log(f"  ✓ upload xong trong {fmt_secs(time.time() - t_up)} · tổng {fmt_secs(time.time() - t_job)}")
            self.store.update(job.id, status="UPLOADED", video_id=vid or None, resumable_uri=None, error=None)
            self.store.inc_uploaded(ch.name, self._today())
            msg = f"✅ #{job.id} {job.title} → {pub.astimezone(ZoneInfo(s.timezone)):%d/%m %H:%M}" + (f" https://youtu.be/{vid}" if vid else "")
            self.log(msg); telegram(self.cfg, msg)
            for ref in (job.video_ref, job.thumb_ref):
                if ref: src.cleanup(ref)
            TRACKER.finish(job.id)
            return True
        except DailyLimitError as e:
            self._after_error(job, up, ch, e, keep_pending=True); self.log(f"⏸ {ch.name}: {e}"); return "BLOCK"
        except QuotaError as e:
            self._after_error(job, up, ch, e, keep_pending=True); self.log(f"⏸ API quota: {e}"); return "QUOTA"
        except Exception as e:
            self._after_error(job, up, ch, e)
            self.lg.exception("upload failed"); telegram(self.cfg, f"❌ #{job.id} {job.title}: {e}")
            return False

    def _after_error(self, job, up, ch, e, keep_pending=False):
        """Quyết định trạng thái sau lỗi, ưu tiên KHÔNG tạo video trùng."""
        TRACKER.finish(job.id)
        cur = self.store.get(job.id)
        err = f"{type(e).__name__}: {e}"[:500]
        if cur.video_id:                                    # đã có video trên YouTube → không upload lại
            st = "UPLOADED"
        elif ch.uploader == "studio" and getattr(up, "file_selected", False) and not keep_pending:
            st = "UPLOAD_UNKNOWN"                           # Studio đã tạo bản nháp, cần kiểm tra
        elif keep_pending:
            st = "PENDING"
        else:
            st = "FAILED"                                   # API: retry sẽ TIẾP TỤC resumable_uri, không tạo mới
        self.store.update(job.id, status=st, error=err, retries=cur.retries + (st == "FAILED"))
        self.store.add_history(job.id, "UPLOAD", "FAILED", f"{err} → {st}")
        self.log(f"❌ #{job.id} {err} → {st}")

    def _today(self) -> str:
        return datetime.now(ZoneInfo(self.cfg.settings.timezone)).date().isoformat()

    def _limit_reached(self, ch_name: str) -> bool:
        ch = self.cfg.channels[ch_name]
        return self.store.uploaded_today(ch_name, self._today()) >= ch.daily_limit
