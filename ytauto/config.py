"""Cấu hình: config/settings.yaml (chung) + config/channels/*.yaml (mỗi kênh 1 file)."""
from __future__ import annotations
from datetime import date
from pathlib import Path
from typing import Literal, Optional
import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------- settings chung ----------------
class BrowserCfg(BaseModel):
    mode: Literal["persistent", "cdp"] = "persistent"
    # persistent: Playwright tự mở trình duyệt với profile riêng (đăng nhập 1 lần bằng `ytauto login`)
    user_data_dir: str = "browser-profile"
    channel: Optional[str] = "chrome"          # chrome | msedge | None (Chromium đi kèm Playwright)
    executable_path: Optional[str] = None      # vd Cốc Cốc: C:/Program Files/CocCoc/Browser/Application/browser.exe
    # cdp: gắn vào trình duyệt đang mở với --remote-debugging-port=9222
    cdp_url: str = "http://127.0.0.1:9222"
    headless: bool = False
    slow_mo_ms: int = 120
    locale: str = "en-US"                      # Studio phải ở English (US)

class GoogleCfg(BaseModel):
    client_secret: str = "secrets/client_secret.json"
    tokens_dir: str = "secrets/tokens"
    daily_quota: int = 10000                   # quota/ngày của project (tăng nếu được duyệt)

class RunCfg(BaseModel):
    gap_sec: int = 30                          # nghỉ giữa 2 video (+ ngẫu nhiên 0–30s)
    max_per_run: int = 10
    max_retries: int = 2
    scan_every_min: int = 30
    run_every_min: int = 20
    min_lead_minutes: int = 10                 # publishAt phải cách hiện tại tối thiểu

class TelegramCfg(BaseModel):
    bot_token: str = ""
    chat_id: str = ""

class Settings(BaseModel):
    timezone: str = "Asia/Ho_Chi_Minh"
    db_path: str = "data/ytauto.db"
    cache_dir: str = "cache"
    logs_dir: str = "logs"
    browser: BrowserCfg = BrowserCfg()
    google: GoogleCfg = GoogleCfg()
    run: RunCfg = RunCfg()
    telegram: TelegramCfg = TelegramCfg()

# ---------------- kênh ----------------
class SourceCfg(BaseModel):
    type: Literal["local", "gdrive"] = "local"
    root: Optional[str] = None                 # local: thư mục kênh (kể cả G:\ của Drive for desktop)
    folder: Optional[str] = None               # gdrive: link hoặc ID thư mục kênh

    @model_validator(mode="after")
    def _auto_detect_drive(self):
        """Dán link Drive vào root mà quên đổi type → tự chuyển sang gdrive."""
        r = (self.root or "").replace("\\", "/")
        if "drive.google.com" in r:
            self.type, self.folder, self.root = "gdrive", r.replace("https:/d", "https://d"), None
        return self

class MappingCfg(BaseModel):
    video: str = "5_final_edit/*.mp4|*.mov|*.mkv|*.webm"
    thumb: str = "6_thumbnail/*.jpg|*.jpeg|*.png|*.webp"
    title: str = "6_thumbnail/tieu_de.txt"
    desc: str = "2_story_script/mo_ta*.txt|description*.txt"
    meta: str = "project.json"

class ScheduleCfg(BaseModel):
    start: date = Field(default_factory=date.today)
    slots: list[str] = ["19:00"]
    per_day: int = 1

    @field_validator("slots", mode="before")
    @classmethod
    def _split(cls, v):
        return [s.strip() for s in v.split(",")] if isinstance(v, str) else v

class BatchCfg(BaseModel):
    metadata_file: str = "metadata.json"       # mỗi thư mục batch có 1 file này
    require_publish_at: bool = True            # bắt buộc publish_at từng video (không thì lấy slot)
    require_made_for_kids: bool = True         # bắt buộc khai made_for_kids từng video
    thumb_max_mb: float = 2.0

class ChannelCfg(BaseModel):
    name: str                                  # khóa nội bộ, trùng tên file
    layout: Literal["folder", "batch"] = "folder"
    # folder: [kênh]/[mỗi video 1 thư mục]/5_final_edit, 6_thumbnail/tieu_de.txt ...
    # batch : [kênh]/[Batch_xxx]/metadata.json + các file video/thumbnail
    batch: BatchCfg = BatchCfg()
    channel_name: str                          # giá trị {channel}
    uploader: Literal["studio", "api"] = "studio"
    studio_channel_id: Optional[str] = None    # UCxxxx, Studio tự chuyển sang kênh này
    source: SourceCfg = SourceCfg()
    mapping: MappingCfg = MappingCfg()
    title_template: str = "{channel} | {title} | {part} {n}"
    description_template: str = "{description}"
    part_label: str = "Phần"
    next_episode: int = 1                      # chỉ dùng lần đầu, sau đó bộ đếm nằm trong DB
    schedule: ScheduleCfg = ScheduleCfg()
    made_for_kids: bool = False
    contains_synthetic_media: bool = False     # mặc định "Có dùng AI / nội dung bị chỉnh sửa, tổng hợp" cho video của kênh
    category_id: str = "27"
    tags: list[str] = []
    playlist_id: Optional[str] = None          # chỉ áp dụng uploader=api
    daily_limit: int = 6                       # số video tối đa/ngày cho kênh
    enabled: bool = True

class Config(BaseModel):
    base_dir: Path
    settings: Settings
    channels: dict[str, ChannelCfg]

    def path(self, p: str | Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else self.base_dir / p

    def channel(self, name: str) -> ChannelCfg:
        if name not in self.channels:
            raise KeyError(f"Không có kênh '{name}'. Có: {', '.join(self.channels) or '(trống)'}")
        return self.channels[name]

def load_config(base_dir: str | Path = ".") -> Config:
    base = Path(base_dir).resolve()
    sfile = base / "config" / "settings.yaml"
    settings = Settings(**(yaml.safe_load(sfile.read_text(encoding="utf-8")) or {})) if sfile.exists() else Settings()
    channels: dict[str, ChannelCfg] = {}
    for f in sorted((base / "config" / "channels").glob("*.y*ml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        data.setdefault("name", f.stem)
        ch = ChannelCfg(**data)
        channels[ch.name] = ch
    return Config(base_dir=base, settings=settings, channels=channels)
