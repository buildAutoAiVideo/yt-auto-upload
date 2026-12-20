"""OAuth Google dùng chung cho Drive và YouTube API. Token lưu theo tên: secrets/tokens/<name>.json"""
from __future__ import annotations
from pathlib import Path

def get_credentials(cfg, token_name: str, scopes: list[str], interactive: bool = True):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow

    tok = cfg.path(cfg.settings.google.tokens_dir) / f"{token_name}.json"
    tok.parent.mkdir(parents=True, exist_ok=True)
    creds = Credentials.from_authorized_user_file(str(tok), scopes) if tok.exists() else None
    if creds and creds.valid and set(scopes) <= set(creds.scopes or []):
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            tok.write_text(creds.to_json(), encoding="utf-8")
            return creds
        except Exception:
            creds = None          # refresh token hết hạn (app Testing: 7 ngày) → đăng nhập lại
    if not interactive:
        raise RuntimeError(f"Token '{token_name}' không hợp lệ, chạy: ytauto auth {token_name}")
    secret = cfg.path(cfg.settings.google.client_secret)
    if not secret.exists():
        raise FileNotFoundError(f"Thiếu {secret}. Tải OAuth client (Desktop app) từ Google Cloud Console.")
    flow = InstalledAppFlow.from_client_secrets_file(str(secret), scopes)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    tok.write_text(creds.to_json(), encoding="utf-8")
    return creds
