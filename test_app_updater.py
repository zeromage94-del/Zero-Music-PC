"""Testes do verificador de atualizações do Zero Music PC."""
from __future__ import annotations

import unittest
from unittest.mock import patch

import app_updater


class AppUpdaterTests(unittest.TestCase):
    def test_semver_comparison(self):
        self.assertTrue(app_updater.is_newer_version('v1.8.0', '1.7.1'))
        self.assertTrue(app_updater.is_newer_version('1.8.1', '1.8.0'))
        self.assertFalse(app_updater.is_newer_version('1.8.0', '1.8.0'))
        self.assertFalse(app_updater.is_newer_version('1.7.1', '1.8.0'))

    def test_parse_github_release_picks_setup_and_portable_assets(self):
        info = app_updater.parse_github_release({
            'tag_name': 'v1.8.0',
            'name': 'Zero Music v1.8.0 (Windows x64)',
            'body': 'Novidades importantes',
            'html_url': 'https://github.com/zeromage94-del/Zero-Music-PC/releases/tag/v1.8.0',
            'assets': [
                {'name': 'ZeroMusic_Setup_v1.8.0_Windows_x64.exe', 'browser_download_url': 'https://dl/setup.exe'},
                {'name': 'ZeroMusic_Portatil_v1.8.0_Windows_x64.zip', 'browser_download_url': 'https://dl/portatil.zip'},
            ],
        })
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.version, '1.8.0')
        self.assertEqual(info.setup_url, 'https://dl/setup.exe')
        self.assertEqual(info.portable_url, 'https://dl/portatil.zip')

    def test_check_for_update_handles_offline_silently(self):
        with patch.object(app_updater, 'fetch_latest_release', side_effect=OSError('offline')):
            self.assertIsNone(app_updater.check_for_update('1.9.0'))

    def test_download_installer_validates_pe_mz_header(self):
        import io
        from pathlib import Path
        import tempfile

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.close()

        with tempfile.TemporaryDirectory() as td:
            with patch.object(app_updater, 'urlopen', return_value=_FakeResp(b'MZ' + b'\x00' * 128)):
                out = app_updater.download_installer('https://example.com/setup.exe', Path(td))
                self.assertTrue(out.is_file())
                self.assertEqual(out.read_bytes()[:2], b'MZ')
            with patch.object(app_updater, 'urlopen', return_value=_FakeResp(b'<html>not exe</html>')):
                with self.assertRaises(ValueError):
                    app_updater.download_installer('https://example.com/bad.exe', Path(td), filename='bad.exe')


if __name__ == '__main__':
    unittest.main()
