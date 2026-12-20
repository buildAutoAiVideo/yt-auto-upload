from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from ytauto.config import load_config
from ytauto.store import Store
from ytauto.scanner import collect_candidates, enqueue
from tests.test_core import proj  # noqa: F401  (fixture)

def test_pick_some_with_custom_times(proj):
    cfg = load_config(proj); st = Store(cfg.path(cfg.settings.db_path)); ch = cfg.channel("enigmas")
    cands = collect_candidates(cfg, st, ch)
    ok = [c for c in cands if c.selectable]
    assert len(ok) == 3 and any(c.errors for c in cands)               # 'rong' không có video
    z = ZoneInfo("Asia/Ho_Chi_Minh")
    t1 = (datetime.now(z) + timedelta(days=5)).replace(hour=8, minute=30, second=0, microsecond=0)
    t2 = t1 + timedelta(days=2, hours=12)
    ids = enqueue(cfg, st, ch, [(ok[2], t2), (ok[0], t1)])              # chọn 2/3, đặt giờ riêng
    jobs = sorted((st.get(i) for i in ids), key=lambda j: j.episode)
    assert [j.episode for j in jobs] == [5, 6]                            # số tập theo thứ tự thư mục
    assert jobs[0].publish_dt == t1 and jobs[1].publish_dt == t2
    # quét lại: 2 video đã trong hàng đợi, 1 video còn chọn được
    again = collect_candidates(cfg, st, ch)
    assert sum(1 for c in again if c.queued) == 2 and sum(1 for c in again if c.selectable) == 1
    assert enqueue(cfg, st, ch, [(ok[0], t1)]) == []                      # không thêm trùng

def test_ai_flag_reaches_uploader(proj, monkeypatch):
    from ytauto import runner as runner_mod
    from ytauto.uploaders.base import Uploader
    cfg = load_config(proj); st = Store(cfg.path(cfg.settings.db_path)); ch = cfg.channel("enigmas")
    ok = [c for c in collect_candidates(cfg, st, ch) if c.selectable]
    z = ZoneInfo("Asia/Ho_Chi_Minh"); t = datetime.now(z) + timedelta(days=3)
    enqueue(cfg, st, ch, [(ok[0], t, True), (ok[1], t + timedelta(days=1), False)])
    seen = {}
    class Cap(Uploader):
        def upload(self, req, log=print):
            seen[req.title] = req.contains_synthetic_media; return f"VID{len(seen):08d}"
    monkeypatch.setattr(runner_mod, "make_uploader", lambda *a: Cap())
    monkeypatch.setattr("ytauto.sync.Syncer.verify", lambda self, ids=None: {})
    cfg.settings.run.gap_sec = 0
    monkeypatch.setattr(runner_mod.time, "sleep", lambda s: None)
    runner_mod.Runner(cfg, st, echo=lambda *_: None).run()
    assert sorted(seen.values()) == [False, True]
