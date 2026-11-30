"""Qt binding shim.

The modern build uses PySide6 (Qt 6, Windows 10/11).  The legacy build uses
PySide2 (Qt 5.15, Windows 7 SP1+).  All UI modules import Qt names from here so
the same source works with either binding.  QtWebEngine is optional: when it is
missing (or fails to initialise) the reader falls back to QTextBrowser.
"""
from __future__ import annotations

import os

QT_API = None
try:  # pragma: no cover - import selection
    if os.environ.get("FFA_QT_API", "").lower() == "pyside2":
        raise ImportError("forced pyside2")
    from PySide6 import QtCore, QtGui, QtWidgets  # noqa: F401
    from PySide6.QtCore import Qt, Signal, Slot, QObject, QThread, QTimer, QSize, QRect, QPoint, QUrl  # noqa: F401
    from PySide6.QtGui import QAction, QShortcut  # noqa: F401
    QT_API = "pyside6"
except ImportError:  # pragma: no cover
    from PySide2 import QtCore, QtGui, QtWidgets  # noqa: F401
    from PySide2.QtCore import Qt, Signal, Slot, QObject, QThread, QTimer, QSize, QRect, QPoint, QUrl  # noqa: F401
    from PySide2.QtWidgets import QAction, QShortcut  # noqa: F401
    QT_API = "pyside2"

HAS_WEBENGINE = False
QWebEngineView = QWebEnginePage = QWebEngineProfile = QWebEngineScript = QWebEngineSettings = None
if os.environ.get("FFA_NO_WEBENGINE") != "1":
    try:  # pragma: no cover
        if QT_API == "pyside6":
            from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F811
            from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile,  # noqa: F811
                                                 QWebEngineScript, QWebEngineSettings)
        else:
            from PySide2.QtWebEngineWidgets import (QWebEngineView, QWebEnginePage,  # noqa: F811
                                                    QWebEngineProfile, QWebEngineScript,
                                                    QWebEngineSettings)
        HAS_WEBENGINE = True
    except Exception:
        HAS_WEBENGINE = False


def exec_(obj, *args):
    """Call exec()/exec_() portably."""
    fn = getattr(obj, "exec", None) or getattr(obj, "exec_")
    return fn(*args)
