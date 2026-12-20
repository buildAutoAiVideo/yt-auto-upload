"""SQLite: hàng đợi job, bộ đếm số tập theo kênh, nhật ký quota API."""
from __future__ import annotations
import json, sqlite3, threading
from contextlib import contextmanager
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  channel       TEXT NOT NULL,
  source_key    TEXT NOT NULL UNIQUE,           -- chống đăng trùng
  folder        TEXT NOT NULL,
  video_ref     TEXT NOT NULL,                  -- đường dẫn local hoặc Drive fileId
  video_name    TEXT NOT NULL,
  thumb_ref     TEXT,
  thumb_name    TEXT,
  raw_title     TEXT NOT NULL,
  title         TEXT NOT NULL,
  description   TEXT NOT NULL DEFAULT '',
  episode       INTEGER,
  publish_at    TEXT NOT NULL,                  -- ISO UTC
  status        TEXT NOT NULL DEFAULT 'PENDING',-- xem STATUSES
  retries       INTEGER NOT NULL DEFAULT 0,
  error         TEXT,
  video_id      TEXT,
  meta_json     TEXT NOT NULL DEFAULT '{}',
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status, publish_at);
CREATE TABLE IF NOT EXISTS history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  action TEXT NOT NULL,          -- SCAN/VALIDATE/DOWNLOAD/UPLOAD/THUMBNAIL/VERIFY/RECONCILE/PUBLISH/EDIT
  status TEXT NOT NULL,          -- STARTED/SUCCESS/FAILED/INFO
  message TEXT,
  at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_history_job ON history(job_id, id);
CREATE TABLE IF NOT EXISTS counters (channel TEXT PRIMARY KEY, next_episode INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS quota_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pt_date TEXT NOT NULL, units INTEGER NOT NULL, op TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS daily_uploads (channel TEXT, day TEXT, cnt INTEGER, PRIMARY KEY(channel, day));
"""

# Vòng đời job
STATUSES = {
    "VALIDATION_FAILED": "Metadata/file không hợp lệ (sửa rồi scan lại)",
    "PENDING":        "Chờ xử lý",
    "DOWNLOADING":    "Đang tải từ Drive",
    "UPLOADING":      "Đang upload",
    "UPLOAD_UNKNOWN": "Không rõ kết quả upload, cần reconcile trước khi upload lại",
    "UPLOADED":       "Đã có video trên YouTube, chưa xác minh lịch",
    "SCHEDULED":      "Đã xác minh lịch phát hành",
    "PUBLISHED":      "Đã phát hành (public)",
    "FAILED":         "Lỗi, sẽ retry hoặc cần can thiệp",
    "SKIPPED":        "Bỏ qua",
}
IN_FLIGHT = ("DOWNLOADING", "UPLOADING")
# Cột bổ sung sau v0.1 (migration nhẹ bằng ALTER TABLE)
EXTRA_COLUMNS = {
    "resumable_uri": "TEXT",        # phiên resumable upload (API) để tiếp tục khi restart
    "upload_started_at": "TEXT",
    "verified_at": "TEXT",
    "batch": "TEXT",                # tên batch (layout=batch)
}

def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

@dataclass
class Job:
    id: int; channel: str; source_key: str; folder: str
    video_ref: str; video_name: str; thumb_ref: Optional[str]; thumb_name: Optional[str]
    raw_title: str; title: str; description: str; episode: Optional[int]
    publish_at: str; status: str; retries: int; error: Optional[str]; video_id: Optional[str]
    meta_json: str; created_at: str; updated_at: str
    resumable_uri: Optional[str] = None; upload_started_at: Optional[str] = None
    verified_at: Optional[str] = None; batch: Optional[str] = None

    @property
    def publish_dt(self) -> datetime:
        return datetime.fromisoformat(self.publish_at)

    @property
    def meta(self) -> dict[str, Any]:
        return json.loads(self.meta_json or "{}")

class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        have = {r[1] for r in self.conn.execute("PRAGMA table_info(jobs)")}
        for col, typ in EXTRA_COLUMNS.items():
            if col not in have:
                self.conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
        self._lock = threading.RLock()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise

    # -------- bộ đếm tập --------
    def next_episode(self, channel: str, initial: int) -> int:
        """Lấy số tập hiện tại và tăng 1, gọi trong transaction của add_job."""
        row = self.conn.execute("SELECT next_episode FROM counters WHERE channel=?", (channel,)).fetchone()
        n = row[0] if row else initial
        self.conn.execute("INSERT INTO counters(channel,next_episode) VALUES(?,?) "
                          "ON CONFLICT(channel) DO UPDATE SET next_episode=excluded.next_episode", (channel, n + 1))
        return n

    def peek_episode(self, channel: str, initial: int) -> int:
        row = self.conn.execute("SELECT next_episode FROM counters WHERE channel=?", (channel,)).fetchone()
        return row[0] if row else initial

    def set_episode(self, channel: str, n: int) -> None:
        self.conn.execute("INSERT INTO counters(channel,next_episode) VALUES(?,?) "
                          "ON CONFLICT(channel) DO UPDATE SET next_episode=excluded.next_episode", (channel, n))

    # -------- job --------
    def has_key(self, key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM jobs WHERE source_key=?", (key,)).fetchone() is not None

    def by_key(self, key: str) -> Optional[Job]:
        r = self.conn.execute("SELECT * FROM jobs WHERE source_key=?", (key,)).fetchone()
        return Job(**dict(r)) if r else None

    def purge_invalid(self, channel: str, batch: str) -> int:
        """Xóa job VALIDATION_FAILED cũ của batch trước khi validate lại."""
        ids = [r[0] for r in self.conn.execute(
            "SELECT id FROM jobs WHERE channel=? AND batch=? AND status='VALIDATION_FAILED'", (channel, batch))]
        for i in ids:
            self.delete_job(i)
        return len(ids)

    def delete_job(self, job_id: int) -> None:
        self.conn.execute("DELETE FROM history WHERE job_id=?", (job_id,))
        self.conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))

    def taken_slots(self, channel: str) -> set[datetime]:
        rows = self.conn.execute("SELECT publish_at FROM jobs WHERE channel=? AND status NOT IN ('SKIPPED','VALIDATION_FAILED')", (channel,))
        return {datetime.fromisoformat(r[0]) for r in rows}

    def insert_job(self, **f: Any) -> int:
        now = utcnow()
        f.setdefault("meta_json", "{}")
        cols = ",".join(f) + ",created_at,updated_at"
        cur = self.conn.execute(f"INSERT INTO jobs({cols}) VALUES({','.join('?' * (len(f) + 2))})", (*f.values(), now, now))
        return cur.lastrowid

    def get(self, job_id: int) -> Optional[Job]:
        r = self.conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return Job(**dict(r)) if r else None

    def list(self, status: str | None = None, channel: str | None = None, limit: int = 200) -> list[Job]:
        q, a = "SELECT * FROM jobs WHERE 1=1", []
        if status: q += " AND status=?"; a.append(status)
        if channel: q += " AND channel=?"; a.append(channel)
        q += " ORDER BY publish_at LIMIT ?"; a.append(limit)
        return [Job(**dict(r)) for r in self.conn.execute(q, a)]

    def next_runnable(self, max_retries: int, exclude_channels: set[str]) -> Optional[Job]:
        # Chỉ PENDING và FAILED chưa có video_id. FAILED đã có video_id nghĩa là video đã tồn tại → không upload lại.
        q = ("SELECT * FROM jobs WHERE (status='PENDING' OR (status='FAILED' AND retries<=? AND video_id IS NULL)) ")
        a: list[Any] = [max_retries]
        if exclude_channels:
            q += f"AND channel NOT IN ({','.join('?' * len(exclude_channels))}) "; a += list(exclude_channels)
        q += "ORDER BY publish_at LIMIT 1"
        r = self.conn.execute(q, a).fetchone()
        return Job(**dict(r)) if r else None

    def update(self, job_id: int, **f: Any) -> None:
        f["updated_at"] = utcnow()
        self.conn.execute(f"UPDATE jobs SET {','.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), job_id))

    def reset_stuck(self) -> list[int]:
        """Tool tắt ngang:
        - DOWNLOADING → PENDING (chưa chạm tới YouTube, an toàn)
        - UPLOADING   → UPLOAD_UNKNOWN (YouTube có thể đã nhận video → KHÔNG upload lại mù, phải reconcile)"""
        now = utcnow()
        self.conn.execute("UPDATE jobs SET status='PENDING', updated_at=? WHERE status='DOWNLOADING'", (now,))
        ids = [r[0] for r in self.conn.execute("SELECT id FROM jobs WHERE status='UPLOADING'")]
        for i in ids:
            self.update(i, status="UPLOAD_UNKNOWN", error="Tiến trình dừng giữa lúc upload")
            self.add_history(i, "UPLOAD", "FAILED", "Bị ngắt giữa chừng → UPLOAD_UNKNOWN")
        return ids

    # -------- history --------
    def add_history(self, job_id: int, action: str, status: str, message: str = "") -> None:
        self.conn.execute("INSERT INTO history(job_id,action,status,message,at) VALUES(?,?,?,?,?)",
                          (job_id, action, status, (message or "")[:2000], utcnow()))

    def history(self, job_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM history WHERE job_id=? ORDER BY id", (job_id,)).fetchall()

    # -------- quota API (ngày tính theo giờ Pacific) --------
    @staticmethod
    def pt_today() -> str:
        return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()

    def quota_used(self) -> int:
        r = self.conn.execute("SELECT COALESCE(SUM(units),0) FROM quota_log WHERE pt_date=?", (self.pt_today(),)).fetchone()
        return r[0]

    def add_quota(self, units: int, op: str) -> None:
        self.conn.execute("INSERT INTO quota_log(pt_date,units,op,at) VALUES(?,?,?,?)", (self.pt_today(), units, op, utcnow()))

    # -------- giới hạn video/ngày theo kênh (ngày local) --------
    def uploaded_today(self, channel: str, day: str) -> int:
        r = self.conn.execute("SELECT cnt FROM daily_uploads WHERE channel=? AND day=?", (channel, day)).fetchone()
        return r[0] if r else 0

    def inc_uploaded(self, channel: str, day: str) -> None:
        self.conn.execute("INSERT INTO daily_uploads VALUES(?,?,1) ON CONFLICT(channel,day) DO UPDATE SET cnt=cnt+1",
                          (channel, day))
