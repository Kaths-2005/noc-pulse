"""Central logging setup.

One rotating file per category + a combined activity.log used by the dashboard
activity panel. Only counts and ids are logged - never raw data rows.
"""
import logging
from logging.handlers import RotatingFileHandler

import config

CATEGORIES = ["ingestion", "duplicates", "late", "traffic", "incidents",
              "sleeping", "api", "errors", "performance"]
_FMT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_configured = False


def setup_logging(log_dir=None):
    """Create handlers once. Safe to call many times."""
    global _configured
    if _configured:
        return
    log_dir = log_dir or config.LOG_DIR
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter(_FMT)

    def rotating(name, level=logging.DEBUG):
        h = RotatingFileHandler(log_dir / name, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(fmt)
        h.setLevel(level)
        return h

    activity = rotating("activity.log", logging.INFO)
    root = logging.getLogger("noc")
    root.setLevel(logging.DEBUG)
    root.propagate = False
    root.addHandler(activity)                       # everything INFO+ also goes here
    root.addHandler(rotating("errors.log", logging.WARNING))   # all warnings/errors
    for cat in CATEGORIES:
        lg = logging.getLogger(f"noc.{cat}")
        lg.addHandler(rotating(f"{cat}.log"))
    _configured = True


def get_logger(category):
    """get_logger('ingestion') -> logger writing to logs/ingestion.log + activity.log"""
    if category not in CATEGORIES:
        raise ValueError(f"unknown log category {category!r}")
    setup_logging()
    return logging.getLogger(f"noc.{category}")


def read_recent_activity(n=50):
    """Last n lines of activity.log (newest last) for the dashboard / API."""
    path = config.LOG_DIR / "activity.log"
    if not path.exists():
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    return [l.rstrip("\n") for l in lines[-n:]]
