# yt-auto-upload (ytauto)

Tool Python tự động đăng video YouTube từ thư mục dự án (local / Google Drive):
- ghép tiêu đề theo mẫu của từng kênh,
- xếp lịch phát hành,
- upload bằng **YouTube Studio (Playwright)** hoặc **YouTube Data API v3**,
- xác minh lịch, chống đăng trùng,
- có **giao diện web** và **CLI**.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\Activate.ps1
ytauto ui        # http://localhost:8080
```

Hướng dẫn đầy đủ: [HUONG_DAN.md](HUONG_DAN.md)
