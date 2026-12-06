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

    def test_classic_screen_when_disabled(self):
        from PySide6.QtWidgets import QApplication
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            w, patches = _window(tmp, mlm, settings_value='false')
            try:
                self.assertIsNone(getattr(w, '_np_quick', None))
                self.assertIsNone(getattr(w, '_np_bridge', None))
            finally:
                w.close()
                w.deleteLater()
                qa.processEvents()
                for p in patches:
                    p.stop()


if __name__ == '__main__':
    unittest.main()
