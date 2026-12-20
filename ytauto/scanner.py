"""Quét nguồn → job. Hai layout:
- folder: [kênh]/[mỗi video 1 thư mục]/... (mapping.py)
- batch : [kênh]/[Batch_xxx]/metadata.json (batch.py) có validate; lỗi → VALIDATION_FAILED"""
from __future__ import annotations
import json, re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from .batch import read_batch
from .config import Config, ChannelCfg
from .mapping import Collected, collect
from .scheduler import parse_publish_at, slot_iter
from .sources import make_source
from .store import Store
from .title import build_description, build_title

UTC = ZoneInfo("UTC")

@dataclass
class ScanResult:
    added: int = 0
    invalid: int = 0
    skipped_existing: int = 0
    no_video: int = 0
    warnings: list[str] = field(default_factory=list)

def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]

def _uses_n(tpl: str) -> bool:
    return re.search(r"\{n(?::\d+)?\}", tpl) is not None

def make_ctx(ch: ChannelCfg, *, title, folder, description, meta, n, tz) -> dict:
    return {"channel": ch.channel_name, "title": title, "part": ch.part_label, "n": n, "folder": folder,
            "description": description, "meta": meta, "date": datetime.now(ZoneInfo(tz)).strftime("%d/%m/%Y")}

# ------------------------------------------------------------------ preview
def preview(cfg: Config, ch: ChannelCfg, limit: int = 3):
    """layout=folder: list[(Collected, title)] | layout=batch: list[BatchResult]"""
    src = make_source(cfg, ch)
    folders = sorted((e for e in src.list(src.root()) if e.is_dir), key=lambda e: _natural(e.name))[:limit]
    if ch.layout == "batch":
        return [b for f in folders if (b := read_batch(src, f, ch, cfg.settings.run.min_lead_minutes))]
    store = Store(cfg.path(cfg.settings.db_path))
    n0 = store.peek_episode(ch.name, ch.next_episode)
    out = []
    for i, f in enumerate(folders):
        c = collect(src, f, ch.mapping)
        ctx = make_ctx(ch, title=c.title, folder=f.name, description=c.description, meta=c.meta,
                       n=c.meta.get("episode", n0 + i), tz=cfg.settings.timezone)
        out.append((c, build_title(ch.title_template, ctx)))
    return out

# ------------------------------------------------------------------ ứng viên (dùng cho UI chọn video)
@dataclass
class Candidate:
    order: int
    key: str
    folder: str
    batch: str | None
    video: object | None
    thumb: object | None
    raw_title: str
    description: str
    meta: dict
    publish_at: datetime | None = None          # từ project.json / metadata.json (nếu có)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    queued: object | None = None                 # Job nếu đã có trong hàng đợi
    title_source: str = ""

    @property
    def selectable(self) -> bool:
        return self.video is not None and not self.errors and self.queued is None

def collect_candidates(cfg: Config, store: Store, ch: ChannelCfg, progress=None) -> list[Candidate]:
    """Quét nguồn nhưng KHÔNG ghi DB: trả về danh sách video để người dùng chọn.
    Đọc song song nhiều thư mục; video đã trong hàng đợi thì không đọc lại file tiêu đề/mô tả."""
    tz, lead = cfg.settings.timezone, cfg.settings.run.min_lead_minutes
    src = make_source(cfg, ch)
    folders = sorted((e for e in src.list(src.root()) if e.is_dir), key=lambda e: _natural(e.name))
    out: list[Candidate] = []
    if ch.layout == "batch":
        for f in folders:
            b = read_batch(src, f, ch, lead)
            if b is None:
                continue
            if b.errors:
                out.append(Candidate(len(out), f"batch-error:{f.name}", b.name, b.name, None, None, b.name, "", {},
                                     errors=b.errors)); continue
            for it in b.items:
                key = src.key_for(it.video, f) if it.video and not it.errors else f"invalid:{b.name}/{it.file}"
                out.append(Candidate(len(out), key, it.file, b.name, it.video, it.thumb, it.title, it.description,
                                     it.meta, it.publish_at, list(it.errors), list(it.warnings),
                                     store.by_key(key) if it.video else None, "metadata.json"))
    else:
        from concurrent.futures import ThreadPoolExecutor
        from .mapping import resolve
        done = [0]

        def one(f):
            try:
                video = resolve(src, f, ch.mapping.video)
                if video:
                    key = src.key_for(video, f)
                    job = store_q.get(key)
                    if job:                                       # đã trong hàng đợi → không đọc thêm gì
                        return Candidate(0, key, f.name, None, video, None, job.raw_title, "", {}, queued=job)
                c = collect(src, f, ch.mapping)
                if not c.video:
                    return Candidate(0, f"novideo:{f.name}", f.name, None, None, c.thumb, c.title, c.description,
                                     c.meta, errors=[f"Không thấy video theo luật '{ch.mapping.video}'"],
                                     title_source=c.title_source)
                pub = None
                if c.meta.get("publishAt"):
                    try: pub = parse_publish_at(c.meta["publishAt"], tz)
                    except Exception: pass
                warns = [f"thiếu {m}" for m in c.missing]
                if c.thumb and c.thumb.size > 2 * 1024 * 1024:
                    warns.append("thumbnail > 2MB, YouTube sẽ từ chối")
                return Candidate(0, src.key_for(c.video, f), f.name, None, c.video, c.thumb, c.title, c.description,
                                 c.meta, pub, [], warns, None, c.title_source)
            except Exception as e:
                return Candidate(0, f"error:{f.name}", f.name, None, None, None, f.name, "", {}, errors=[f"Lỗi đọc: {e}"])
            finally:
                done[0] += 1
                if progress: progress(done[0], len(folders))

        # tra cứu hàng đợi trước (1 truy vấn) để luồng con không đụng SQLite
        store_q = {j.source_key: j for j in store.list(channel=ch.name, limit=100000)}
        workers = 8
        with ThreadPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(one, folders))                     # giữ nguyên thứ tự thư mục
        for i, c in enumerate(res):
            c.order = i
        out.extend(res)
    return out

def render_title(ch: ChannelCfg, c: Candidate, n, tz: str) -> str:
    return build_title(ch.title_template, make_ctx(ch, title=c.raw_title, folder=c.batch or c.folder,
                                                   description=c.description, meta=c.meta, n=n, tz=tz))

def enqueue(cfg: Config, store: Store, ch: ChannelCfg, picks: list[tuple]) -> list[int]:
    """Đưa các video ĐƯỢC CHỌN vào hàng đợi với giờ đăng do người dùng đặt. Số tập cấp theo thứ tự thư mục."""
    tz = cfg.settings.timezone
    ids = []
    with store.tx():
        for pick in sorted(picks, key=lambda x: x[0].order):
            c, pub = pick[0], pick[1]
            if not c.selectable or store.has_key(c.key):
                continue
            meta = dict(c.meta)
            if len(pick) > 2 and pick[2] is not None:          # tick "Có dùng AI" ở UI
                meta["contains_synthetic_media"] = bool(pick[2])
            n = _episode(store, ch, c.meta)
            ctx = make_ctx(ch, title=c.raw_title, folder=c.batch or c.folder, description=c.description, meta=c.meta, n=n, tz=tz)
            jid = store.insert_job(
                channel=ch.name, source_key=c.key, folder=c.batch or c.folder, batch=c.batch,
                video_ref=c.video.ref, video_name=c.video.name,
                thumb_ref=c.thumb.ref if c.thumb else None, thumb_name=c.thumb.name if c.thumb else None,
                raw_title=c.raw_title, title=build_title(ch.title_template, ctx),
                description=build_description(ch.description_template, ctx), episode=n,
                publish_at=pub.astimezone(UTC).isoformat(), meta_json=json.dumps(meta, ensure_ascii=False))
            store.add_history(jid, "SCAN", "SUCCESS", f"Chọn tay · đăng {pub.isoformat()}"
                              + (" · có dùng AI" if meta.get("contains_synthetic_media") else ""))
            ids.append(jid)
    return ids

# ------------------------------------------------------------------ scan
def scan_channel(cfg: Config, store: Store, ch: ChannelCfg, log=print) -> ScanResult:
    src = make_source(cfg, ch)
    folders = sorted((e for e in src.list(src.root()) if e.is_dir), key=lambda e: _natural(e.name))
    res = ScanResult()
    with store.tx():
        slots = slot_iter(ch.schedule, cfg.settings.timezone, store.taken_slots(ch.name), cfg.settings.run.min_lead_minutes)
        if ch.layout == "batch":
            _scan_batches(cfg, store, ch, src, folders, slots, res)
        else:
            _scan_folders(cfg, store, ch, src, folders, slots, res)
    for w in res.warnings:
        log(f"  ⚠ {w}")
    return res

def _episode(store, ch, meta):
    if str(meta.get("episode", "")).isdigit():
        return int(meta["episode"])
    return store.next_episode(ch.name, ch.next_episode) if _uses_n(ch.title_template) else None

def _scan_folders(cfg, store, ch, src, folders, slots, res):
    tz = cfg.settings.timezone
    for f in folders:
        c = collect(src, f, ch.mapping)
        if not c.video:
            res.no_video += 1; continue
        key = src.key_for(c.video, f)
        if store.has_key(key):
            res.skipped_existing += 1; continue
        if c.missing:
            res.warnings.append(f"{f.name}: thiếu {', '.join(c.missing)}")
        if c.thumb and c.thumb.size > 2 * 1024 * 1024:
            res.warnings.append(f"{f.name}: thumbnail > 2MB, YouTube sẽ từ chối")
        n = _episode(store, ch, c.meta)
        ctx = make_ctx(ch, title=c.title, folder=f.name, description=c.description, meta=c.meta, n=n, tz=tz)
        pub = parse_publish_at(c.meta["publishAt"], tz) if c.meta.get("publishAt") else next(slots)
        jid = store.insert_job(
            channel=ch.name, source_key=key, folder=f.name,
            video_ref=c.video.ref, video_name=c.video.name,
            thumb_ref=c.thumb.ref if c.thumb else None, thumb_name=c.thumb.name if c.thumb else None,
            raw_title=c.title, title=build_title(ch.title_template, ctx),
            description=build_description(ch.description_template, ctx),
            episode=n, publish_at=pub.astimezone(UTC).isoformat(), meta_json=json.dumps(c.meta, ensure_ascii=False))
        store.add_history(jid, "SCAN", "SUCCESS", f"{c.video.name} · tiêu đề từ {c.title_source}")
        res.added += 1

def _scan_batches(cfg, store, ch, src, folders, slots, res):
    tz, lead = cfg.settings.timezone, cfg.settings.run.min_lead_minutes
    for f in folders:
        b = read_batch(src, f, ch, lead)
        if b is None:
            res.warnings.append(f"{f.name}: không có {ch.batch.metadata_file}, bỏ qua"); continue
        store.purge_invalid(ch.name, b.name)                         # validate lại từ đầu
        if b.errors:
            res.invalid += 1
            res.warnings.append(f"[{b.name}] {'; '.join(b.errors)}"); continue
        for idx, it in enumerate(b.items, 1):
            if it.video is not None and not it.errors:
                key = src.key_for(it.video, f)
                if store.has_key(key):
                    res.skipped_existing += 1; continue
            else:
                key = f"invalid:{ch.name}:{b.name}#{idx}/{it.file}"
            for w in it.warnings:
                res.warnings.append(f"[{b.name}/{it.file}] {w}")
            n = _episode(store, ch, it.meta) if not it.errors else None
            ctx = make_ctx(ch, title=it.title, folder=b.name, description=it.description, meta=it.meta, n=n, tz=tz)
            pub = it.publish_at or (next(slots) if not it.errors else datetime.now(UTC))
            jid = store.insert_job(
                channel=ch.name, source_key=key, folder=b.name, batch=b.name,
                video_ref=it.video.ref if it.video else "", video_name=it.video.name if it.video else it.file,
                thumb_ref=it.thumb.ref if it.thumb else None, thumb_name=it.thumb.name if it.thumb else None,
                raw_title=it.title, title=build_title(ch.title_template, ctx) if it.title else it.file,
                description=build_description(ch.description_template, ctx),
                episode=n, publish_at=pub.astimezone(UTC).isoformat(),
                meta_json=json.dumps(it.meta, ensure_ascii=False),
                **({"status": "VALIDATION_FAILED", "error": "; ".join(it.errors)[:500]} if it.errors else {}))
            if it.errors:
                store.add_history(jid, "VALIDATE", "FAILED", "; ".join(it.errors))
                res.invalid += 1
                res.warnings.append(f"[{b.name}/{it.file}] ❌ {'; '.join(it.errors)}")
            else:
                store.add_history(jid, "VALIDATE", "SUCCESS", f"batch {b.name}")
                res.added += 1
