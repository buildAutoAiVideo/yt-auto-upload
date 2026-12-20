"""Ghép tiêu đề/mô tả theo mẫu: {channel} {title} {part} {n} {n:3} {folder} {date} {description} {meta.xxx}"""
from __future__ import annotations
import re
from typing import Any

YT_TITLE_MAX, YT_DESC_MAX = 100, 5000
_VAR = re.compile(r"\{([\w.]+)(?::(\d+))?\}")

def render(tpl: str, ctx: dict[str, Any]) -> str:
    def sub(m: re.Match) -> str:
        key, pad = m.group(1), m.group(2)
        v = (ctx.get("meta") or {}).get(key[5:]) if key.startswith("meta.") else ctx.get(key)
        if v is None:
            return ""
        v = str(v)
        return v.zfill(int(pad)) if pad and v.isdigit() else v
    return _VAR.sub(sub, tpl)

def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("<", "").replace(">", "")).strip()   # YouTube cấm < >

def build_title(tpl: str, ctx: dict[str, Any]) -> str:
    out = _clean(render(tpl, ctx))
    if len(out) <= YT_TITLE_MAX or not ctx.get("title"):
        return out[:YT_TITLE_MAX]
    # quá dài: chỉ cắt phần {title}, giữ tên kênh và số tập
    over, t = len(out) - YT_TITLE_MAX, str(ctx["title"])
    cut = t[: max(0, len(t) - over - 1)].rstrip()
    out = _clean(render(tpl, {**ctx, "title": cut + "…" if cut else ""}))
    return out[:YT_TITLE_MAX]

def build_description(tpl: str, ctx: dict[str, Any]) -> str:
    return render(tpl, ctx).replace("<", "").replace(">", "").strip()[:YT_DESC_MAX]
