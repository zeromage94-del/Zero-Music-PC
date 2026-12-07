"""Testes automatizados da integração OpenRouter IA (openrouter/free) para playlists no PC."""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from ai_playlist import (
    AiPlaylistError,
    DEFAULT_OPENROUTER_MODEL,
    generate_ai_playlist,
    verify_openrouter_connection,
)


class AiPlaylistTests(unittest.TestCase):
    def test_openrouter_connection_ok_with_punctuation(self):
        sess = MagicMock()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            'model': 'meta-llama/llama-3.3-70b-instruct:free',
            'choices': [{'message': {'content': 'OK.'}}],
        }
        sess.post.return_value = resp

        res = verify_openrouter_connection('sk-test-fake', model=DEFAULT_OPENROUTER_MODEL, session=sess)
        self.assertTrue(res['ok'])
        self.assertEqual(res['model_requested'], 'openrouter/free')
        self.assertEqual(res['model_used'], 'meta-llama/llama-3.3-70b-instruct:free')

    def test_generate_ai_playlist_prompt_mode_parses_fenced_json_and_deduplicates(self):
        sess = MagicMock()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            'model': 'openrouter/free',
            'choices': [
                {
                    'message': {
                        'content': (
                            '```json\n'
                            '{"title":"Estrada Noturna Rock","description":"Clássicos de rock para dirigir",'
                            '"tracks":['
                            '{"title":"Highway to Hell","artist":"AC/DC","album":"Highway to Hell"},'
                            '{"title":"Highway to Hell","artist":"AC/DC","album":"Highway to Hell"},'
                            '{"title":"Hotel California","artist":"Eagles","album":"Hotel California"}'
                            ']}\n```'
                        )
                    }
                }
            ],
        }
        sess.post.return_value = resp

        pl = generate_ai_playlist('Rock para estrada', api_key='sk-test-fake', max_tracks=10, session=sess)
        self.assertEqual(pl.title, 'Estrada Noturna Rock')
        self.assertEqual(len(pl.tracks), 2)
        self.assertEqual(pl.tracks[0]['artist'], 'AC/DC')
        self.assertEqual(pl.tracks[1]['title'], 'Hotel California')

    def test_generate_ai_playlist_library_curation_mode(self):
        sess = MagicMock()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            'model': 'openrouter/free',
            'choices': [
                {
                    'message': {
                        'content': '{"title":"Mix Foco","description":"Seleção da biblioteca","trackIds":[0,2,999]}'
                    }
                }
            ],
        }
        sess.post.return_value = resp

        lib = [
            {'title': 'Time', 'artist': 'Pink Floyd', 'path': '/a.flac'},
            {'title': 'Noise', 'artist': 'Other', 'path': '/b.flac'},
            {'title': 'Veridis Quo', 'artist': 'Daft Punk', 'path': '/c.flac'},
        ]
        pl = generate_ai_playlist('Foco total', api_key='sk-test-fake', library_tracks=lib, session=sess)
        self.assertEqual(pl.title, 'Mix Foco')
        self.assertEqual(len(pl.tracks), 2)
        self.assertEqual([t['title'] for t in pl.tracks], ['Time', 'Veridis Quo'])

    def test_openrouter_http_error_raises_clean_exception(self):
        sess = MagicMock()
        resp = MagicMock()
        resp.status_code = 401
        resp.json.return_value = {'error': {'message': 'Invalid API key'}}
        sess.post.return_value = resp

        with self.assertRaisesRegex(AiPlaylistError, 'HTTP 401'):
            verify_openrouter_connection('sk-invalid', session=sess)


if __name__ == '__main__':
    unittest.main()
