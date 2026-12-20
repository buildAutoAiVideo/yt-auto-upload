import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from ytauto.config import load_config
from ytauto.store import Store
from ytauto.scanner import scan_channel
from ytauto.youtube_api import evaluate
from ytauto import runner as runner_mod
from ytauto.uploaders.base import Uploader

FUT = (datetime.now(timezone(timedelta(hours=7))) + timedelta(days=3)).replace(microsecond=0)

def batch_proj(tmp_path, videos, batch_name="Batch_001", extra=None):
    root = tmp_path / "MumMim"; b = root / "Batch_001"; b.mkdir(parents=True)
    for f in ("audio_001.mp4", "audio_002.mp4"): (b / f).write_bytes(b"v" * 100)
    (b / "audio_001.jpg").write_bytes(b"i"); (b / "big.jpg").write_bytes(b"i" * (3 * 1024 * 1024))
    (b / "metadata.json").write_text(json.dumps({"batch_name": batch_name, "videos": videos}, ensure_ascii=False), encoding="utf-8")
    base = tmp_path / "app"; (base / "config/channels").mkdir(parents=True)
    (base / "config/settings.yaml").write_text("db_path: data/t.db\nrun: {gap_sec: 0}\n", encoding="utf-8")
    (base / "config/channels/mummim.yaml").write_text(
        f'channel_name: Mũm mĩm Audio\nlayout: batch\nuploader: api\ntitle_template: "{{title}}"\n'
        f'source: {{type: local, root: "{root.as_posix()}"}}\n{extra or ""}', encoding="utf-8")
    return base

def V(file="audio_001.mp4", **kw):
    d = {"file": file, "thumbnail": "audio_001.jpg", "title": "Mũm mĩm Audio - Tập 01", "description": "Mô tả",
         "tags": ["Audio"], "category_id": "22", "privacy_status": "private", "made_for_kids": False,
         "publish_at": FUT.isoformat()}
    d.update(kw); return d

def test_batch_valid_and_invalid(tmp_path):
    vids = [V(), V("audio_002.mp4", title="Tập 02", thumbnail="big.jpg", made_for_kids=None),
            V("missing.mp4"), V("audio_001.mp4"),                                     # thiếu file, trùng file
            V("audio_002.mp4", publish_at="2020-01-01T20:00:00+07:00"),
            {"file": "audio_002.mp4", "title": "x", "description": "d", "publish_at": FUT.replace(tzinfo=None).isoformat(),
             "privacy_status": "public"}]
    vids[1].pop("made_for_kids")
    base = batch_proj(tmp_path, vids)
    cfg = load_config(base); st = Store(cfg.path(cfg.settings.db_path))
    r = scan_channel(cfg, st, cfg.channel("mummim"), log=lambda *_: None)
    assert r.added == 1 and r.invalid == 5
    errs = " | ".join(j.error for j in st.list("VALIDATION_FAILED"))
    assert "Thumbnail 3.0MB" in errs
    for frag in ("Không thấy file video", "Trùng file", "đã qua", "thiếu múi giờ", "bắt buộc 'private'", "made_for_kids"):
        assert frag in errs, frag
    ok = st.list("PENDING")[0]
    assert ok.title == "Mũm mĩm Audio - Tập 01" and ok.episode is None and ok.batch == "Batch_001"
    assert json.loads(ok.meta_json)["category_id"] == "22"
    assert [h["action"] for h in st.history(ok.id)] == ["VALIDATE"]
    # sửa metadata → scan lại: job invalid cũ bị xóa, validate lại
    r2 = scan_channel(cfg, st, cfg.channel("mummim"), log=lambda *_: None)
    assert r2.skipped_existing == 1 and len(st.list("VALIDATION_FAILED")) == 5

def test_batch_missing_name(tmp_path):
    base = batch_proj(tmp_path, [V()], batch_name="")
    cfg = load_config(base); st = Store(cfg.path(cfg.settings.db_path))
    r = scan_channel(cfg, st, cfg.channel("mummim"), log=lambda *_: None)
    assert r.invalid == 1 and r.added == 0

def test_reset_stuck_marks_unknown(tmp_path):
    st = Store(tmp_path / "x.db")
    a = st.insert_job(channel="c", source_key="k1", folder="f", video_ref="v", video_name="v", raw_title="t",
                      title="t", publish_at=FUT.isoformat(), status="UPLOADING")
    b = st.insert_job(channel="c", source_key="k2", folder="f", video_ref="v", video_name="v", raw_title="t",
                      title="t", publish_at=FUT.isoformat(), status="DOWNLOADING")
    st.reset_stuck()
    assert st.get(a).status == "UPLOAD_UNKNOWN" and st.get(b).status == "PENDING"
    # UNKNOWN và FAILED đã có video_id không bao giờ được chọn để upload lại
    st.update(b, status="FAILED", video_id="abcdefghijk")
    assert st.next_runnable(5, set()) is None

def test_evaluate():
    exp = datetime(2030, 1, 1, 13, tzinfo=timezone.utc)
    sched = {"status": {"privacyStatus": "private", "publishAt": "2030-01-01T13:00:00Z", "uploadStatus": "uploaded"}}
    assert evaluate(sched, exp)[0] == "SCHEDULED"
    assert evaluate({"status": {"privacyStatus": "private", "uploadStatus": "processed"}}, exp)[0] == "FAILED"
    assert evaluate({"status": {"privacyStatus": "public"}}, exp)[0] == "PUBLISHED"
    assert evaluate({"status": {"uploadStatus": "rejected", "rejectionReason": "duplicate"}}, exp)[0] == "FAILED"
    assert evaluate(None, exp)[0] == "FAILED"

class FakeUp(Uploader):
    def __init__(self, mode): self.mode, self.calls = mode, 0
    def upload(self, req, log=print):
        self.calls += 1
        if self.mode == "crash_after_id":
            req.on_video_id("VIDEOID0001"); raise ConnectionError("mất mạng sau khi YouTube nhận video")
        if self.mode == "crash_with_session":
            req.on_resumable("https://upload/session/1"); raise ConnectionError("đứt giữa chừng")
        req.on_stage("UPLOAD", "SUCCESS", "ok"); return "VIDEOID0002"

@pytest.mark.parametrize("mode,status,vid", [("ok", "UPLOADED", "VIDEOID0002"),
                                              ("crash_after_id", "UPLOADED", "VIDEOID0001"),
                                              ("crash_with_session", "FAILED", None)])
def test_runner_never_duplicates(tmp_path, monkeypatch, mode, status, vid):
    base = batch_proj(tmp_path, [V()])
    cfg = load_config(base); st = Store(cfg.path(cfg.settings.db_path))
    scan_channel(cfg, st, cfg.channel("mummim"), log=lambda *_: None)
    fake = FakeUp(mode)
    monkeypatch.setattr(runner_mod, "make_uploader", lambda *a: fake)
    monkeypatch.setattr("ytauto.sync.Syncer.verify", lambda self, ids=None: {})
    runner_mod.Runner(cfg, st, echo=lambda *_: None).run()
    j = st.list()[0]
    assert (j.status, j.video_id) == (status, vid)
    if mode == "crash_with_session":
        assert j.resumable_uri == "https://upload/session/1"         # lần retry sẽ TIẾP TỤC phiên này
    if mode == "crash_after_id":                                     # có video rồi → không bao giờ upload lại
        runner_mod.Runner(cfg, st, echo=lambda *_: None).run()
        assert fake.calls == 1
    actions = [h["action"] for h in st.history(j.id)]
    assert actions[:4] == ["VALIDATE", "PREFLIGHT", "DOWNLOAD", "DOWNLOAD"]
