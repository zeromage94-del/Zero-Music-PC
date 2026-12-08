import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from play_history import PlayHistory
from spotify_web import (
    REDIRECT_URI,
    SpotifyAuthError,
    SpotifyClient,
    authorize_url,
    build_daily_mixes,
    generate_totp_code,
    pkce_pair,
    to_track,
)


def _art(i, genres):
    return {'id': f'a{i}', 'name': f'Artista {i}', 'genres': genres, 'images': [{'url': f'img{i}'}]}


def _tr(i, artist_id, name=None):
    return {'title': name or f'Faixa {i}', 'artist': artist_id, 'artist_ids': [artist_id], 'spotify_id': f's{i}',
            'cover_big': 'c'}


class SpotifyTests(unittest.TestCase):
    def test_pkce_and_url(self):
        v, c = pkce_pair()
        self.assertGreaterEqual(len(v), 43)
        self.assertNotIn('=', c)
        u = authorize_url('cid', c, 'st')
        self.assertIn('code_challenge_method=S256', u)
        self.assertIn('user-top-read', u.replace('+', ' ').replace('%20', ' '))
        self.assertIn('127.0.0.1', REDIRECT_URI)

    def test_to_track(self):
        t = to_track({'name': 'Kids', 'artists': [{'name': 'MGMT', 'id': 'x'}], 'duration_ms': 302000,
                      'external_ids': {'isrc': 'us123'}, 'album': {'name': 'Oracular', 'images': [{'url': 'big'}, {'url': 'small'}]},
                      'id': 'sp1', 'external_urls': {'spotify': 'https://open.spotify.com/track/sp1'}})
        self.assertEqual((t['title'], t['artist'], t['duration_s'], t['isrc'], t['cover_url'], t['cover_big']),
                         ('Kids', 'MGMT', 302, 'US123', 'small', 'big'))

    def test_daily_mixes(self):
        artists = [_art(1, ['indie rock']), _art(2, ['rock']), _art(3, ['funk carioca']), _art(4, ['brazilian phonk'])]
        user = [_tr(i, 'a1') for i in range(5)] + [_tr(100 + i, 'a3') for i in range(3)]
        pops = {f'a{k}': [_tr(1000 * k + i, f'a{k}') for i in range(10)] for k in range(1, 5)}
        mixes = build_daily_mixes(artists, user, pops, day=date(2026, 12, 5))
        self.assertEqual(len(mixes), 2)
        self.assertEqual(mixes[0]['name'], 'Mix diário 1')
        all_ids = [t['spotify_id'] for m in mixes for t in m['tracks']]
        self.assertEqual(len(all_ids), len(set(all_ids)))            # nada repete entre mixes
        self.assertTrue(all(len(m['tracks']) <= 30 for m in mixes))
        again = build_daily_mixes(artists, user, {k: list(v) for k, v in pops.items()}, day=date(2026, 12, 5))
        self.assertEqual([t['spotify_id'] for t in again[0]['tracks']], [t['spotify_id'] for t in mixes[0]['tracks']])
        other_day = build_daily_mixes(artists, user, {k: list(v) for k, v in pops.items()}, day=date(2026, 12, 6))
        self.assertNotEqual([t['spotify_id'] for t in other_day[0]['tracks']], [t['spotify_id'] for t in mixes[0]['tracks']])

    def test_client_refresh_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            http = MagicMock()
            ok_token = MagicMock(status_code=200)
            ok_token.json.return_value = {'access_token': 'AT2', 'expires_in': 3600}
            http.post.return_value = ok_token
            unauthorized = MagicMock(status_code=401)
            ok = MagicMock(status_code=200)
            ok.json.return_value = {'display_name': 'Felipe'}
            http.get.side_effect = [unauthorized, ok]
            c = SpotifyClient(Path(tmp) / 's.json', 'cid', session=http)
            self.assertFalse(c.connected)
            c.tokens = {'access_token': 'AT1', 'refresh_token': 'RT', 'expires_at': 9e12}
            self.assertTrue(c.connected)
            self.assertEqual(c.me()['display_name'], 'Felipe')
            self.assertEqual(c.tokens['access_token'], 'AT2')     # renovou após 401
            self.assertEqual(SpotifyClient(Path(tmp) / 's.json').client_id, 'cid')
            c.logout()
            self.assertFalse(c.connected)

    def test_totp_sp_dc_pagination_and_403_handling(self):
        # 1) RFC 6238 TOTP returns 6 digits deterministically
        code1 = generate_totp_code('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 1700000000)
        code2 = generate_totp_code('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 1700000000)
        self.assertEqual(len(code1), 6)
        self.assertTrue(code1.isdigit())
        self.assertEqual(code1, code2)

        with tempfile.TemporaryDirectory() as tmp:
            http = MagicMock()
            # 2) HTTP 403 raises SpotifyAuthError with helpful sp_dc guidance
            resp_403 = MagicMock(status_code=403)
            resp_403.json.return_value = {'error': {'message': 'User not registered in Developer Dashboard'}}
            http.get.return_value = resp_403
            c = SpotifyClient(Path(tmp) / 's403.json', 'cid', session=http)
            c.tokens = {'access_token': 'AT1', 'expires_at': 9e12, 'auth_mode': 'pkce'}
            with self.assertRaises(SpotifyAuthError) as ctx:
                c.me()
            self.assertIn('403', str(ctx.exception))

            # 3) Pagination across next URL in playlists() and official_daily_mixes()
            p1 = MagicMock(status_code=200)
            p1.json.return_value = {
                'items': [{'id': 'dm1', 'name': 'Daily Mix 1', 'owner': {'id': 'spotify'},
                           'tracks': {'total': 50}, 'images': [{'url': 'https://img/dm1'}]}],
                'next': 'https://api.spotify.com/v1/me/playlists?offset=50&limit=50',
            }
            p2 = MagicMock(status_code=200)
            p2.json.return_value = {
                'items': [{'id': 'pl2', 'name': 'Minha Playlist', 'owner': {'id': 'user1'},
                           'tracks': {'total': 12}, 'images': []}],
                'next': None,
            }
            http.get.side_effect = [p1, p2]
            pls = c.playlists(limit=100)
            self.assertEqual([p['id'] for p in pls], ['dm1', 'pl2'])

            p_tracks = MagicMock(status_code=200)
            p_tracks.json.return_value = {
                'items': [{'track': {
                    'id': 'tr1', 'name': 'Kids', 'duration_ms': 302000,
                    'artists': [{'id': 'a1', 'name': 'MGMT'}],
                    'album': {'name': 'Oracular', 'images': [{'url': 'https://img/a1'}]},
                    'external_ids': {'isrc': 'US123'},
                    'external_urls': {'spotify': 'https://open.spotify.com/track/tr1'},
                }}],
                'next': None,
            }
            http.get.side_effect = [p1, p2, p_tracks]
            dms = c.official_daily_mixes()
            self.assertEqual(len(dms), 1)
            self.assertEqual(dms[0]['name'], 'Daily Mix 1')
            self.assertTrue(dms[0]['official'])
            self.assertEqual(len(dms[0]['tracks']), 1)


class HistoryTests(unittest.TestCase):
    def test_recent_and_top(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = PlayHistory(Path(tmp) / 'h.json')
            h.record({'title': 'A', 'artist': 'X'}, now=1000)
            h.record({'title': 'A', 'artist': 'X'}, now=1010)        # reabertura: ignorada
            h.record({'title': 'B', 'artist': 'Y feat. Z'}, now=1100)
            h.record({'title': 'A', 'artist': 'X'}, now=1200)
            h.record({'title': ''}, now=1300)
            h2 = PlayHistory(Path(tmp) / 'h.json')
            self.assertEqual([i['title'] for i in h2.recent()], ['A', 'B'])
            self.assertEqual(h2.top_artists(now=1300), [('X', 2), ('Y', 1)])


if __name__ == '__main__':
    unittest.main()
