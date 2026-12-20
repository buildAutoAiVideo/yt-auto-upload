"""ytauto CLI: chạy `ytauto --help`."""
from __future__ import annotations
import time
from datetime import datetime
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo
import typer
from rich.console import Console
from rich.table import Table

from .config import load_config
from .store import Store

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Tự động upload video YouTube (Studio/API)")
con = Console()
STATE: dict = {}

@app.callback()
def main(base: Path = typer.Option(Path("."), "--base", "-b", help="Thư mục dự án (chứa config/)")):
    STATE["base"] = base

def ctx():
    cfg = load_config(STATE["base"])
    return cfg, Store(cfg.path(cfg.settings.db_path))

def _channels(cfg, name: Optional[str]):
    return [cfg.channel(name)] if name else [c for c in cfg.channels.values() if c.enabled]

# ---------------------------------------------------------------- cấu hình
@app.command()
def channels():
    """Liệt kê kênh đã cấu hình."""
    cfg, st = ctx()
    t = Table("Kênh", "Tên {channel}", "Uploader", "Nguồn", "Mẫu tiêu đề", "Tập tiếp", "Lịch", "Max/ngày")
    for c in cfg.channels.values():
        src = c.source.root if c.source.type == "local" else f"gdrive:{c.source.folder}"
        t.add_row(c.name + ("" if c.enabled else " (tắt)"), c.channel_name, c.uploader, str(src), c.title_template,
                  str(st.peek_episode(c.name, c.next_episode)), ",".join(c.schedule.slots), str(c.daily_limit))
    con.print(t)

@app.command()
def preview(channel: str, limit: int = typer.Option(3, "--limit", "-n")):
    """Xem trước ánh xạ file + tiêu đề cuối cùng của N thư mục đầu (không ghi DB)."""
    from .scanner import preview as pv
    cfg, _ = ctx()
    ch = cfg.channel(channel)
    if ch.layout == "batch":
        tz = ZoneInfo(cfg.settings.timezone)
        for b in pv(cfg, ch, limit):
            con.print(f"[bold]📦 {b.name}[/] ({b.folder.name}) · {len(b.items)} video")
            for e in b.errors: con.print(f"   [red]❌ {e}[/]")
            for it in b.items:
                ok = "[green]✔[/]" if not it.errors else "[red]✘[/]"
                when = it.publish_at.astimezone(tz).strftime("%d/%m %H:%M") if it.publish_at else "—"
                con.print(f"   {ok} {it.file} · {it.title} · {when} · thumb={it.thumb.name if it.thumb else '—'}")
                for e in it.errors: con.print(f"       [red]{e}[/]")
                for w in it.warnings: con.print(f"       [yellow]{w}[/]")
        return
    for c, title in pv(cfg, ch, limit):
        con.print(f"[bold]📁 {c.folder.name}[/]")
        con.print(f"   video : {c.video.name if c.video else '[red]❌ không thấy[/]'}")
        con.print(f"   thumb : {c.thumb.name if c.thumb else '[yellow]— không có[/]'}")
        con.print(f"   tiêu đề gốc ({c.title_source}): {c.title}")
        con.print(f"   [green]→ {title}[/] ({len(title)}/100)")
        con.print(f"   mô tả : {(c.description[:70] + '…') if c.description else '(trống)'}")
        con.print(f"   meta  : {', '.join(c.meta) or '(không có)'}")

@app.command("set-episode")
def set_episode(channel: str, n: int):
    """Đặt số tập tiếp theo cho kênh."""
    cfg, st = ctx(); cfg.channel(channel); st.set_episode(channel, n)
    con.print(f"{channel}: tập tiếp theo = {n}")

# ---------------------------------------------------------------- đăng nhập
@app.command()
def login():
    """Mở trình duyệt (profile riêng) để đăng nhập YouTube lần đầu, cho uploader=studio."""
    from .uploaders.studio import StudioUploader
    cfg, _ = ctx()
    if cfg.settings.browser.mode == "cdp":
        con.print("Chế độ cdp dùng trình duyệt đang mở, chỉ cần đăng nhập trên trình duyệt đó."); return
    StudioUploader(cfg).login()

@app.command()
def auth(channel: str = typer.Argument(..., help="Tên kênh (uploader=api), hoặc _drive cho nguồn Drive")):
    """Đăng nhập OAuth Google, lưu token vào secrets/tokens/<tên>.json."""
    from .google_auth import get_credentials
    from .youtube_api import SCOPES as YT
    from .sources.gdrive import SCOPES as DRV
    cfg, _ = ctx()
    if channel == "_drive":
        get_credentials(cfg, "_drive", DRV)
    else:
        cfg.channel(channel)
        con.print("[yellow]Khi Google hỏi, chọn ĐÚNG kênh YouTube (Brand Account) cần đăng.[/]")
        creds = get_credentials(cfg, channel, YT)
        from googleapiclient.discovery import build
        me = build("youtube", "v3", credentials=creds, cache_discovery=False).channels().list(part="snippet", mine=True).execute()
        for it in me.get("items", []):
            con.print(f"✔ Đã liên kết kênh: [bold]{it['snippet']['title']}[/] ({it['id']})")
    con.print("[green]Đã lưu token[/]")

# ---------------------------------------------------------------- hàng đợi
@app.command()
def scan(channel: Optional[str] = typer.Argument(None, help="Bỏ trống = tất cả kênh")):
    """Quét nguồn, thêm video mới vào hàng đợi."""
    from .scanner import scan_channel
    cfg, st = ctx()
    for ch in _channels(cfg, channel):
        con.print(f"[bold]🔍 {ch.name}[/]")
        try:
            r = scan_channel(cfg, st, ch, log=con.print)
            con.print(f"   +{r.added} mới · [red]{r.invalid} không hợp lệ[/] · {r.skipped_existing} đã có · {r.no_video} thư mục không có video · "
                      f"tập tiếp theo {st.peek_episode(ch.name, ch.next_episode)}")
        except Exception as e:
            con.print(f"   [red]Lỗi: {e}[/]")

@app.command("list")
def list_jobs(status: Optional[str] = typer.Option(None, "--status", "-s"),
              channel: Optional[str] = typer.Option(None, "--channel", "-c"),
              limit: int = typer.Option(50, "--limit", "-n")):
    """Xem hàng đợi."""
    cfg, st = ctx()
    tz = ZoneInfo(cfg.settings.timezone)
    color = {"PENDING": "yellow", "DOWNLOADING": "cyan", "UPLOADING": "cyan", "UPLOAD_UNKNOWN": "magenta",
             "UPLOADED": "blue", "SCHEDULED": "green", "PUBLISHED": "bold green", "FAILED": "red",
             "VALIDATION_FAILED": "red", "SKIPPED": "dim"}
    t = Table("#", "Kênh", "Tập", "Tiêu đề", "Đăng lúc", "Trạng thái", "Video/Lỗi")
    for j in st.list(status.upper() if status else None, channel, limit):
        t.add_row(str(j.id), j.channel, str(j.episode or ""), j.title,
                  j.publish_dt.astimezone(tz).strftime("%d/%m %H:%M"),
                  f"[{color.get(j.status, '')}]{j.status}[/]" + (f" ({j.retries})" if j.retries else ""),
                  (f"youtu.be/{j.video_id}" if j.video_id else (j.error or ""))[:60])
    con.print(t)

@app.command("edit")
def edit_job(job_id: int,
             title: Optional[str] = typer.Option(None, "--title", "-t"),
             publish: Optional[str] = typer.Option(None, "--publish", "-p", help="'2026-12-25 19:00' (giờ VN)"),
             skip: bool = typer.Option(False, "--skip", help="Bỏ qua job này")):
    """Sửa tiêu đề / giờ đăng / bỏ qua 1 job."""
    cfg, st = ctx()
    j = st.get(job_id) or (_ for _ in ()).throw(typer.BadParameter("Không có job"))
    f = {}
    if title: f["title"] = title[:100]
    if publish:
        dt = datetime.fromisoformat(publish).replace(tzinfo=ZoneInfo(cfg.settings.timezone))
        f["publish_at"] = dt.astimezone(ZoneInfo("UTC")).isoformat()
    if skip: f["status"] = "SKIPPED"
    if f: st.update(job_id, **f)
    con.print(f"#{job_id} đã cập nhật: {', '.join(f) or 'không có thay đổi'}")

@app.command()
def retry(job_id: Optional[int] = typer.Argument(None), all_failed: bool = typer.Option(False, "--all-failed")):
    """Đưa job FAILED về PENDING."""
    _, st = ctx()
    ids = [j.id for j in st.list("FAILED", limit=10000)] if all_failed else [job_id]
    for i in ids:
        if not i: continue
        j = st.get(i)
        # đã có videoId → không upload lại, chỉ verify lại
        st.update(i, status="UPLOADED" if j.video_id else "PENDING", retries=0, error=None)
        st.add_history(i, "RETRY", "INFO", "UPLOADED (verify lại)" if j.video_id else "PENDING")
    con.print(f"Đã đặt lại {len([i for i in ids if i])} job")

@app.command()
def run(channel: Optional[str] = typer.Option(None, "--channel", "-c"),
        max_jobs: Optional[int] = typer.Option(None, "--max", "-m")):
    """Upload các job đang chờ."""
    from .runner import Runner
    cfg, st = ctx()
    n = Runner(cfg, st, echo=con.print).run(max_jobs, channel)
    con.print(f"[bold]Xong {n} video[/]")

@app.command()
def sync(skip_reconcile: bool = typer.Option(False, "--no-reconcile")):
    """Đối soát UPLOAD_UNKNOWN + xác minh lịch (UPLOADED→SCHEDULED, SCHEDULED→PUBLISHED)."""
    from .sync import Syncer
    cfg, st = ctx()
    sy = Syncer(cfg, st, log=con.print)
    if not skip_reconcile:
        con.print(f"reconcile: {sy.reconcile() or 'không có job UPLOAD_UNKNOWN'}")
    con.print(f"verify   : {sy.verify() or 'không có thay đổi'}")

@app.command()
def resolve(job_id: int,
            video_id: Optional[str] = typer.Option(None, "--video-id", help="Video đã có trên kênh (ID 11 ký tự)"),
            not_uploaded: bool = typer.Option(False, "--not-uploaded", help="Chắc chắn chưa có trên kênh → PENDING")):
    """Xử lý tay job UPLOAD_UNKNOWN (kênh studio chưa có token API)."""
    _, st = ctx()
    j = st.get(job_id)
    if not j: raise typer.BadParameter("Không có job")
    if video_id:
        st.update(job_id, status="UPLOADED", video_id=video_id, error=None)
        st.add_history(job_id, "RECONCILE", "SUCCESS", f"Xác nhận tay videoId={video_id}")
    elif not_uploaded:
        st.update(job_id, status="PENDING", video_id=None, resumable_uri=None, error=None)
        st.add_history(job_id, "RECONCILE", "SUCCESS", "Xác nhận tay: chưa upload → PENDING")
    else:
        raise typer.BadParameter("Dùng --video-id hoặc --not-uploaded")
    con.print(f"#{job_id} → {st.get(job_id).status}")

@app.command()
def diag(job_id: int):
    """Chẩn đoán trực tiếp với YouTube: token thuộc kênh nào, xác minh SĐT, video còn không, lý do bị từ chối."""
    from . import youtube_api
    cfg, st = ctx()
    j = st.get(job_id)
    if not j: raise typer.BadParameter("Không có job")
    svc = youtube_api.service(cfg, j.channel)
    if svc is None:
        con.print(f"[red]Kênh '{j.channel}' chưa có token API: ytauto auth {j.channel}[/]"); return
    icon = {"ok": "[green]✔[/]", "warn": "[yellow]⚠[/]", "error": "[red]✘[/]", "info": "•"}
    for lv, k, v in youtube_api.diagnose(svc, j.video_id):
        con.print(f"{icon[lv]} [bold]{k}[/]: {v}")

@app.command()
def history(job_id: int):
    """Lịch sử xử lý 1 job."""
    cfg, st = ctx()
    j = st.get(job_id)
    if not j: raise typer.BadParameter("Không có job")
    tz = ZoneInfo(cfg.settings.timezone)
    con.print(f"[bold]#{j.id} {j.title}[/] · {j.status} · {('youtu.be/' + j.video_id) if j.video_id else ''}")
    t = Table("Thời điểm", "Bước", "Kết quả", "Chi tiết")
    for h in st.history(job_id):
        t.add_row(datetime.fromisoformat(h["at"]).astimezone(tz).strftime("%d/%m %H:%M:%S"), h["action"], h["status"], h["message"] or "")
    con.print(t)

@app.command()
def backup(keep: int = typer.Option(14, help="Giữ N bản gần nhất")):
    """Sao lưu DB SQLite an toàn khi đang chạy (sqlite backup API) → data/backups/."""
    import sqlite3
    cfg, st = ctx()
    d = cfg.path(cfg.settings.db_path).parent / "backups"; d.mkdir(parents=True, exist_ok=True)
    out = d / f"ytauto-{datetime.now():%Y%m%d-%H%M%S}.db"
    with sqlite3.connect(out) as dst:
        st.conn.backup(dst)
    olds = sorted(d.glob("ytauto-*.db"))[:-keep]
    for f in olds: f.unlink()
    con.print(f"Đã sao lưu: {out} (xóa {len(olds)} bản cũ)")

@app.command()
def statuses():
    """Giải thích các trạng thái job."""
    from .store import STATUSES
    for k, v in STATUSES.items():
        con.print(f"[bold]{k:<18}[/] {v}")

@app.command()
def quota():
    """Quota YouTube API đã dùng hôm nay (ngày Pacific)."""
    cfg, st = ctx()
    used, cap = st.quota_used(), cfg.settings.google.daily_quota
    con.print(f"Đã dùng {used}/{cap} unit ({st.pt_today()} PT) · còn ~{(cap - used) // 1650} video")

@app.command()
def daemon():
    """Chạy nền: quét + upload theo chu kỳ trong settings.run."""
    from .runner import Runner
    from .scanner import scan_channel
    cfg, st = ctx()
    rc = cfg.settings.run
    next_scan = next_run = 0.0
    con.print(f"[bold]ytauto daemon[/]: quét mỗi {rc.scan_every_min}', upload mỗi {rc.run_every_min}'. Ctrl+C để dừng.")
    while True:
        try:
            cfg = load_config(STATE["base"])          # đọc lại config mỗi vòng
            now = time.time()
            if now >= next_scan:
                for ch in _channels(cfg, None):
                    try:
                        r = scan_channel(cfg, st, ch, log=con.print)
                        if r.added: con.print(f"🔍 {ch.name}: +{r.added}")
                    except Exception as e:
                        con.print(f"[red]scan {ch.name}: {e}[/]")
                next_scan = now + rc.scan_every_min * 60
            if now >= next_run:
                Runner(cfg, st, echo=con.print).run()
                if datetime.now().hour == 3 and not (cfg.path(cfg.settings.db_path).parent / "backups" / f"ytauto-{datetime.now():%Y%m%d}-03").exists():
                    try: backup(keep=14)
                    except Exception as e: con.print(f"[red]backup: {e}[/]")
                try:
                    from .sync import Syncer
                    Syncer(cfg, st, log=con.print).verify()   # cập nhật SCHEDULED → PUBLISHED
                except Exception as e:
                    con.print(f"[red]verify: {e}[/]")
                next_run = time.time() + rc.run_every_min * 60
            time.sleep(30)
        except KeyboardInterrupt:
            con.print("Dừng."); break
        except Exception as e:
            con.print(f"[red]Lỗi vòng lặp: {e}[/]"); time.sleep(60)

@app.command()
def ui(host: str = typer.Option("127.0.0.1", help="0.0.0.0 để truy cập từ máy khác trong LAN (không có đăng nhập!)"),
       port: int = typer.Option(8080), no_browser: bool = typer.Option(False, "--no-browser")):
    """Mở giao diện web (NiceGUI) tại http://localhost:8080."""
    from .ui.app import run as run_ui
    run_ui(STATE["base"], host, port, not no_browser)

@app.command("install-browser")
def install_browser(name: str = typer.Argument("chromium")):
    """Tải trình duyệt cho Playwright (không cần nếu browser.channel=chrome/msedge hoặc dùng Cốc Cốc)."""
    import sys
    from playwright.__main__ import main as pw_main
    sys.argv = ["playwright", "install", name]
    pw_main()

@app.command()
def version():
    """In phiên bản."""
    from . import __version__
    con.print(f"ytauto {__version__}")

@app.command()
def init():
    """Tạo cấu trúc thư mục + file cấu hình mẫu (không ghi đè)."""
    base = STATE["base"]
    import shutil, sys
    for d in ("config/channels", "data", "logs", "cache", "secrets/tokens"):
        (base / d).mkdir(parents=True, exist_ok=True)
    # bản exe: copy config mẫu đóng kèm ra thư mục làm việc nếu chưa có
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "config"
    if bundled.exists():
        for f in bundled.rglob("*"):
            dst = base / "config" / f.relative_to(bundled)
            if f.is_file() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(f, dst)
    con.print("Đã tạo thư mục. Sửa config/settings.yaml và config/channels/*.yaml")

if __name__ == "__main__":
    app()
