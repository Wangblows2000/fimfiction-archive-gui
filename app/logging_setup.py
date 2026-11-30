from __future__ import annotations

import logging
import logging.handlers
import sys
import threading

from . import paths


def setup_logging(level=logging.INFO) -> None:
    root = logging.getLogger()
    if getattr(root, "_ffa_configured", False):
        return
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(paths.log_path(), maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr is not None:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        sh.setLevel(logging.WARNING)
        root.addHandler(sh)
    root._ffa_configured = True  # type: ignore[attr-defined]

    def excepthook(exc_type, exc, tb):
        logging.getLogger("crash").critical("Unhandled exception", exc_info=(exc_type, exc, tb))
    sys.excepthook = excepthook
    if hasattr(threading, "excepthook"):
        def thook(args):
            logging.getLogger("crash").critical("Unhandled thread exception in %s", args.thread,
                                                exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        threading.excepthook = thook
