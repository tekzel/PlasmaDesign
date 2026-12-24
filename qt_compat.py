"""
Qt compatibility layer: uses PySide6 if QtWidgets is available,
otherwise seamlessly uses PyQt5 (preinstalled on the system).
"""

try:
    from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets
    from PySide6.QtCore import Signal
    QT_BACKEND = "PySide6"
except ImportError:
    from PyQt5 import QtCore, QtGui, QtNetwork, QtWidgets
    from PyQt5.QtCore import pyqtSignal as Signal
    QT_BACKEND = "PyQt5"


def exec_dialog(dlg):
    """Cross-compatible dialog exec()."""
    if hasattr(dlg, "exec"):
        return dlg.exec()
    return dlg.exec_()


def exec_app(app):
    """Cross-compatible QApplication exec()."""
    if hasattr(app, "exec"):
        return app.exec()
    return app.exec_()


def mouse_pos_f(event):
    """Return QPointF position for mouse events across Qt5/Qt6."""
    if hasattr(event, "position"):
        return event.position()
    return QtCore.QPointF(event.pos())
