"""Central logging: console + daily-rotated files in the logs directory.

- <log_dir>/portal.log   — everything (app + UniFi), rolls to portal-YYYY-MM-DD.log
- <log_dir>/unifi.log    — UniFi traffic only, rolls to unifi-YYYY-MM-DD.log

The UniFi logger also propagates to the root logger, so its lines appear in
portal.log and on the console too.
"""
import logging
import os
from logging.handlers import TimedRotatingFileHandler

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_CONFIGURED = "_portal_handler"


def _daily_namer(default_name: str) -> str:
    # ".../portal.log.2026-07-28" -> ".../portal-2026-07-28.log"
    head, _, date = default_name.rpartition(".")
    base = head[:-4] if head.endswith(".log") else head
    return f"{base}-{date}.log"


def _daily_handler(path: str, backup_count: int) -> TimedRotatingFileHandler:
    h = TimedRotatingFileHandler(path, when="midnight", backupCount=backup_count,
                                 encoding="utf-8", utc=False)
    h.setFormatter(logging.Formatter(_FORMAT))
    h.suffix = "%Y-%m-%d"
    h.namer = _daily_namer
    setattr(h, _CONFIGURED, True)
    return h


def configure_logging(log_dir: str = "logs", level=logging.INFO, backup_count: int = 30) -> str:
    os.makedirs(log_dir, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)

    if not any(getattr(h, _CONFIGURED, False) for h in root.handlers):
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter(_FORMAT))
        setattr(console, _CONFIGURED, True)
        root.handlers = [console, _daily_handler(os.path.join(log_dir, "portal.log"), backup_count)]

    # Dedicated UniFi log file (still propagates to root -> console + portal.log).
    ulog = logging.getLogger("app.unifi")
    if not any(getattr(h, _CONFIGURED, False) for h in ulog.handlers):
        ulog.addHandler(_daily_handler(os.path.join(log_dir, "unifi.log"), backup_count))

    logging.getLogger(__name__).info(
        "Logging to console, %s/portal.log and %s/unifi.log (daily rotation).", log_dir, log_dir)
    return log_dir
