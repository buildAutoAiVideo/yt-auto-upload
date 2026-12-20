import pytest

@pytest.fixture(autouse=True)
def _no_login_requirement(monkeypatch, request):
    """Test runner không có trình duyệt / token thật: bỏ qua nhóm kiểm tra Đăng nhập (trừ test preflight)."""
    if "preflight" in request.node.name:
        return
    import ytauto.preflight as pf
    real = pf.check_job
    def fake(*a, **k):
        r = real(*a, **k)
        r.checks = [c for c in r.checks if c.group != "Đăng nhập"]
        return r
    monkeypatch.setattr(pf, "check_job", fake)
