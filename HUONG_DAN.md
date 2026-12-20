# ytauto v0.2: Tự động upload video YouTube (Studio + API)

Tool Python đọc video, thumbnail và tiêu đề từ thư mục dự án (local, G:\ của Drive for desktop, hoặc Drive API), ghép tiêu đề theo mẫu của từng kênh, lập lịch đăng, rồi upload bằng **một trong hai cách, chọn riêng cho từng kênh**:

| `uploader` | Cách làm | Khi nào dùng |
|---|---|---|
| `studio` | Playwright điều khiển YouTube Studio | Không cần quota hay audit. Dễ hỏng khi YouTube đổi giao diện |
| `api` | YouTube Data API v3 | Ổn định. Khoảng 6 video/ngày/project và phải qua audit thì video mới public |

---

## 1. Cấu trúc dự án
```
ytauto/
├── config/
│   ├── settings.yaml                 # cấu hình chung
│   └── channels/<kenh>.yaml          # mỗi kênh 1 file (mẫu: enigmas.yaml.example)
├── ytauto/
│   ├── cli.py                        # lệnh ytauto ...
│   ├── config.py                     # đọc/kiểm tra YAML (Pydantic)
│   ├── sources/                      # nguồn: local.py, gdrive.py
│   ├── mapping.py                    # luật lấy file trong thư mục video
│   ├── title.py                      # mẫu tiêu đề/mô tả
│   ├── scheduler.py                  # sinh giờ đăng
│   ├── scanner.py                    # quét nguồn → job
│   ├── store.py                      # SQLite: job, bộ đếm tập, quota
│   ├── runner.py                     # chạy hàng đợi, retry, giới hạn
│   ├── uploaders/
│   │   ├── base.py                   # interface Uploader
│   │   ├── studio.py + selectors.py  # Playwright
│   │   └── api.py                    # YouTube Data API v3
│   └── google_auth.py                # OAuth dùng chung
├── data/ytauto.db  logs/  cache/  secrets/  browser-profile/   (sinh ra khi chạy)
├── setup.ps1  run-daemon.bat  start-coccoc-cdp.bat
└── tests/
```

## 2. Build và cài đặt (Windows)

### Cách A: Chạy từ mã nguồn (máy phát triển)
Yêu cầu Python 3.10 trở lên (khuyên dùng 3.11/3.12, khi cài nhớ tick *Add python.exe to PATH*).
```powershell
cd D:\Work\ytauto
powershell -ExecutionPolicy Bypass -File .\setup.ps1     # tạo .venv, cài thư viện, Playwright, thư mục
.\.venv\Scripts\Activate.ps1                            # mỗi lần mở terminal mới
ytauto version
```

### Cách B: Build bản phát hành
```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1       # chạy test → wheel → exe
```
Kết quả nằm trong `dist\`:

| File | Dùng khi |
|---|---|
| `ytauto-0.2.0-py3-none-any.whl` | Máy đích có Python: `pip install ytauto-0.2.0-py3-none-any.whl[all]` |
| `ytauto-0.2.0-win64.zip` | Máy đích **không cần Python**: giải nén rồi dùng `ytauto.exe` |

Cài bản exe trên máy khác:
1. Giải nén vào một thư mục cố định, ví dụ `D:\Tools\ytauto`.
2. Mở PowerShell tại thư mục đó và chạy `.\ytauto.exe init` để tạo `config\`, `data\`, `logs\`, `secrets\`.
3. Trình duyệt:
   - Nếu `browser.channel: chrome` (Chrome đã cài sẵn) hoặc dùng Cốc Cốc thì **không cần làm gì**.
   - Nếu muốn dùng Chromium của Playwright: `.\ytauto.exe install-browser`.
4. Từ đây thay mọi lệnh `ytauto` trong tài liệu bằng `.\ytauto.exe`.

> Cập nhật phiên bản: giải nén đè (giữ nguyên `config\ data\ secrets\ browser-profile\`). DB tự nâng cấp schema khi mở.
> Không chia sẻ thư mục `secrets\` và `browser-profile\`, vì chứa token và phiên đăng nhập.

## 3. Cấu hình

### 3.1. Kênh
Copy `config/channels/enigmas.yaml.example` thành `config/channels/<ten>.yaml` và sửa các mục:
- `channel_name`, `part_label`, `title_template`: tạo tiêu đề cuối cùng, ví dụ `{channel} | {title} | {part} {n}`.
- `source`: nguồn video
  - `type: local`, `root: "G:/My Drive/<Tên kênh>"`: **khuyên dùng** Google Drive for desktop, không cần OAuth. Bật "Available offline" cho thư mục kênh.
  - `type: gdrive`, `folder: <link thư mục kênh>`: dùng Drive API, video được tải về `cache/`.
- `mapping`: luật lấy file. Mặc định khớp cấu trúc `[kênh]/[tiêu đề video]/5_final_edit, 6_thumbnail/tieu_de.txt, 2_story_script, project.json`.
- `uploader`: `studio` hoặc `api`. Nên điền `studio_channel_id` để Studio tự chuyển đúng kênh.
- `schedule`, `daily_limit`: lịch đăng và số video tối đa mỗi ngày.

Biến dùng trong mẫu: `{channel} {title} {part} {n} {n:3} {folder} {date} {description} {meta.xxx}`.

Trong `project.json`, trường `episode` sẽ ép số tập và `publishAt` sẽ ép giờ đăng.

### 3.2. Uploader `studio`
1. Đổi YouTube Studio sang **English (US)**, múi giờ tài khoản **GMT+07:00**.
2. Chọn một trong hai chế độ trình duyệt (`settings.yaml → browser.mode`):
   - `persistent` (mặc định): chạy `ytauto login` → đăng nhập trong cửa sổ hiện ra → nhấn Enter. Profile được lưu trong `browser-profile/`.
   - `cdp`: đóng hết Cốc Cốc → chạy `start-coccoc-cdp.bat` → đăng nhập YouTube trên Cốc Cốc như bình thường. Tool sẽ gắn vào trình duyệt này.

### 3.3. Uploader `api` / nguồn `gdrive`
1. Google Cloud Console: bật **YouTube Data API v3** (và **Google Drive API** nếu dùng nguồn gdrive).
2. OAuth consent screen: External, thêm Gmail vào Test users. **Chuyển sang In production** để refresh token không hết hạn sau 7 ngày.
3. Credentials → OAuth client ID → **Desktop app** → tải về và lưu thành `secrets/client_secret.json`.
4. Đăng nhập:
   - `ytauto auth <kenh>`: chọn đúng kênh (Brand Account) khi Google hỏi.
   - `ytauto auth _drive`: nếu dùng nguồn gdrive.
5. Nộp **Audit + Quota Extension**. Chưa qua audit thì video upload bằng API bị khóa Private.

### 3.4. Layout `batch` (metadata.json)
Cho kênh chuẩn bị dữ liệu theo batch (ví dụ Mũm mĩm Audio). Mẫu cấu hình: `config/channels/mummim.yaml.example`.
```
[Kênh]/Batch_001/metadata.json + audio_001.mp4 + audio_001.jpg + ...
```
Mỗi video trong `metadata.json`: `file, thumbnail, title, description, tags, category_id, privacy_status, made_for_kids, publish_at`.

Validate khi `scan`. Các lỗi sau làm job chuyển sang `VALIDATION_FAILED` và **không upload**:
- thiếu hoặc trùng file;
- file video sai loại;
- thumbnail không có, sai định dạng hoặc lớn hơn 2MB;
- thiếu title hoặc description;
- `publish_at` sai định dạng, thiếu múi giờ hoặc đã qua;
- `privacy_status` khác `private`;
- thiếu `made_for_kids`.

Sửa `metadata.json` rồi `scan` lại, batch sẽ được validate lại từ đầu.

## 4. Sử dụng
```powershell
ytauto channels                 # danh sách kênh + số tập tiếp theo
ytauto preview enigmas -n 3     # xem trước file + tiêu đề cuối (không ghi DB)
ytauto scan                     # quét tất cả kênh → hàng đợi
ytauto list                     # xem hàng đợi    (-s FAILED, -c enigmas)
ytauto edit 12 -t "Tiêu đề mới" -p "2026-12-25 19:00"   # sửa job; --skip để bỏ qua
ytauto run                      # upload các job chờ (-c kênh, -m số lượng)
ytauto retry --all-failed       # chạy lại job lỗi
ytauto set-episode enigmas 20   # đặt số tập tiếp theo
ytauto quota                    # quota API đã dùng hôm nay
ytauto sync                     # đối soát UPLOAD_UNKNOWN + xác minh lịch (SCHEDULED/PUBLISHED)
ytauto history 12               # lịch sử từng bước của job #12
ytauto resolve 12 --video-id abc123DEF45 | --not-uploaded   # xử lý tay job UPLOAD_UNKNOWN
ytauto statuses                 # giải thích trạng thái
ytauto backup                   # sao lưu DB → data/backups/
ytauto daemon                   # chạy nền: quét + upload theo chu kỳ
```

**Chạy tự động khi mở máy:** Task Scheduler → Create Task → Trigger *At log on* → Action chạy `D:\Work\ytauto\run-daemon.bat`.

**Thông báo Telegram:** điền `telegram.bot_token` và `chat_id` trong `settings.yaml`.

## 5. Vòng đời job và chống đăng trùng
```
scan → PENDING ─┬→ DOWNLOADING → UPLOADING → UPLOADED → (verify) → SCHEDULED → (tới giờ) → PUBLISHED
VALIDATION_FAILED│                    │
                 │                    └─ tắt ngang / lỗi không rõ → UPLOAD_UNKNOWN → (sync) → UPLOADED | PENDING
                 └→ FAILED (retry ≤ max_retries)
```
- **Lưu `video_id` ngay** khi YouTube trả về, trước bước thumbnail. Job đã có `video_id` thì **không bao giờ** upload lại.
- **API:** lưu `resumable_uri` sau chunk đầu. Lỗi hoặc restart thì **tiếp tục đúng phiên cũ** (hỏi offset bằng `Content-Range: bytes */size`), không gọi `videos.insert` mới.
- **Tắt ngang khi đang UPLOADING** thì job sang `UPLOAD_UNKNOWN`, rồi đối soát lần lượt:
  1. Hỏi lại phiên resumable.
  2. Tìm trong playlist uploads của kênh: so tiêu đề và thời điểm upload, khoảng 2 unit, không dùng `search.list`.
  3. Chỉ khi chắc chắn video chưa có trên kênh mới đưa về `PENDING`.
- **Studio:** khi đã nạp file, Studio đã tạo bản nháp. Lỗi sau thời điểm đó → `UPLOAD_UNKNOWN`. Nếu kênh chưa có token API thì xử lý tay bằng `ytauto resolve`.
- **Xác minh:** `videos.list` (1 unit/50 video) kiểm tra `privacyStatus=private` và `publishAt` khớp (±60s) thì mới chuyển `SCHEDULED`. Nếu private mà mất `publishAt` thì báo lỗi, thường do project chưa qua audit.
  - Kênh `studio` muốn được xác minh thì chạy `ytauto auth <kenh>` một lần.
- **Thumbnail lỗi** được retry độc lập, không upload lại video.

## 6. Lưu trữ dữ liệu khi chạy trên máy
- Toàn bộ dữ liệu nằm trong **một file SQLite**: `data/ytauto.db`. SQLite có sẵn trong Python, không cần cài server.
  - Chế độ **WAL** cho phép vừa chạy daemon vừa gõ lệnh `list` hay `history`.
  - Mỗi thay đổi trạng thái ghi ngay xuống đĩa, nên tắt máy đột ngột không mất trạng thái.
- Các bảng:

  | Bảng | Nội dung |
  |---|---|
  | `jobs` | Mỗi video: nguồn, tiêu đề, mô tả, lịch, trạng thái, `video_id`, `resumable_uri`, lỗi, batch |
  | `history` | Từng bước: SCAN/VALIDATE/DOWNLOAD/UPLOAD/THUMBNAIL/VERIFY/RECONCILE/PUBLISH |
  | `counters` | Số tập tiếp theo của từng kênh |
  | `quota_log` | Unit API đã dùng theo ngày Pacific |
  | `daily_uploads` | Số video đã upload mỗi ngày của từng kênh |
- **Sao lưu:** `ytauto backup` giữ 14 bản trong `data/backups/`. Daemon tự sao lưu khoảng 3h sáng. Không copy file `.db` trong lúc tool đang ghi, vì có thể ra bản lỗi.
- **Xem dữ liệu bằng giao diện:** mở `data/ytauto.db` bằng **DB Browser for SQLite** hoặc DBeaver (nên mở chế độ chỉ đọc khi daemon đang chạy).
- **Sau này đưa lên server:** chuyển sang PostgreSQL bằng cách đổi lớp `store.py` (SQLAlchemy). Schema giữ nguyên.

## 7. Cơ chế khác
- **Chống đăng trùng:** mỗi video có khóa `nguồn:đường dẫn:dung lượng` (UNIQUE trong SQLite).
- **Số tập:** gán khi quét, theo thứ tự tự nhiên của tên thư mục (1, 2, 10). Bộ đếm lưu trong DB.
- **Giờ đăng đã qua** khi tới lượt upload: tự dời sang cùng giờ ngày hôm sau.
- **Lỗi:**
  - Lỗi thường: FAILED, tự thử lại tối đa `max_retries` lần. Uploader studio chụp màn hình và lưu HTML vào `logs/studio/`.
  - `DailyLimit` hoặc hết quota: job giữ PENDING, kênh đó dừng trong lượt hiện tại.
  - Tool tắt ngang: job UPLOADING được trả về PENDING ở lần chạy sau.
- **Quota API:** ghi nhận theo ngày giờ Pacific (reset khoảng 15h VN). Kiểm tra trước mỗi lần upload.

## 8. Xử lý sự cố
| Hiện tượng | Xử lý |
|---|---|
| `SelectorError` / timeout trên Studio | Xem ảnh trong `logs/studio/`, sửa `ytauto/uploaders/selectors.py` |
| Kẹt ở bước Schedule | Studio chưa ở English (US), hoặc múi giờ tài khoản khác `timezone` |
| "Chưa đăng nhập" | `ytauto login` (persistent) hoặc đăng nhập trên Cốc Cốc (cdp) |
| `Token ... không hợp lệ` | `ytauto auth <kenh>` |
| Video API bị khóa private | Project chưa qua audit |
| Job `UPLOAD_UNKNOWN` | `ytauto sync`. Kênh studio không có token: kiểm tra Studio → `ytauto resolve` |
| `VALIDATION_FAILED` | `ytauto list -s VALIDATION_FAILED`, sửa `metadata.json`, `ytauto scan` |
| `QuotaError` | Chờ reset ~15h VN, hoặc chuyển kênh sang `uploader: studio` |
| File trên G:\ báo lỗi đọc | Bật "Available offline" cho thư mục trong Drive for desktop |

## 9. Phát triển
```powershell
pytest -q                       # test lõi (mapping, tiêu đề, lịch, quét)
```
Muốn thêm cách upload mới thì implement `ytauto.uploaders.base.Uploader` và đăng ký trong `uploaders/__init__.py`.

> Tự động hóa giao diện YouTube có thể vi phạm điều khoản của YouTube. Nên test trên kênh phụ và giữ `gap_sec` / `daily_limit` hợp lý.
