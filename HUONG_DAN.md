# ytauto: Hướng dẫn cài đặt, chạy và sử dụng (v0.3)

ytauto tự động đăng video lên YouTube từ thư mục dự án (local, ổ `G:\` của Google Drive for desktop, hoặc Google Drive API):
- ghép tiêu đề theo mẫu riêng của từng kênh,
- xếp lịch phát hành,
- upload bằng **YouTube Studio (Playwright)** hoặc **YouTube Data API v3**, chọn theo từng kênh,
- xác minh lịch đăng sau khi upload.

Có **giao diện web** (`ytauto ui`) và **dòng lệnh** (`ytauto ...`). Hai cách dùng chung dữ liệu, dùng song song được.

---

## Mục lục
1. [Yêu cầu](#1-yêu-cầu)
2. [Cài đặt](#2-cài-đặt)
3. [Cấu hình lần đầu](#3-cấu-hình-lần-đầu)
4. [Chạy tool](#4-chạy-tool)
5. [Sử dụng giao diện](#5-sử-dụng-giao-diện)
6. [Sử dụng dòng lệnh](#6-sử-dụng-dòng-lệnh)
7. [Quy trình hằng ngày](#7-quy-trình-hằng-ngày)
8. [Trạng thái và chống đăng trùng](#8-trạng-thái-và-chống-đăng-trùng)
9. [Dữ liệu và sao lưu](#9-dữ-liệu-và-sao-lưu)
10. [Build bản phát hành](#10-build-bản-phát-hành)
11. [Video tới giờ mà chưa đăng](#11-video-đã-tới-giờ-hẹn-nhưng-chưa-đăng)
12. [Xử lý sự cố](#12-xử-lý-sự-cố)
13. [Cấu trúc mã nguồn](#13-cấu-trúc-mã-nguồn)

---

## 1. Yêu cầu
| Thành phần | Ghi chú |
|---|---|
| Windows 10/11 | Cũng chạy được trên macOS/Linux |
| Python 3.11 hoặc 3.12 | Khi cài nhớ tick **Add python.exe to PATH** (không cần nếu dùng bản `.exe`) |
| Google Chrome hoặc Cốc Cốc | Cho uploader `studio` |
| Google Drive for desktop | Không bắt buộc. Nên dùng nếu video nằm trên Drive |
| Google Cloud project + OAuth | Chỉ cần cho uploader `api` hoặc nguồn `gdrive` |

## 2. Cài đặt

### 2.1. Từ mã nguồn (khuyên dùng)
```powershell
git clone https://github.com/buildAutoAiVideo/yt-auto-upload.git D:\Work\ytauto
cd D:\Work\ytauto
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
`setup.ps1` thực hiện các bước sau:
1. Tạo môi trường `.venv`.
2. Cài ytauto với đủ các phần: Studio, API, UI.
3. Cài Chromium cho Playwright.
4. Tạo các thư mục `config\ data\ logs\ cache\ secrets\`.

Mỗi lần mở PowerShell mới, kích hoạt môi trường:
```powershell
cd D:\Work\ytauto
.\.venv\Scripts\Activate.ps1
ytauto version            # → ytauto 0.3.0
```

**Cập nhật code mới:**
```powershell
git pull
.\.venv\Scripts\pip install -e ".[all,dev]"
```
Database tự nâng cấp schema khi mở, không cần làm gì thêm.

### 2.2. Từ bản exe (máy không có Python)
1. Giải nén `ytauto-0.3.0-win64.zip` vào `D:\Tools\ytauto`. Cách tạo gói này xem [mục 10](#10-build-bản-phát-hành).
2. Mở PowerShell tại thư mục đó và chạy `.\ytauto.exe init`.
3. Trong toàn bộ tài liệu này, thay `ytauto` bằng `.\ytauto.exe`.

## 3. Cấu hình lần đầu

### 3.1. Cấu hình chung: `config\settings.yaml`
| Mục | Ý nghĩa |
|---|---|
| `timezone` | `Asia/Ho_Chi_Minh`, phải trùng múi giờ trong tài khoản YouTube |
| `browser.mode` | `persistent`: profile riêng, đăng nhập 1 lần. `cdp`: dùng Cốc Cốc đang mở |
| `browser.channel` / `executable_path` | `chrome`, `msedge`, hoặc đường dẫn `browser.exe` của Cốc Cốc |
| `google.client_secret` | `secrets/client_secret.json` (uploader api / nguồn gdrive) |
| `run.gap_sec`, `max_per_run`, `max_retries` | Nhịp upload |
| `run.scan_every_min`, `run_every_min` | Chu kỳ chế độ tự động / daemon |
| `telegram.bot_token`, `chat_id` | Không bắt buộc, dùng để nhận thông báo |

### 3.2. Thêm kênh
Có hai cách:
- **Bằng giao diện:** `ytauto ui` → **Kênh** → **Thêm kênh** (xem [mục 5.3](#53-kênh)).
- **Bằng file:** copy file mẫu trong `config\channels\` thành `<ma_kenh>.yaml`:

| File mẫu | Dùng cho cấu trúc |
|---|---|
| `enigmas.yaml.example` | **folder**: `[Kênh]\[Tiêu đề video]\5_final_edit, 6_thumbnail\tieu_de.txt, 2_story_script, project.json` |
| `mummim.yaml.example` | **batch**: `[Kênh]\Batch_001\metadata.json + video + thumbnail` |

Các trường quan trọng:
```yaml
channel_name: Enigmas de Hispania          # → {channel}
uploader: studio                           # studio | api
studio_channel_id: UCxxxxxxxxxxxxxxxxxxxxxx
layout: folder                             # folder | batch
source: { type: local, root: "G:/My Drive/Enigmas de Hispania" }   # hoặc type: gdrive, folder: <link>
title_template: "{channel} | {title} | {part} {n}"
part_label: "Capítulo"
schedule: { start: 2026-12-21, slots: ["19:00"], per_day: 1 }
daily_limit: 3
made_for_kids: false
```
Biến dùng trong mẫu tiêu đề và mô tả:

| Biến | Ý nghĩa |
|---|---|
| `{channel}` | Tên kênh |
| `{title}` | Tiêu đề gốc |
| `{part}` | Nhãn tập |
| `{n}` | Số tập tự tăng. `{n:3}` cho ra dạng `007` |
| `{folder}` | Tên thư mục |
| `{date}` | Ngày |
| `{description}` | Mô tả |
| `{meta.xxx}` | Trường `xxx` trong `project.json` |

### 3.3. Uploader `studio`
1. Trong YouTube Studio: **Language → English (US)**, múi giờ tài khoản **GMT+07:00**.
2. Đăng nhập YouTube, chọn một trong hai cách:
   - **persistent** (mặc định): chạy `ytauto login`, đăng nhập trong cửa sổ hiện ra, rồi nhấn Enter ở terminal.
   - **cdp**: đặt `browser.mode: cdp` → đóng hết Cốc Cốc → chạy `start-coccoc-cdp.bat` → đăng nhập YouTube trên Cốc Cốc như bình thường.
3. Không bắt buộc: chạy `ytauto auth <ma_kenh>` để tool xác minh được lịch đăng qua API.

### 3.4. Uploader `api` / nguồn `gdrive`
1. Vào [Google Cloud Console](https://console.cloud.google.com/), bật **YouTube Data API v3**. Nếu dùng nguồn gdrive thì bật thêm **Google Drive API**.
2. **OAuth consent screen:** chọn External, thêm Gmail của bạn vào Test users. Sau đó chuyển sang **In production** để token không hết hạn sau 7 ngày.
3. **Credentials → OAuth client ID → Desktop app**, tải file về và lưu thành `secrets\client_secret.json`.
4. Chạy `ytauto auth <ma_kenh>` và chọn đúng kênh YouTube. Nếu dùng nguồn gdrive, chạy thêm `ytauto auth _drive`.
5. Nộp form **YouTube API Audit + Quota Extension**. Chưa được duyệt thì video upload bằng API bị khóa Private.

> Quota mặc định 10.000 unit/ngày/project, tương đương khoảng **6 video/ngày**. Quota reset khoảng 15h giờ Việt Nam.

## 4. Chạy tool

| Cách chạy | Lệnh | Khi nào dùng |
|---|---|---|
| **Giao diện** | `ytauto ui` hoặc nháy đúp `start-ui.bat` → http://localhost:8080 | Dùng hằng ngày |
| Dòng lệnh | `ytauto scan`, `ytauto run`, … | Thao tác nhanh, viết script |
| Chạy nền | `ytauto daemon` hoặc `run-daemon.bat` | Máy bật là tool tự chạy, không cần mở UI |

**Tự chạy khi mở máy:** mở Task Scheduler → *Create Task* → Trigger **At log on** → Action chạy `D:\Work\ytauto\run-daemon.bat`.

> Chỉ chọn **một** trong hai: daemon, hoặc công tắc **Tự động** trong UI. Không bật cả hai cùng lúc.

Tùy chọn của `ytauto ui`: `--port 8080`, `--no-browser`. UI chỉ mở trên `127.0.0.1` và **không có đăng nhập**, nên đừng dùng `--host 0.0.0.0` trên mạng lạ.

## 5. Sử dụng giao diện

### 5.1. Thanh trên cùng
| Thành phần | Chức năng |
|---|---|
| **Quota API** | Số unit API đã dùng hôm nay |
| **Tự động** | Bật: upload + sync các job trong hàng đợi mỗi `run_every_min` phút. **Không tự quét**, vì video được chọn tay ở màn Quét nguồn. Chỉ chạy khi UI đang mở |
| **Chọn video** | Mở màn Quét nguồn |
| **Upload** | Upload các job đang chờ |
| **Sync** | Đối soát `UPLOAD_UNKNOWN` và xác minh lịch (`SCHEDULED` / `PUBLISHED`) |
| ⏹ | Dừng sau khi xong video đang upload. Chỉ hiện khi có tác vụ đang chạy |
| 🌙 | Chuyển giao diện sáng/tối |

Mỗi lúc chỉ chạy một tác vụ. Chip màu tím hiện tên tác vụ đang chạy và thời gian đã chạy.

### 5.2. Tổng quan
- **4 thẻ thống kê:** Đang chờ / Đã lên lịch / Đã phát hành / Cần xử lý. Bấm vào thẻ để mở Hàng đợi đã lọc sẵn.
- **Biểu đồ lịch 14 ngày tới**, chia theo kênh.
- **Kênh hôm nay:** số video đã upload so với `daily_limit`.
- **Sắp phát hành** và **Hoạt động gần đây**.
- **Tiến trình upload** (trên cùng):
  - video đang xử lý, bước hiện tại, thanh %, dung lượng đã gửi, tốc độ, thời gian còn lại;
  - khi không có video nào đang chạy: số video đang chờ, kèm nhắc bấm **Upload** hoặc thời gian tới lượt Tự động kế tiếp;
  - cảnh báo các video **đã quá giờ đăng mà chưa upload**.

### 5.3. Kênh
- Mỗi kênh là một thẻ, gồm: uploader, layout, nguồn, giới hạn upload/ngày, **tiêu đề mẫu**, số tập tiếp theo, và công tắc bật/tắt kênh.
- Nút ✏️ mở hộp thoại sửa kênh với 3 tab:
  - **Chung:**
    - mã kênh, tên kênh, cách upload, cấu trúc nguồn;
    - Studio channel ID, category, tags, playlist;
    - **Upload tối đa/ngày**, made for kids;
    - **Mặc định: video có dùng AI**: giá trị mặc định của cột *Dùng AI* ở màn Quét nguồn.
  - **Tiêu đề:**
    - mẫu tiêu đề, nhãn `{part}`, số tập tiếp theo `{n}`, các chip mẫu nhanh;
    - nhập *Tiêu đề thử* để **xem trước** kết quả cuối cùng (≤ 100 ký tự);
    - mẫu mô tả.
  - **Nguồn & ánh xạ:**
    - thư mục local hoặc link Drive (dán link Drive thì ô Nguồn tự chuyển sang *Google Drive API*);
    - luật lấy file;
    - tùy chọn batch.
- **Kênh không có cấu hình lịch.** Giờ đăng được đặt riêng cho từng video ở màn Quét nguồn.
- Bấm **Lưu** để ghi vào `config\channels\<ma_kenh>.yaml`. Bản cũ được giữ ở `.yaml.bak`, nhưng chú thích trong file YAML sẽ mất.

### 5.4. Quét nguồn: chọn video và đặt giờ đăng
1. **Chọn kênh.** Tool đọc toàn bộ thư mục nguồn và liệt kê các video:
   - ☐ **chọn được**: video hợp lệ, chưa có trong hàng đợi;
   - ✅ **đã trong hàng đợi**: kèm số job, trạng thái và giờ đăng. Bật hoặc tắt công tắc *Ẩn video đã trong hàng đợi* để ẩn hay hiện nhóm này;
   - ⛔ **không dùng được**: thiếu video, hoặc batch sai dữ liệu. Lý do hiện ngay dưới tên video.
2. **Tick chọn** các video muốn đăng. Ô tick ở dòng tiêu đề bảng dùng để chọn hoặc bỏ chọn tất cả.
   - Video được chọn hiện ngay **tiêu đề cuối cùng** kèm **số tập dự kiến**. Số tập cấp theo thứ tự thư mục, chỉ tính các video được chọn.
3. **Cột "Dùng AI":** tick nếu video có nội dung **bị chỉnh sửa hoặc tạo bằng AI mà trông như thật**, ví dụ:
   - người thật nói hoặc làm điều họ không làm;
   - cảnh hoặc sự kiện thật bị chỉnh sửa;
   - cảnh trông như thật nhưng do AI tạo ra.

   Giá trị mặc định lấy theo cấu hình kênh. Nút **Đánh dấu AI / Bỏ AI** áp dụng cho tất cả video đang chọn.
   - API: tool gửi lên trường `status.containsSyntheticMedia`.
   - Studio: tool chọn mục *Altered content: Yes/No*. Nếu đã tick mà không tìm thấy mục này trên Studio, tool **dừng job** để không đăng video thiếu khai báo.
   - Layout batch: có thể khai sẵn `"contains_synthetic_media": true` cho từng video trong `metadata.json`.
4. **Đặt giờ đăng**, chọn một trong hai cách:
   - **Từng video:** sửa ô *Ngày đăng* và *Giờ* trên từng dòng;
   - **Xếp lịch nhanh:** nhập *Từ ngày*, *Khung giờ* (ví dụ `19:00` hoặc `12:00, 19:00`) và *Cách nhau (ngày)*, rồi bấm **Áp dụng**. Tool điền giờ cho các video đã chọn theo thứ tự thư mục. Sau đó vẫn sửa tay từng dòng được.
   - Nếu `project.json` hoặc `metadata.json` có sẵn `publishAt` / `publish_at`, giờ đó được điền sẵn.
5. Bấm **Đưa N video vào hàng đợi**.
   - Giờ đăng phải sau thời điểm hiện tại ít nhất `min_lead_minutes` phút (mặc định 10).
   - Có video trùng giờ đăng thì tool cảnh báo nhưng vẫn cho thêm.
6. Sang **Hàng đợi** kiểm tra (chi tiết job hiện *Dùng AI: Có/Không*), rồi bấm **Upload**.

Video **không được tick** thì không vào hàng đợi. Lần quét sau chúng vẫn hiện ra để bạn chọn.

> Dòng lệnh `ytauto scan` / `daemon` vẫn dùng khối `schedule` trong file YAML của kênh (nếu có) để tự xếp giờ và đưa **tất cả** video mới vào hàng đợi. Khi đã chọn video bằng giao diện thì không nên dùng `ytauto scan` hay daemon.

### 5.5. Hàng đợi
- Lọc theo **trạng thái** và **kênh**, tìm theo tiêu đề, sắp xếp theo giờ phát hành.
- **Bấm một dòng** để mở chi tiết:
  - tab **Chi tiết**: sửa tiêu đề (≤ 100 ký tự), mô tả, **ngày và giờ phát hành** (cho các job chưa upload), xem file nguồn, link YouTube, metadata;
  - tab **Lịch sử**: timeline từng bước SCAN → DOWNLOAD → UPLOAD → THUMBNAIL → VERIFY…;
  - các nút xử lý:

    | Trạng thái | Nút |
    |---|---|
    | `FAILED` | **Retry** |
    | `PENDING` / `FAILED` / `VALIDATION_FAILED` | **Bỏ qua** |
    | `UPLOAD_UNKNOWN` | **Đã có trên kênh…** (dán link hoặc ID video) hoặc **Chưa upload → chờ lại** |
- Tick nhiều dòng để **Retry** hoặc **Bỏ qua** hàng loạt.

### 5.5b. Kiểm tra trước khi upload
- **Hàng đợi → nút Kiểm tra**: kiểm tra các dòng đang tick. Nếu không tick dòng nào, tool kiểm tra mọi job *Chờ / Lỗi / Cần đối soát*. Cột **Kiểm tra** hiện ✅ / ⚠️ / ❌. Rê chuột vào biểu tượng để xem lý do.
- **Bấm vào một job → tab Kiểm tra** (mở sẵn khi vào job): ảnh **xem trước thumbnail**, tiêu đề cuối cùng, và danh sách kiểm tra:

| Nhóm | Kiểm tra gì |
|---|---|
| Kênh | Kênh còn trong cấu hình, đang bật hay tắt, cách upload |
| Đăng nhập | Studio: đã `ytauto login` (có profile), hoặc trình duyệt CDP đang mở. API: có token. Thiếu Studio channel ID thì cảnh báo |
| Video | File còn tồn tại; đọc/tải được (Drive for desktop chưa offline, file trong thùng rác Drive); không rỗng; đúng định dạng video |
| Thumbnail | Có file; định dạng JPG/PNG/GIF/BMP; **≤ 2MB**; kích thước px; tỉ lệ 16:9; rộng ≥ 640px |
| Tiêu đề | Không trống, ≤ 100 ký tự, không có `<` `>` |
| Mô tả | ≤ 5000 byte (tiếng Việt có dấu tốn 2–3 byte/ký tự), không có `<` `>` |
| Tags | Tổng ≤ 500 ký tự |
| Giờ đăng | Còn bao lâu nữa; cảnh báo nếu đã quá giờ (sẽ bị dời sang ngày hôm sau) |
| Khai báo | Dùng AI, Dành cho trẻ em |

- Nút **Copy kết quả** và nút copy cạnh dòng lỗi giúp bạn gửi nhanh thông tin khi cần hỗ trợ.
- **Lúc upload, Runner tự chạy bước kiểm tra này trước.** Job có ❌ sẽ **không được upload**, chuyển sang *Lỗi* kèm lý do "Kiểm tra trước: …". Mục ⚠️ chỉ ghi vào log, video vẫn được upload. Sửa xong lỗi thì bấm **Retry**.

### 5.6. Nhật ký
Log thời gian thực của mọi tác vụ. Log đầy đủ nằm ở `logs\ytauto.log`. Ảnh lỗi của Studio nằm ở `logs\studio\`.

## 6. Sử dụng dòng lệnh
```powershell
ytauto --help                     # danh sách lệnh
ytauto channels                   # các kênh + số tập tiếp theo
ytauto preview <kenh> -n 3        # xem trước, không ghi gì
ytauto scan [kenh]                # quét → hàng đợi
ytauto list [-s FAILED] [-c kenh] # xem hàng đợi
ytauto edit 12 -t "Tiêu đề" -p "2026-12-25 19:00"   # --skip để bỏ qua
ytauto run [-c kenh] [-m 1]       # upload
ytauto sync                       # đối soát + xác minh lịch
ytauto history 12                 # lịch sử job
ytauto retry 12 | --all-failed
ytauto resolve 12 --video-id <ID> | --not-uploaded
ytauto set-episode <kenh> 20
ytauto quota | statuses | backup | version
ytauto login | auth <kenh> | auth _drive
ytauto ui | daemon | install-browser | init
```

## 7. Quy trình hằng ngày
**Lần đầu với một kênh:**
1. Mở **Quét nguồn**, tick 1 video, đặt giờ đăng, kiểm tra tiêu đề cuối cùng.
2. Bấm *Đưa vào hàng đợi*.
3. Mở **Hàng đợi** và kiểm tra.
4. Chạy thử `ytauto run -m 1` trên kênh phụ.
5. Bấm **Sync**, rồi xem *Lịch sử* của job.

**Hằng ngày:**
1. Đưa video mới vào thư mục kênh trên Drive hoặc máy.
2. Vào **Quét nguồn**, tick các video cần đăng, xếp giờ, rồi đưa vào hàng đợi.
3. Bật **Tự động** (upload + sync theo chu kỳ), hoặc tự bấm **Upload → Sync**.
4. Mở **Tổng quan** và xử lý các job ở thẻ **Cần xử lý**.

## 8. Trạng thái và chống đăng trùng
```
scan → PENDING → DOWNLOADING → UPLOADING → UPLOADED → (verify) → SCHEDULED → (tới giờ) → PUBLISHED
         │                         └─ ngắt giữa chừng → UPLOAD_UNKNOWN → (sync) → UPLOADED | PENDING
         ├→ FAILED (retry ≤ max_retries)
VALIDATION_FAILED (batch sai dữ liệu)        SKIPPED (bỏ qua)
```
| Trạng thái | Ý nghĩa / việc cần làm |
|---|---|
| PENDING | Chờ upload |
| UPLOADED | Đã có video, chưa xác minh lịch, bấm **Sync** |
| SCHEDULED | Lịch đã xác minh: private + `publishAt` khớp |
| PUBLISHED | Đã public |
| FAILED | Xem lỗi, sửa rồi **Retry** |
| UPLOAD_UNKNOWN | Chưa rõ YouTube đã nhận video chưa, bấm **Sync**, hoặc xử lý tay trong chi tiết job |
| VALIDATION_FAILED | Sửa `metadata.json` rồi **Quét** lại |

Nguyên tắc chống đăng trùng:
- Ngay khi có `video_id`, tool lưu vào DB. Job đã có `video_id` thì **không bao giờ upload lại**.
- **API:** tool lưu phiên resumable. Khi lỗi hoặc restart, tool **tiếp tục phiên cũ**, không tạo video mới.
- Khi gặp `UPLOAD_UNKNOWN`, tool đối soát với playlist uploads của kênh rồi mới quyết định có upload lại hay không.

## 9. Dữ liệu và sao lưu
| Đường dẫn | Nội dung |
|---|---|
| `data\ytauto.db` | SQLite: `jobs`, `history`, `counters` (số tập), `quota_log`, `daily_uploads` |
| `data\backups\` | Bản sao lưu: `ytauto backup`, daemon tự chạy khoảng 3h sáng, giữ 14 bản |
| `config\` | Cấu hình chung và cấu hình kênh |
| `secrets\` | `client_secret.json`, token OAuth. **Không chia sẻ, không commit** |
| `browser-profile\` | Phiên đăng nhập YouTube cho Studio. **Không chia sẻ** |
| `logs\` | `ytauto.log`, ảnh lỗi Studio |
| `cache\` | Video tạm tải từ Drive API, tự xóa sau khi upload |

Muốn xem DB, mở bằng DB Browser for SQLite hoặc DBeaver (chế độ chỉ đọc khi tool đang chạy). Đừng copy tay file `.db` khi tool đang chạy, hãy dùng `ytauto backup`.

## 10. Build bản phát hành
```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1             # test → wheel → exe
powershell -ExecutionPolicy Bypass -File .\build.ps1 -WheelOnly
```
| Kết quả trong `dist\` | Dùng khi |
|---|---|
| `ytauto-0.3.0-py3-none-any.whl` | Máy đích có Python: `pip install "ytauto-0.3.0-py3-none-any.whl[all]"` |
| `ytauto-0.3.0-win64.zip` | Máy đích không có Python. Gói gồm `ytauto.exe`, `start-ui.bat`, `run-daemon.bat` |

Nếu test lỗi, build sẽ dừng. Khi lên phiên bản mới, tăng `version` trong `pyproject.toml` và `ytauto\__init__.py`.

## 11. Video đã tới giờ hẹn nhưng chưa đăng
Kiểm tra lần lượt:

| Kiểm tra | Ở đâu | Nếu đúng như vậy thì… |
|---|---|---|
| Job vẫn **Chờ** (PENDING) | Hàng đợi | Video **chưa được upload**. Tool chỉ upload khi bạn bấm **Upload**, khi bật **Tự động**, hoặc khi chạy `ytauto daemon`. Lúc upload, giờ đăng đã qua nên tool tự dời sang **cùng giờ ngày hôm sau**. Muốn đăng ngay hôm nay: mở job, đặt giờ mới cách hiện tại ít nhất 10 phút, rồi bấm Upload |
| Job **Đang upload** | Tổng quan → *Tiến trình upload* | Video đang lên YouTube, xem % và thời gian còn lại. YouTube chỉ phát hành sau khi upload xong |
| Job **Lỗi** / **Cần đối soát** | Hàng đợi → chi tiết → Lịch sử | Xem lỗi. Sửa rồi bấm Retry, hoặc **Sync** |
| Job **Đã upload** / **Đã lên lịch** | Studio → Content | Kiểm tra cột Visibility. Nếu là **Private** mà không có lịch hẹn và bạn dùng uploader API: project chưa qua audit, YouTube khóa private |
| Đã lên lịch đúng giờ nhưng vẫn chưa public | Studio | YouTube có thể trễ vài phút. Video chưa xử lý xong (Processing) cũng có thể bị lùi giờ |

**Nhật ký** ghi từng bước của mỗi lượt upload:
```
📋 Hàng đợi: 4 chờ, 1 lỗi sẽ thử lại · tối đa 10 video lượt này
   • #8 [enigmas] đăng 20/12 16:40  ⚠ ĐÃ QUA GIỜ → sẽ dời sang ngày mai · …
▶ #8 [enigmas/studio] …
   giờ đăng 21/12/2026 16:40 · nguồn gdrive
  ⬇ Tải video từ Drive · 45% · 360MB/800MB · 12MB/s · còn ~0m37s
  ✓ file sẵn sàng: 800MB trong 1m05s (12.3MB/s)
  • Mở YouTube Studio · • Điền tiêu đề / mô tả · • Đặt thumbnail · • Đặt lịch phát hành: 21/12/2026 16:40
  ⬆ Uploading 40% … (đã chờ 95s)
  ✓ upload xong trong 3m12s · tổng 4m30s
✅ #8 … → 21/12 16:40
```
Log đầy đủ nằm ở `logs\ytauto.log`.

## 12. Xử lý sự cố
| Hiện tượng | Xử lý |
|---|---|
| `SelectorError` / timeout ở Studio | Xem ảnh trong `logs\studio\`, sửa `ytauto\uploaders\selectors.py` |
| Kẹt ở bước Schedule | Studio chưa ở English (US), hoặc múi giờ tài khoản khác `timezone` |
| "Chưa đăng nhập" | `ytauto login`, hoặc đăng nhập lại trên Cốc Cốc (cdp) |
| `Token ... không hợp lệ` | `ytauto auth <kenh>` |
| Video API bị khóa private / mất `publishAt` | Project chưa qua audit |
| `QuotaError` | Chờ reset khoảng 15h VN, hoặc chuyển kênh sang `uploader: studio` |
| `UPLOAD_UNKNOWN` | **Sync**. Kênh studio không có token thì kiểm tra Studio rồi xử lý trong chi tiết job |
| `VALIDATION_FAILED` | Xem lỗi trong Quét nguồn hoặc Hàng đợi, sửa `metadata.json`, rồi Quét lại |
| File trên `G:\` báo lỗi đọc | Bật *Available offline* cho thư mục trong Drive for desktop |
| UI báo "Đang chạy: …" | Đợi tác vụ xong, hoặc bấm ⏹ |
| Cổng 8080 bị chiếm | `ytauto ui --port 8090` |

## 13. Cấu trúc mã nguồn
```
ytauto/
├── cli.py            # lệnh dòng lệnh (Typer)
├── config.py         # cấu hình YAML (Pydantic)
├── sources/          # local.py, gdrive.py
├── mapping.py        # layout folder: luật lấy file
├── batch.py          # layout batch: đọc + validate metadata.json
├── title.py          # mẫu tiêu đề / mô tả
├── scheduler.py      # sinh giờ đăng
├── scanner.py        # quét nguồn → job
├── store.py          # SQLite: jobs, history, counters, quota
├── runner.py         # xử lý hàng đợi, chống trùng
├── sync.py           # đối soát + xác minh lịch
├── youtube_api.py    # đọc YouTube API
├── uploaders/        # studio.py + selectors.py, api.py
└── ui/               # app.py (NiceGUI), controller.py, theme.py
tests/                # pytest -q
```

> Tự động hóa giao diện YouTube Studio có thể vi phạm điều khoản của YouTube. Nên thử trên kênh phụ và giữ `gap_sec` / `daily_limit` ở mức hợp lý.
