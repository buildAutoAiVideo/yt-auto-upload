"""Selector YouTube Studio (giao diện English). Studio đổi UI thì chỉ sửa file này.
Playwright CSS tự xuyên shadow DOM."""
CREATE_BTN       = "ytcp-button#create-icon, #create-icon"
UPLOAD_MENU_ITEM = "tp-yt-paper-item#text-item-0"
FILE_INPUT       = "ytcp-uploads-file-picker input[type=file], ytcp-uploads-dialog input[type=file]"
# Nhãn hiển thị (EN + VI) dùng làm dự phòng khi selector id đổi
CREATE_NAMES     = ["Create", "Tạo"]
UPLOAD_NAMES     = ["Upload videos", "Tải video lên"]
NEXT_NAMES       = ["Next", "Tiếp"]
SCHEDULE_NAMES   = ["Schedule", "Lên lịch", "Lên lịch đăng"]
DIALOG           = "ytcp-uploads-dialog"
TITLE_BOX        = "ytcp-social-suggestions-textbox#title-textarea #textbox"
DESC_BOX         = "ytcp-social-suggestions-textbox#description-textarea #textbox"
THUMB_INPUT      = "ytcp-thumbnail-uploader input[type=file], input#file-loader"
NOT_FOR_KIDS     = 'tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]'
FOR_KIDS         = 'tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_MFK"]'
# Mục "Altered content" trong Details (có thể nằm trong phần "Show more")
SHOW_MORE        = "ytcp-button#toggle-button"
ALTERED_YES      = 'tp-yt-paper-radio-button[name="VIDEO_HAS_ALTERED_CONTENT_YES"]'
ALTERED_NO       = 'tp-yt-paper-radio-button[name="VIDEO_HAS_ALTERED_CONTENT_NO"]'
NEXT_BTN         = "ytcp-button#next-button"
SCHEDULE_EXPAND  = "#second-container-expand-button"
DATE_TRIGGER     = "ytcp-text-dropdown-trigger#datepicker-trigger, #datepicker-trigger"
DATE_INPUT       = "ytcp-date-picker tp-yt-paper-input input"
TIME_INPUT       = "#time-of-day-container tp-yt-paper-input input"
TIME_OPTION      = "tp-yt-paper-item"
DONE_BTN         = "ytcp-button#done-button"
VIDEO_LINK       = "ytcp-video-info a.ytcp-video-info, ytcp-video-info a[href*='youtu']"
PROGRESS_LABEL   = "ytcp-video-upload-progress .progress-label, ytcp-video-upload-progress span.progress-label"
ERROR_AREA       = "ytcp-uploads-dialog .error-area, ytcp-uploads-dialog #error-message"
CLOSE_AFTER      = "ytcp-video-share-dialog ytcp-button#close-button, ytcp-uploads-still-processing-dialog ytcp-button#close-button"
DAILY_LIMIT_TEXT = "Daily upload limit reached"
