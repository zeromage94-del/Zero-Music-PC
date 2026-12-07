"""Testes caóticos de Player, Now Playing Sync, Pureza de Áudio padrão e Cofre de Credenciais."""
from __future__ import annotations

import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import wave

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app as mlm


def _write_wav(path: Path, sr: int = 44100, dur: float = 1.5) -> None:
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(int(sr * dur)):
            v = int(12000 * math.sin(2 * math.pi * 440.0 * i / sr))
            frames.extend(struct.pack('<hh', v, v))
        wf.writeframes(bytes(frames))


class ChaosPlayerAndSecurityTests(unittest.TestCase):
    def test_pure_audio_defaults_and_visual_browse_does_not_hijack_next_track(self):
        app = QApplication.instance() or QApplication([])
        ff = mlm.executable('ffmpeg')
        tmp_dir = tempfile.mkdtemp()
        root = Path(tmp_dir)
        try:
            wav = root / 'tone.wav'
            _write_wav(wav)
            for idx in range(1, 5):
                fl = root / f'Artist {idx} - Track {idx}.flac'
                if ff:
                    subprocess.run([ff, '-y', '-i', str(wav), '-c:a', 'flac', str(fl)], capture_output=True, check=True)
                else:
                    shutil.copy(wav, fl)

            with patch.object(mlm.MainWindow, '_refresh_deps', lambda self: None), \
                 patch.object(mlm.MainWindow, 'refresh_history', lambda self: None):
                win = mlm.MainWindow()

            # 1) Pureza de áudio padrão (sem processamento automático não solicitado)
            win.settings.remove('crossfadeSec')
            win.settings.remove('normalize')
            self.assertEqual(win._crossfade_ms(), 0)
            self.assertEqual(str(win.settings.value('normalize', 'false')), 'false')
            self.assertEqual(win._eq_preset, 'flat')

            # 2) Carrega biblioteca real
            win.base = root
            win.path_box.setText(str(root))
            win.scan_library()
            for _ in range(40):
                app.processEvents()
                if win.lib_table.rowCount() >= 4:
                    break
                time.sleep(0.05)
            self.assertGreaterEqual(win.lib_table.rowCount(), 4)

            # 3) Toca linha 0, seleciona visualmente linha 3 sem tocar e clica Próxima -> deve tocar linha 1!
            win._play_library_row(0)
            app.processEvents()
            expected_row1 = win.lib_table.item(1, 0).data(Qt.UserRole)
            win.lib_table.setCurrentCell(3, 0)
            app.processEvents()
            win._play_next_track()
            app.processEvents()
            self.assertEqual((win._current_play_track or {}).get('path'), expected_row1)

            # 4) Spam rápido de Play/Pause 20x + Next/Prev 15x mantém player.source() sincronizado com a UI
            for _ in range(20):
                QTest.mouseClick(win.bottom_play_btn, Qt.LeftButton)
                app.processEvents()
            for i in range(15):
                if i % 2 == 0:
                    win._play_next_track()
                else:
                    win._play_prev_track()
                app.processEvents()
            src_name = Path(win.player.source().toLocalFile()).name
            cur_name = Path((win._current_play_track or {}).get('path', '')).name
            self.assertEqual(src_name, cur_name)

            # 5) Shuffle Next com múltiplas faixas nunca repete a mesma faixa
            win._set_shuffle_mode(True)
            before_p = (win._current_play_track or {}).get('path')
            win._play_next_track()
            app.processEvents()
            self.assertNotEqual((win._current_play_track or {}).get('path'), before_p)
            win._set_shuffle_mode(False)

            win.player.stop()
            win.player.setSource(QUrl())
            win.close()
            app.processEvents()
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_vault_secret_helper_removes_plaintext_registry_key(self):
        app = QApplication.instance() or QApplication([])
        with patch.object(mlm.MainWindow, '_refresh_deps', lambda self: None), \
             patch.object(mlm.MainWindow, 'refresh_history', lambda self: None):
            win = mlm.MainWindow()
        try:
            stored: dict[tuple[str, str], str] = {}

            class FakeKeyring:
                @staticmethod
                def get_password(svc, key):
                    return stored.get((svc, key))

                @staticmethod
                def set_password(svc, key, val):
                    stored[(svc, key)] = val

                @staticmethod
                def delete_password(svc, key):
                    stored.pop((svc, key), None)

            with patch.dict('sys.modules', {'keyring': FakeKeyring}):
                win.settings.setValue('__test_legacy_secret', 'segredo-teste')
                # Migração automática do registro para o cofre
                got = win._read_vault_secret('__test-vault-k', '__test_legacy_secret')
                self.assertEqual(got, 'segredo-teste')
                self.assertFalse(win.settings.contains('__test_legacy_secret'))
                self.assertEqual(stored[(mlm.APP_ID, '__test-vault-k')], 'segredo-teste')
                win._write_vault_secret('__test-vault-k', '', '__test_legacy_secret')
                self.assertNotIn((mlm.APP_ID, '__test-vault-k'), stored)
        finally:
            win.close()
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
