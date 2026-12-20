from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

@dataclass
class UploadRequest:
    channel: str                    # khóa kênh nội bộ
    studio_channel_id: Optional[str]
    video: Path
    thumb: Optional[Path]
    title: str
    description: str
    publish_at: datetime            # có tzinfo
    made_for_kids: bool = False
    contains_synthetic_media: bool = False      # nội dung AI / chỉnh sửa, tổng hợp (altered or synthetic)
    category_id: str = "27"
    tags: list[str] = field(default_factory=list)
    playlist_id: Optional[str] = None
    # --- chống trùng / khôi phục ---
    resume_uri: Optional[str] = None                          # phiên resumable cũ (API)
    on_resumable: Optional[Callable[[str], None]] = None      # lưu ngay URI phiên vào DB
    on_video_id: Optional[Callable[[str], None]] = None       # lưu ngay videoId vào DB
    on_stage: Optional[Callable[[str, str, str], None]] = None  # (action, status, message) → history
    on_progress: Optional[Callable[..., None]] = None          # (step, done=None, total=None, detail="")

class Uploader(ABC):
    """Interface chung: Studio (Playwright) và YouTube Data API đều implement."""
    @abstractmethod
    def upload(self, req: UploadRequest, log=print) -> str:
        """Upload + hẹn giờ. Trả về videoId (hoặc '' nếu không đọc được)."""
    def close(self) -> None: ...
