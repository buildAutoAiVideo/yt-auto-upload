"""Nguồn Google Drive qua Drive API v3 (scope drive.readonly). Video được tải về cache trước khi upload."""
from __future__ import annotations
import io, re, threading
from pathlib import Path
from datetime import datetime
from .base import Entry, SourceAdapter
from ..google_auth import get_credentials

FOLDER = "application/vnd.google-apps.folder"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
_TEXT_CACHE: dict[tuple[str, float], str] = {}      # (fileId, modifiedTime) → nội dung, dùng lại giữa các lần quét
_LS_CACHE: dict[str, tuple[float, list]] = {}       # folderId → (thời điểm, danh sách); hết hạn sau 60s

def parse_folder_id(link: str) -> str:
    m = re.search(r"folders/([\w-]{10,})", link) or re.search(r"[?&]id=([\w-]{10,})", link)
    if m:
        return m.group(1)
    if re.fullmatch(r"[\w-]{10,}", link):
        return link
    raise ValueError(f"Link/ID thư mục Drive không hợp lệ: {link}")

class DriveSource(SourceAdapter):
    kind = "gdrive"

    def __init__(self, folder: str | None, cfg):
        if not folder:
            raise ValueError("source.folder chưa cấu hình")
        self.cfg = cfg
        self.root_id = parse_folder_id(folder)
        self._creds = get_credentials(cfg, "_drive", SCOPES)
        self._local = threading.local()
        self.cache = cfg.path(cfg.settings.cache_dir) / "gdrive"
        self.cache.mkdir(parents=True, exist_ok=True)

    @property
    def svc(self):
        """Mỗi thread một client riêng (httplib2 không an toàn khi dùng chung giữa các thread)."""
        if not hasattr(self._local, "svc"):
            from googleapiclient.discovery import build
            self._local.svc = build("drive", "v3", credentials=self._creds, cache_discovery=False)
        return self._local.svc

    def root(self) -> Entry:
        m = self.svc.files().get(fileId=self.root_id, fields="id,name", supportsAllDrives=True).execute()
        return Entry(m["name"], True, m["id"])

    def list(self, d: Entry) -> list[Entry]:
        import time
        hit = _LS_CACHE.get(d.ref)
        if hit and time.time() - hit[0] < 60:
            return hit[1]
        out, token = [], None
        while True:
            r = self.svc.files().list(
                q=f"'{d.ref}' in parents and trashed=false", pageSize=1000, pageToken=token,
                fields="nextPageToken,files(id,name,mimeType,size,modifiedTime)",
                supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
            for f in r.get("files", []):
                ts = datetime.fromisoformat(f["modifiedTime"].replace("Z", "+00:00")).timestamp()
                out.append(Entry(f["name"], f["mimeType"] == FOLDER, f["id"], int(f.get("size", 0)), ts, f["mimeType"]))
            token = r.get("nextPageToken")
            if not token:
                break
        _LS_CACHE[d.ref] = (time.time(), out)
        return out

    def _download(self, file_id: str, dest: Path, progress=None) -> None:
        from googleapiclient.http import MediaIoBaseDownload
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as fh:
            dl = MediaIoBaseDownload(fh, self.svc.files().get_media(fileId=file_id, supportsAllDrives=True),
                                     chunksize=32 * 1024 * 1024)
            done = False
            while not done:
                st, done = dl.next_chunk(num_retries=5)
                if progress and st:
                    progress(st.resumable_progress, st.total_size)
        tmp.replace(dest)

    def read_text(self, f: Entry) -> str:
        ck = (f.ref, f.modified)
        if ck in _TEXT_CACHE:
            return _TEXT_CACHE[ck]
        buf = io.BytesIO()
        from googleapiclient.http import MediaIoBaseDownload
        dl = MediaIoBaseDownload(buf, self.svc.files().get_media(fileId=f.ref, supportsAllDrives=True))
        done = False
        while not done:
            _, done = dl.next_chunk(num_retries=3)
        _TEXT_CACHE[ck] = buf.getvalue().decode("utf-8-sig", "replace")
        return _TEXT_CACHE[ck]

    def info(self, ref: str) -> dict:
        try:
            m = self.svc.files().get(fileId=ref, supportsAllDrives=True,
                                     fields="id,name,size,mimeType,trashed,capabilities(canDownload),imageMediaMetadata(width,height)").execute()
        except Exception as e:
            return {"exists": False, "error": f"Không truy cập được file Drive ({ref}): {e}"}
        out = {"exists": not m.get("trashed"), "readable": m.get("capabilities", {}).get("canDownload", True),
               "size": int(m.get("size", 0)), "mime": m.get("mimeType"), "name": m.get("name")}
        if m.get("trashed"):
            out["error"] = "File đã bị chuyển vào thùng rác trên Drive"
        im = m.get("imageMediaMetadata") or {}
        if im.get("width"):
            out["width"], out["height"] = im["width"], im["height"]
        return out

    def read_bytes(self, ref: str, max_bytes: int = 3 * 1024 * 1024) -> bytes:
        from googleapiclient.http import MediaIoBaseDownload
        buf = io.BytesIO()
        dl = MediaIoBaseDownload(buf, self.svc.files().get_media(fileId=ref, supportsAllDrives=True))
        done = False
        while not done and buf.tell() < max_bytes:
            _, done = dl.next_chunk(num_retries=3)
        return buf.getvalue()[:max_bytes]

    def materialize(self, ref: str, name: str, progress=None) -> Path:
        dest = self.cache / f"{ref}_{name}"
        if not dest.exists() or dest.stat().st_size == 0:
            self._download(ref, dest, progress)
        return dest

    def cleanup(self, ref: str) -> None:
        for p in self.cache.glob(f"{ref}_*"):
            p.unlink(missing_ok=True)
