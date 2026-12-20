from .base import Entry, SourceAdapter

def make_source(cfg, ch):
    if ch.source.type == "local":
        from .local import LocalSource
        return LocalSource(ch.source.root)
    from .gdrive import DriveSource
    return DriveSource(ch.source.folder, cfg)
