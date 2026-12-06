"""Mounting the QML screens inside the existing MainWindow.

If anything goes wrong while loading QML (missing module, old GPU driver, QML error), the
classic screen stays in place and the reason goes to the app log: nothing is lost.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import QScrollArea, QSizePolicy, QStackedWidget, QWidget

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


def _make_view(provider, context: dict, qml_file: str, log, transparent: bool = False, min_size=(320, 240)):
    from PySide6.QtQuickWidgets import QQuickWidget

    view = QQuickWidget()
    view.setResizeMode(QQuickWidget.SizeRootObjectToView)
    if transparent:   # bars drawn over the window's own background
        view.setAttribute(Qt.WA_AlwaysStackOnTop)
        view.setClearColor(Qt.transparent)
    else:
        view.setClearColor(QColor('#08080a'))
    view.setMinimumSize(*min_size)
    view.engine().addImageProvider('zm', provider.sibling())   # the engine owns (and deletes) it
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
    # the hidden classic page must not impose its (tall) minimum size on the QML page
    classic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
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


def _shell_spec(win, tabs: dict):
    """Widgets mirrored by the shell bridge, plus the actions and extra values QML uses."""
    widgets = {
        # top bar
        'back': 'nav_back_btn', 'forward': 'nav_fwd_btn', 'omni': 'omni_input',
        'status': 'top_status_dot', 'tidal': 'top_tidal_btn',
        # sidebar
        'collapse': 'side_collapse_btn', 'playlists': 'sidebar_playlists_list',
        'queueLbl': 'sidebar_queue_lbl', 'openLast': 'right_open_last_btn',
        # player bar
        'title': 'bottom_title', 'sub': 'bottom_sub', 'shuffle': 'bottom_shuffle_btn',
        'repeat': 'bottom_repeat_btn', 'fav': 'bottom_fav_btn', 'sleep': 'bottom_sleep_btn',
        'audio': 'bottom_audio_btn', 'vol': 'bottom_vol_slider', 'quality': 'bottom_quality_pill',
        'queueBox': 'bottom_queue_box', 'qdot': 'bottom_status_dot', 'speed': 'bottom_speed_pill',
        'progress': 'bottom_progress', 'qpause': 'bottom_pause_btn',
    }

    def nav_items():
        out, last = [], None
        sections = getattr(win, 'nav_sections', None) or [''] * len(win.nav_buttons)
        for i, b in enumerate(win.nav_buttons):
            sec = sections[i] if i < len(sections) else ''
            out.append({'text': b.text().replace('&&', '&'), 'icon': getattr(b, 'icon_kind', '') or 'home',
                        'checked': b.isChecked(), 'header': sec if (sec and sec != last) else ''})
            last = sec
        return out

    def queue_paused():
        ev = getattr(win, 'pause_event', None)
        return bool(ev is not None and ev.is_set())

    def sleep_menu():
        menu = getattr(win, '_sleep_menu', None)
        if menu is None:
            win.bottom_sleep_btn.click()
            return
        win._update_sleep_btn()
        menu.exec(QCursor.pos() - QPoint(0, menu.sizeHint().height() + 8))

    mute_state = {'prev': 0}

    def mute_toggle():
        sl = win.bottom_vol_slider
        if sl.value() > 0:
            mute_state['prev'] = sl.value()
            sl.setValue(0)
        else:
            sl.setValue(mute_state['prev'] or 60)

    def nav(i):
        i = int(i)
        if 0 <= i < len(win.nav_buttons):
            win.nav_buttons[i].click()

    actions = {
        'home': lambda: win._switch(tabs['home']),
        'settings': lambda: win._switch(tabs['settings']),
        'folder': win.pick_download_folder,
        'refreshPlaylists': win._load_sidebar_tidal_playlists,
        'nav': nav,
        'cancelQueue': win.cancel,
        'sleepMenu': sleep_menu,
        'muteToggle': mute_toggle,
        'mini': win.toggle_mini_player,
        'lyrics': lambda: win._open_now_playing_mode('lyrics'),
        'fullscreen': win._toggle_now_playing_fullscreen,
    }
    values = {
        'nav': nav_items,
        'compact': lambda: bool(getattr(win, '_side_compact', False)),
        'queuePaused': queue_paused,
    }
    return widgets, actions, values


def install_shell(win, icon_factory, line_icon_factory, brand_pixmap, tabs: dict, reduced_motion: bool,
                  log=print) -> bool:
    """Replace the top bar, the sidebar contents and the player bar with QML views.

    The classic widgets stay alive (hidden) as the state holders; on any failure nothing is
    swapped and the classic bars stay. Returns True when the QML bars are in place.
    """
    try:
        from .bridge import NowPlayingBridge, PixmapProvider, WidgetsBridge

        provider = getattr(win, '_quick_provider', None)
        if provider is None:
            provider = PixmapProvider(icon_factory, line_icon_factory)
        else:
            provider._line_icon_factory = line_icon_factory
        np = getattr(win, '_np_bridge', None) or NowPlayingBridge(win, provider)
        if brand_pixmap is not None:
            provider.set_pixmap('brand', brand_pixmap)
        widgets, actions, values = _shell_spec(win, tabs)
        shell = WidgetsBridge(win, provider, widgets, actions, values, poll_ms=250)
        ctx = {'shell': shell, 'np': np, 'zmReducedMotion': bool(reduced_motion)}

        views = {}
        for key, qml, size in (('top', 'TopBar.qml', (320, 40)), ('side', 'Sidebar.qml', (60, 200)),
                               ('bottom', 'PlayerBar.qml', (320, 60))):
            v = _make_view(provider, ctx, qml, log, transparent=True, min_size=size)
            if v is None:
                for done in views.values():
                    done.deleteLater()
                return False
            views[key] = v

        # top bar: same slot in the window layout, same fixed height
        outer = win._outer_layout
        top_classic = win._topbar_frame
        views['top'].setFixedHeight(top_classic.height() or 52)
        outer.replaceWidget(top_classic, views['top'])
        top_classic.hide()
        win._classic_topbar = top_classic
        win._topbar_frame = views['top']   # _switch hides/shows it on the Now Playing screen

        # sidebar: the frame (width, compact mode, visibility) stays; only its contents change
        side_scroll = win._side_scroll
        win._sidebar_frame.layout().replaceWidget(side_scroll, views['side'])
        side_scroll.hide()

        # player bar
        bottom_classic = win._bottombar_frame
        views['bottom'].setFixedHeight(80)
        outer.replaceWidget(bottom_classic, views['bottom'])
        bottom_classic.hide()
        win._bottombar_frame = views['bottom']
        win._classic_bottombar = bottom_classic

        win._quick_provider = provider
        win._np_bridge = np
        win._shell_bridge = shell
        win._shell_views = views
        if np.parent() is win and getattr(win, '_np_quick', None) is None:
            np.refresh()
        shell.set_active(True)
        return True
    except Exception as exc:  # never block the app because of the new UI
        log(f'Barras Qt Quick indisponíveis: {exc}. Usando as barras clássicas.')
        return False


def _page_of(win, idx: int):
    w = win.stack.widget(idx)
    return w.widget() if isinstance(w, QScrollArea) else w


def _section_titles(sections: dict) -> list:
    return [{'key': k, 'title': hdr.text().replace('›', '').strip()} for k, (hdr, _l) in sections.items()]


def _home_spec(win):
    widgets = {'greeting': 'home_greeting', 'sub': 'home_sub', 'spotify': 'home_spotify_btn',
               'refresh': 'home_refresh_btn', 'empty': 'home_empty'}
    for key in win.home_sections:
        widgets[f'sec.{key}'] = (lambda k=key: win.home_sections[k][1])
    values = {'sections': lambda: _section_titles(win.home_sections), 'cardSize': lambda: 168,
              'roundArtists': lambda: True}
    return widgets, {}, values


def _radio_spec(win):
    widgets = {'sub': 'radio_sub'}
    for key in win.radio_sections:
        widgets[f'sec.{key}'] = (lambda k=key: win.radio_sections[k][1])
    values = {'sections': lambda: _section_titles(win.radio_sections), 'cardSize': lambda: 196,
              'headline': lambda: 'Rádio'}
    return widgets, {}, values


def _explore_spec(win, provider):
    from .bridge import _strip_symbol
    widgets = {'exSearch': 'explore_search_input', 'heroCover': 'explore_hero_cover',
               'heroBadge': 'explore_hero_badge', 'heroTitle': 'explore_hero_title',
               'status': 'explore_status_lbl', 'tracks': 'explore_table'}

    def card(i):
        lst = win.explore_mixes_list
        it = lst.item(int(i)) if 0 <= int(i) < lst.count() else None
        return lst.itemWidget(it) if it is not None else None

    def mixes():
        lst = win.explore_mixes_list
        out = []
        for i in range(lst.count()):
            c = lst.itemWidget(lst.item(i))
            if c is None:
                continue
            cover = ''
            pm = c.cover_lbl.pixmap()
            if pm is not None and not pm.isNull():
                provider.set_pixmap(f'mix.{i}', pm)
                cover = f'image://zm/mix.{i}/{pm.cacheKey()}'
            out.append({'title': str(c.item_data.get('title') or c.title_lbl.text()), 'sub': c.sub_lbl.text(),
                        'cover': cover})
        return out

    def click_in(buttons):
        def run(i):
            i = int(i)
            if 0 <= i < len(buttons):
                buttons[i].click()
        return run

    actions = {
        'chip': click_in(win.explore_chip_btns),
        'heroBtn': click_in(win.explore_hero_btns),
        'mixOpen': lambda i: card(i) and card(i).cardClicked.emit(card(i).item_data),
        'mixPlay': lambda i: card(i) and card(i).playRequested.emit(card(i).item_data),
        'mixDownload': lambda i: card(i) and card(i).downloadRequested.emit(card(i).item_data),
    }
    values = {
        'chips': lambda: [{'text': _strip_symbol(b.text()).replace('&&', '&')} for b in win.explore_chip_btns],
        'heroBtns': lambda: [{'text': _strip_symbol(b.text()), 'tip': b.toolTip()} for b in win.explore_hero_btns],
        'mixes': mixes,
        'mixesVisible': lambda: not win.explore_mixes_list.isHidden(),
    }
    return widgets, actions, values


def install_pages(win, tabs: dict, reduced_motion: bool, log=print) -> list[str]:
    """Replace Início, Rádio and Explorar with their QML screens. Returns the pages installed.

    Each page falls back to its classic screen on its own if its QML cannot load.
    """
    done: list[str] = []
    provider = getattr(win, '_quick_provider', None)
    if provider is None:
        return done
    from .bridge import WidgetsBridge
    specs = (('home', 'Shelves.qml', lambda: _home_spec(win)),
             ('radio', 'Shelves.qml', lambda: _radio_spec(win)),
             ('explore', 'Explore.qml', lambda: _explore_spec(win, provider)))
    win._page_bridges = getattr(win, '_page_bridges', {})
    win._page_views = getattr(win, '_page_views', {})
    for key, qml, spec in specs:
        try:
            widgets, actions, values = spec()
            bridge = WidgetsBridge(win, provider, widgets, actions, values, poll_ms=250)
            view = _make_view(provider, {'page': bridge, 'zmReducedMotion': bool(reduced_motion)}, qml, log)
            if view is None:
                continue
            _swap_in(_page_of(win, tabs[key]), view)
            _VisibilityWatch(view, bridge)
            bridge.refresh()
            win._page_bridges[key] = bridge
            win._page_views[key] = view
            done.append(key)
        except Exception as exc:  # never block the app because of the new UI
            log(f'Tela Qt Quick "{key}" indisponível: {exc}. Usando a tela clássica.')
    return done


def _form_spec(win, page_widget):
    """Bridge contents for a mirrored classic form page (see form.py)."""
    from .form import build_form
    tree = build_form(page_widget)
    if tree is None:
        return None
    widgets = dict(tree.widgets)
    empties = {}
    for es in (getattr(win, '_empty_states', None) or {}).values():
        for wid, w in tree.widgets.items():
            if getattr(es, '_view', None) is w:
                empties[wid] = es

    def empty_value(es):
        return lambda: {'shown': not es.isHidden(), 'title': es._title.text(), 'hint': es._hint.text(),
                        'action': es._btn.text(), 'hasAction': not es._btn.isHidden()}

    values = {f'empty.{wid}': empty_value(es) for wid, es in empties.items()}

    def empty_action(wid):
        es = empties.get(str(wid))
        if es is not None and not es._btn.isHidden():
            es._btn.click()

    return widgets, {'emptyAction': empty_action}, values, tree.root


def install_forms(win, tabs: dict, reduced_motion: bool, log=print) -> list[str]:
    """Downloads, Histórico and Configurações as QML views of their own classic layouts."""
    done: list[str] = []
    provider = getattr(win, '_quick_provider', None)
    if provider is None:
        return done
    from .bridge import WidgetsBridge
    win._page_bridges = getattr(win, '_page_bridges', {})
    win._page_views = getattr(win, '_page_views', {})
    for key in ('downloads', 'history', 'settings', 'library'):
        try:
            if key not in tabs:
                continue
            classic = _page_of(win, tabs[key])
            spec = _form_spec(win, classic)
            if spec is None:
                continue
            widgets, actions, values, root = spec
            bridge = WidgetsBridge(win, provider, widgets, actions, values, poll_ms=250)
            bridge.set_tree(root)
            view = _make_view(provider, {'page': bridge, 'zmReducedMotion': bool(reduced_motion)}, 'Form.qml', log)
            if view is None:
                continue
            _swap_in(classic, view)
            _VisibilityWatch(view, bridge)
            bridge.refresh()
            win._page_bridges[key] = bridge
            win._page_views[key] = view
            done.append(key)
        except Exception as exc:  # never block the app because of the new UI
            log(f'Tela Qt Quick "{key}" indisponível: {exc}. Usando a tela clássica.')
    return done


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
