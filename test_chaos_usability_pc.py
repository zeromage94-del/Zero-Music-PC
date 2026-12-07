"""Suíte caótica de usabilidade diária (PC / Zero Music):
cobre reprodução rápida durante download, cancelamento + .part, retry de falhas,
letras offline/ausentes + tradução sem chave IA, criação de playlist IA sem chave OpenRouter,
arquivos FLAC/MP3 0-byte ou corrompidos, e caminhos/títulos longos com acentos/Unicode/emoji.
"""
from __future__ import annotations

import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
import wave

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QApplication, QMessageBox

import app as mlm
import library_tools


def _write_wav(path: Path, sr: int = 44100, dur: float = 0.6) -> None:
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(int(sr * dur)):
            v = int(10000 * math.sin(2 * math.pi * 440.0 * i / sr))
            frames.extend(struct.pack('<hh', v, v))
        wf.writeframes(bytes(frames))


def _make_flac_or_wav(target: Path, wav_src: Path) -> Path:
    ff = mlm.executable('ffmpeg')
    if ff:
        subprocess.run(
            [ff, '-y', '-i', str(wav_src), '-c:a', 'flac', str(target)],
            capture_output=True,
            check=True,
        )
    else:
        shutil.copy(wav_src, target)
    return target


class ChaosUsabilityPcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def _new_window(self) -> mlm.MainWindow:
        with patch.object(mlm.MainWindow, '_refresh_deps', lambda self: None), \
             patch.object(mlm.MainWindow, 'refresh_history', lambda self: None):
            win = mlm.MainWindow()
        return win

    def _close_window(self, win: mlm.MainWindow) -> None:
        win.player.stop()
        win.player.setSource(QUrl())
        win.close()
        self.qt_app.processEvents()

    def _scan_and_wait(self, win: mlm.MainWindow, root: Path) -> None:
        win.base = root
        win.path_box.setText(str(root))
        win.scan_library()
        for _ in range(80):
            self.qt_app.processEvents()
            if not getattr(win, '_lib_scan_running', False) and win.lib_table.rowCount() > 0:
                break
            time.sleep(0.05)
        for _ in range(10):
            self.qt_app.processEvents()
            time.sleep(0.02)

    def test_rapid_playback_while_download_job_active(self):
        tmp = Path(tempfile.mkdtemp())
        win = self._new_window()
        try:
            wav = tmp / 'tone.wav'
            _write_wav(wav)
            for idx in range(1, 4):
                _make_flac_or_wav(tmp / f'Artist {idx} - Song {idx}.flac', wav)

            self._scan_and_wait(win, tmp)
            self.assertGreaterEqual(win.lib_table.rowCount(), 3)

            fake_worker = MagicMock()
            cancel_ev = threading.Event()
            win.active_jobs[0] = {'cancel': cancel_ev, 'worker': fake_worker, 'row': 0}

            win._play_library_row(0)
            self.qt_app.processEvents()
            for i in range(10):
                win._toggle_play_pause()
                if i % 2 == 0:
                    win._play_next_track()
                else:
                    win._play_prev_track()
                self.qt_app.processEvents()

            win.player.stop()
            self.qt_app.processEvents()
            cur_path = (win._current_play_track or {}).get('path', '')
            self.assertTrue(cur_path)
            self.assertIn(0, win.active_jobs)
            self.assertFalse(cancel_ev.is_set())
        finally:
            win.active_jobs.clear()
            self._close_window(win)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_cancel_downloads_and_orphan_part_detection(self):
        tmp = Path(tempfile.mkdtemp())
        win = self._new_window()
        try:
            part_file = tmp / 'Track Incomplete.flac.part'
            part_file.write_bytes(b'fLaCpartialdata')
            self.assertIn('incompleto', library_tools.file_problem(part_file).lower())

            win.table.insertRow(0)
            for col, text in enumerate(['Qobuz', 'Track A', 'FLAC', 'Baixando']):
                from PySide6.QtWidgets import QTableWidgetItem
                win.table.setItem(0, col, QTableWidgetItem(text))

            cancel_ev = threading.Event()
            fake_worker = MagicMock()
            win.active_jobs[0] = {'cancel': cancel_ev, 'worker': fake_worker, 'row': 0}
            win.queue.append(('Qobuz', 'https://example.com/2', 1, tmp, True, 'FLAC', 'p1', 0, 'Track B'))
            win.pause_event.set()

            win.cancel()
            self.qt_app.processEvents()

            self.assertTrue(cancel_ev.is_set())
            fake_worker.abort_process_tree.assert_called_once()
            self.assertEqual(len(win.queue), 0)
            self.assertFalse(win.pause_event.is_set())
        finally:
            win.active_jobs.clear()
            win.queue.clear()
            self._close_window(win)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_retry_failed_downloads_empty_and_populated(self):
        win = self._new_window()
        try:
            win._last_failed_retry_items = []
            with patch.object(QMessageBox, 'information') as mock_info:
                win.retry_failed_downloads()
            mock_info.assert_called_once()
            self.assertIn('falha', mock_info.call_args[0][2].lower())

            win._last_failed_retry_items = [{'title': 'Song X', 'artist': 'Art X', 'url': 'https://open.spotify.com/track/123'}]
            win._last_failed_retry_meta = {'title': 'Playlist Teste', 'svc': 'Spotify'}
            with patch.object(win, '_enqueue_track_batch') as mock_enq:
                win.retry_failed_downloads()
            mock_enq.assert_called_once_with(
                'Repetir Falhas — Playlist Teste',
                [{'title': 'Song X', 'artist': 'Art X', 'url': 'https://open.spotify.com/track/123'}],
                svc='Spotify',
            )
        finally:
            self._close_window(win)

    def test_offline_missing_lyrics_and_translation_without_ai_key(self):
        tmp = Path(tempfile.mkdtemp())
        win = self._new_window()
        try:
            wav = tmp / 'tone.wav'
            _write_wav(wav)
            song = _make_flac_or_wav(tmp / 'Offline Artist - No Lyrics.flac', wav)
            win._play_local_file(song)
            self.qt_app.processEvents()

            with patch.object(mlm, 'read_tidal_token_info', return_value={}), \
                 patch.object(mlm, 'fetch_lyrics_online', side_effect=OSError('offline')):
                win._load_np_content('lyrics')
                for _ in range(30):
                    self.qt_app.processEvents()
                    time.sleep(0.02)

            rendered_lines = list(win.np_lyrics_view.line_texts() or [])
            if not rendered_lines:
                from PySide6.QtWidgets import QLabel
                rendered_lines = [lbl.text() for lbl in win.np_lyrics_view.findChildren(QLabel)]
            status_txt = win.np_lyrics_status.text() if hasattr(win, 'np_lyrics_status') else ''
            self.assertTrue(' '.join(rendered_lines + [status_txt]).strip())

            # Toggle de tradução sem chave OpenRouter não deve quebrar e deve avisar de forma amigável
            with patch.object(win, '_read_vault_secret', return_value=''), \
                 patch.object(QMessageBox, 'information') as mock_info, \
                 patch.object(QMessageBox, 'warning') as mock_warn, \
                 patch.object(win, 'open_ai_settings', create=True) if hasattr(win, 'open_ai_settings') else patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
                win._toggle_lyrics_translation(True)
                self.qt_app.processEvents()
            self.assertTrue(mock_info.called or mock_warn.called or not win.np_transl_btn.isChecked())
        finally:
            self._close_window(win)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_explore_create_ai_playlist_missing_openrouter_key(self):
        win = self._new_window()
        try:
            with patch.object(win, '_read_vault_secret', return_value=''), \
                 patch.object(QMessageBox, 'information') as mock_info:
                win.explore_create_ai_playlist()
            mock_info.assert_called_once()
            msg = mock_info.call_args[0][2].lower()
            self.assertTrue('chave' in msg or 'openrouter' in msg)
        finally:
            self._close_window(win)

    def test_zero_byte_and_corrupt_audio_audit_scan_and_playback(self):
        tmp = Path(tempfile.mkdtemp())
        win = self._new_window()
        try:
            wav = tmp / 'tone.wav'
            _write_wav(wav)
            valid = _make_flac_or_wav(tmp / 'Valid Artist - Valid Song.flac', wav)
            zero_flac = tmp / 'empty.flac'
            zero_flac.write_bytes(b'')
            zero_mp3 = tmp / 'empty.mp3'
            zero_mp3.write_bytes(b'')
            bad_flac = tmp / 'broken.flac'
            bad_flac.write_bytes(b'fLaCnotvalidheader')
            bad_mp3 = tmp / 'broken.mp3'
            bad_mp3.write_bytes(b'ID3\x03\x00brokenbytesonly')

            # valid audit succeeds; empty/corrupt files MUST fail flac_audit cleanly (not pretend valid!)
            self.assertEqual(mlm.flac_audit(valid)[1], 'FLAC')
            for bad in (zero_flac, zero_mp3, bad_flac, bad_mp3):
                with self.assertRaises(Exception, msg=f'flac_audit deveria rejeitar arquivo inválido: {bad.name}'):
                    mlm.flac_audit(bad)

            # scan_library e _play_local_file não devem derrubar a aplicação em arquivos 0-byte/corrompidos
            self._scan_and_wait(win, tmp)
            win._play_local_file(zero_flac)
            win._play_local_file(zero_mp3)
            self.qt_app.processEvents()
        finally:
            self._close_window(win)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_unicode_emoji_long_titles_and_accented_directory_paths(self):
        tmp = Path(tempfile.mkdtemp())
        win = self._new_window()
        try:
            nested = tmp / 'Música Acentuada — Teste 🎵' / 'Álbuns & Faixas Especiais'
            nested.mkdir(parents=True, exist_ok=True)
            wav = tmp / 'tone.wav'
            _write_wav(wav)
            long_title = 'Café com Ação & Éxito 🎧 ' + ('x' * 145)
            song = _make_flac_or_wav(nested / f'{long_title}.flac', wav)

            self._scan_and_wait(win, tmp)
            self.assertGreaterEqual(win.lib_table.rowCount(), 1)
            win._play_local_file(song)
            self.qt_app.processEvents()
            self.assertTrue(win.bottom_title.text())
        finally:
            self._close_window(win)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
