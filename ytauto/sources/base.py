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
    def cleanup(self, ref: str) -> None:
        """Xóa file tạm sau khi upload xong (local: không làm gì)."""

    def key_for(self, video: Entry, folder: Entry) -> str:
        return f"{self.kind}:{video.ref}:{video.size}"
