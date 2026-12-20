from .base import Uploader, UploadRequest

def make_uploader(kind: str, cfg, store):
    if kind == "api":
        from .api import ApiUploader
        return ApiUploader(cfg, store)
    from .studio import StudioUploader
    return StudioUploader(cfg)
