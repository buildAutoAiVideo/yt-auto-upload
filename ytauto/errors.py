class YtAutoError(Exception):
    """Lỗi chung."""

class DailyLimitError(YtAutoError):
    """Kênh đã chạm giới hạn upload trong ngày, dời job sang ngày sau."""

class QuotaError(YtAutoError):
    """Hết quota YouTube Data API của project."""

class SelectorError(YtAutoError):
    """Không tìm thấy phần tử trên Studio, nhiều khả năng YouTube đã đổi giao diện."""
