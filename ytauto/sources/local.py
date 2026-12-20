from __future__ import annotations
from pathlib import Path
from .base import Entry, SourceAdapter

class LocalSource(SourceAdapter):
    """Thư mục trên máy, kể cả ổ G:\\ của Google Drive for desktop."""
    kind = "local"

    def __init__(self, root: str | None):
        if not root:
            raise ValueError("source.root chưa cấu hình")
        self._root = Path(root).expanduser()
        self._ls: dict[str, list[Entry]] = {}          # cache trong 1 lần quét (mỗi luật ánh xạ không liệt kê lại)
        if not self._root.is_dir():
            raise FileNotFoundError(f"Không thấy thư mục nguồn: {self._root}")

    @staticmethod
    def _entry(p: Path) -> Entry:
        st = p.stat()
        return Entry(p.name, p.is_dir(), str(p), 0 if p.is_dir() else st.st_size, st.st_mtime)

    def root(self) -> Entry:
        return self._entry(self._root)

    def list(self, d: Entry) -> list[Entry]:
        if d.ref in self._ls:
            return self._ls[d.ref]
        out = []
        for p in Path(d.ref).iterdir():
            if p.name.startswith(("~$", ".")) or p.name.lower() == "desktop.ini":
                continue
            try:
                out.append(self._entry(p))
            except OSError:
                continue          # file đang sync/khóa
        self._ls[d.ref] = out
        return out

    def read_text(self, f: Entry) -> str:
        raw = Path(f.ref).read_bytes()
        for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "replace")

    def info(self, ref: str) -> dict:
        p = Path(ref)
        if not p.exists():
            return {"exists": False, "error": f"Không còn file: {p}"}
        try:
            with open(p, "rb") as f:
                f.read(1)                                   # thử đọc: Drive for desktop chưa tải offline sẽ lỗi
        except OSError as e:
            return {"exists": True, "readable": False, "size": p.stat().st_size, "name": p.name, "error": f"Không đọc được: {e}"}
        return {"exists": True, "readable": True, "size": p.stat().st_size, "name": p.name, "mime": None}

    def read_bytes(self, ref: str, max_bytes: int = 3 * 1024 * 1024) -> bytes:
        with open(ref, "rb") as f:
            return f.read(max_bytes)

    def materialize(self, ref: str, name: str, progress=None) -> Path:
        p = Path(ref)
        if not p.exists():
            raise FileNotFoundError(f"File không còn tồn tại: {p}")
        return p

    def key_for(self, video: Entry, folder: Entry) -> str:
        rel = Path(video.ref).relative_to(self._root).as_posix()
        return f"local:{rel}:{video.size}"
