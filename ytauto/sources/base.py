from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

@dataclass(frozen=True)
class Entry:
    name: str
    is_dir: bool
    ref: str                 # local: đường dẫn tuyệt đối | gdrive: fileId
    size: int = 0
    modified: float = 0.0
    mime: Optional[str] = None

class SourceAdapter(ABC):
    kind: str

    @abstractmethod
    def root(self) -> Entry: ...
    @abstractmethod
    def list(self, d: Entry) -> list[Entry]: ...
    @abstractmethod
    def read_text(self, f: Entry) -> str: ...
    @abstractmethod
    def materialize(self, ref: str, name: str, progress=None) -> Path:
        """Trả về file trên đĩa để upload (gdrive: tải về cache)."""
    def info(self, ref: str) -> dict:
        """Thông tin file mà không tải về: {exists, size, mime, name, width?, height?, error?}."""
        raise NotImplementedError

    def read_bytes(self, ref: str, max_bytes: int = 3 * 1024 * 1024) -> bytes:
        """Đọc file nhỏ (thumbnail) để kiểm tra / xem trước."""
        raise NotImplementedError

    def cleanup(self, ref: str) -> None:
        """Xóa file tạm sau khi upload xong (local: không làm gì)."""

    def key_for(self, video: Entry, folder: Entry) -> str:
        return f"{self.kind}:{video.ref}:{video.size}"
