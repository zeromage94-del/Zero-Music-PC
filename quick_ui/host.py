"""Mounting the QML screens inside the existing MainWindow.

If anything goes wrong while loading QML (missing module, old GPU driver, QML error), the
classic screen stays in place and the reason goes to the app log: nothing is lost.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QScrollArea, QStackedWidget, QWidget

QML_DIR = Path(__file__).resolve().parent / 'qml'


def quick_ui_enabled(settings) -> bool:
    """Qt Quick screens are on by default; ZM_CLASSIC_UI=1 or the setting turns them off."""
    if os.environ.get('ZM_CLASSIC_UI', '').strip() == '1':
        return False
    return str(settings.value('quickUi', 'true')) == 'true'


class _VisibilityWatch(QObject):
    """Tells a bridge when its QML view is on screen, so it only works while visible."""

    def __init__(self, view: QWidget, bridge):
        super().__init__(view)
        self._bridge = bridge
        view.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802 - Qt API
        if ev.type() == QEvent.Show:
            self._bridge.set_active(True)
        elif ev.type() == QEvent.Hide:
            self._bridge.set_active(False)
        return False


def _make_view(provider, context: dict, qml_file: str, log):
    from PySide6.QtQuickWidgets import QQuickWidget

    view = QQuickWidget()
    view.setResizeMode(QQuickWidget.SizeRootObjectToView)
    view.setClearColor(QColor('#08080a'))
    view.setMinimumSize(320, 240)
    view.engine().addImageProvider('zm', provider)
    ctx = view.rootContext()
    for name, value in context.items():
        ctx.setContextProperty(name, value)
    view.setSource(QUrl.fromLocalFile(str(QML_DIR / qml_file)))
    if view.status() != QQuickWidget.Ready:
        errs = '; '.join(e.toString() for e in view.errors()) or str(view.status())
        log(f'Interface Qt Quick indisponível ({qml_file}): {errs}. Usando a tela clássica.')
        view.deleteLater()
        return None
    return view


def _swap_in(classic: QWidget, view: QWidget) -> QStackedWidget:
    """Put ``view`` where ``classic`` was; ``classic`` stays alive (hidden) as the state holder."""
    holder = QStackedWidget()
    holder.setObjectName('quickholder')
    sa = None
    p = classic.parentWidget()
    while p is not None:
        if isinstance(p, QScrollArea):
            sa = p
            break
        p = p.parentWidget()
    if sa is not None and sa.widget() is classic:
        sa.takeWidget()
        holder.addWidget(classic)
        holder.addWidget(view)
        sa.setWidget(holder)
    else:
        parent_stack = classic.parentWidget()
        while parent_stack is not None and not isinstance(parent_stack, QStackedWidget):
            parent_stack = parent_stack.parentWidget()
        idx = parent_stack.indexOf(classic)
        parent_stack.removeWidget(classic)
        holder.addWidget(classic)
        holder.addWidget(view)
        parent_stack.insertWidget(idx, holder)
    holder.setCurrentWidget(view)
    return holder


def install_now_playing(win, icon_factory, reduced_motion: bool, log=print) -> bool:
    """Replace the Now Playing screen with the QML one. Returns False (classic kept) on failure."""
    try:
        from .bridge import NowPlayingBridge, PixmapProvider

        provider = PixmapProvider(icon_factory)
        bridge = NowPlayingBridge(win, provider)
        view = _make_view(provider, {'np': bridge, 'zmReducedMotion': bool(reduced_motion)}, 'NowPlaying.qml', log)
        if view is None:
            return False
        win._quick_provider = provider
        win._np_bridge = bridge
        win._np_quick = view
        win._np_quick_holder = _swap_in(win.now_playing_page, view)
        _VisibilityWatch(view, bridge)
        bridge.refresh()
        return True
    except Exception as exc:  # never block the app because of the new UI
        log(f'Interface Qt Quick indisponível: {exc}. Usando a tela clássica.')
        return False


def check_qml_files() -> list[str]:
    """Compile every QML screen (imports included) without showing it. Returns the errors.

    Used by ``--build-check`` so a package missing a Qt Quick module fails the build
    instead of silently falling back to the classic screens on users' PCs.
    """
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    errors: list[str] = []
    engine = QQmlEngine()
    files = sorted(QML_DIR.glob('*.qml'))
    if not files:
        return [f'nenhum arquivo QML em {QML_DIR}']
    for f in files:
        comp = QQmlComponent(engine, QUrl.fromLocalFile(str(f)))
        if comp.status() != QQmlComponent.Ready:
            errors.append(f'{f.name}: ' + '; '.join(e.toString() for e in comp.errors()))
    return errors
