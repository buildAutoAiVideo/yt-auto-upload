"""Điều phối tác vụ nền cho UI: 1 tác vụ tại 1 thời điểm (scan/run/sync/auto), log dùng chung, dừng mềm."""
from __future__ import annotations
import re, threading, time, traceback
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from ..config import load_config
from ..store import Store

# chỉ bỏ thẻ định dạng của rich ([red], [/], [bold green]…), giữ nguyên nội dung như [enigmas]
_STYLE = r"(?:bold|dim|italic|underline|red|green|yellow|blue|magenta|cyan|white|black|grey\d*)"
_MARKUP = re.compile(rf"\[/(?:{_STYLE}(?: {_STYLE})*)?\]|\[{_STYLE}(?: {_STYLE})*\]")

class Controller:
    def __init__(self, base: Path):
        self.base = base
        self.logs: deque[tuple[str, str]] = deque(maxlen=3000)
        self.task: Optional[str] = None
        self.started_at: Optional[datetime] = None
        self.auto = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._auto_thread: Optional[threading.Thread] = None
        self.version = 0
        self.next_auto: Optional[float] = None   # thời điểm chế độ Tự động chạy lượt tiếp theo                     # tăng mỗi khi dữ liệu đổi → UI biết để làm mới

    # ---------- tiện ích ----------
    def cfg(self):
        return load_config(self.base)

    def store(self) -> Store:
        cfg = self.cfg()
        return Store(cfg.path(cfg.settings.db_path))

    def log(self, msg) -> None:
        for line in str(msg).splitlines() or [""]:
            self.logs.append((datetime.now().strftime("%H:%M:%S"), _MARKUP.sub("", line)))
        self.version += 1

    @property
    def busy(self) -> bool:
        return self.task is not None

    def stop(self) -> None:
        self._stop.set()
        self.log("⏹ Đã yêu cầu dừng, sẽ dừng sau video đang xử lý")

    # ---------- chạy tác vụ ----------
    def start(self, name: str, fn: Callable[[], object]) -> bool:
        with self._lock:
            if self.task:
                return False
            self.task, self.started_at = name, datetime.now()
            self._stop.clear()

        def wrap():
            self.log(f"▶ Bắt đầu: {name}")
            try:
                r = fn()
                self.log(f"✔ Xong: {name}" + (f" · {r}" if r not in (None, "") else ""))
            except Exception as e:
                self.log(f"✖ Lỗi {name}: {e}")
                self.log(traceback.format_exc(limit=3))
            finally:
                self.task, self.started_at = None, None
                self.version += 1

        self._thread = threading.Thread(target=wrap, daemon=True, name=f"ytauto-{name}")
        self._thread.start()
        return True

    def do_scan(self, channel: Optional[str] = None) -> str:
        from ..scanner import scan_channel
        cfg, st = self.cfg(), self.store()
        chs = [cfg.channel(channel)] if channel else [c for c in cfg.channels.values() if c.enabled]
        total = 0
        for ch in chs:
            try:
                r = scan_channel(cfg, st, ch, log=self.log)
                total += r.added
                self.log(f"🔍 {ch.name}: +{r.added} mới · {r.invalid} không hợp lệ · {r.skipped_existing} đã có")
            except Exception as e:
                self.log(f"✖ {ch.name}: {e}")
        return f"+{total} job"

    def do_run(self, channel: Optional[str] = None, max_jobs: Optional[int] = None) -> str:
        from ..runner import Runner
        n = Runner(self.cfg(), self.store(), echo=self.log, should_stop=self._stop.is_set).run(max_jobs, channel)
        return f"{n} video"

    def do_sync(self) -> str:
        from ..sync import Syncer
        sy = Syncer(self.cfg(), self.store(), log=self.log)
        return f"reconcile {sy.reconcile() or '-'} · verify {sy.verify() or '-'}"

    # ---------- chế độ tự động (thay cho daemon) ----------
    def set_auto(self, on: bool) -> None:
        self.auto = on
        if not on:
            self.next_auto = None
        self.log("🤖 Bật chế độ tự động" if on else "🤖 Tắt chế độ tự động")
        if on and not (self._auto_thread and self._auto_thread.is_alive()):
            self._auto_thread = threading.Thread(target=self._auto_loop, daemon=True, name="ytauto-auto")
            self._auto_thread.start()

    def _auto_loop(self):
        next_run = 0.0
        while self.auto:
            rc = self.cfg().settings.run
            now = time.time()
            # Không tự quét: video được chọn và đặt giờ thủ công ở màn Quét nguồn
            if not self.busy and now >= next_run:
                self.start("Upload tự động", lambda: f"{self.do_run()} · {self.do_sync()}")
                next_run = now + rc.run_every_min * 60
            self.next_auto = next_run if self.auto else None
            time.sleep(5)
