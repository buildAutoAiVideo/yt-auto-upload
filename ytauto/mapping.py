"""Ánh xạ file trong 1 thư mục video theo luật 'thu_muc_con/mau1|mau2'."""
from __future__ import annotations
import fnmatch, json
from dataclasses import dataclass, field
from typing import Any, Optional
from .sources.base import Entry, SourceAdapter
from .config import MappingCfg

@dataclass
class Collected:
    folder: Entry
    video: Optional[Entry]
    thumb: Optional[Entry]
    title: str
    title_source: str
    description: str
    meta: dict[str, Any] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)

def _match(name: str, pattern: str) -> bool:
    return any(fnmatch.fnmatch(name.lower(), p.strip().lower()) for p in pattern.split("|") if p.strip())

def resolve(src: SourceAdapter, root: Entry, rule: str | None) -> Optional[Entry]:
    if not rule:
        return None
    *dirs, pat = rule.replace("\\", "/").split("/")
    cur = root
    for d in dirs:
        nxt = next((e for e in src.list(cur) if e.is_dir and e.name.lower() == d.lower()), None)
        if nxt is None:
            return None
        cur = nxt
    hits = [e for e in src.list(cur) if not e.is_dir and _match(e.name, pat)]
    if not hits:
        return None
    # nhiều file khớp: lấy file sửa gần nhất, rồi file lớn nhất (bản render cuối)
    hits.sort(key=lambda e: (e.modified or 0, e.size or 0), reverse=True)
    return hits[0]

def _first_line(s: str) -> str:
    return next((l.strip() for l in s.lstrip("\ufeff").splitlines() if l.strip()), "")

def collect(src: SourceAdapter, folder: Entry, m: MappingCfg) -> Collected:
    video, thumb = resolve(src, folder, m.video), resolve(src, folder, m.thumb)
    title_f, desc_f, meta_f = resolve(src, folder, m.title), resolve(src, folder, m.desc), resolve(src, folder, m.meta)
    meta: dict[str, Any] = {}
    if meta_f:
        try:
            meta = json.loads(src.read_text(meta_f).lstrip("\ufeff"))
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
    file_title = _first_line(src.read_text(title_f)) if title_f else ""
    if file_title:
        title, ts = file_title, title_f.name
    elif meta.get("title"):
        title, ts = str(meta["title"]), "project.json"
    else:
        title, ts = folder.name, "tên thư mục"
    desc = src.read_text(desc_f).lstrip("\ufeff").strip() if desc_f else str(meta.get("description", ""))
    missing = [n for n, v in (("video", video), ("thumbnail", thumb), ("tiêu đề", title_f)) if not v]
    return Collected(folder, video, thumb, title, ts, desc, meta, missing)
