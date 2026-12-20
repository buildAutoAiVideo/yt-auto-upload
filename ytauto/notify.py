from __future__ import annotations
import json, urllib.request

def telegram(cfg, text: str) -> None:
    t = cfg.settings.telegram
    if not (t.bot_token and t.chat_id):
        return
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{t.bot_token}/sendMessage",
            data=json.dumps({"chat_id": t.chat_id, "text": text[:4000]}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass
