"""Testes de metadados completos (FLAC + MP3 320 com capa), tradução OpenRouter, SyncedLyricsView, Retry Failed, AI 1-click e Sync PC <-> Android."""
from __future__ import annotations

import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import wave

from mutagen.flac import FLAC
from mutagen.id3 import ID3
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import app as mlm
from library_sync import export_portable_library, merge_favorites_non_destructive, parse_portable_library
from lyrics_extras import translate_lines
from qobuz_engine import QobuzEngine, QobuzTrack


def _make_png_1x1() -> bytes:
    # PNG 1x1 válido (>100 bytes com padding de comentário para passar validação >100B)
    return (
        b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde'
        b'\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0'
        b'\x00\x00\x00\x40tEXtComment\x00' + b'A' * 56 + b'\x00\x00\x00\x00\x00\x00\x00\x00IEND\xaeB`\x82'
    )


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


class UxMetadataAndSyncTests(unittest.TestCase):
    def test_qobuz_embeds_full_artist_metadata_and_cover_on_both_flac_and_mp3(self):
        ff = mlm.executable('ffmpeg')
        if not ff:
            self.skipTest('ffmpeg não disponível')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / 'src.wav'
            flac_p = root / 'song.flac'
            mp3_p = root / 'song.mp3'
            _write_wav(wav)
            subprocess.run([ff, '-y', '-i', str(wav), '-c:a', 'flac', str(flac_p)], capture_output=True, check=True)
            subprocess.run([ff, '-y', '-i', str(wav), '-c:a', 'libmp3lame', '-b:a', '320k', str(mp3_p)], capture_output=True, check=True)

            sess = MagicMock()
            cov_resp = MagicMock()
            cov_resp.status_code = 200
            cov_resp.content = _make_png_1x1()
            sess.get.return_value = cov_resp

            eng = QobuzEngine(app_id='1', user_auth_token='t', app_secrets=['s'], session=sess)
            track = QobuzTrack(
                track_id=101,
                title='Veridis Quo',
                artist='Daft Punk',
                album='Discovery',
                album_artist='Daft Punk',
                track_number=11,
                disc_number=1,
                genre='Electronic',
                year='2001',
                isrc='GBDUW0000059',
                label='Virgin Records',
                composer='Thomas Bangalter',
                cover_url='https://cdn.example.invalid/cover.png',
            )

            # 1) FLAC tags + capa
            eng._embed_flac_tags(flac_p, track)
            fl = FLAC(str(flac_p))
            self.assertEqual(fl['title'], ['Veridis Quo'])
            self.assertEqual(fl['artist'], ['Daft Punk'])
            self.assertEqual(fl['albumartist'], ['Daft Punk'])
            self.assertEqual(fl['album'], ['Discovery'])
            self.assertEqual(fl['genre'], ['Electronic'])
            self.assertEqual(fl['isrc'], ['GBDUW0000059'])
            self.assertEqual(fl['organization'], ['Virgin Records'])
            self.assertEqual(len(fl.pictures), 1)
            self.assertEqual(fl.pictures[0].mime, 'image/png')

            # 2) MP3 320 ID3 tags + capa APIC
            eng._embed_mp3_tags(mp3_p, track)
            id3 = ID3(str(mp3_p))
            self.assertEqual(str(id3['TIT2']), 'Veridis Quo')
            self.assertEqual(str(id3['TPE1']), 'Daft Punk')
            self.assertEqual(str(id3['TPE2']), 'Daft Punk')
            self.assertEqual(str(id3['TALB']), 'Discovery')
            self.assertEqual(str(id3['TCON']), 'Electronic')
            self.assertEqual(str(id3['TSRC']), 'GBDUW0000059')
            self.assertEqual(str(id3['TPUB']), 'Virgin Records')
            self.assertEqual(len(id3.getall('APIC')), 1)
            self.assertEqual(id3.getall('APIC')[0].mime, 'image/png')

    def test_lyrics_translation_retries_on_empty_reasoning_response_with_openrouter_headers(self):
        sess = MagicMock()
        r_empty = MagicMock()
        r_empty.status_code = 200
        r_empty.json.return_value = {'choices': [{'message': {'content': ''}}]}
        r_ok = MagicMock()
        r_ok.status_code = 200
        r_ok.json.return_value = {'choices': [{'message': {'content': '["Olá mundo", "Boa noite"]'}}]}
        sess.post.side_effect = [r_empty, r_ok]

        got = translate_lines(['Hello world', 'Good night'], 'https://openrouter.ai/api/v1', 'sk-fake', 'openrouter/free', session=sess)
        self.assertEqual(got, ['Olá mundo', 'Boa noite'])
        self.assertEqual(sess.post.call_count, 2)
        sent_headers = sess.post.call_args_list[0].kwargs['headers']
        self.assertIn('HTTP-Referer', sent_headers)
        self.assertEqual(sess.post.call_args_list[0].kwargs['json']['max_tokens'], 4096)

    def test_cross_platform_zero_music_sync_roundtrip_and_non_destructive_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'zero_music_sync.json'
            export_portable_library(
                out,
                favorites=[
                    {'title': 'Time', 'artist': 'Pink Floyd', 'album': 'DSOTM', 'isrc': 'GBN9Y1100076'},
                    {'title': 'Time', 'artist': 'Pink Floyd', 'album': 'DSOTM', 'isrc': 'gbn9y1100076'},
                ],
                playlists=[{'name': 'Classic Rock', 'tracks': [{'title': 'Time', 'artist': 'Pink Floyd'}]}],
                source='pc',
            )
            parsed = parse_portable_library(out.read_text(encoding='utf-8'))
            self.assertEqual(len(parsed['favorites']), 1)
            self.assertEqual(parsed['playlists'][0]['name'], 'Classic Rock')

            merged, added = merge_favorites_non_destructive(
                [{'title': 'Time', 'artist': 'Pink Floyd', 'isrc': 'GBN9Y1100076'}],
                [
                    {'title': 'Time', 'artist': 'Pink Floyd', 'isrc': 'GBN9Y1100076'},
                    {'title': 'Nightcall', 'artist': 'Kavinsky'},
                ],
            )
            self.assertEqual(added, 1)
            self.assertEqual(len(merged), 2)

    def test_pc_one_click_ai_playlist_download_and_retry_failed_button(self):
        app = QApplication.instance() or QApplication([])
        with patch.object(mlm.MainWindow, '_refresh_deps', lambda self: None), \
             patch.object(mlm.MainWindow, 'refresh_history', lambda self: None), \
             patch.object(mlm.MainWindow, '_start_next', lambda self: None):
            win = mlm.MainWindow()
            try:
                # 1) Playlist IA sem URLs no Explorar -> 1 clique em Baixar Selecionadas enfileira lote diretamente
                ai_tracks = [
                    {'index': 1, 'title': 'Back in Black', 'artist': 'AC/DC', 'album': 'Back in Black', 'quality': 'IA', 'url': ''},
                    {'index': 2, 'title': 'Nightcall', 'artist': 'Kavinsky', 'album': 'OutRun', 'quality': 'IA', 'url': ''},
                ]
                win._populate_explore_table(ai_tracks, hero_title='Rock IA', hero_badge='IA • openrouter/free')
                win.explore_download_selected()
                self.assertEqual(len(win.queue), 1)
                row = win.queue[0][2]
                self.assertEqual(len(win._batch_payloads[row]['tracks']), 2)

                # 2) Botão Repetir Falhas re-enfileira apenas os itens que falharam
                win._last_failed_retry_items = [{'title': 'Failed Track', 'artist': 'Artist X', 'url': ''}]
                win._last_failed_retry_meta = {'svc': 'Spotify', 'title': 'Mix'}
                win.retry_failed_btn.setEnabled(True)
                win.retry_failed_downloads()
                self.assertEqual(len(win.queue), 2)
                self.assertFalse(win.retry_failed_btn.isEnabled())

                # 3) SyncedLyricsView renderiza tradução em itálico dourado estilo Android
                win.np_lyrics_view.set_lyrics('[00:01.00] Hello world\n[00:04.00] Good night')
                win.np_lyrics_view.set_extras(transl=['Olá mundo', 'Boa noite'])
                win.np_lyrics_view.set_show(transl=True)
                html_out = win.np_lyrics_view._line_html(0)
                self.assertIn('Olá mundo', html_out)
                self.assertIn('font-style:italic', html_out)
            finally:
                win.close()
                app.processEvents()


if __name__ == '__main__':
    unittest.main()
