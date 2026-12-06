"""Bridges between the running MainWindow and the QML screens.

Design rule: QML never owns business logic. Each bridge *reads* the state the classic code
already maintains (labels, buttons, lists, the player) and *calls* the very same methods the
classic widgets call. That keeps every engine (downloads, queue, player, lyrics, logins)
exactly as it is, and lets the classic screen come back at any time.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Property, QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtQml import QQmlImageProviderBase
from PySide6.QtQuick import QQuickImageProvider


class PixmapProvider(QQuickImageProvider):
    """``image://zm/...`` for QML.

    - ``icon/<kind>/<rrggbb>``: the app's own vector icons (same drawing code as the widgets).
    - ``line/<kind>/<rrggbb>``: the sidebar's line icons.
    - ``<key>/<generation>``: a pixmap registered with :meth:`set_pixmap` (e.g. the cover).

    A QML engine takes ownership of (and later deletes) the provider it is given, so every
    engine gets its own :meth:`sibling`; siblings share the registered pixmaps and factories.
    """

    def __init__(self, icon_factory, line_icon_factory=None, _shared=None):
        super().__init__(QQmlImageProviderBase.ImageType.Pixmap)
        if _shared is None:
            _shared = {'pixmaps': {}, 'icon': icon_factory, 'line': line_icon_factory or icon_factory}
        self._shared = _shared
        self._pixmaps: dict[str, QPixmap] = _shared['pixmaps']

    @property
    def _icon_factory(self):
        return self._shared['icon']

    @property
    def _line_icon_factory(self):
        return self._shared['line']

    @_line_icon_factory.setter
    def _line_icon_factory(self, fn):
        self._shared['line'] = fn

    def sibling(self) -> 'PixmapProvider':
        """A provider for one more QML engine, sharing this one's pixmaps and icon factories."""
        return PixmapProvider(None, None, _shared=self._shared)

    def set_pixmap(self, key: str, pix: QPixmap | None):
        if pix is None or pix.isNull():
            self._pixmaps.pop(key, None)
        else:
            self._pixmaps[key] = pix

    def requestPixmap(self, id_: str, size: QSize, requested: QSize):  # noqa: N802 - Qt API
        parts = id_.split('/')
        if parts[0] in ('icon', 'line') and len(parts) >= 3:
            px = requested.width() if requested.isValid() and requested.width() > 0 else 48
            factory = self._icon_factory if parts[0] == 'icon' else self._line_icon_factory
            try:
                return factory(parts[1], '#' + parts[2], int(px))
            except Exception:
                return QPixmap()
        pix = self._pixmaps.get(parts[0])
        if pix is None:
            return QPixmap()
        if requested.isValid() and requested.width() > 0 and requested.height() > 0 \
                and (pix.width() > requested.width() * 1.5 or pix.height() > requested.height() * 1.5):
            return pix.scaled(requested, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        return pix


def _strip_symbol(text: str) -> str:
    """Drop a leading emoji/symbol (the classic buttons draw those as icons)."""
    t = (text or '').strip()
    while t and not t[0].isalnum() and t[0] not in '.(':
        t = t[1:].lstrip()
    return t


class NowPlayingBridge(QObject):
    """State and actions of the Now Playing screen, read from / sent to the MainWindow."""

    stateChanged = Signal()
    positionChanged = Signal()
    lyricsChanged = Signal()
    similarChanged = Signal()

    POLL_MS = 250

    def __init__(self, host, provider: PixmapProvider):
        super().__init__(host)
        self._host = host
        self._provider = provider
        self._state: dict = {}
        self._lyrics: list = []
        self._lyrics_meta: dict = {}
        self._lyrics_sig = None
        self._similar: list = []
        self._similar_sig = None
        self._cover_gen = 0
        self._cover_url = ''
        self._tint = '#2a2418'
        self._position = 0
        self._duration = 0
        self._pos_wall_ms = 0.0
        self._playing = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_MS)
        self._timer.timeout.connect(self.refresh)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(0)
        self._soon.timeout.connect(self.refresh)

    # --- lifecycle ---------------------------------------------------------------------------
    def set_active(self, active: bool):
        """Poll the classic widgets only while the QML screen is on screen."""
        if active:
            self.refresh()
            self._timer.start()
        else:
            self._timer.stop()

    def schedule(self):
        self._soon.start()

    # --- pushed by MainWindow hooks ----------------------------------------------------------
    def on_position(self, pos_ms: int, dur_ms: int):
        self._position = max(0, int(pos_ms))
        self._duration = max(0, int(dur_ms))
        self._pos_wall_ms = time.time() * 1000.0
        self.positionChanged.emit()

    def on_playing(self, playing: bool, pos_ms: int):
        self._playing = bool(playing)
        self.on_position(pos_ms, self._duration)
        self.schedule()

    def on_cover(self, pix: QPixmap | None, rgb: tuple[int, int, int] | None):
        self._cover_gen += 1
        if pix is not None and not pix.isNull():
            self._provider.set_pixmap('cover', pix)
            self._cover_url = f'image://zm/cover/{self._cover_gen}'
        else:
            self._provider.set_pixmap('cover', None)
            self._cover_url = ''
        if rgb:
            r, g, b = (max(0, min(255, int(c))) for c in rgb)
            self._tint = f'#{r:02x}{g:02x}{b:02x}'
        self.schedule()

    # --- snapshot of the classic widgets -------------------------------------------------------
    def _w(self, name):
        return getattr(self._host, name, None)

    def _text(self, name) -> str:
        w = self._w(name)
        return w.text() if w is not None else ''

    def _shown(self, name) -> bool:
        w = self._w(name)
        return bool(w is not None and not w.isHidden())

    def _checked(self, name) -> bool:
        w = self._w(name)
        return bool(w is not None and w.isChecked())

    def _snapshot(self) -> dict:
        h = self._host
        lv = self._w('np_lyrics_view')
        vol = self._w('bottom_vol_slider')
        return {
            'title': self._text('np_title_lbl'),
            'artist': self._text('np_artist_lbl'),
            'badge': self._text('np_badge_lbl'),
            'eq': _strip_symbol(self._text('np_eq_btn')),
            'drawer': (getattr(h, '_np_active_mode', '') or '') if self._shown('np_drawer') else '',
            'credits': self._text('np_credits_lbl'),
            'radioVisible': self._shown('np_radio_card'),
            'radioTitle': self._text('np_radio_title'),
            'radioSub': self._text('np_radio_sub'),
            'dlSimilarVisible': self._shown('np_drawer_dl_btn'),
            'syncVisible': self._shown('np_sync_bar'),
            'syncLabel': self._text('np_sync_lbl'),
            'romajiAvailable': self._shown('np_romaji_btn'),
            'romajiOn': self._checked('np_romaji_btn'),
            'translOn': self._checked('np_transl_btn'),
            'shuffle': self._checked('bottom_shuffle_btn'),
            'repeat': self._checked('bottom_repeat_btn'),
            'favorite': self._checked('bottom_fav_btn'),
            'volume': int(vol.value()) if vol is not None else 0,
            'quality': self._text('bottom_quality_pill'),
            'hasTrack': bool(getattr(h, '_current_play_track', None)),
            'cover': self._cover_url,
            'tint': self._tint,
            'userOffset': int(getattr(lv, '_user_offset_ms', 0)) if lv is not None else 0,
        }

    def _lyrics_snapshot(self):
        lv = self._w('np_lyrics_view')
        if lv is None:
            return
        doc = getattr(lv, '_lyrics', None)
        sig = (id(doc), len(lv._lines), tuple(lv._romaji), tuple(lv._transl), lv.show_romaji, lv.show_transl)
        if sig == self._lyrics_sig:
            return
        self._lyrics_sig = sig
        lines = []
        doc_lines = list(doc.lines) if doc is not None else []
        for i, (ts, txt) in enumerate(lv._lines):
            words = []
            if i < len(doc_lines) and doc_lines[i].words:
                words = [{'s': int(w.start_ms), 't': str(w.text)} for w in doc_lines[i].words]
            lines.append({
                't': int(ts),
                'text': str(txt),
                'romaji': lv._romaji[i] if (lv.show_romaji and i < len(lv._romaji)) else '',
                'transl': lv._transl[i] if (lv.show_transl and i < len(lv._transl)) else '',
                'words': words,
            })
        message = ''
        if not lines:
            from PySide6.QtWidgets import QLabel
            lbl = lv.widget().findChild(QLabel) if lv.widget() is not None else None
            message = lbl.text() if lbl is not None and not lbl.isHidden() else ''
        self._lyrics = lines
        self._lyrics_meta = {
            'synced': bool(lv.is_synced()),
            'fileOffset': int(getattr(lv, '_file_offset_ms', 0)),
            'message': message,
        }
        self.lyricsChanged.emit()

    def _similar_snapshot(self):
        lst = self._w('np_similar_list')
        if lst is None:
            return
        rows = []
        for i in range(lst.count()):
            it = lst.item(i)
            data = it.data(Qt.UserRole)
            if isinstance(data, dict):
                rows.append({'kind': 'track', 'row': i, 'title': str(data.get('title') or ''),
                             'artist': str(data.get('artist') or ''), 'cover': str(data.get('cover_url') or ''),
                             'canPlay': bool(data.get('url'))})
            else:
                rows.append({'kind': 'msg', 'row': i, 'title': it.text(), 'artist': '', 'cover': '', 'canPlay': False})
        sig = tuple((r['kind'], r['title'], r['artist'], r['cover']) for r in rows)
        if sig == self._similar_sig:
            return
        self._similar_sig = sig
        self._similar = rows
        self.similarChanged.emit()

    @Slot()
    def refresh(self):
        try:
            snap = self._snapshot()
        except RuntimeError:  # widgets already destroyed while closing
            self._timer.stop()
            return
        if snap != self._state:
            self._state = snap
            self.stateChanged.emit()
        self._lyrics_snapshot()
        self._similar_snapshot()

    # --- properties --------------------------------------------------------------------------
    def _get_state(self):
        return self._state

    def _get_lyrics(self):
        return self._lyrics

    def _get_lyrics_meta(self):
        return self._lyrics_meta

    def _get_similar(self):
        return self._similar

    def _get_position(self):
        return self._position

    def _get_duration(self):
        return self._duration

    def _get_pos_wall(self):
        return self._pos_wall_ms

    def _get_playing(self):
        return self._playing

    def _get_lead(self):
        from lyrics_engine import LINE_LEAD_MS
        return int(LINE_LEAD_MS)

    state = Property('QVariantMap', _get_state, notify=stateChanged)
    lyrics = Property('QVariantList', _get_lyrics, notify=lyricsChanged)
    lyricsMeta = Property('QVariantMap', _get_lyrics_meta, notify=lyricsChanged)
    similar = Property('QVariantList', _get_similar, notify=similarChanged)
    position = Property(int, _get_position, notify=positionChanged)
    duration = Property(int, _get_duration, notify=positionChanged)
    positionWallMs = Property(float, _get_pos_wall, notify=positionChanged)
    playing = Property(bool, _get_playing, notify=positionChanged)
    lineLeadMs = Property(int, _get_lead, constant=True)

    # --- actions: the same methods the classic widgets call ----------------------------------
    def _after(self):
        self.schedule()

    @Slot()
    def togglePlay(self):
        self._host._toggle_play_pause()
        self._after()

    @Slot()
    def next(self):
        self._host._play_next_track()
        self._after()

    @Slot()
    def previous(self):
        self._host._play_prev_track()
        self._after()

    @Slot(int)
    def seek(self, pos_ms):
        self._host._seek(int(pos_ms))

    @Slot(bool)
    def setShuffle(self, on):
        self._host.bottom_shuffle_btn.setChecked(bool(on))
        self._after()

    @Slot(bool)
    def setRepeat(self, on):
        self._host.bottom_repeat_btn.setChecked(bool(on))
        self._after()

    @Slot()
    def toggleFavorite(self):
        self._host.bottom_fav_btn.click()
        self._after()

    @Slot(int)
    def setVolume(self, value):
        self._host.bottom_vol_slider.setValue(int(value))
        self._after()

    @Slot()
    def cycleEq(self):
        self._host._cycle_eq_preset()
        self._after()

    @Slot(str)
    def openDrawer(self, mode):
        self._host._open_np_drawer(str(mode))
        self._after()

    @Slot()
    def back(self):
        self._host._toggle_now_playing_fullscreen()

    @Slot()
    def exportM3u(self):
        self._host._export_library_m3u8()

    @Slot(int)
    def nudgeOffset(self, delta_ms):
        self._host.np_lyrics_view.nudge_offset(int(delta_ms))
        self._after()

    @Slot()
    def resetOffset(self):
        self._host.np_lyrics_view.set_user_offset(0)
        self._after()

    @Slot(bool)
    def setRomaji(self, on):
        self._host.np_romaji_btn.setChecked(bool(on))
        self._after()

    @Slot(bool)
    def setTranslation(self, on):
        self._host.np_transl_btn.setChecked(bool(on))
        self._after()

    @Slot()
    def lyricsCard(self):
        self._host.open_lyrics_card()

    @Slot(int)
    def seekLyric(self, ts_ms):
        self._host.np_lyrics_view._on_line_clicked(int(ts_ms))

    def _similar_item(self, row):
        lst = self._host.np_similar_list
        return lst.item(int(row)) if 0 <= int(row) < lst.count() else None

    @Slot(int)
    def playSimilar(self, row):
        it = self._similar_item(row)
        if it is not None:
            self._host._on_np_similar_double_clicked(it)

    @Slot(int)
    def queueSimilar(self, row):
        it = self._similar_item(row)
        data = it.data(Qt.UserRole) if it is not None else None
        if isinstance(data, dict):
            self._host._queue_single_track_quick(dict(data))

    @Slot()
    def downloadSimilar(self):
        self._host._download_np_similar_tracks()


class WidgetsBridge(QObject):
    """Generic mirror of a set of classic widgets, for QML.

    ``widgets`` maps a QML-facing name to a host attribute name (or a callable returning the
    widget). QML reads ``w.state[name]`` (text, checked, visible, enabled, value, items...) and
    acts through the widget itself (``click``, ``setChecked``, ``setValue``, ``setText``...),
    so every existing signal/handler keeps doing the work. ``actions`` are extra named callables
    (e.g. switching tabs) and ``values`` extra named read-only values.
    """

    stateChanged = Signal()
    keysChanged = Signal('QStringList')   # which entries of `state` changed (lists use it)
    focusRequested = Signal(str)
    treeChanged = Signal()

    def __init__(self, host, provider: PixmapProvider, widgets: dict, actions: dict | None = None,
                 values: dict | None = None, poll_ms: int = 200):
        super().__init__(host)
        self._host = host
        self._provider = provider
        self._widgets = dict(widgets)
        self._actions = dict(actions or {})
        self._values = dict(values or {})
        self._state: dict = {}
        self._lw_cache: dict = {}
        self._tree: dict = {}
        self._tbl_ver: dict = {}      # table name -> change counter (bumped by its model's signals)
        self._tbl_cache: dict = {}    # table name -> (version, rows)
        self._tbl_vis: dict = {}      # table name -> ((version, hidden rows), visible rows)
        self._timer = QTimer(self)
        self._timer.setInterval(poll_ms)
        self._timer.timeout.connect(self.refresh)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(0)
        self._soon.timeout.connect(self.refresh)

    def set_active(self, active: bool):
        if active:
            self.refresh()
            self._timer.start()
        else:
            self._timer.stop()

    def schedule(self):
        self._soon.start()

    def widget(self, name):
        ref = self._widgets.get(name)
        if ref is None:
            return None
        if isinstance(ref, str):
            return getattr(self._host, ref, None)
        if isinstance(ref, QObject):
            return ref
        return ref() if callable(ref) else None

    def _describe(self, name, w) -> dict:
        from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QComboBox, QLabel, QLineEdit,
                                       QListWidget, QPlainTextEdit, QProgressBar, QTableWidget)
        d = {'visible': not w.isHidden(), 'enabled': w.isEnabled(), 'tip': w.toolTip()}
        if isinstance(w, QAbstractButton):
            d.update(text=_strip_symbol(w.text()), checked=w.isChecked(), checkable=w.isCheckable())
        elif isinstance(w, QLabel):
            d['text'] = w.text()
            pm = w.pixmap()
            if pm is not None and not pm.isNull():
                key = f'lbl.{name}'
                self._provider.set_pixmap(key, pm)
                d['pixmap'] = f'image://zm/{key}/{pm.cacheKey()}'
            else:
                d['pixmap'] = ''
        elif isinstance(w, QAbstractSlider):
            d.update(value=w.value(), min=w.minimum(), max=w.maximum())
        elif isinstance(w, QProgressBar):
            d.update(value=w.value(), min=w.minimum(), max=w.maximum(), text=w.text())
        elif hasattr(w, 'stepBy') and hasattr(w, 'value'):   # spin boxes
            d.update(text=str(w.value()), value=w.value())
        elif isinstance(w, QLineEdit):
            d.update(text=w.text(), placeholder=_strip_symbol(w.placeholderText()))
        elif isinstance(w, QPlainTextEdit):
            txt = w.toPlainText()
            if w.isReadOnly() and w.blockCount() > 300:   # logs: the last lines are enough on screen
                txt = '\n'.join(txt.split('\n')[-300:])
            d.update(text=txt, placeholder=w.placeholderText())
        elif isinstance(w, QComboBox):
            d.update(text=w.currentText(), index=w.currentIndex(),
                     items=[w.itemText(i) for i in range(w.count())])
        elif isinstance(w, QListWidget):
            sig = tuple((w.item(i).text(), w.item(i).toolTip(), w.item(i).icon().cacheKey()) for i in range(w.count()))
            cached = self._lw_cache.get(name)
            if cached is not None and cached[0] == sig:
                items = cached[1]
            else:   # rebuild (and re-render the icons) only when the list really changed
                items = []
                for i in range(w.count()):
                    it = w.item(i)
                    icon_url = ''
                    ic = it.icon()
                    if not ic.isNull():
                        px = max(64, w.iconSize().width())
                        pm = ic.pixmap(px, px)
                        key = f'lw.{name}.{i}'
                        self._provider.set_pixmap(key, pm)
                        icon_url = f'image://zm/{key}/{pm.cacheKey()}'
                    items.append({'text': it.text(), 'tip': it.toolTip(), 'icon': icon_url, 'row': i})
                self._lw_cache[name] = (sig, items)
            d.update(items=items, current=w.currentRow())
        elif isinstance(w, QTableWidget):
            d.update(rows=self._visible_rows(name, w), current=w.currentRow(), total=w.rowCount(),
                     headers=[(w.horizontalHeaderItem(c).text() if w.horizontalHeaderItem(c) else '')
                              for c in range(w.columnCount())])
        if hasattr(w, '_pulsing'):
            d['pulsing'] = bool(w._pulsing)
        col = getattr(w, '_color', None)
        if col is not None and hasattr(col, 'name'):
            d['color'] = col.name()
        return d

    def _table_rows(self, name, w) -> list:
        """Rows of a QTableWidget, rebuilt only after its model changed."""
        if name not in self._tbl_ver:
            self._tbl_ver[name] = 0
            m = w.model()

            def bump(*_a, n=name):
                self._tbl_ver[n] += 1
            for sig in (m.rowsInserted, m.rowsRemoved, m.dataChanged, m.modelReset, m.layoutChanged,
                        m.columnsInserted, m.columnsRemoved):
                sig.connect(bump)
        ver = self._tbl_ver[name]
        cached = self._tbl_cache.get(name)
        if cached is not None and cached[0] == ver:
            return cached[1]
        from PySide6.QtCore import Qt as _Qt
        rows = []
        cols = w.columnCount()
        for r in range(w.rowCount()):
            cells = []
            for c in range(cols):
                it = w.item(r, c)
                cells.append(it.text() if it is not None else '')
            first = w.item(r, 0)
            icon_url, checkable, checked = '', False, False
            if first is not None:
                # QTableWidgetItem is user-checkable by default: only a real check state counts
                checkable = bool(first.flags() & _Qt.ItemIsUserCheckable) and first.data(_Qt.CheckStateRole) is not None
                checked = first.checkState() == _Qt.Checked
                ic = first.icon()
                if not ic.isNull():
                    px = max(48, w.iconSize().width() * 2)
                    pm = ic.pixmap(px, px)
                    key = f'tb.{name}.{r}'
                    self._provider.set_pixmap(key, pm)
                    icon_url = f'image://zm/{key}/{pm.cacheKey()}'
            rows.append({'cells': cells, 'icon': icon_url, 'checkable': checkable, 'checked': checked,
                         'tip': first.toolTip() if first is not None else '', 'row': r})
        self._tbl_cache[name] = (ver, rows)
        return rows

    def _visible_rows(self, name, w) -> list:
        """Rows not hidden by the screen's own filter (setRowHidden does not touch the model)."""
        rows = self._table_rows(name, w)
        hidden = tuple(r for r in range(len(rows)) if w.isRowHidden(r))
        if not hidden:
            return rows
        key = (self._tbl_cache[name][0], hidden)
        cached = self._tbl_vis.get(name)
        if cached is not None and cached[0] == key:
            return cached[1]
        hs = set(hidden)
        out = [row for row in rows if row['row'] not in hs]
        self._tbl_vis[name] = (key, out)
        return out

    @Slot()
    def refresh(self):
        snap = {}
        try:
            for name in self._widgets:
                w = self.widget(name)
                if w is not None:
                    snap[name] = self._describe(name, w)
            for name, fn in self._values.items():
                try:
                    snap[name] = fn()
                except Exception:
                    snap[name] = None
        except RuntimeError:  # closing
            self._timer.stop()
            return
        if snap != self._state:
            old = self._state
            self._state = snap
            changed = [k for k in snap if snap[k] != old.get(k)]
            self.stateChanged.emit()
            if changed:
                self.keysChanged.emit(changed)

    def _get_state(self):
        return self._state

    state = Property('QVariantMap', _get_state, notify=stateChanged)

    @Slot(str, result='QVariant')
    def get(self, name):
        return self._state.get(name)

    def set_tree(self, tree: dict):
        """Static structure of a mirrored form page (kept out of `state`, which changes often)."""
        self._tree = tree
        self.treeChanged.emit()

    def _get_tree(self):
        return self._tree

    tree = Property('QVariantMap', _get_tree, notify=treeChanged)

    # --- actions -----------------------------------------------------------------------------
    @Slot(str)
    def click(self, name):
        w = self.widget(name)
        if w is not None and w.isEnabled():
            w.click()
        self.schedule()

    @Slot(str, bool)
    def setChecked(self, name, on):
        w = self.widget(name)
        if w is not None:
            w.setChecked(bool(on))
        self.schedule()

    @Slot(str, int)
    def setValue(self, name, value):
        w = self.widget(name)
        if w is not None:
            w.setValue(int(value))
            if hasattr(w, 'sliderMoved'):
                w.sliderMoved.emit(int(value))
        self.schedule()

    @Slot(str, str)
    def setText(self, name, text):
        from PySide6.QtWidgets import QPlainTextEdit
        w = self.widget(name)
        if w is None:
            return
        if isinstance(w, QPlainTextEdit):
            if w.toPlainText() != text:
                w.setPlainText(text)
        elif w.text() != text:
            w.setText(text)
        self.schedule()

    @Slot(str)
    def submit(self, name):
        w = self.widget(name)
        if w is not None and hasattr(w, 'returnPressed'):
            w.returnPressed.emit()
        self.schedule()

    @Slot(str, int)
    def selectIndex(self, name, index):
        w = self.widget(name)
        if w is not None:
            w.setCurrentIndex(int(index))
        self.schedule()

    @Slot(str, int)
    def activateItem(self, name, row):
        w = self.widget(name)
        if w is None or not (0 <= int(row) < w.count()):
            return
        it = w.item(int(row))
        w.setCurrentRow(int(row))
        w.itemClicked.emit(it)
        self.schedule()

    @Slot(str, int)
    def selectRow(self, name, row):
        w = self.widget(name)
        if w is not None and 0 <= int(row) < w.rowCount():
            w.setCurrentCell(int(row), 0)
        self.schedule()

    @Slot(str, int)
    def toggleCheck(self, name, row):
        from PySide6.QtCore import Qt as _Qt
        w = self.widget(name)
        it = w.item(int(row), 0) if w is not None and 0 <= int(row) < w.rowCount() else None
        if it is not None and it.flags() & _Qt.ItemIsUserCheckable:
            it.setCheckState(_Qt.Unchecked if it.checkState() == _Qt.Checked else _Qt.Checked)
        self.schedule()

    @Slot(str, int)
    def activateRow(self, name, row):
        """Same as a double click on the row (the classic tables play / open on double click)."""
        w = self.widget(name)
        if w is None or not (0 <= int(row) < w.rowCount()):
            return
        r = int(row)
        w.setCurrentCell(r, 0)
        # QTableWidget relays doubleClicked to itemDoubleClicked / cellDoubleClicked itself
        w.doubleClicked.emit(w.model().index(r, 0))
        self.schedule()

    def request_focus(self, name: str):
        self.focusRequested.emit(name)

    @Slot(str)
    def run(self, name):
        fn = self._actions.get(name)
        if fn is not None:
            fn()
        self.schedule()

    @Slot(str, 'QVariant')
    def runWith(self, name, value):
        fn = self._actions.get(name)
        if fn is not None:
            fn(value)
        self.schedule()
