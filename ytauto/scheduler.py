"""Sinh giờ đăng (publish_at) theo khung giờ cấu hình, bỏ qua slot đã có job."""
from __future__ import annotations
from datetime import datetime, timedelta, date
from typing import Iterator
from zoneinfo import ZoneInfo
from .config import ScheduleCfg

def slot_iter(cfg: ScheduleCfg, tz: str, taken: set[datetime], min_lead_minutes: int = 30,
              now: datetime | None = None) -> Iterator[datetime]:
    z = ZoneInfo(tz)
    now = now or datetime.now(z)
    earliest = now + timedelta(minutes=min_lead_minutes)
    slots = sorted(cfg.slots)[: max(1, cfg.per_day)]
    d: date = max(cfg.start, now.date())
    taken_utc = {t.astimezone(ZoneInfo("UTC")).replace(second=0, microsecond=0) for t in taken}
    while True:
        for hm in slots:
            h, m = map(int, hm.split(":"))
            t = datetime(d.year, d.month, d.day, h, m, tzinfo=z)
            if t >= earliest and t.astimezone(ZoneInfo("UTC")) not in taken_utc:
                yield t
        d += timedelta(days=1)

def parse_publish_at(v, tz: str) -> datetime:
    """Đọc publishAt từ project.json: ISO có/không múi giờ."""
    dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo(tz))
