"""ytauto Web UI (NiceGUI). Chạy: ytauto ui  → http://localhost:8080"""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import yaml
from nicegui import app, ui

from ..config import ChannelCfg
from ..store import STATUSES
from ..title import build_title
from . import theme
from .controller import Controller
from ..progress import TRACKER, fmt_secs

CHECKS: dict[int, object] = {}       # job_id → preflight.Report gần nhất
LV_ICON = {"ok": ("check_circle", "text-green-6"), "warn": ("warning", "text-amber-8"), "error": ("cancel", "text-red-6")}

def run_checks(job_ids: list[int]) -> str:
    """Chạy kiểm tra cho nhiều job (luồng nền), mỗi kênh mở nguồn 1 lần."""
    from ..preflight import check_job
    from ..sources import make_source
    cfg, st = CTL.cfg(), CTL.store()
    srcs, n_err, n_warn = {}, 0, 0
    for jid in job_ids:
        j = st.get(jid)
        if not j:
            continue
        ch = cfg.channels.get(j.channel)
        try:
            if ch and ch.name not in srcs:
                srcs[ch.name] = make_source(cfg, ch)
            rep = check_job(cfg, j, srcs.get(ch.name) if ch else None, with_thumb_bytes=False)
        except Exception as e:
            from ..preflight import Report
            rep = Report(jid); rep.add("Nguồn", "error", str(e))
        CHECKS[jid] = rep
        n_err += rep.level == "error"; n_warn += rep.level == "warn"
        if rep.errors:
            CTL.log(f"🔎 #{jid} lỗi: " + " | ".join(rep.errors))
    CTL.version += 1
    return f"{len(job_ids)} job · {n_err} lỗi · {n_warn} cảnh báo"

CTL: Controller  # gán trong run()
NAV = [("dashboard", "Tổng quan", "/"), ("queue_music", "Hàng đợi", "/queue"), ("tv", "Kênh", "/channels"),
       ("playlist_add_check", "Quét nguồn", "/scan"), ("terminal", "Nhật ký", "/logs")]

# ------------------------------------------------------------------ helpers
def tz():
    return ZoneInfo(CTL.cfg().settings.timezone)

def fmt_dt(iso: str | None, f="%d/%m %H:%M") -> str:
    if not iso:
        return ""
    return datetime.fromisoformat(iso).astimezone(tz()).strftime(f)

def status_badge(st: str):
    return ui.badge(theme.STATUS_LABEL.get(st, st), color=theme.STATUS_COLOR.get(st, "grey")).props("rounded")

def card(**kw):
    return ui.card(**kw).classes("card w-full")

def run_task(name, fn):
    if not CTL.start(name, fn):
        ui.notify(f"Đang chạy: {CTL.task}. Đợi xong hoặc bấm Dừng.", type="warning")
    else:
        ui.notify(f"Bắt đầu: {name}", type="info")

# ------------------------------------------------------------------ layout
def frame(active: str):
    theme.apply()
    dark = ui.dark_mode(app.storage.user.get("dark", False))

    with ui.header(elevated=False).classes("app-header items-center px-4 py-2").style(
            "border-bottom:1px solid rgba(16,24,40,.08)").props("bordered") as hdr:
        ui.button(icon="menu", on_click=lambda: drawer.toggle()).props("flat round dense")
        with ui.row().classes("items-center gap-2"):
            ui.icon("smart_display", size="28px").classes("text-primary")
            ui.label("ytauto").classes("text-lg font-bold")
            ui.label("YouTube Auto Publisher").classes("muted text-sm max-sm:hidden")
        ui.space()
        task_chip = ui.chip("", icon="sync").props("color=primary text-color=white").classes("pulse")
        quota_lbl = ui.label().classes("muted text-sm max-md:hidden")
        auto = ui.switch("Tự động", value=CTL.auto, on_change=lambda e: CTL.set_auto(e.value)).props("color=primary")
        ui.button("Chọn video", icon="playlist_add_check", on_click=lambda: ui.navigate.to("/scan")).props("flat no-caps")
        ui.button("Upload", icon="cloud_upload", on_click=lambda: run_task("Upload hàng đợi", CTL.do_run)).props("unelevated no-caps")
        ui.button("Sync", icon="verified", on_click=lambda: run_task("Đối soát & xác minh", CTL.do_sync)).props("flat no-caps")
        stop_btn = ui.button(icon="stop_circle", on_click=CTL.stop).props("flat round color=negative").tooltip("Dừng sau video hiện tại")

        def toggle_dark():
            app.storage.user["dark"] = not dark.value
            dark.set_value(app.storage.user["dark"])
        ui.button(icon="dark_mode", on_click=toggle_dark).props("flat round")

    with ui.left_drawer(value=True, bordered=True).props("width=230").classes("pt-4") as drawer:
        for icon, label, path in NAV:
            with ui.link(target=path).classes("no-underline text-inherit"):
                with ui.row().classes(f"nav-item items-center gap-3 px-3 py-2 {'active' if path == active else ''}"):
                    ui.icon(icon, size="20px"); ui.label(label)
        ui.separator().classes("my-4")
        ver = ui.label().classes("muted text-xs px-5")
        from .. import __version__
        ver.text = f"v{__version__} · {CTL.base}"

    def tick():
        task_chip.visible = CTL.busy
        stop_btn.visible = CTL.busy
        if CTL.busy:
            secs = int((datetime.now() - CTL.started_at).total_seconds()) if CTL.started_at else 0
            task_chip.text = f"{CTL.task} · {secs // 60}:{secs % 60:02d}"
        try:
            cfg, st = CTL.cfg(), CTL.store()
            quota_lbl.text = f"Quota API {st.quota_used():,}/{cfg.settings.google.daily_quota:,}"
        except Exception:
            quota_lbl.text = ""
        auto.value = CTL.auto
        if CTL.auto and CTL.next_auto:
            import time as _t
            left = CTL.next_auto - _t.time()
            auto.text = "Tự động · đang chạy" if CTL.busy else f"Tự động · lượt tới {fmt_secs(left) if left > 0 else 'ngay'}"
        else:
            auto.text = "Tự động"
    ui.timer(1.5, tick)
    tick()

def page_title(title: str, sub: str = ""):
    with ui.column().classes("gap-0 mb-2"):
        ui.label(title).classes("text-2xl font-bold")
        if sub:
            ui.label(sub).classes("muted")

# ================================================================== TỔNG QUAN
@ui.page("/")
def dashboard():
    frame("/")
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-5"):
        page_title("Tổng quan", "Tình trạng hàng đợi, lịch phát hành và hoạt động gần đây")
        live_card = card().classes("gap-2")
        stats_row = ui.row().classes("w-full gap-4 flex-nowrap max-md:flex-wrap")
        with ui.row().classes("w-full gap-5 flex-nowrap max-lg:flex-wrap items-stretch"):
            with card().classes("flex-[3] min-w-0"):
                ui.label("Lịch phát hành 14 ngày tới").classes("font-semibold")
                chart = ui.echart({}).classes("w-full h-72")
            with card().classes("flex-[2] min-w-0"):
                ui.label("Kênh hôm nay").classes("font-semibold")
                ch_box = ui.column().classes("w-full gap-3")
        with ui.row().classes("w-full gap-5 flex-nowrap max-lg:flex-wrap items-stretch"):
            with card().classes("flex-1 min-w-0"):
                ui.label("Sắp phát hành").classes("font-semibold")
                upcoming = ui.column().classes("w-full gap-1")
            with card().classes("flex-1 min-w-0"):
                ui.label("Hoạt động gần đây").classes("font-semibold")
                recent = ui.column().classes("w-full gap-1")

    def refresh():
        cfg, st = CTL.cfg(), CTL.store()
        jobs = st.list(limit=100000)
        cnt = {}
        for j in jobs:
            cnt[j.status] = cnt.get(j.status, 0) + 1
        stats_row.clear()
        with stats_row:
            for label, keys, icon, color in [
                ("Đang chờ", ["PENDING"], "schedule", "amber"),
                ("Đã lên lịch", ["SCHEDULED", "UPLOADED"], "event_available", "teal"),
                ("Đã phát hành", ["PUBLISHED"], "public", "green"),
                ("Cần xử lý", ["FAILED", "UPLOAD_UNKNOWN", "VALIDATION_FAILED"], "error_outline", "red")]:
                with card().classes("flex-1 min-w-[180px] cursor-pointer").on("click", lambda k=keys: ui.navigate.to(f"/queue?status={k[0]}")):
                    with ui.row().classes("items-center justify-between w-full"):
                        with ui.column().classes("gap-1"):
                            ui.label(label).classes("stat-label muted")
                            ui.label(str(sum(cnt.get(k, 0) for k in keys))).classes("stat-value")
                        ui.icon(icon, size="34px").classes(f"text-{color}-6")
        # biểu đồ 14 ngày
        z = tz(); today = datetime.now(z).date()
        days = [today + timedelta(days=i) for i in range(14)]
        series = {}
        for j in jobs:
            if j.status in ("SKIPPED", "VALIDATION_FAILED"):
                continue
            d = j.publish_dt.astimezone(z).date()
            if d in days:
                series.setdefault(j.channel, [0] * 14)[days.index(d)] += 1
        chart.options.clear()
        chart.options.update({
            "tooltip": {"trigger": "axis"}, "legend": {"bottom": 0},
            "grid": {"left": 30, "right": 10, "top": 20, "bottom": 40},
            "xAxis": {"type": "category", "data": [d.strftime("%d/%m") for d in days]},
            "yAxis": {"type": "value", "minInterval": 1},
            "series": [{"name": k, "type": "bar", "stack": "a", "data": v, "barMaxWidth": 26,
                        "itemStyle": {"borderRadius": [4, 4, 0, 0]}} for k, v in series.items()],
            "color": ["#6366F1", "#0EA5E9", "#A855F7", "#F59E0B", "#10B981", "#EF4444"]})
        chart.update()
        # kênh
        ch_box.clear()
        with ch_box:
            if not cfg.channels:
                ui.label("Chưa có kênh, vào mục Kênh để tạo.").classes("muted")
            for c in cfg.channels.values():
                done = st.uploaded_today(c.name, datetime.now(z).date().isoformat())
                with ui.row().classes("w-full items-center gap-3"):
                    ui.avatar(c.channel_name[:1].upper(), color="primary", text_color="white", size="36px")
                    with ui.column().classes("gap-0 flex-1"):
                        ui.label(c.channel_name).classes("font-medium")
                        ui.label(f"{c.uploader} · {c.layout} · {'bật' if c.enabled else 'tắt'}").classes("muted text-xs")
                    ui.label(f"{done}/{c.daily_limit}").classes("text-sm")
                ui.linear_progress(min(done / max(c.daily_limit, 1), 1), show_value=False, size="6px").props("rounded")
        # sắp phát hành
        now = datetime.now(timezone.utc)
        upcoming.clear()
        with upcoming:
            nxt = sorted([j for j in jobs if j.publish_dt > now and j.status not in ("SKIPPED", "VALIDATION_FAILED")],
                         key=lambda j: j.publish_at)[:8]
            if not nxt:
                ui.label("Không có video nào sắp phát hành").classes("muted")
            for j in nxt:
                with ui.row().classes("w-full items-center gap-3 py-1 no-wrap"):
                    ui.label(fmt_dt(j.publish_at, "%d/%m\n%H:%M")).classes("mono text-center w-12 whitespace-pre-line")
                    with ui.column().classes("gap-0 flex-1 min-w-0"):
                        ui.label(j.title).classes("truncate font-medium w-full")
                        ui.label(j.channel).classes("muted text-xs")
                    status_badge(j.status)
        # hoạt động
        recent.clear()
        rows = st.conn.execute("SELECT h.*, j.title FROM history h JOIN jobs j ON j.id=h.job_id ORDER BY h.id DESC LIMIT 10").fetchall()
        with recent:
            if not rows:
                ui.label("Chưa có hoạt động").classes("muted")
            for h in rows:
                ic = {"SUCCESS": ("check_circle", "text-green-6"), "FAILED": ("cancel", "text-red-6"),
                      "STARTED": ("play_circle", "text-blue-6")}.get(h["status"], ("info", "text-grey-6"))
                with ui.row().classes("w-full items-center gap-2 py-1 no-wrap"):
                    ui.icon(ic[0]).classes(ic[1])
                    with ui.column().classes("gap-0 flex-1 min-w-0"):
                        ui.label(f"{h['action']} · {h['title']}").classes("truncate text-sm w-full")
                        ui.label(h["message"] or "").classes("muted text-xs truncate w-full")
                    ui.label(fmt_dt(h["at"], "%H:%M")).classes("muted text-xs")

    def render_live():
        live_card.clear()
        st = CTL.store(); now = datetime.now(timezone.utc)
        pend = st.list("PENDING", limit=1000)
        late = [j for j in pend if j.publish_dt < now + timedelta(minutes=5)]
        with live_card:
            with ui.row().classes("w-full items-center gap-2"):
                ui.icon("cloud_upload").classes("text-primary")
                ui.label("Tiến trình upload").classes("font-semibold")
                ui.space()
                ui.label(f"Tác vụ: {CTL.task}" if CTL.busy else "Không có tác vụ đang chạy").classes("muted text-sm")
            if TRACKER.jobs:
                for pr in list(TRACKER.jobs.values()):
                    with ui.column().classes("w-full gap-1"):
                        with ui.row().classes("w-full items-center no-wrap gap-2"):
                            ui.label(f"#{pr.job_id}").classes("mono muted")
                            ui.label(pr.title).classes("truncate font-medium flex-1 min-w-0")
                            ui.label(f"đã chạy {fmt_secs(__import__('time').time() - pr.started)}").classes("muted text-xs")
                        if pr.pct is not None:
                            ui.linear_progress(pr.pct, show_value=False, size="10px").props("rounded")
                        else:
                            ui.linear_progress(show_value=False, size="10px").props("rounded indeterminate")
                        ui.label(pr.summary()).classes("text-sm")
            elif pend:
                msg = (f"Có {len(pend)} video đang chờ upload. "
                       + ("Chế độ Tự động đang bật, lượt tới sau "
                          + fmt_secs(max(0, (CTL.next_auto or 0) - __import__('time').time())) if CTL.auto and CTL.next_auto
                          else "Bấm **Upload** trên thanh trên cùng, hoặc bật **Tự động**."))
                ui.markdown(msg).classes("text-sm")
            else:
                ui.label("Không có video nào đang chờ upload.").classes("muted text-sm")
            if late:
                with ui.row().classes("w-full items-start gap-2 bg-amber-1 text-amber-10 rounded-lg p-2"):
                    ui.icon("warning").classes("text-amber-8")
                    ui.label(f"{len(late)} video đã quá giờ đăng mà chưa upload "
                             f"(#{', #'.join(str(j.id) for j in late[:5])}). Khi upload, tool sẽ dời sang cùng giờ ngày hôm sau. "
                             "Muốn giữ đúng ngày: mở job trong Hàng đợi và đặt giờ mới.").classes("text-sm")

    refresh(); render_live()
    last = {"v": CTL.version}
    def maybe():
        if CTL.version != last["v"]:
            last["v"] = CTL.version; refresh()
    ui.timer(3, maybe)
    ui.timer(1.5, render_live)

# ================================================================== HÀNG ĐỢI
COLUMNS = [
    {"name": "id", "label": "#", "field": "id", "sortable": True, "align": "left"},
    {"name": "channel", "label": "Kênh", "field": "channel", "sortable": True, "align": "left"},
    {"name": "episode", "label": "Tập", "field": "episode", "sortable": True},
    {"name": "title", "label": "Tiêu đề", "field": "title", "align": "left", "classes": "max-w-[420px] truncate",
     "headerClasses": "w-[40%]"},
    {"name": "publish", "label": "Phát hành", "field": "publish", "sortable": True, "align": "left"},
    {"name": "status", "label": "Trạng thái", "field": "status", "sortable": True, "align": "left"},
    {"name": "check", "label": "Kiểm tra", "field": "check", "align": "center"},
    {"name": "info", "label": "Video / Lỗi", "field": "info", "align": "left"},
]

@ui.page("/queue")
def queue(status: str = "", channel: str = ""):
    frame("/queue")
    state = {"status": status or None, "channel": channel or None, "q": ""}
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-4"):
        page_title("Hàng đợi", "Bấm vào một dòng để xem chi tiết, sửa tiêu đề/lịch, retry hoặc xem lịch sử")
        with card():
            with ui.row().classes("w-full items-center gap-3"):
                cfg = CTL.cfg()
                ui.select({None: "Tất cả trạng thái", **{k: theme.STATUS_LABEL[k] for k in STATUSES}}, value=state["status"],
                          label="Trạng thái", on_change=lambda e: (state.update(status=e.value), refresh())).classes("w-48").props("outlined dense")
                ui.select({None: "Tất cả kênh", **{k: k for k in cfg.channels}}, value=state["channel"], label="Kênh",
                          on_change=lambda e: (state.update(channel=e.value), refresh())).classes("w-48").props("outlined dense")
                ui.input(placeholder="Tìm tiêu đề…", on_change=lambda e: (state.update(q=e.value), refresh())) \
                    .props("outlined dense clearable").classes("flex-1").props('prepend-icon=search')
                ui.button("Retry đã chọn", icon="replay", on_click=lambda: bulk("retry")).props("flat no-caps")
                ui.button("Bỏ qua đã chọn", icon="block", on_click=lambda: bulk("skip")).props("flat no-caps color=grey-8")
                ui.button("Kiểm tra", icon="fact_check", on_click=lambda: check_rows()).props("unelevated no-caps") \
                    .tooltip("Kiểm tra video, thumbnail, tiêu đề, mô tả, giờ đăng, đăng nhập cho các dòng đã chọn (hoặc mọi job chờ/lỗi)")
            table = ui.table(columns=COLUMNS, rows=[], row_key="id", selection="multiple",
                             pagination={"rowsPerPage": 20, "sortBy": "publish"}).classes("w-full").props("flat")
            table.add_slot("body-cell-status", """
                <q-td :props="props"><q-badge rounded :color="props.row.color" :label="props.row.status_label"/></q-td>""")
            table.add_slot("body-cell-title", """
                <q-td :props="props"><div class="truncate" style="max-width:340px" :title="props.value">{{ props.value }}</div>
                <div class="muted text-xs">{{ props.row.folder }}</div></q-td>""")
            table.add_slot("body-cell-info", """
                <q-td :props="props"><div class="truncate" style="max-width:200px" :title="props.value">{{ props.value }}</div></q-td>""")
            table.add_slot("body-cell-check", """
                <q-td :props="props" class="text-center"><span style="font-size:16px">{{ props.value }}</span>
                <q-tooltip v-if="props.row.check_tip" max-width="480px">{{ props.row.check_tip }}</q-tooltip></q-td>""")
            table.on("rowClick", lambda e: job_dialog(e.args[1]["id"], refresh))

    def refresh():
        st = CTL.store()
        rows = []
        for j in st.list(state["status"], state["channel"], limit=5000):
            if state["q"] and state["q"].lower() not in j.title.lower():
                continue
            rows.append({"id": j.id, "channel": j.channel, "episode": j.episode or "", "title": j.title, "folder": j.folder,
                         "publish": fmt_dt(j.publish_at, "%Y-%m-%d %H:%M"), "status": j.status,
                         "status_label": theme.STATUS_LABEL.get(j.status, j.status),
                         "color": theme.STATUS_COLOR.get(j.status, "grey"),
                         "check": {"ok": "✅", "warn": "⚠️", "error": "❌"}.get(getattr(CHECKS.get(j.id), "level", ""), "—"),
                         "check_tip": " | ".join(f"{c.group}: {c.message}" for c in CHECKS[j.id].checks if c.level != "ok")
                                      if j.id in CHECKS else "Chưa kiểm tra",
                         "info": (f"⏳ {TRACKER.jobs[j.id].summary()}" if j.id in TRACKER.jobs
                                  else f"youtu.be/{j.video_id}" if j.video_id
                                  else "⚠ quá giờ đăng, sẽ dời sang ngày mai" if j.status == "PENDING"
                                       and j.publish_dt < datetime.now(timezone.utc) + timedelta(minutes=5)
                                  else (j.error or ""))})
        table.rows = rows
        table.update()

    def check_rows():
        ids = [r["id"] for r in table.selected] or [j.id for j in CTL.store().list(limit=5000)
                                                    if j.status in ("PENDING", "FAILED", "UPLOAD_UNKNOWN")]
        if not ids:
            ui.notify("Không có job nào để kiểm tra", type="warning"); return
        run_task(f"Kiểm tra {len(ids)} job", lambda: run_checks(ids))

    def bulk(action):
        sel = table.selected
        if not sel:
            ui.notify("Chưa chọn dòng nào", type="warning"); return
        st = CTL.store()
        for r in sel:
            j = st.get(r["id"])
            if action == "retry" and j.status in ("FAILED", "SKIPPED"):
                st.update(j.id, status="UPLOADED" if j.video_id else "PENDING", retries=0, error=None)
                st.add_history(j.id, "RETRY", "INFO", "UI")
            elif action == "skip" and j.status not in ("UPLOADED", "SCHEDULED", "PUBLISHED"):
                st.update(j.id, status="SKIPPED"); st.add_history(j.id, "EDIT", "INFO", "Bỏ qua (UI)")
        table.selected = []
        ui.notify(f"Đã cập nhật {len(sel)} job", type="positive"); refresh()

    refresh()
    last = {"v": CTL.version}
    def maybe():
        if CTL.version != last["v"]:
            last["v"] = CTL.version; refresh()
    ui.timer(3, maybe)
    ui.timer(2, lambda: TRACKER.jobs and refresh())

def job_dialog(job_id: int, on_change):
    st = CTL.store(); j = st.get(job_id); z = tz()
    with ui.dialog().props("maximized=false") as dlg, ui.card().classes("card w-[860px] max-w-[95vw] p-6 gap-4"):
        with ui.row().classes("w-full items-start justify-between no-wrap"):
            with ui.column().classes("gap-1 min-w-0"):
                ui.label(f"#{j.id} · {j.channel}" + (f" · tập {j.episode}" if j.episode else "")).classes("muted text-sm")
                ui.label(j.title).classes("text-xl font-bold")
            status_badge(j.status)
        if j.error:
            with ui.row().classes("w-full items-start no-wrap gap-2 bg-red-1 rounded-lg p-2"):
                ui.icon("error").classes("text-red-7 mt-0.5")
                ui.label(j.error).classes("text-red-9 text-sm flex-1 break-all").style("white-space:pre-wrap")
                ui.button(icon="content_copy", on_click=lambda: (ui.clipboard.write(f"#{j.id} {j.status}\n{j.error}"),
                                                                 ui.notify("Đã copy lỗi"))).props("flat round dense size=sm") \
                    .tooltip("Copy lỗi")
        live = ui.column().classes("w-full gap-1")
        def upd_live():
            live.clear()
            pr = TRACKER.jobs.get(job_id)
            if not pr:
                return
            with live:
                if pr.pct is not None:
                    ui.linear_progress(pr.pct, show_value=False, size="10px").props("rounded")
                else:
                    ui.linear_progress(show_value=False, size="10px").props("rounded indeterminate")
                ui.label(pr.summary()).classes("text-sm")
        upd_live(); ui.timer(1.5, upd_live)
        with ui.tabs().classes("w-full").props("align=left no-caps") as tabs:
            t0 = ui.tab("Kiểm tra"); t1 = ui.tab("Chi tiết"); t2 = ui.tab("Lịch sử")
        with ui.tab_panels(tabs, value=t0).classes("w-full bg-transparent"):
            with ui.tab_panel(t0).classes("p-0 gap-3"):
                chk_box = ui.column().classes("w-full gap-3")

                async def do_check():
                    from nicegui import run as nrun
                    from ..preflight import check_job
                    chk_box.clear()
                    with chk_box:
                        with ui.row().classes("items-center gap-2"):
                            ui.spinner(); ui.label("Đang kiểm tra video, thumbnail, tiêu đề…").classes("muted")
                    try:
                        rep = await nrun.io_bound(check_job, CTL.cfg(), CTL.store().get(job_id))
                    except Exception as e:
                        chk_box.clear()
                        with chk_box:
                            ui.label(f"Không kiểm tra được: {e}").classes("text-red-7")
                        return
                    CHECKS[job_id] = rep
                    chk_box.clear()
                    with chk_box:
                        with ui.row().classes("w-full gap-4 no-wrap items-start max-sm:flex-wrap"):
                            with ui.column().classes("gap-1 w-[320px] shrink-0"):
                                if rep.thumb_bytes:
                                    import base64
                                    ui.image(f"data:{rep.thumb_mime};base64,{base64.b64encode(rep.thumb_bytes).decode()}") \
                                        .classes("w-[320px] rounded-lg border").style("aspect-ratio:16/9;object-fit:cover")
                                else:
                                    with ui.element("div").classes("w-[320px] rounded-lg border flex items-center justify-center muted") \
                                            .style("aspect-ratio:16/9"):
                                        ui.label("Không có thumbnail")
                                ui.label("Xem trước thumbnail (tỉ lệ 16:9)").classes("muted text-xs")
                            with ui.column().classes("gap-1 flex-1 min-w-0"):
                                cur = CTL.store().get(job_id)
                                ui.label(cur.title).classes("font-semibold text-lg break-words")
                                ui.label(f"{len(cur.title)}/100 ký tự · mô tả {len(cur.description.encode())}/5000 byte").classes("muted text-xs")
                                lvl = rep.level
                                badge = {"ok": ("Sẵn sàng upload", "positive"), "warn": ("Upload được, có cảnh báo", "warning"),
                                         "error": ("Có lỗi: sẽ KHÔNG upload", "negative")}[lvl]
                                ui.badge(badge[0], color=badge[1]).classes("text-sm mt-1")
                        with ui.column().classes("w-full gap-0"):
                            for c in rep.checks:
                                ic, col = LV_ICON[c.level]
                                with ui.row().classes("w-full items-start no-wrap gap-2 py-1").style("border-bottom:1px solid rgba(128,128,128,.12)"):
                                    ui.icon(ic).classes(col + " mt-0.5")
                                    ui.label(c.group).classes("font-medium w-24 shrink-0")
                                    ui.label(c.message).classes("text-sm flex-1 break-all")
                        with ui.row().classes("gap-2"):
                            ui.button("Kiểm tra lại", icon="refresh", on_click=do_check).props("flat no-caps")
                            ui.button("Copy kết quả", icon="content_copy", on_click=lambda: (ui.clipboard.write(
                                f"#{job_id} {cur.title}\n" + "\n".join(f"[{c.level}] {c.group}: {c.message}" for c in rep.checks)
                                + (f"\nLỗi gần nhất: {cur.error}" if cur.error else "")), ui.notify("Đã copy"))).props("flat no-caps")
                ui.timer(0.1, do_check, once=True)
            with ui.tab_panel(t1).classes("p-0 gap-3"):
                editable = j.status in ("PENDING", "FAILED", "VALIDATION_FAILED", "SKIPPED")
                title = ui.input("Tiêu đề", value=j.title, validation={"Tối đa 100 ký tự": lambda v: len(v) <= 100}) \
                    .props("outlined counter maxlength=100").classes("w-full")
                desc = ui.textarea("Mô tả", value=j.description).props("outlined autogrow").classes("w-full")
                local = j.publish_dt.astimezone(z)
                with ui.row().classes("w-full gap-3"):
                    d_in = ui.input("Ngày phát hành", value=local.strftime("%Y-%m-%d")).props("outlined type=date").classes("flex-1")
                    t_in = ui.input("Giờ", value=local.strftime("%H:%M")).props("outlined type=time").classes("w-40")
                for w in (title, desc, d_in, t_in):
                    w.set_enabled(editable)
                with ui.grid(columns=2).classes("w-full gap-x-6 gap-y-1 text-sm"):
                    for k, v in [("Thư mục / batch", j.folder), ("Video", j.video_name), ("Thumbnail", j.thumb_name or "—"),
                                 ("Tiêu đề gốc", j.raw_title), ("YouTube", f"https://youtu.be/{j.video_id}" if j.video_id else "—"),
                                 ("Dùng AI (altered/synthetic)", "Có" if j.meta.get("contains_synthetic_media",
                                     CTL.cfg().channels.get(j.channel).contains_synthetic_media if CTL.cfg().channels.get(j.channel) else False) else "Không"),
                                 ("Số lần thử", j.retries), ("Tạo lúc", fmt_dt(j.created_at, "%d/%m/%Y %H:%M")),
                                 ("Xác minh lúc", fmt_dt(j.verified_at, "%d/%m/%Y %H:%M") or "—")]:
                        ui.label(k).classes("muted")
                        if str(v).startswith("https://"):
                            ui.link(str(v), str(v), new_tab=True)
                        else:
                            ui.label(str(v)).classes("break-all")
                if j.meta_json and j.meta_json != "{}":
                    with ui.expansion("Metadata", icon="data_object").classes("w-full"):
                        ui.code(json.dumps(json.loads(j.meta_json), ensure_ascii=False, indent=2), language="json").classes("w-full")
            with ui.tab_panel(t2).classes("p-0"):
                with ui.timeline(side="right").classes("w-full"):
                    for h in reversed(st.history(job_id)):
                        color = {"SUCCESS": "positive", "FAILED": "negative", "STARTED": "primary"}.get(h["status"], "grey")
                        ui.timeline_entry(h["message"] or "", title=f"{h['action']} · {h['status']}",
                                          subtitle=fmt_dt(h["at"], "%d/%m %H:%M:%S"), color=color)

        def save():
            if len(title.value) > 100:
                ui.notify("Tiêu đề quá 100 ký tự", type="negative"); return
            dt = datetime.fromisoformat(f"{d_in.value}T{t_in.value}").replace(tzinfo=z)
            if dt < datetime.now(z) + timedelta(minutes=CTL.cfg().settings.run.min_lead_minutes):
                ui.notify(f"Giờ phát hành phải sau hiện tại ít nhất {CTL.cfg().settings.run.min_lead_minutes} phút", type="negative"); return
            st.update(job_id, title=title.value.strip(), description=desc.value,
                      publish_at=dt.astimezone(ZoneInfo("UTC")).isoformat())
            st.add_history(job_id, "EDIT", "INFO", "Sửa tiêu đề/mô tả/lịch (UI)")
            ui.notify("Đã lưu", type="positive"); dlg.close(); on_change()

        def act(kind):
            if kind == "retry":
                st.update(job_id, status="UPLOADED" if j.video_id else "PENDING", retries=0, error=None)
            elif kind == "skip":
                st.update(job_id, status="SKIPPED")
            elif kind == "not_uploaded":
                st.update(job_id, status="PENDING", video_id=None, resumable_uri=None, error=None)
            st.add_history(job_id, "EDIT", "INFO", f"{kind} (UI)")
            ui.notify("Đã cập nhật", type="positive"); dlg.close(); on_change()

        def resolve_with_id():
            with ui.dialog() as d2, ui.card().classes("card p-5 gap-3 w-96"):
                ui.label("Video đã có trên kênh").classes("font-semibold")
                vid = ui.input("Video ID (11 ký tự) hoặc link").props("outlined").classes("w-full")
                def ok():
                    import re
                    m = re.search(r"([\w-]{11})(?:\?|$|&)", vid.value.strip() + "?")
                    if not m:
                        ui.notify("ID không hợp lệ", type="negative"); return
                    st.update(job_id, status="UPLOADED", video_id=m.group(1), error=None)
                    st.add_history(job_id, "RECONCILE", "SUCCESS", f"Xác nhận tay {m.group(1)} (UI)")
                    d2.close(); dlg.close(); on_change()
                ui.button("Xác nhận", on_click=ok).props("unelevated no-caps")
            d2.open()

        async def do_diag():
            from nicegui import run as nrun
            from .. import youtube_api
            with ui.dialog() as dd, ui.card().classes("card w-[760px] max-w-[95vw] p-5 gap-2"):
                ui.label("Chẩn đoán YouTube").classes("text-lg font-bold")
                box = ui.column().classes("w-full gap-1")
                with box:
                    ui.spinner()
            dd.open()
            def work():
                svc = youtube_api.service(CTL.cfg(), j.channel)
                if svc is None:
                    return [("error", "Token", f"Kênh '{j.channel}' chưa có token API. Chạy: ytauto auth {j.channel}")]
                return youtube_api.diagnose(svc, CTL.store().get(job_id).video_id)
            try:
                res = await nrun.io_bound(work)
            except Exception as e:
                res = [("error", "Lỗi", str(e))]
            CTL.log(f"🩺 Chẩn đoán #{job_id}: " + " | ".join(f"{k}: {v}" for lv, k, v in res if lv != "ok"))
            CTL.store().add_history(job_id, "DIAG", "INFO", " | ".join(f"[{lv}] {k}: {v}" for lv, k, v in res)[:2000])
            box.clear()
            with box:
                for lv, k, v in res:
                    ic, col = LV_ICON.get(lv, ("info", "text-blue-6"))
                    with ui.row().classes("w-full no-wrap items-start gap-2 py-1"):
                        ui.icon(ic).classes(col + " mt-0.5"); ui.label(k).classes("font-medium w-32 shrink-0")
                        ui.label(v).classes("text-sm flex-1 break-words")
                with ui.row().classes("gap-2 pt-2"):
                    ui.button("Copy", icon="content_copy", on_click=lambda: (ui.clipboard.write(
                        "\n".join(f"[{lv}] {k}: {v}" for lv, k, v in res)), ui.notify("Đã copy"))).props("flat no-caps")
                    ui.button("Đóng", on_click=dd.close).props("flat no-caps")

        with ui.row().classes("w-full justify-end gap-2 pt-2"):
            if j.video_id or j.status in ("FAILED", "UPLOADED", "SCHEDULED", "UPLOAD_UNKNOWN"):
                ui.button("Chẩn đoán YouTube", icon="medical_information", on_click=do_diag).props("flat no-caps color=deep-purple")
            if j.status == "UPLOAD_UNKNOWN":
                ui.button("Đã có trên kênh…", icon="link", on_click=resolve_with_id).props("flat no-caps")
                ui.button("Chưa upload → chờ lại", icon="restart_alt", on_click=lambda: act("not_uploaded")).props("flat no-caps color=warning")
            if j.status in ("FAILED", "SKIPPED"):
                ui.button("Retry", icon="replay", on_click=lambda: act("retry")).props("flat no-caps")
            if j.status in ("PENDING", "FAILED", "VALIDATION_FAILED"):
                ui.button("Bỏ qua", icon="block", on_click=lambda: act("skip")).props("flat no-caps color=grey-8")
            ui.button("Đóng", on_click=dlg.close).props("flat no-caps")
            if j.status in ("PENDING", "FAILED", "VALIDATION_FAILED", "SKIPPED"):
                ui.button("Lưu thay đổi", icon="save", on_click=save).props("unelevated no-caps")
    dlg.open()

# ================================================================== KÊNH
def channel_path(name: str) -> Path:
    return CTL.base / "config" / "channels" / f"{name}.yaml"

def save_channel(ch: ChannelCfg):
    p = channel_path(ch.name)
    if p.exists():
        p.with_suffix(".yaml.bak").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    data = ch.model_dump(mode="json", exclude={"name"})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# Sửa bằng ytauto UI (bản trước: .yaml.bak)\n" + yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                 encoding="utf-8")

@ui.page("/channels")
def channels():
    frame("/channels")
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-4"):
        with ui.row().classes("w-full items-end justify-between"):
            page_title("Kênh", "Mẫu tiêu đề, nguồn, ánh xạ file và lịch đăng của từng kênh")
            ui.button("Thêm kênh", icon="add", on_click=lambda: channel_editor(None, render)).props("unelevated no-caps")
        grid = ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4")

    def render():
        cfg, st = CTL.cfg(), CTL.store()
        grid.clear()
        with grid:
            if not cfg.channels:
                with card().classes("items-center p-10"):
                    ui.icon("tv_off", size="48px").classes("muted")
                    ui.label("Chưa có kênh nào").classes("muted")
            for c in cfg.channels.values():
                n = st.peek_episode(c.name, c.next_episode)
                sample = build_title(c.title_template, {"channel": c.channel_name, "title": "Tiêu đề mẫu", "part": c.part_label,
                                                        "n": n, "meta": {}, "folder": "", "description": "", "date": ""})
                with card().classes("gap-3"):
                    with ui.row().classes("w-full items-center no-wrap gap-3"):
                        ui.avatar(c.channel_name[:1].upper(), color="primary", text_color="white")
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            ui.label(c.channel_name).classes("font-semibold truncate")
                            ui.label(c.name).classes("muted text-xs")
                        ui.switch(value=c.enabled, on_change=lambda e, c=c: (save_channel(c.model_copy(update={"enabled": e.value})),
                                                                             ui.notify("Đã lưu")))
                    with ui.row().classes("gap-1"):
                        ui.badge(c.uploader, color="indigo-5").props("outline")
                        ui.badge(c.layout, color="cyan-7").props("outline")
                        ui.badge(c.source.type, color="purple-5").props("outline")
                        ui.badge(f"tối đa {c.daily_limit}/ngày", color="grey-7").props("outline")
                    ui.label(sample).classes("preview-box text-sm w-full")
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(f"Tập tiếp theo: {n}").classes("muted text-sm")
                        with ui.row().classes("gap-1"):
                            ui.button(icon="playlist_add_check", on_click=lambda c=c: ui.navigate.to(f"/scan?channel={c.name}")).props("flat round").tooltip("Chọn video & đặt lịch")
                            ui.button(icon="edit", on_click=lambda c=c: channel_editor(c, render)).props("flat round").tooltip("Sửa")
    render()

def channel_editor(ch: ChannelCfg | None, on_saved):
    is_new = ch is None
    ch = ch or ChannelCfg(name="kenh_moi", channel_name="Kênh mới")
    st = CTL.store()
    d = ch.model_dump(mode="json")
    with ui.dialog() as dlg, ui.card().classes("card w-[980px] max-w-[96vw] p-6 gap-3"):
        ui.label("Thêm kênh" if is_new else f"Sửa kênh · {ch.name}").classes("text-xl font-bold")
        with ui.tabs().props("align=left no-caps").classes("w-full") as tabs:
            tg = ui.tab("Chung"); tt = ui.tab("Tiêu đề"); ts = ui.tab("Nguồn & ánh xạ")
        with ui.tab_panels(tabs, value=tt if not is_new else tg).classes("w-full bg-transparent"):
            with ui.tab_panel(tg).classes("p-0 gap-3"):
                with ui.grid(columns=2).classes("w-full gap-3"):
                    key = ui.input("Mã kênh (tên file)", value=d["name"]).props("outlined")
                    key.set_enabled(is_new)
                    cname = ui.input("Tên kênh  {channel}", value=d["channel_name"]).props("outlined")
                    uploader = ui.select({"studio": "Studio (Playwright)", "api": "YouTube Data API"}, value=d["uploader"],
                                         label="Cách upload").props("outlined")
                    layout = ui.select({"folder": "Mỗi video 1 thư mục", "batch": "Batch + metadata.json"}, value=d["layout"],
                                       label="Cấu trúc nguồn").props("outlined")
                    sid = ui.input("Studio channel ID (UC…)", value=d["studio_channel_id"] or "").props("outlined")
                    cat = ui.input("Category ID", value=d["category_id"]).props("outlined")
                    tags = ui.input("Tags (phẩy)", value=", ".join(d["tags"])).props("outlined")
                    playlist = ui.input("Playlist ID (API)", value=d["playlist_id"] or "").props("outlined")
                    lim = ui.number("Upload tối đa / ngày", value=d["daily_limit"], min=1, format="%d").props("outlined")
                ui.label("Giờ đăng được đặt cho từng video ở màn Quét nguồn.").classes("muted text-xs")
                kids = ui.switch("Nội dung dành cho trẻ em (made for kids)", value=d["made_for_kids"])
                ai_def = ui.switch("Mặc định: video có dùng AI / nội dung chỉnh sửa, tổng hợp (altered or synthetic content)",
                                   value=d.get("contains_synthetic_media", False))
                ui.label("Có thể bật/tắt riêng từng video ở màn Quét nguồn.").classes("muted text-xs")
            with ui.tab_panel(tt).classes("p-0 gap-3"):
                with ui.row().classes("w-full gap-3"):
                    tpl = ui.input("Mẫu tiêu đề", value=d["title_template"]).props("outlined").classes("flex-1")
                    part = ui.input("Nhãn tập  {part}", value=d["part_label"]).props("outlined").classes("w-40")
                    nxt = ui.number("Tập tiếp theo  {n}", value=st.peek_episode(ch.name, ch.next_episode), min=1, format="%d") \
                        .props("outlined").classes("w-40")
                with ui.row().classes("gap-2"):
                    for p in ["{channel} | {title} | {part} {n}", "{title} | {part} {n}", "{title} - {part} {n:2}", "{title} #{n}", "{title}"]:
                        ui.chip(p, on_click=lambda p=p: tpl.set_value(p)).props("outline clickable color=primary")
                sample = ui.input("Tiêu đề thử", value="Bí ẩn thành Toledo bị lãng quên").props("outlined").classes("w-full")
                prev = ui.label().classes("preview-box w-full")
                ui.label("Biến: {channel} {title} {part} {n} {n:3} {folder} {date} {description} {meta.xxx} · "
                         "quá 100 ký tự sẽ tự cắt phần {title}").classes("muted text-xs")
                desc_tpl = ui.textarea("Mẫu mô tả", value=d["description_template"]).props("outlined autogrow").classes("w-full")
                def upd(*_):
                    t = build_title(tpl.value or "", {"channel": cname.value, "title": sample.value, "part": part.value,
                                                      "n": int(nxt.value or 1), "meta": {}, "folder": "", "description": "", "date": ""})
                    prev.text = f"{t}   ({len(t)}/100)"
                    prev.classes(replace="preview-box w-full" + (" text-red-7" if len(t) >= 100 else ""))
                for w in (tpl, part, nxt, sample, cname):
                    w.on_value_change(upd)
                upd()
            with ui.tab_panel(ts).classes("p-0 gap-3"):
                with ui.row().classes("w-full gap-3"):
                    stype = ui.select({"local": "Thư mục local / G:\\", "gdrive": "Google Drive API"}, value=d["source"]["type"],
                                      label="Nguồn").props("outlined").classes("w-56")
                    sroot = ui.input("Thư mục / link Drive", value=d["source"]["root"] or d["source"]["folder"] or "") \
                        .props("outlined").classes("flex-1")
                    sroot.on_value_change(lambda e: stype.set_value("gdrive") if "drive.google.com" in (e.value or "") else None)
                ui.label("Ánh xạ file (layout folder) · cú pháp: thư_mục/mẫu1|mẫu2").classes("font-medium mt-2")
                maps = {k: ui.input(k, value=v).props("outlined dense").classes("w-full") for k, v in d["mapping"].items()}
                ui.label("Batch (layout batch)").classes("font-medium mt-2")
                with ui.row().classes("w-full gap-4 items-center"):
                    bfile = ui.input("File metadata", value=d["batch"]["metadata_file"]).props("outlined dense")
                    breq = ui.switch("Bắt buộc publish_at", value=d["batch"]["require_publish_at"])
                    bkid = ui.switch("Bắt buộc made_for_kids", value=d["batch"]["require_made_for_kids"])

        def save():
            try:
                src = {"type": stype.value, "root": sroot.value if stype.value == "local" else None,
                       "folder": sroot.value if stype.value == "gdrive" else None}
                new = ChannelCfg(
                    name=key.value.strip(), channel_name=cname.value.strip(), uploader=uploader.value, layout=layout.value,
                    studio_channel_id=sid.value.strip() or None, source=src, mapping={k: w.value for k, w in maps.items()},
                    batch={"metadata_file": bfile.value, "require_publish_at": breq.value, "require_made_for_kids": bkid.value,
                           "thumb_max_mb": d["batch"]["thumb_max_mb"]},
                    title_template=tpl.value, description_template=desc_tpl.value, part_label=part.value,
                    next_episode=int(nxt.value or 1),
                    schedule=d["schedule"],
                    made_for_kids=kids.value, contains_synthetic_media=ai_def.value, category_id=cat.value, tags=[t.strip() for t in tags.value.split(",") if t.strip()],
                    playlist_id=playlist.value.strip() or None, daily_limit=int(lim.value or 1), enabled=ch.enabled)
            except Exception as e:
                ui.notify(f"Dữ liệu không hợp lệ: {e}", type="negative", multi_line=True); return
            if is_new and channel_path(new.name).exists():
                ui.notify("Mã kênh đã tồn tại", type="negative"); return
            save_channel(new)
            st.set_episode(new.name, int(nxt.value or 1))
            ui.notify("Đã lưu kênh", type="positive"); dlg.close(); on_saved()

        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Hủy", on_click=dlg.close).props("flat no-caps")
            ui.button("Lưu", icon="save", on_click=save).props("unelevated no-caps")
    dlg.open()

# ================================================================== QUÉT (chọn video + đặt giờ)
@ui.page("/scan")
def scan_page(channel: str = ""):
    frame("/scan")
    cfg = CTL.cfg()
    state = {"cands": [], "rows": {}, "ch": None}
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-4"):
        page_title("Quét nguồn", "Tick chọn video cần đăng, đặt ngày giờ cho từng video rồi đưa vào hàng đợi")
        with card():
            with ui.row().classes("w-full items-center gap-3"):
                sel = ui.select({k: f"{c.channel_name} ({k})" for k, c in cfg.channels.items()},
                                value=channel or next(iter(cfg.channels), None), label="Kênh",
                                on_change=lambda: load()).props("outlined dense").classes("w-80")
                ui.button("Quét lại", icon="refresh", on_click=lambda: load()).props("flat no-caps")
                hide_q = ui.switch("Ẩn video đã trong hàng đợi", value=True, on_change=lambda: render())
                ui.space()
                count_lbl = ui.label().classes("muted")
        with card().classes("gap-2"):
            ui.label("Xếp lịch nhanh cho các video đã chọn").classes("font-semibold")
            with ui.row().classes("w-full items-end gap-3"):
                tomorrow = (datetime.now(tz()) + timedelta(days=1)).strftime("%Y-%m-%d")
                q_date = ui.input("Từ ngày", value=tomorrow).props("outlined dense type=date").classes("w-44")
                q_times = ui.input("Khung giờ (phẩy)", value="19:00").props("outlined dense").classes("w-48") \
                    .tooltip("Ví dụ: 19:00 hoặc 12:00, 19:00")
                q_every = ui.number("Cách nhau (ngày)", value=1, min=1, format="%d").props("outlined dense").classes("w-36")
                ui.button("Áp dụng", icon="event_repeat", on_click=lambda: quick_fill()).props("unelevated no-caps")
                ui.button("Đánh dấu AI", icon="auto_awesome", on_click=lambda: set_ai(True)).props("flat no-caps color=deep-purple") \
                    .tooltip("Tick 'Dùng AI' cho các video đã chọn")
                ui.button("Bỏ AI", on_click=lambda: set_ai(False)).props("flat no-caps color=grey-8")
                ui.label("Video được xếp theo thứ tự thư mục; mỗi ngày dùng các khung giờ đã nhập.").classes("muted text-xs")
        with card().classes("gap-0 p-0"):
            with ui.row().classes("w-full items-center gap-3 px-4 py-3").style("border-bottom:1px solid rgba(128,128,128,.15)"):
                master = ui.checkbox(on_change=lambda e: select_all(e.value))
                ui.label("Video").classes("stat-label muted flex-1")
                ui.label("Dùng AI").classes("stat-label muted w-20 text-center").tooltip(
                    "Khai báo với YouTube: nội dung bị chỉnh sửa hoặc tạo bằng AI trông như thật")
                ui.label("Ngày đăng").classes("stat-label muted w-40")
                ui.label("Giờ").classes("stat-label muted w-36")
            body = ui.column().classes("w-full gap-0")
        with ui.row().classes("w-full justify-end gap-3 sticky bottom-0 py-3 sticky-bar"):
            add_btn = ui.button("Đưa video đã chọn vào hàng đợi", icon="playlist_add",
                                on_click=lambda: submit()).props("unelevated no-caps size=lg")

    def chcfg():
        return CTL.cfg().channel(sel.value)

    def selected_rows():
        return [r for r in state["rows"].values() if r["cb"] and r["cb"].value]

    def update_titles():
        """Số tập dự kiến theo thứ tự các video được chọn."""
        from ..scanner import render_title, _uses_n
        ch = chcfg(); st = CTL.store()
        n0 = st.peek_episode(ch.name, ch.next_episode)
        i = 0
        for r in sorted(state["rows"].values(), key=lambda r: r["c"].order):
            c = r["c"]
            if c.queued:
                continue
            if r["cb"] and r["cb"].value:
                ep = c.meta.get("episode") if str(c.meta.get("episode", "")).isdigit() else (n0 + i if _uses_n(ch.title_template) else None)
                if not str(c.meta.get("episode", "")).isdigit() and _uses_n(ch.title_template):
                    i += 1
                t = render_title(ch, c, ep, CTL.cfg().settings.timezone)
                r["title"].text = f"{t}  ({len(t)}/100)"
                r["title"].classes(replace="font-medium" + (" text-red-7" if len(t) > 100 else ""))
            else:
                r["title"].text = c.raw_title
                r["title"].classes(replace="font-medium muted")
        n = len(selected_rows())
        count_lbl.text = f"Đã chọn {n} / {sum(1 for r in state['rows'].values() if r['c'].selectable)} video"
        add_btn.text = f"Đưa {n} video vào hàng đợi"
        add_btn.set_enabled(n > 0)

    def select_all(v):
        for r in state["rows"].values():
            if r["cb"] and r["row"].visible:
                r["cb"].value = v
        update_titles()

    def quick_fill():
        rows = sorted(selected_rows(), key=lambda r: r["c"].order)
        if not rows:
            ui.notify("Chưa chọn video nào", type="warning"); return
        try:
            times = sorted(t.strip() for t in q_times.value.split(",") if t.strip())
            [datetime.strptime(t, "%H:%M") for t in times]
            d0 = datetime.strptime(q_date.value, "%Y-%m-%d").date()
        except Exception:
            ui.notify("Ngày hoặc khung giờ không hợp lệ (HH:MM)", type="negative"); return
        every = max(1, int(q_every.value or 1))
        for i, r in enumerate(rows):
            day = d0 + timedelta(days=(i // len(times)) * every)
            r["date"].value = day.isoformat(); r["time"].value = times[i % len(times)]
        ui.notify(f"Đã xếp lịch cho {len(rows)} video", type="positive")

    def set_ai(v: bool):
        rows = selected_rows()
        if not rows:
            ui.notify("Chưa chọn video nào", type="warning"); return
        for r in rows:
            r["ai"].value = v
        ui.notify(f"{'Đánh dấu' if v else 'Bỏ'} 'Dùng AI' cho {len(rows)} video", type="positive")

    def render():
        body.clear(); state["rows"] = {}
        z = tz()
        default_day = (datetime.now(z) + timedelta(days=1)).strftime("%Y-%m-%d")
        with body:
            if not state["cands"]:
                ui.label("Không thấy video nào trong thư mục nguồn").classes("muted p-6")
            for c in state["cands"]:
                if c.queued and hide_q.value:
                    continue
                with ui.row().classes("w-full items-start gap-3 px-4 py-3 no-wrap").style(
                        "border-bottom:1px solid rgba(128,128,128,.12)") as row:
                    cb = ui.checkbox(value=False, on_change=lambda: update_titles()) if c.selectable else None
                    if not cb:
                        ui.icon("check_circle" if c.queued else "block").classes(
                            ("text-teal-6" if c.queued else "text-red-6") + " mt-1")
                    with ui.column().classes("gap-0 flex-1 min-w-0"):
                        title = ui.label(c.raw_title).classes("font-medium muted")
                        meta = f"{(c.batch + ' / ') if c.batch else ''}{c.folder}"
                        meta += f" · 🎬 {c.video.name}" if c.video else ""
                        meta += f" · 🖼 {c.thumb.name}" if c.thumb else " · 🖼 —"
                        ui.label(meta).classes("muted text-xs truncate w-full")
                        if c.queued:
                            ui.badge(f"Đã trong hàng đợi #{c.queued.id} · {theme.STATUS_LABEL.get(c.queued.status)} · "
                                     f"{fmt_dt(c.queued.publish_at)}", color="teal-6").classes("mt-1")
                            title.text = c.queued.title
                        for e in c.errors:
                            ui.label(e).classes("text-red-7 text-xs")
                        for w in c.warnings:
                            ui.label(w).classes("text-amber-8 text-xs")
                    ch_ai = chcfg().contains_synthetic_media
                    ai_val = bool(c.meta.get("contains_synthetic_media", ch_ai)) if not c.queued else \
                        bool(c.queued.meta.get("contains_synthetic_media", ch_ai))
                    with ui.element("div").classes("w-20 flex justify-center"):
                        ai_cb = ui.checkbox(value=ai_val).props("color=deep-purple").tooltip("Có dùng AI / nội dung tổng hợp")
                    pub = c.publish_at.astimezone(z) if c.publish_at else None
                    d_in = ui.input(value=pub.strftime("%Y-%m-%d") if pub else default_day).props("outlined dense type=date").classes("w-40")
                    t_in = ui.input(value=pub.strftime("%H:%M") if pub else "19:00").props("outlined dense type=time").classes("w-36")
                    if not c.selectable:
                        d_in.set_enabled(False); t_in.set_enabled(False); ai_cb.set_enabled(False)
                        if c.queued:
                            q = datetime.fromisoformat(c.queued.publish_at).astimezone(z)
                            d_in.value, t_in.value = q.strftime("%Y-%m-%d"), q.strftime("%H:%M")
                state["rows"][c.key] = {"c": c, "cb": cb, "date": d_in, "time": t_in, "title": title, "row": row, "ai": ai_cb}
        master.value = False
        update_titles()

    async def load():
        from nicegui import run as nrun
        from ..scanner import collect_candidates
        body.clear()
        prog = {"d": 0, "t": 0}
        with body:
            with ui.column().classes("p-6 gap-2 w-full"):
                with ui.row().classes("items-center gap-3"):
                    ui.spinner(size="lg"); plabel = ui.label("Đang đọc thư mục nguồn…").classes("muted")
                pbar = ui.linear_progress(0, show_value=False, size="6px").props("rounded").classes("w-full")
        def tick_p():
            if prog["t"]:
                plabel.text = f"Đang đọc thư mục nguồn… {prog['d']}/{prog['t']}"
                pbar.value = prog["d"] / prog["t"]
        ptimer = ui.timer(0.3, tick_p)
        t0 = datetime.now()
        try:
            c = CTL.cfg()
            state["cands"] = await nrun.io_bound(collect_candidates, c, CTL.store(), c.channel(sel.value),
                                                 lambda d, t: prog.update(d=d, t=t))
            CTL.log(f"🔍 Đọc {len(state['cands'])} thư mục trong {(datetime.now() - t0).total_seconds():.1f}s")
        except Exception as e:
            ptimer.deactivate(); body.clear()
            with body:
                ui.label(f"Lỗi: {e}").classes("text-red-7 p-6")
            return
        ptimer.deactivate()
        render()

    def submit():
        from ..scanner import enqueue
        z = tz(); lead = CTL.cfg().settings.run.min_lead_minutes
        picks, bad = [], []
        for r in selected_rows():
            try:
                dt = datetime.fromisoformat(f"{r['date'].value}T{r['time'].value}").replace(tzinfo=z)
            except Exception:
                bad.append(f"{r['c'].folder}: ngày/giờ không hợp lệ"); continue
            if dt < datetime.now(z) + timedelta(minutes=lead):
                bad.append(f"{r['c'].folder}: giờ đăng phải sau hiện tại ít nhất {lead} phút"); continue
            picks.append((r["c"], dt, r["ai"].value))
        if bad:
            ui.notify("\n".join(bad[:5]) + (f"\n… và {len(bad) - 5} lỗi khác" if len(bad) > 5 else ""),
                      type="negative", multi_line=True, timeout=8000); return
        times = [p[1] for p in picks]
        if len(set(times)) < len(times):
            ui.notify("Lưu ý: có video trùng giờ đăng", type="warning")
        ch = chcfg()
        ids = enqueue(CTL.cfg(), CTL.store(), ch, picks)
        CTL.log(f"➕ {ch.name}: thêm {len(ids)} video vào hàng đợi (chọn tay)")
        ui.notify(f"Đã thêm {len(ids)} video vào hàng đợi", type="positive")
        ui.timer(0.1, load, once=True)

    if sel.value:
        ui.timer(0.1, load, once=True)

# ================================================================== NHẬT KÝ
@ui.page("/logs")
def logs_page():
    frame("/logs")
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-4"):
        with ui.row().classes("w-full items-end justify-between"):
            page_title("Nhật ký", "Log thời gian thực của các tác vụ (file đầy đủ: logs/ytauto.log)")
            ui.button("Xóa màn hình", icon="delete_sweep", on_click=lambda: (CTL.logs.clear(), lg.clear())).props("flat no-caps")
        lg = ui.log(max_lines=3000).classes("log-box mono w-full h-[70vh] p-3")
    shown = {"n": 0}
    for t, m in list(CTL.logs):
        lg.push(f"{t}  {m}")
    shown["n"] = len(CTL.logs)
    def pull():
        cur = list(CTL.logs)
        if len(cur) < shown["n"]:
            shown["n"] = 0
        for t, m in cur[shown["n"]:]:
            lg.push(f"{t}  {m}")
        shown["n"] = len(cur)
    ui.timer(1, pull)

# ================================================================== RUN
def run(base: Path, host: str = "127.0.0.1", port: int = 8080, open_browser: bool = True):
    global CTL
    CTL = Controller(base.resolve())
    CTL.log(f"ytauto UI khởi động · {CTL.base}")
    ui.run(host=host, port=port, title="ytauto", favicon="🎬", show=open_browser, reload=False,
           storage_secret="ytauto-local-ui", language="vi")
