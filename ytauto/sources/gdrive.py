"""Nguồn Google Drive qua Drive API v3 (scope drive.readonly). Video được tải về cache trước khi upload."""
from __future__ import annotations
import io, re
from pathlib import Path
from datetime import datetime
from .base import Entry, SourceAdapter
from ..google_auth import get_credentials

FOLDER = "application/vnd.google-apps.folder"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]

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
        from googleapiclient.discovery import build
        self.cfg = cfg
        self.root_id = parse_folder_id(folder)
        creds = get_credentials(cfg, "_drive", SCOPES)
        self.svc = build("drive", "v3", credentials=creds, cache_discovery=False)
        self.cache = cfg.path(cfg.settings.cache_dir) / "gdrive"
        self.cache.mkdir(parents=True, exist_ok=True)
        self._ls: dict[str, list[Entry]] = {}

    def root(self) -> Entry:
        m = self.svc.files().get(fileId=self.root_id, fields="id,name", supportsAllDrives=True).execute()
        return Entry(m["name"], True, m["id"])

    def list(self, d: Entry) -> list[Entry]:
        if d.ref in self._ls:
            return self._ls[d.ref]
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
        self._ls[d.ref] = out
        return out

    def _download(self, file_id: str, dest: Path) -> None:
        from googleapiclient.http import MediaIoBaseDownload
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as fh:
            dl = MediaIoBaseDownload(fh, self.svc.files().get_media(fileId=file_id, supportsAllDrives=True),
                                     chunksize=32 * 1024 * 1024)
            done = False
            while not done:
                _, done = dl.next_chunk(num_retries=5)
        tmp.replace(dest)

    def read_text(self, f: Entry) -> str:
        buf = io.BytesIO()
        from googleapiclient.http import MediaIoBaseDownload
        dl = MediaIoBaseDownload(buf, self.svc.files().get_media(fileId=f.ref, supportsAllDrives=True))
        done = False
        while not done:
            _, done = dl.next_chunk(num_retries=3)
        return buf.getvalue().decode("utf-8-sig", "replace")

    def materialize(self, ref: str, name: str) -> Path:
        dest = self.cache / f"{ref}_{name}"
        if not dest.exists() or dest.stat().st_size == 0:
            self._download(ref, dest)
        return dest

    def cleanup(self, ref: str) -> None:
        for p in self.cache.glob(f"{ref}_*"):
            p.unlink(missing_ok=True)
