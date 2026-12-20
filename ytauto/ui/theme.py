"""Giao diện: màu, font, CSS dùng chung."""
from nicegui import ui

PRIMARY = "#6366F1"     # indigo
STATUS_COLOR = {
    "PENDING": "amber-7", "DOWNLOADING": "cyan-7", "UPLOADING": "light-blue-7", "UPLOAD_UNKNOWN": "purple-6",
    "UPLOADED": "blue-6", "SCHEDULED": "teal-6", "PUBLISHED": "green-7", "FAILED": "red-6",
    "VALIDATION_FAILED": "deep-orange-7", "SKIPPED": "grey-6",
}
STATUS_LABEL = {
    "PENDING": "Chờ", "DOWNLOADING": "Đang tải", "UPLOADING": "Đang upload", "UPLOAD_UNKNOWN": "Cần đối soát",
    "UPLOADED": "Đã upload", "SCHEDULED": "Đã lên lịch", "PUBLISHED": "Đã phát hành", "FAILED": "Lỗi",
    "VALIDATION_FAILED": "Sai dữ liệu", "SKIPPED": "Bỏ qua",
}

CSS = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
 :root { --radius: 14px; }
 body, .q-field, .q-table { font-family: 'Inter', system-ui, sans-serif !important; }
 body { background: #F5F6FA; }
 body.body--dark { background: #0F1117; }
 .card { border-radius: var(--radius) !important; box-shadow: 0 1px 2px rgba(16,24,40,.04), 0 1px 3px rgba(16,24,40,.06) !important;
         border: 1px solid rgba(16,24,40,.06); }
 .body--dark .card { background: #171A23 !important; border-color: rgba(255,255,255,.06); box-shadow: none !important; }
 .app-header { background: #FFFFFF !important; color: #111827 !important; }
 .body--dark .app-header { background: #171A23 !important; color: #E5E7EB !important; border-color: rgba(255,255,255,.06) !important; }
 .body--dark .q-drawer { background: #12151C !important; }
 .muted { color: #6B7280; } .body--dark .app-header { background: #FFFFFF !important; color: #111827 !important; }
 .body--dark .app-header { background: #171A23 !important; color: #E5E7EB !important; border-color: rgba(255,255,255,.06) !important; }
 .body--dark .q-drawer { background: #12151C !important; }
 .muted { color: #9CA3AF; }
 .stat-value { font-size: 28px; font-weight: 700; line-height: 1.1; }
 .stat-label { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; }
 .nav-item { border-radius: 10px; margin: 2px 8px; }
 .nav-item.active { background: rgba(99,102,241,.12); color: #6366F1; font-weight: 600; }
 .q-table th { font-weight: 600 !important; text-transform: uppercase; font-size: 11px !important; letter-spacing: .05em; }
 .mono { font-family: ui-monospace, 'Cascadia Code', Consolas, monospace; font-size: 12.5px; }
 .preview-box { background: rgba(99,102,241,.08); border: 1px dashed rgba(99,102,241,.5); border-radius: 10px; padding: 10px 14px; font-weight: 600; }
 .log-box { background: #0B0D12 !important; color: #C9F7D5 !important; border-radius: var(--radius); }
 .sticky-bar { background: linear-gradient(to top, #F5F6FA 70%, transparent); z-index: 5; }
 .body--dark .sticky-bar { background: linear-gradient(to top, #0F1117 70%, transparent); }
 .pulse { animation: pulse 1.6s infinite; } @keyframes pulse { 50% { opacity: .45; } }
</style>
"""

def apply():
    ui.add_head_html(CSS)
    ui.colors(primary=PRIMARY, secondary="#0EA5E9", accent="#A855F7", positive="#16A34A",
              negative="#DC2626", warning="#F59E0B", info="#0EA5E9")
