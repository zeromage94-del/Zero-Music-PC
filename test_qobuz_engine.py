"""Testes automatizados do motor Qobuz Desktop (matcher, cache, rotação de secrets, FLAC/MP3)."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock

from qobuz_engine import (
    AdaptiveConcurrency,
    FORMAT_FLAC_CD,
    FORMAT_FLAC_HIRES_192,
    FORMAT_MP3_320,
    MIN_FLAC_BYTES,
    QobuzCandidateMatcher,
    QobuzEngine,
    QobuzTrack,
    TrackQuery,
    parse_flac_streaminfo,
    sniff_audio_container,
)


def _fake_flac_bytes(
    sample_rate: int = 44100,
    channels: int = 2,
    bits: int = 16,
    total_samples: int = 44100 * 10,
    payload_size: int = MIN_FLAC_BYTES + 4096,
) -> bytes:
    header = bytearray(42)
    header[0:4] = b'fLaC'
    header[4] = 0x80
    header[5:8] = (34).to_bytes(3, 'big')
    packed = (
        (sample_rate << 44)
        | ((channels - 1) << 41)
        | ((bits - 1) << 36)
        | (total_samples & ((1 << 36) - 1))
    )
    header[18:26] = packed.to_bytes(8, 'big')
    return bytes(header) + b'\x00' * payload_size


class QobuzEngineTests(unittest.TestCase):
    def test_matcher_rejects_wrong_versions_and_accepts_remaster(self):
        q = TrackQuery(title='Bohemian Rhapsody', artist='Queen', duration_sec=354)
        base = dict(track_id=1, artist='Queen', album='A Night at the Opera', duration_sec=354)

        for bad_title, bad_ver in [
            ('Bohemian Rhapsody (Live at Wembley)', ''),
            ('Bohemian Rhapsody', 'Ao Vivo'),
            ('Bohemian Rhapsody (Club Remix)', ''),
            ('Bohemian Rhapsody (Acoustic)', ''),
            ('Bohemian Rhapsody (Instrumental)', ''),
            ('Bohemian Rhapsody (Sped Up)', ''),
            ('Bohemian Rhapsody (A Cappella)', ''),
            ('Bohemian Rhapsody (Demo)', ''),
        ]:
            cand = QobuzTrack(title=bad_title, version=bad_ver, **base)
            self.assertEqual(QobuzCandidateMatcher.confidence(q, cand), 0.0, f'Devia rejeitar: {bad_title} / {bad_ver}')

        remaster = QobuzTrack(title='Bohemian Rhapsody (2011 Remaster)', version='Remastered', **base)
        self.assertGreaterEqual(QobuzCandidateMatcher.confidence(q, remaster), 0.90)

    def test_matcher_isrc_exact_gives_1_0_and_duration_guard_rejects_mismatch(self):
        q_isrc = TrackQuery(title='Blinding Lights', artist='The Weeknd', isrc='USUG11904206', duration_sec=200)
        cand_isrc = QobuzTrack(
            track_id=10, title='Blinding Lights', artist='The Weeknd', isrc='usug11904206', duration_sec=201
        )
        self.assertEqual(QobuzCandidateMatcher.confidence(q_isrc, cand_isrc), 1.0)

        q_no_isrc = TrackQuery(title='Blinding Lights', artist='The Weeknd', duration_sec=200)
        cand_long = QobuzTrack(track_id=11, title='Blinding Lights', artist='The Weeknd', duration_sec=260)
        self.assertEqual(QobuzCandidateMatcher.confidence(q_no_isrc, cand_long), 0.0)

        cand_unavail = QobuzTrack(
            track_id=12, title='Blinding Lights', artist='The Weeknd', duration_sec=200, streamable=False
        )
        self.assertEqual(QobuzCandidateMatcher.confidence(q_no_isrc, cand_unavail), 0.0)

    def test_adaptive_concurrency_backoff_and_recovery(self):
        lim = AdaptiveConcurrency(minimum=2, maximum=4, initial=4)
        self.assertEqual(lim.limit, 4)
        lim.report(False)
        self.assertEqual(lim.limit, 3)
        self.assertGreater(lim.spacing_sec, 0.0)
        lim.report(False)
        self.assertEqual(lim.limit, 2)
        lim.report(False)
        self.assertEqual(lim.limit, 2)

        for _ in range(6):
            lim.report(True)
        self.assertEqual(lim.limit, 3)

    def test_parse_flac_streaminfo_and_sniff_containers(self):
        raw = _fake_flac_bytes(sample_rate=96000, channels=2, bits=24, total_samples=96000 * 12)
        self.assertEqual(sniff_audio_container(raw[:42]), 'flac')
        info = parse_flac_streaminfo(raw[:42])
        self.assertIsNotNone(info)
        self.assertEqual(info['sample_rate_hz'], 96000)
        self.assertEqual(info['bit_depth'], 24)
        self.assertEqual(info['channels'], 2)
        self.assertEqual(info['duration_sec'], 12.0)

        self.assertEqual(sniff_audio_container(b'ID3\x03\x00\x00\x00\x00'), 'mp3')
        self.assertEqual(sniff_audio_container(b'\xff\xfb\x90\x00'), 'mp3')
        self.assertEqual(sniff_audio_container(b'\x00\x00\x00\x18ftypM4A '), 'm4a')
        self.assertEqual(sniff_audio_container(b'OggS\x00\x02'), 'ogg')
        self.assertIsNone(parse_flac_streaminfo(b'NOT_A_FLAC_HEADER'))

    def test_qobuz_engine_rotates_secrets_rejects_preview_and_caches(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sess = MagicMock()

            search_resp = MagicMock()
            search_resp.status_code = 200
            search_resp.json.return_value = {
                'tracks': {
                    'items': [
                        {
                            'id': 777,
                            'title': 'Starboy',
                            'performer': {'name': 'The Weeknd'},
                            'album': {'title': 'Starboy', 'image': {'large': ''}, 'release_date_original': '2016-11-25'},
                            'isrc': 'USUG11600976',
                            'duration': 230,
                            'streamable': True,
                            'maximum_bit_depth': 24,
                            'maximum_sampling_rate': 44.1,
                        }
                    ]
                }
            }

            bad_sig_resp = MagicMock()
            bad_sig_resp.status_code = 400

            good_url_resp = MagicMock()
            good_url_resp.status_code = 200
            good_url_resp.json.return_value = {
                'url': 'https://cdn.example.invalid/starboy.flac',
                'sample': False,
                'bit_depth': 24,
                'sampling_rate': 44.1,
                'mime_type': 'audio/flac',
            }

            flac_bytes = _fake_flac_bytes(sample_rate=44100, channels=2, bits=24, total_samples=44100 * 230)
            stream_resp = MagicMock()
            stream_resp.status_code = 200
            stream_resp.headers = {'content-length': str(len(flac_bytes))}
            stream_resp.iter_content.return_value = [flac_bytes[:32768], flac_bytes[32768:]]
            stream_resp.__enter__.return_value = stream_resp
            stream_resp.__exit__.return_value = False

            calls = {'n': 0}

            def fake_get(url, **kwargs):
                if '/track/search' in url:
                    return search_resp
                if '/track/getFileUrl' in url:
                    if calls['n'] == 0:
                        calls['n'] += 1
                        return bad_sig_resp
                    return good_url_resp
                return stream_resp

            sess.get.side_effect = fake_get

            cache_file = tmp_path / 'cache.json'
            eng = QobuzEngine(
                app_id='12345',
                user_auth_token='tok-test',
                app_secrets=['bad-secret', 'good-secret'],
                cache_path=cache_file,
                session=sess,
            )
            q = TrackQuery(title='Starboy', artist='The Weeknd', isrc='USUG11600976', duration_sec=230)
            res = eng.download_track(q, tmp_path / 'music', format_id=FORMAT_FLAC_HIRES_192)
            self.assertTrue(res.ok)
            self.assertIsNotNone(res.path)
            self.assertTrue(res.path.is_file())
            self.assertEqual(res.codec, 'flac')
            self.assertEqual(res.bit_depth, 24)
            self.assertEqual(res.sample_rate_hz, 44100)
            self.assertTrue(cache_file.is_file())

            res2 = eng.download_track(q, tmp_path / 'music', format_id=FORMAT_MP3_320)
            self.assertTrue(res2.ok)
            self.assertTrue(res2.skipped_existing)
            self.assertEqual(res2.codec, 'flac')

    def test_qobuz_engine_rejects_30s_preview(self):
        sess = MagicMock()
        preview_resp = MagicMock()
        preview_resp.status_code = 200
        preview_resp.json.return_value = {
            'url': 'https://cdn.example.invalid/preview.mp3',
            'sample': True,
        }
        sess.get.return_value = preview_resp

        eng = QobuzEngine(app_id='12345', user_auth_token='tok', app_secrets=['sec'], session=sess)
        self.assertIsNone(eng.get_file_url(999, format_id=FORMAT_FLAC_CD))


if __name__ == '__main__':
    unittest.main()
