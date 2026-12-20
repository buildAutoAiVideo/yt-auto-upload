import json, os, time
from datetime import datetime, date
from zoneinfo import ZoneInfo
import pytest
from ytauto.config import load_config, ScheduleCfg
from ytauto.title import build_title
from ytauto.scheduler import slot_iter
from ytauto.store import Store
from ytauto.scanner import scan_channel, preview

def mk(p, text=b"x", mtime=None):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    if mtime: os.utime(p, (mtime, mtime))

@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "Enigmas"
    for i, name in enumerate(["2_Bí ẩn Cordoba", "1_Bí ẩn Toledo", "10_Granada"]):
        v = root / name
        mk(v / "5_final_edit" / "draft.mp4", b"a" * 10, mtime=1000)
        mk(v / "5_final_edit" / "final.mp4", b"b" * 20, mtime=2000)
        mk(v / "6_thumbnail" / "thumb.jpg"); mk(v / "6_thumbnail" / "prompt_thumbnail.txt", "p")
        mk(v / "6_thumbnail" / "tieu_de.txt", "\ufeff\n  Tiêu đề " + name + "  \nphương án 2")
        mk(v / "2_story_script" / "mo_ta.txt", "Mô tả " + name)
        mk(v / "project.json", json.dumps({"lang": "es"}))
    mk(root / "rong" / "1_get_sub" / "a.srt")              # thư mục không có video
    base = tmp_path / "app"; (base / "config/channels").mkdir(parents=True)
    (base / "config/settings.yaml").write_text("db_path: data/t.db\n", encoding="utf-8")
    (base / "config/channels/enigmas.yaml").write_text(f"""
channel_name: Enigmas
source: {{type: local, root: "{root.as_posix()}"}}
title_template: "{{channel}} | {{title}} | {{part}} {{n}}"
part_label: Capítulo
next_episode: 5
schedule: {{start: 2030-01-01, slots: "19:00, 12:00", per_day: 2}}
""", encoding="utf-8")
    return base

def test_title_cut():
    t = build_title("{channel} | {title} | {part} {n:3}", {"channel": "K", "title": "x" * 200, "part": "Phần", "n": 7})
    assert len(t) == 100 and t.endswith("| Phần 007")

def test_slots_skip_taken():
    tz = "Asia/Ho_Chi_Minh"
    cfg = ScheduleCfg(start=date(2030, 1, 1), slots=["19:00"], per_day=1)
    taken = {datetime(2030, 1, 1, 19, tzinfo=ZoneInfo(tz))}
    it = slot_iter(cfg, tz, taken, now=datetime(2029, 12, 31, tzinfo=ZoneInfo(tz)))
    assert next(it).day == 2

def test_scan(proj):
    cfg = load_config(proj); st = Store(cfg.path(cfg.settings.db_path)); ch = cfg.channel("enigmas")
    r = scan_channel(cfg, st, ch, log=lambda *_: None)
    assert (r.added, r.no_video) == (3, 1)
    jobs = st.list()
    titles = [j.title for j in sorted(jobs, key=lambda j: j.episode)]
    assert titles[0] == "Enigmas | Tiêu đề 1_Bí ẩn Toledo | Capítulo 5"   # sắp xếp tự nhiên 1,2,10
    assert titles[2].endswith("Capítulo 7") and "10_Granada" in titles[2]
    assert all(j.video_name == "final.mp4" and j.thumb_name == "thumb.jpg" for j in jobs)
    assert jobs[0].description.startswith("Mô tả")
    local = [j.publish_dt.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d %H") for j in jobs]
    assert local == ["01 12", "01 19", "02 12"]
    # quét lại không trùng
    assert scan_channel(cfg, st, ch, log=lambda *_: None).added == 0
    assert st.peek_episode("enigmas", 5) == 8

def test_preview(proj):
    cfg = load_config(proj)
    out = preview(cfg, cfg.channel("enigmas"), 2)
    assert out[0][1].startswith("Enigmas | Tiêu đề 1_Bí ẩn Toledo")
