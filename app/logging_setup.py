"""Central logging: console + a daily-rotated file in the logs directory.

The active file is `<log_dir>/portal.log`; at midnight it rolls to
`<log_dir>/portal-YYYY-MM-DD.log` (kept for `backup_count` days). Every UniFi
request/response (app.unifi logger) lands here and on the console.
"""
import logging
import os
from logging.handlers import TimedRotatingFileHandler

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_CONFIGURED = "_portal_handler"


def _daily_namer(default_name: str) -> str:
    # default_name like ".../portal.log.2026-07-28" -> ".../portal-2026-07-28.log"
    head, _, date = default_name.rpartition(".")
    base = head[:-4] if head.endswith(".log") else head
    return f"{base}-{date}.log"


def configure_logging(log_dir: str = "logs", level=logging.INFO, backup_count: int = 30) -> str:
    os.makedirs(log_dir, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)

    # Don't stack duplicate handlers if called more than once.
    if any(getattr(h, _CONFIGURED, False) for h in root.handlers):
        return log_dir

    fmt = logging.Formatter(_FORMAT)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    setattr(console, _CONFIGURED, True)

    path = os.path.join(log_dir, "portal.log")
    fileh = TimedRotatingFileHandler(path, when="midnight", backupCount=backup_count,
                                     encoding="utf-8", utc=False)
    fileh.setFormatter(fmt)
    fileh.suffix = "%Y-%m-%d"
    fileh.namer = _daily_namer
    setattr(fileh, _CONFIGURED, True)

    # Replace any bootstrap handlers (e.g. basicConfig) with ours.
    root.handlers = [console, fileh]
    logging.getLogger(__name__).info("Logging to console and %s (daily rotation).", path)
    return log_dir
