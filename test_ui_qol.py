"""Quality-of-life features: link detection, clipboard offer, drag & drop, Ctrl+K, diagnostics."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import ui_qol

try:
    import PySide6  # noqa: F401
    _HAS_QT = True
except Exception:
    _HAS_QT = False


class LinkDetectionTest(unittest.TestCase):
    def test_extracts_supported_links_and_dedupes(self):
        text = ('olha https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd?si=1, '
                'e https://tidal.com/browse/album/123456. de novo '
                'https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd?si=1 '
                'https://youtu.be/dQw4w9WgXcQ spotify:track:4uLU6hMCjMI75M1A2tKUQC '
                'https://exemplo.com/nada')
        links = ui_qol.extract_music_links(text)
        self.assertEqual(links, [
            'https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd?si=1',
            'https://tidal.com/browse/album/123456',
            'https://youtu.be/dQw4w9WgXcQ',
            'spotify:track:4uLU6hMCjMI75M1A2tKUQC',
        ])

    def test_no_links(self):
        self.assertEqual(ui_qol.extract_music_links('só texto https://google.com'), [])
        self.assertEqual(ui_qol.extract_music_links(None), [])

    def test_describe(self):
        self.assertEqual(ui_qol.describe_links(['https://open.spotify.com/track/x']), 'link do Spotify')
        self.assertEqual(ui_qol.describe_links(['a', 'b']), '2 links de música')

    def test_clipboard_offer_only_once_and_not_if_queued(self):
        offer = ui_qol.ClipboardOffer()
        url = 'https://tidal.com/browse/track/1'
        self.assertEqual(offer.check(url), [url])
        self.assertEqual(offer.check(url), [])  # same clipboard: not offered twice
        offer2 = ui_qol.ClipboardOffer()
        self.assertEqual(offer2.check(url, already_in_box=url + '\n'), [])

    def test_memory_reading(self):
        mem = ui_qol.process_memory_mb()
        self.assertTrue(mem is None or mem > 1)


@unittest.skipUnless(_HAS_QT, 'PySide6 required')
class MainWindowQolTest(unittest.TestCase):
    def test_window_features(self):
        from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
        from PySide6.QtGui import QDropEvent
        from PySide6.QtWidgets import QApplication
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(mlm, 'app_data', lambda: Path(tmp) / 'appdata'), \
                patch.object(mlm.MainWindow, '_refresh_deps', lambda self, *a, **k: None), \
                patch.object(mlm.MainWindow, 'refresh_history', lambda self: None), \
                patch.object(mlm.MainWindow, 'add_jobs', lambda self: None):
            w = mlm.MainWindow()
            w.resize(1280, 800)
            w.show()
            qa.processEvents()

            # Ctrl+K focuses the omnibar
            w._focus_omnibar()
            qa.processEvents()
            views = getattr(w, '_shell_views', None)
            if views:   # Qt Quick top bar: its own field (synced with omni_input) gets the focus
                item = views['top'].quickWindow().activeFocusItem()
                self.assertIsNotNone(item)
                self.assertIn('TextInput', item.metaObject().className())
            else:
                self.assertTrue(w.omni_input.hasFocus() or qa.focusWidget() is w.omni_input)

            # Copied link -> banner offer -> accepted -> link lands in the download box
            qa.clipboard().setText('https://open.spotify.com/album/abc123XYZ')
            w._on_app_state_changed(Qt.ApplicationActive)
            self.assertTrue(w._link_banner.isVisible())
            w._link_banner._accept()
            self.assertIn('https://open.spotify.com/album/abc123XYZ', w.links.toPlainText())
            # Same clipboard is not offered again
            w._link_banner.hide()
            w._on_app_state_changed(Qt.ApplicationActive)
            self.assertFalse(w._link_banner.isVisible())

            # Drag & drop of a link anywhere on the window
            md = QMimeData()
            md.setUrls([QUrl('https://tidal.com/browse/playlist/xyz-1')])
            ev = QDropEvent(QPointF(200, 200), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
            w.dropEvent(ev)
            self.assertIn('https://tidal.com/browse/playlist/xyz-1', w.links.toPlainText())

            # Diagnostics overlay toggles and shows real readings
            w._toggle_diagnostics()
            self.assertTrue(w._diag.isVisible())
            self.assertIn('Hz', w._diag.text())
            w._toggle_diagnostics()
            self.assertFalse(w._diag.isVisible())
            w.close()
            w.deleteLater()
            qa.processEvents()


class EtaTests(unittest.TestCase):
    def test_no_estimate_without_enough_data(self):
        self.assertIsNone(ui_qol.estimate_remaining_s(5, 50))
        self.assertIsNone(ui_qol.estimate_remaining_s(60, 1))
        self.assertIsNone(ui_qol.estimate_remaining_s(60, 100))
        self.assertIsNone(ui_qol.estimate_remaining_s(60, None))

    def test_linear_estimate_and_format(self):
        self.assertAlmostEqual(ui_qol.estimate_remaining_s(60, 25), 180)
        self.assertEqual(ui_qol.format_eta(180), '~3 min restantes')
        self.assertEqual(ui_qol.format_eta(42), '~45 s restantes')
        self.assertEqual(ui_qol.format_eta(3900), '~1 h 05 min restantes')
        self.assertEqual(ui_qol.format_eta(None), '')



class UndoAndEmptyStateTest(unittest.TestCase):
    def test_undo_and_empty_states(self):
        from PySide6.QtWidgets import QApplication, QTableWidgetItem
        import app as mlm
        qa = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(mlm, 'app_data', lambda: Path(tmp) / 'appdata'), \
                patch.object(mlm.MainWindow, '_refresh_deps', lambda self, *a, **k: None), \
                patch.object(mlm.MainWindow, 'add_jobs', lambda self: None), \
                patch.object(mlm.MainWindow, '_start_next', lambda self: self._update_queue_summary()):
            w = mlm.MainWindow()
            w.resize(1280, 800)
            w.show()
            qa.processEvents()

            # Empty queue shows a friendly empty state with an action
            w._update_queue_summary()
            es = w._empty_states['queue']
            self.assertFalse(es.isHidden())
            self.assertEqual(es.title(), 'A fila está vazia')

            def add_waiting(n):
                for i in range(n):
                    row = w.table.rowCount()
                    w.table.insertRow(row)
                    for col, v in enumerate(['TIDAL', f'Album {i}', 'Max', 'Na fila']):
                        w.table.setItem(row, col, QTableWidgetItem(v))
                    w.queue.append(('TIDAL', f'https://tidal.com/album/{i}', row, Path(tmp), True, 'Max', 'flat_artist', 0, f'Album {i}'))
                w._update_queue_summary()

            add_waiting(3)
            self.assertTrue(es.isHidden())

            # Clearing the queue (no active job) removes rows; Desfazer puts them back
            w.clear_queue_table()
            self.assertEqual(w.table.rowCount(), 0)
            self.assertFalse(es.isHidden())
            self.assertTrue(w._undo_bar.isVisible())
            w._undo_bar._undo()
            self.assertEqual(len(w.queue), 3)
            self.assertEqual(w.table.rowCount(), 3)
            self.assertEqual([w.table.item(r, 3).text() for r in range(3)], ['Na fila'] * 3)
            self.assertEqual([q[2] for q in w.queue], [0, 1, 2])
            self.assertFalse(w._undo_bar.isVisible())
            self.assertTrue(es.isHidden())

            # Cancel keeps the rows as "Cancelado"; Desfazer reuses them instead of duplicating
            w.cancel()
            self.assertEqual(w.queue, [])
            self.assertEqual(w.table.item(1, 3).text(), 'Cancelado')
            w._undo_bar._undo()
            self.assertEqual(w.table.rowCount(), 3)
            self.assertEqual(len(w.queue), 3)
            self.assertEqual(w.table.item(1, 3).text(), 'Na fila')

            # Clearing history can be undone
            mlm.append_download_history({'timestamp': 't', 'source': 'TIDAL', 'title': 'X', 'status': 'Concluído'})
            w.refresh_history()
            self.assertEqual(w.history_table.rowCount(), 1)
            self.assertTrue(w._empty_states['history'].isHidden())
            w._clear_history_clicked()
            self.assertEqual(w.history_table.rowCount(), 0)
            self.assertEqual(w._empty_states['history'].title(), 'Nenhum download ainda')
            self.assertFalse(w._empty_states['history'].isHidden())
            w._undo_bar._undo()
            self.assertEqual(w.history_table.rowCount(), 1)
            self.assertEqual(len(mlm.load_download_history()), 1)

            # History filter with no match -> "Nada encontrado" + clear action
            w.hist_search.setText('zzz-nada')
            w._apply_history_filter()
            self.assertEqual(w._empty_states['history'].title(), 'Nada encontrado com esse filtro')
            w._clear_history_filter()
            self.assertTrue(w._empty_states['history'].isHidden())

            # Library: search with no match -> empty state that clears the search
            w.lib_table.setRowCount(1)
            for c, v in enumerate(['Song', 'Artist', 'FLAC', '16-bit', '—', 'Sim', '1 MB']):
                w.lib_table.setItem(0, c, QTableWidgetItem(v))
            w._lib_view = 'songs'
            w.lib_search.setText('nao-existe')
            w._apply_library_filters()
            les = w._empty_states['library']
            self.assertEqual(les.title(), 'Nenhuma música encontrada')
            self.assertFalse(les.isHidden())
            les._btn.click()
            self.assertEqual(w.lib_search.text(), '')
            self.assertTrue(les.isHidden())

            w.close()
            w.deleteLater()
            qa.processEvents()


if __name__ == '__main__':
    unittest.main()
