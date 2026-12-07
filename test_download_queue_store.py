"""Testes para persistência da fila de downloads e retentativas de falhas."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from download_queue_store import clear_download_state, load_download_state, save_download_state


class DownloadQueueStoreTests(unittest.TestCase):
    def test_save_load_and_clear_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'download_queue_state.json'
            save_download_state(
                p,
                pending_items=[{'svc': 'Spotify', 'url': 'https://open.spotify.com/track/1', 'disp': 'Song 1'}],
                failed_items=[{'title': 'Failed Track', 'artist': 'Artist', 'url': 'https://open.spotify.com/track/2'}],
                failed_meta={'title': 'Playlist A', 'svc': 'Spotify'},
            )
            loaded = load_download_state(p)
            self.assertEqual(len(loaded['pending']), 1)
            self.assertEqual(loaded['pending'][0]['disp'], 'Song 1')
            self.assertEqual(len(loaded['failedItems']), 1)
            self.assertEqual(loaded['failedMeta']['title'], 'Playlist A')

            clear_download_state(p)
            empty = load_download_state(p)
            self.assertEqual(empty['pending'], [])
            self.assertEqual(empty['failedItems'], [])

    def test_corrupt_json_returns_safe_empty_state(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'broken.json'
            p.write_text('{not valid json', encoding='utf-8')
            loaded = load_download_state(p)
            self.assertEqual(loaded['pending'], [])
            self.assertEqual(loaded['failedItems'], [])


if __name__ == '__main__':
    unittest.main()
