"""Theo dõi tiến trình job đang chạy (UI đọc để hiển thị %, tốc độ, ETA, bước hiện tại)."""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Optional

def fmt_bytes(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f}{u}" if u in ("B", "KB") else f"{n:.1f}{u}"
        n /= 1024
    return f"{n:.1f}GB"

def fmt_secs(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}h{s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m{s % 60:02d}s"

@dataclass
class Progress:
    job_id: int
    title: str = ""
    step: str = "Chuẩn bị"
    pct: Optional[float] = None          # 0..1
    done_bytes: float = 0
    total_bytes: float = 0
    speed: float = 0                     # byte/s
    eta: Optional[float] = None          # giây
    detail: str = ""
    started: float = field(default_factory=time.time)
    step_started: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)

    def set_step(self, step: str, detail: str = ""):
        self.step, self.detail = step, detail
        self.pct = None; self.done_bytes = self.total_bytes = self.speed = 0; self.eta = None
        self.step_started = self.updated = time.time()

    def bytes(self, done: float, total: float):
        now = time.time()
        el = max(now - self.step_started, 1e-3)
        self.done_bytes, self.total_bytes = done, total
        self.speed = done / el
        self.pct = (done / total) if total else None
        self.eta = ((total - done) / self.speed) if self.speed and total else None
        self.updated = now

    def summary(self) -> str:
        parts = [self.step]
        if self.pct is not None:
            parts.append(f"{self.pct:.0%}")
        if self.total_bytes:
            parts.append(f"{fmt_bytes(self.done_bytes)}/{fmt_bytes(self.total_bytes)}")
        if self.speed:
            parts.append(f"{fmt_bytes(self.speed)}/s")
        if self.eta is not None:
            parts.append(f"còn ~{fmt_secs(self.eta)}")
        if self.detail:
            parts.append(self.detail)
        return " · ".join(parts)

class Tracker:
    """Lưu tiến trình các job đang chạy; luồng runner ghi, luồng UI đọc."""
    def __init__(self):
        self.jobs: dict[int, Progress] = {}

    def start(self, job_id: int, title: str) -> Progress:
        self.jobs[job_id] = Progress(job_id, title)
        return self.jobs[job_id]

    def finish(self, job_id: int):
        self.jobs.pop(job_id, None)

TRACKER = Tracker()
