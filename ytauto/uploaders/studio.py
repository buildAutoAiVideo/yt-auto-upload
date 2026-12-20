"""Upload bằng cách điều khiển giao diện YouTube Studio (Playwright, sync API)."""
from __future__ import annotations
import random, re, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from ..errors import DailyLimitError, SelectorError
from . import selectors as S
from .base import Uploader, UploadRequest

STUDIO = "https://studio.youtube.com"

class StudioUploader(Uploader):
    def __init__(self, cfg):
        self.cfg = cfg
        self.b = cfg.settings.browser
        self._pw = self._ctx = self._page = self._browser = None
        self.file_selected = False      # True khi đã nạp file → Studio đã tạo bản nháp → lỗi sau đó là UPLOAD_UNKNOWN
        self.logs = cfg.path(cfg.settings.logs_dir) / "studio"
        self.logs.mkdir(parents=True, exist_ok=True)

    # ---------------- trình duyệt ----------------
    def open(self):
        if self._page:
            return self._page
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        if self.b.mode == "cdp":
            self._browser = self._pw.chromium.connect_over_cdp(self.b.cdp_url)
            self._ctx = self._browser.contexts[0]
        else:
            kw = dict(user_data_dir=str(self.cfg.path(self.b.user_data_dir)), headless=self.b.headless,
                      slow_mo=self.b.slow_mo_ms, locale=self.b.locale, viewport={"width": 1440, "height": 900},
                      args=["--disable-blink-features=AutomationControlled"])
            if self.b.executable_path:
                kw["executable_path"] = self.b.executable_path
            elif self.b.channel:
                kw["channel"] = self.b.channel
            self._ctx = self._pw.chromium.launch_persistent_context(**kw)
        self._page = self._ctx.new_page()
        self._page.set_default_timeout(30_000)
        return self._page

    def close(self):
        try:
            if self._page: self._page.close()
            if self.b.mode != "cdp" and self._ctx: self._ctx.close()
            if self._pw: self._pw.stop()
        finally:
            self._pw = self._ctx = self._page = self._browser = None

    def login(self):
        """Mở Studio để người dùng đăng nhập tay lần đầu (chỉ chế độ persistent)."""
        p = self.open()
        p.goto(STUDIO)
        input(">> Đăng nhập Google/YouTube trong cửa sổ trình duyệt, chuyển Studio sang English (US), rồi nhấn Enter ở đây...")
        self.close()

    # ---------------- helpers ----------------
    @staticmethod
    def _pause(a=0.4, b=1.2):
        time.sleep(random.uniform(a, b))

    def _click(self, sel: str, timeout=30_000):
        try:
            el = self._page.locator(sel).first
            el.wait_for(state="visible", timeout=timeout)
            el.scroll_into_view_if_needed()
            el.click()
        except Exception as e:
            raise SelectorError(f"Không click được '{sel}' sau {timeout // 1000}s (URL {self._page.url}): "
                                f"{str(e).splitlines()[0][:200]}") from e
        self._pause()

    def _fill_editable(self, sel: str, text: str):
        el = self._page.locator(sel).first
        el.wait_for(state="visible")
        el.click()
        self._page.keyboard.press("Control+A")
        self._page.keyboard.press("Delete")
        # insert_text không gõ từng phím → nhanh và giữ nguyên Unicode/emoji
        self._page.keyboard.insert_text(text)
        self._pause()

    def _snapshot(self, tag: str) -> Path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png = self.logs / f"{ts}_{tag}.png"
        try:
            self._page.screenshot(path=str(png), full_page=True)
            (self.logs / f"{ts}_{tag}.html").write_text(self._page.content(), encoding="utf-8")
        except Exception:
            pass
        return png

    def _check_daily_limit(self):
        if self._page.get_by_text(S.DAILY_LIMIT_TEXT, exact=False).count():
            raise DailyLimitError("Studio báo đạt giới hạn upload trong ngày")

    # ---------------- luồng chính ----------------
    def upload(self, req: UploadRequest, log=print) -> str:
        self.file_selected = False
        p = self.open()
        try:
            return self._upload(p, req, log)
        except DailyLimitError:
            raise
        except Exception:
            shot = self._snapshot(f"err_{req.channel}")
            log(f"  ảnh lỗi: {shot}")
            p.goto(STUDIO)       # reset UI cho job sau
            raise

    def _step(self, req, log, step, detail=""):
        log(f"  • {step}" + (f": {detail}" if detail else ""))
        if req.on_progress:
            req.on_progress(step, detail=detail)

    def _upload(self, p, req: UploadRequest, log) -> str:
        self._step(req, log, "Mở YouTube Studio", req.studio_channel_id or "kênh mặc định")
        url = f"{STUDIO}/channel/{req.studio_channel_id}" if req.studio_channel_id else STUDIO
        p.goto(url, wait_until="domcontentloaded")
        if "accounts.google.com" in p.url:
            raise RuntimeError("Chưa đăng nhập. Chạy: ytauto login")
        self._pause(2, 3)
        log(f"  URL: {p.url}")
        if req.studio_channel_id and req.studio_channel_id not in p.url:
            log(f"  ⚠ URL không chứa channel ID {req.studio_channel_id}: tài khoản đang đăng nhập có thể không quản lý kênh này")
        lang = (p.evaluate("document.documentElement.lang") or "").lower()
        if lang and not lang.startswith("en"):
            log(f"  ⚠ Studio đang ở ngôn ngữ '{lang}', nên chuyển sang English (US) để các bước sau ổn định")

        # 1. mở dialog upload: ưu tiên mở thẳng bằng URL (?d=ud), dự phòng bấm Create → Upload videos
        self._step(req, log, "Mở hộp thoại upload")
        self._open_upload_dialog(p, req, log)
        p.locator(S.FILE_INPUT).first.set_input_files(str(req.video))
        self.file_selected = True
        if req.on_stage: req.on_stage("UPLOAD", "STARTED", f"Studio: nạp file {req.video.name}")
        log(f"  đã chọn file {req.video.name}")
        self._check_daily_limit()

        # 2. Details
        self._step(req, log, "Điền tiêu đề / mô tả")
        p.locator(S.TITLE_BOX).first.wait_for(state="visible", timeout=120_000)
        time.sleep(2)                                   # Studio tự điền tên file vào title
        self._fill_editable(S.TITLE_BOX, req.title)
        if req.description:
            self._fill_editable(S.DESC_BOX, req.description)
        if req.thumb:
            self._step(req, log, "Đặt thumbnail", req.thumb.name)
            p.locator(S.THUMB_INPUT).first.set_input_files(str(req.thumb))
            time.sleep(3)
        self._click(S.FOR_KIDS if req.made_for_kids else S.NOT_FOR_KIDS)
        self._set_altered(p, req, log)

        # 3. Next x3 → Visibility
        self._step(req, log, "Qua các bước Video elements / Checks")
        for i in range(3):
            try:
                self._click(S.NEXT_BTN, timeout=15_000)
            except SelectorError:
                btn = next((p.get_by_role("button", name=n).first for n in S.NEXT_NAMES
                            if p.get_by_role("button", name=n).count()), None)
                if not btn:
                    raise
                btn.click(); self._pause()
            log(f"  Next {i + 1}/3")

        # 4. Schedule
        self._step(req, log, "Đặt lịch phát hành", req.publish_at.astimezone(ZoneInfo(self.cfg.settings.timezone)).strftime("%d/%m/%Y %H:%M"))
        self._set_schedule(p, req.publish_at)
        video_id = self._read_video_id(p)
        if video_id and req.on_video_id:
            req.on_video_id(video_id)                   # lưu ngay, phục vụ đối soát nếu bước sau lỗi

        # 5. chờ upload xong rồi mới bấm Schedule
        self._step(req, log, "Chờ upload hoàn tất")
        self._wait_upload_done(p, log, req)
        self._step(req, log, "Bấm Schedule")
        self._click(S.DONE_BTN)
        time.sleep(3)
        close = p.locator(S.CLOSE_AFTER).first
        if close.count():
            try: close.click(timeout=5000)
            except Exception: pass
        return video_id

    def _open_upload_dialog(self, p, req, log):
        base = f"{STUDIO}/channel/{req.studio_channel_id}" if req.studio_channel_id else None
        # Cách 1: URL mở sẵn hộp thoại upload
        if base:
            p.goto(f"{base}/videos/upload?d=ud", wait_until="domcontentloaded")
            try:
                p.locator(S.FILE_INPUT).first.wait_for(state="attached", timeout=20_000)
                log("  hộp thoại upload đã mở (URL ?d=ud)")
                return
            except Exception:
                log("  URL ?d=ud chưa mở được hộp thoại, thử bấm nút Create")
        # Cách 2: bấm Create → Upload videos (selector id, rồi theo chữ hiển thị EN/VI)
        def click_any(css, names, what):
            for attempt in (lambda: p.locator(css).first,
                            *[(lambda n=n: p.get_by_role("button", name=n).first) for n in names],
                            *[(lambda n=n: p.get_by_text(n, exact=True).first) for n in names]):
                try:
                    el = attempt(); el.wait_for(state="visible", timeout=6000); el.click(); self._pause(); return
                except Exception:
                    continue
            raise SelectorError(f"Không tìm thấy nút '{what}' trên Studio (URL {p.url}). "
                                "Kiểm tra Studio đã chuyển sang English (US), sửa selectors.py nếu YouTube đổi giao diện")
        click_any(S.CREATE_BTN, S.CREATE_NAMES, "Create / Tạo")
        click_any(S.UPLOAD_MENU_ITEM, S.UPLOAD_NAMES, "Upload videos / Tải video lên")
        p.locator(S.FILE_INPUT).first.wait_for(state="attached", timeout=20_000)

    def _set_altered(self, p, req: UploadRequest, log):
        """Khai báo 'Altered content' (nội dung AI / chỉnh sửa, tổng hợp)."""
        target = S.ALTERED_YES if req.contains_synthetic_media else S.ALTERED_NO
        loc = p.locator(target).first
        if not loc.count():
            more = p.locator(S.SHOW_MORE).first
            if more.count():
                more.click(); self._pause()
        if loc.count():
            loc.scroll_into_view_if_needed(); loc.click(); self._pause()
            if req.on_stage: req.on_stage("ALTERED", "SUCCESS", "Có" if req.contains_synthetic_media else "Không")
        elif req.contains_synthetic_media:
            # Đã yêu cầu khai báo AI mà không tìm thấy ô → dừng, không đăng thiếu khai báo
            from ..errors import SelectorError
            raise SelectorError("Không tìm thấy mục 'Altered content' trên Studio (sửa ALTERED_YES trong selectors.py)")
        else:
            log("  ⚠ không thấy mục Altered content, giữ mặc định của Studio (Không)")

    def _set_schedule(self, p, at: datetime):
        tz = ZoneInfo(self.cfg.settings.timezone)       # phải trùng múi giờ cài trong tài khoản YouTube
        local = at.astimezone(tz)
        date_s = f"{local.strftime('%b')} {local.day}, {local.year}"                  # Dec 25, 2026
        time_s = f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"  # 7:00 PM
        self._click(S.SCHEDULE_EXPAND)
        self._click(S.DATE_TRIGGER)
        di = p.locator(S.DATE_INPUT).first
        di.fill(date_s); di.press("Enter"); self._pause()
        ti = p.locator(S.TIME_INPUT).first
        ti.click(); self._pause()
        opt = p.locator(S.TIME_OPTION).filter(has_text=re.compile(rf"^\s*{re.escape(time_s)}\s*$"))
        if opt.count():
            opt.first.click()
        else:                                           # phút lẻ, không có trong danh sách 15'
            ti.fill(time_s); ti.press("Enter")
        self._pause()

    def _read_video_id(self, p) -> str:
        try:
            href = p.locator(S.VIDEO_LINK).first.get_attribute("href", timeout=10_000) or ""
            m = re.search(r"(?:youtu\.be/|v=|shorts/)([\w-]{11})", href)
            return m.group(1) if m else ""
        except Exception:
            return ""

    def _wait_upload_done(self, p, log, req=None, timeout_s=6 * 3600):
        t0, last, last_log = time.time(), "", 0.0
        size = req.video.stat().st_size if req else 0
        while time.time() - t0 < timeout_s:
            self._check_daily_limit()
            err = p.locator(S.ERROR_AREA).first
            if err.count() and (et := (err.inner_text() or "").strip()):
                raise RuntimeError(f"Studio báo lỗi: {et}")
            lbl = (p.locator(S.PROGRESS_LABEL).first.inner_text() if p.locator(S.PROGRESS_LABEL).count() else "").strip()
            m = re.search(r"(\d{1,3})\s*%", lbl)
            if req and req.on_progress:
                if m and size:
                    req.on_progress("Upload lên YouTube (Studio)", int(m.group(1)) / 100 * size, size, lbl)
                else:
                    req.on_progress("Upload lên YouTube (Studio)", detail=lbl or "đang chờ Studio")
            # log khi nhãn đổi phần trăm theo bước 10%, hoặc mỗi 60s nếu nhãn không đổi
            bucket = (int(m.group(1)) // 10) if m else lbl
            if bucket != last or time.time() - last_log > 60:
                log(f"  ⬆ {lbl or 'Studio chưa hiện tiến trình'} (đã chờ {int(time.time() - t0)}s)")
                last, last_log = bucket, time.time()
            if lbl and "uploading" not in lbl.lower() and re.search(r"complete|processing|checks|SD|HD", lbl, re.I):
                return
            time.sleep(3)
        raise TimeoutError("Hết thời gian chờ upload")
