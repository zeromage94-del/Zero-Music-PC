"""Qt Quick screens: they load, mirror the classic state and call the same methods."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


class QmlFilesTest(unittest.TestCase):
    def test_all_qml_files_compile(self):
        from PySide6.QtWidgets import QApplication
        from quick_ui.host import check_qml_files
        QApplication.instance() or QApplication([])
        self.assertEqual(check_qml_files(), [])

    def test_disable_switches(self):
        from quick_ui.host import quick_ui_enabled

        class S:
            def __init__(self, v):
                self.v = v

            def value(self, _k, default=None):
                return self.v if self.v is not None else default

        self.assertTrue(quick_ui_enabled(S(None)))
        self.assertFalse(quick_ui_enabled(S('false')))
        with patch.dict(os.environ, {'ZM_CLASSIC_UI': '1'}):
            self.assertFalse(quick_ui_enabled(S('true')))


def _window(tmp, mlm, settings_value='true'):
    from PySide6.QtCore import QSettings
    patches = [
        patch.object(mlm, 'app_data', lambda: Path(tmp) / 'appdata'),
        patch.object(mlm.MainWindow, '_refresh_deps', lambda self, *a, **k: None),
        patch.object(mlm.MainWindow, 'refresh_history', lambda self: None),
    ]
    for p in patches:
        p.start()
    orig = QSettings.value

    def fake_value(self, key, default=None, *a, **k):
        if key == 'quickUi':
            return settings_value
        return orig(self, key, default, *a, **k)
    vp = patch.object(QSettings, 'value', fake_value)
    vp.start()
    patches.append(vp)
    try:
        w = mlm.MainWindow()
    finally:
        pass
    return w, patches


class NowPlayingQuickTest(unittest.TestCase):
    def test_mirrors_state_and_calls_same_methods(self):
        from PySide6.QtGui import QColor, QPixmap
        from PySide6.QtWidgets import QApplication
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            w, patches = _window(tmp, mlm)
            try:
                w.resize(1280, 800)
                w.show()
                qa.processEvents()
                self.assertIsNotNone(getattr(w, '_np_quick', None), 'QML screen should be installed')
                np = w._np_bridge
                # classic screen kept alive as the state holder
                self.assertIsNotNone(w.now_playing_page)
                self.assertIs(w.now_playing_page.parentWidget(), w._np_quick_holder)

                # cover + title mirrored
                pm = QPixmap(64, 64)
                pm.fill(QColor('#3366aa'))
                w._apply_pixmap_visuals(pm, title='Faixa X', artist='Artista Y', meta_line='FLAC 24-bit')
                np.refresh()
                st = np.state
                self.assertEqual(st['title'], 'Faixa X')
                self.assertEqual(st['artist'], 'Artista Y')
                self.assertTrue(st['cover'].startswith('image://zm/cover/'))
                self.assertFalse(w._quick_provider.requestPixmap('cover/1', pm.size(), pm.size()).isNull())
                self.assertFalse(w._quick_provider.requestPixmap('icon/play/ffffff', pm.size(), pm.size()).isNull())

                # actions reach the same widgets / methods as the classic screen
                np.setShuffle(True)
                self.assertTrue(w.bottom_shuffle_btn.isChecked())
                np.setRepeat(False)
                self.assertFalse(w.bottom_repeat_btn.isChecked())
                np.setVolume(37)
                self.assertEqual(w.bottom_vol_slider.value(), 37)
                with patch.object(w, '_load_np_content', lambda mode: None):
                    np.openDrawer('lyrics')
                self.assertEqual(w._np_active_mode, 'lyrics')
                np.refresh()
                self.assertEqual(np.state['drawer'], 'lyrics')

                # lyrics model: synced lines with per-word timing and offset
                w.np_lyrics_view.set_lyrics('[00:01.00]Linha um\n[00:03.00]Linha <00:03.00>dois <00:03.50>tres')
                np.refresh()
                self.assertEqual([l['text'] for l in np.lyrics][:1], ['Linha um'])
                self.assertTrue(np.lyricsMeta['synced'])
                np.nudgeOffset(100)
                self.assertEqual(w.np_lyrics_view.user_offset_ms, 100)
                np.refresh()
                self.assertEqual(np.state['userOffset'], 100)
                with patch.object(w, '_seek') as seek:
                    np.seekLyric(3000)
                    seek.assert_called()

                # similar list mirrored, queue/play go to the classic handlers
                w._populate_np_similar_items([{'title': 'S1', 'artist': 'A1', 'url': 'https://tidal.com/track/1'}])
                np.refresh()
                self.assertEqual(np.similar[0]['title'], 'S1')
                with patch.object(w, '_queue_single_track_quick') as q:
                    np.queueSimilar(0)
                    q.assert_called_once()
                with patch.object(w, '_on_np_similar_double_clicked') as play:
                    np.playSimilar(0)
                    play.assert_called_once()

                # position/playing pushed from the player hooks
                w._on_player_pos(1234)
                self.assertEqual(np.position, 1234)
            finally:
                w.close()
                w.deleteLater()
                qa.processEvents()
                for p in patches:
                    p.stop()

    def test_shell_bars_mirror_and_act(self):
        from PySide6.QtGui import QColor, QIcon, QPixmap
        from PySide6.QtWidgets import QApplication, QListWidgetItem
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            w, patches = _window(tmp, mlm)
            try:
                w.resize(1280, 800)
                w.show()
                qa.processEvents()
                views = getattr(w, '_shell_views', None)
                self.assertIsNotNone(views, 'QML bars should be installed')
                sh = w._shell_bridge
                # classic bars kept alive but hidden; QML bars in their place
                self.assertTrue(w._classic_topbar.isHidden())
                self.assertTrue(w._classic_bottombar.isHidden())
                self.assertTrue(w._side_scroll.isHidden())
                self.assertIs(w._topbar_frame, views['top'])
                self.assertIs(w._bottombar_frame, views['bottom'])

                # player bar mirror
                w.bottom_title.setText('Faixa Z')
                w.bottom_queue_box.setVisible(True)
                w.bottom_progress.setValue(40)
                sh.refresh()
                st = sh.state
                self.assertEqual(st['title']['text'], 'Faixa Z')
                self.assertTrue(st['queueBox']['visible'])
                self.assertEqual(st['progress']['value'], 40)

                # sidebar: nav items with section headers, click = same nav button
                nav = st['nav']
                self.assertEqual(len(nav), len(w.nav_buttons))
                self.assertIn('BIBLIOTECA', [n['header'] for n in nav])
                lib_idx = [n['text'] for n in nav].index('Álbuns')
                sh.runWith('nav', lib_idx)
                self.assertEqual(w.stack.currentIndex(), mlm.TAB_LIBRARY)
                self.assertEqual(w._lib_view, 'albums')
                sh.refresh()
                self.assertTrue(sh.state['nav'][lib_idx]['checked'])
                sh.click('collapse')
                sh.refresh()
                self.assertTrue(sh.state['compact'])
                sh.click('collapse')

                # playlists list: icons go through the image provider, click = itemClicked
                pm = QPixmap(40, 40)
                pm.fill(QColor('#884422'))
                w.sidebar_playlists_list.addItem(QListWidgetItem(QIcon(pm), 'Minha playlist'))
                sh.refresh()
                item = sh.state['playlists']['items'][0]
                self.assertEqual(item['text'], 'Minha playlist')
                self.assertTrue(item['icon'].startswith('image://zm/lw.playlists.0/'))
                with patch.object(w, '_on_sidebar_playlist_clicked') as clicked:
                    w.sidebar_playlists_list.itemClicked.disconnect()
                    w.sidebar_playlists_list.itemClicked.connect(clicked)
                    sh.activateItem('playlists', 0)
                    clicked.assert_called_once()

                # top bar: the field writes into the classic omnibar and submits through it
                with patch.object(w, 'download_from_omnibar') as go:
                    w.omni_input.returnPressed.disconnect()
                    w.omni_input.returnPressed.connect(go)
                    sh.setText('omni', 'https://tidal.com/track/1')
                    sh.submit('omni')
                    self.assertEqual(w.omni_input.text(), 'https://tidal.com/track/1')
                    go.assert_called_once()
                # Space while typing in the QML field must not toggle playback
                w._focus_omnibar()
                qa.processEvents()
                if views['top'].quickWindow().activeFocusItem() is not None:
                    with patch.object(w, '_toggle_play_pause') as tp:
                        w._toggle_play_pause_space()
                        tp.assert_not_called()
                sh.run('settings')
                self.assertEqual(w.stack.currentIndex(), mlm.TAB_SETTINGS)
                sh.run('home')
                self.assertEqual(w.stack.currentIndex(), mlm.TAB_HOME)

                # volume + mute keep using the classic slider (and its saved setting)
                sh.setValue('vol', 30)
                self.assertEqual(w.bottom_vol_slider.value(), 30)
                sh.run('muteToggle')
                self.assertEqual(w.bottom_vol_slider.value(), 0)
                sh.run('muteToggle')
                self.assertEqual(w.bottom_vol_slider.value(), 30)

                # the Now Playing screen still hides the top bar / sidebar
                w._switch(mlm.TAB_NOW_PLAYING)
                self.assertTrue(views['top'].isHidden())
                self.assertTrue(w._sidebar_frame.isHidden())
                w._switch(mlm.TAB_HOME)
                self.assertFalse(views['top'].isHidden())

                # line icons + brand mark come from the provider
                prov = w._quick_provider
                self.assertFalse(prov.requestPixmap('line/songs/d4af37', pm.size(), pm.size()).isNull())
                self.assertFalse(prov.requestPixmap('brand/1', pm.size(), pm.size()).isNull())
            finally:
                w.close()
                w.deleteLater()
                qa.processEvents()
                for p in patches:
                    p.stop()

    def test_pages_home_radio_explore(self):
        from PySide6.QtGui import QColor, QIcon, QPixmap
        from PySide6.QtWidgets import QApplication
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            w, patches = _window(tmp, mlm)
            try:
                w.resize(1280, 800)
                w.show()
                qa.processEvents()
                for key in ('explore', 'home', 'radio'):
                    self.assertIn(key, w._page_views)

                # Início: shelves mirror the classic card rows; a click = the same itemClicked
                home = w._page_bridges['home']
                hdr, lst = w.home_sections['recent']
                w._home_card(lst, 'Faixa H', 'Artista H', {'kind': 'x'})
                hdr.setVisible(True)
                lst.setVisible(True)
                home.refresh()
                sec = home.state['sec.recent']
                self.assertEqual(sec['items'][0]['text'], 'Faixa H\nArtista H')
                self.assertTrue(sec['items'][0]['icon'].startswith('image://zm/'))
                self.assertIn('recent', [x['key'] for x in home.state['sections']])
                with patch.object(w, '_on_home_card_clicked') as clicked:
                    lst.itemClicked.disconnect()
                    lst.itemClicked.connect(clicked)
                    home.activateItem('sec.recent', 0)
                    clicked.assert_called_once()

                # Rádio uses the same shelves screen
                w.refresh_radio()
                radio = w._page_bridges['radio']
                radio.refresh()
                self.assertEqual(radio.state['headline'], 'Rádio')
                self.assertGreater(len(radio.state['sec.genres']['items']), 0)

                # Explorar: track table mirrored; check / play go through the classic table
                tracks = [{'title': f'T{i}', 'artist': 'A', 'album': 'B', 'quality': 'LOSSLESS'} for i in range(5)]
                with patch.object(w, '_load_thumb_async', lambda *a, **k: None):
                    w._populate_explore_table(tracks, hero_title='Lista X', hero_badge='PLAYLIST TIDAL')
                pm = QPixmap(36, 36)
                pm.fill(QColor('#225588'))
                w.explore_table.item(0, 0).setIcon(QIcon(pm))
                ex = w._page_bridges['explore']
                ex.refresh()
                rows = ex.state['tracks']['rows']
                self.assertEqual(len(rows), 5)
                self.assertEqual(rows[1]['cells'][1], 'T1')
                self.assertTrue(rows[0]['icon'].startswith('image://zm/tb.tracks.0/'))
                self.assertTrue(rows[2]['checked'])
                ex.toggleCheck('tracks', 2)
                self.assertEqual(w.explore_table.item(2, 0).checkState(), mlm.Qt.Unchecked)
                with patch.object(w, '_play_explore_row') as play:
                    ex.activateRow('tracks', 3)
                    play.assert_called_once_with(3)
                self.assertEqual(ex.state['heroTitle']['text'], 'Lista X')
                self.assertEqual(len(ex.state['chips']), len(w.explore_chip_btns))
                with patch.object(w, 'explore_load_curated') as cur:
                    ex.runWith('chip', 1)
                    cur.assert_called_once()
                with patch.object(w, 'explore_search_tidal') as search:
                    w.explore_search_input.returnPressed.disconnect()
                    w.explore_search_input.returnPressed.connect(search)
                    ex.setText('exSearch', 'jazz')
                    ex.submit('exSearch')
                    search.assert_called_once()
                    self.assertEqual(w.explore_search_input.text(), 'jazz')
            finally:
                w.close()
                w.deleteLater()
                qa.processEvents()
                for p in patches:
                    p.stop()

    def test_form_pages_mirror_classic_layouts(self):
        from PySide6.QtWidgets import QApplication, QTableWidgetItem
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            w, patches = _window(tmp, mlm)
            try:
                w.resize(1280, 800)
                w.show()
                qa.processEvents()
                for key in ('downloads', 'history', 'settings', 'library'):
                    self.assertIn(key, w._page_views, key)

                def find(bridge, widget):
                    return next(k for k, v in bridge._widgets.items() if v is widget)

                # Configurações: every check box of the classic page is there and toggles the real one
                st = w._page_bridges['settings']
                wid = find(st, w.quick_ui_chk)
                st.refresh()
                self.assertEqual(st.state[wid]['text'], w.quick_ui_chk.text())
                before = w.quick_ui_chk.isChecked()
                st.click(wid)
                self.assertNotEqual(w.quick_ui_chk.isChecked(), before)
                st.click(wid)

                # Downloads: the links box writes into the classic editor; combos select the same index
                dl = w._page_bridges['downloads']
                links = find(dl, w.links)
                dl.setText(links, 'https://tidal.com/album/1')
                self.assertEqual(w.links.toPlainText(), 'https://tidal.com/album/1')
                combos = [k for k, v in dl._widgets.items() if hasattr(v, 'setCurrentIndex') and hasattr(v, 'itemText')]
                self.assertTrue(combos)
                cb = dl._widgets[combos[0]]
                if cb.count() > 1:
                    dl.selectIndex(combos[0], 1)
                    self.assertEqual(cb.currentIndex(), 1)

                # Histórico: filter rows hidden by the classic filter are hidden in QML too
                hs = w._page_bridges['history']
                t = w.history_table
                t.setRowCount(3)
                for r in range(3):
                    for c in range(t.columnCount()):
                        t.setItem(r, c, QTableWidgetItem(f'r{r}c{c}'))
                t.setRowHidden(1, True)
                tid = find(hs, t)
                hs.refresh()
                self.assertEqual([x['row'] for x in hs.state[tid]['rows']], [0, 2])
                self.assertFalse(hs.state[tid]['rows'][0]['checkable'])
                empty_key = f'empty.{tid}'
                self.assertIn(empty_key, hs.state)

                # the page tree keeps the classic order and the static structure stays out of `state`
                self.assertTrue(hs.tree)
                self.assertNotIn('tree', hs.state)
            finally:
                w.close()
                w.deleteLater()
                qa.processEvents()
                for p in patches:
                    p.stop()

    def test_classic_screen_when_disabled(self):
        from PySide6.QtWidgets import QApplication
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            w, patches = _window(tmp, mlm, settings_value='false')
            try:
                self.assertIsNone(getattr(w, '_np_quick', None))
                self.assertIsNone(getattr(w, '_np_bridge', None))
                self.assertIsNone(getattr(w, '_shell_views', None))
                self.assertFalse(w._topbar_frame.isHidden())
                self.assertFalse(w._bottombar_frame.isHidden())
            finally:
                w.close()
                w.deleteLater()
                qa.processEvents()
                for p in patches:
                    p.stop()


if __name__ == '__main__':
    unittest.main()
