import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[0]

class PackagingTests(unittest.TestCase):
    def test_scripts_exist(self):
        for rel in (
            'build_windows.ps1',
            'packaging/ZeroMusic.iss',
            'version.py',
            'audio_audit.py',
            'tag_editor.py',
            'app.py',
            'app_updater.py',
            'download_queue_store.py',
            'lan_sync.py',
            'library_repair.py',
            'audio_engine.py',
            'tidal_engine.py',
            'collect_licenses.py',
        ):
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_entrypoints_parse(self):
        for rel in (
            'version.py',
            'audio_audit.py',
            'tag_editor.py',
            'app.py',
            'app_updater.py',
            'download_queue_store.py',
            'lan_sync.py',
            'library_repair.py',
            'audio_engine.py',
            'tidal_engine.py',
            'collect_licenses.py',
        ):
            ast.parse((ROOT / rel).read_text(encoding='utf-8'))

    def test_no_data_deleted_on_uninstall(self):
        setup = (ROOT / 'packaging/ZeroMusic.iss').read_text(encoding='utf-8')
        self.assertNotIn('[UninstallDelete]', setup)
        self.assertIn('PrivilegesRequired=lowest', setup)
        self.assertIn('#ifndef AppVersion', setup)
        self.assertIn('ZeroMusic_Setup_v{#AppVersion}_Windows_x64', setup)
        self.assertIn('SetupIconFile=..\\assets\\zero_music.ico', setup)

    def test_build_creates_single_zero_music_exe_with_hidden_ffmpeg(self):
        build = (ROOT / 'build_windows.ps1').read_text(encoding='utf-8')
        self.assertIn('--name ZeroMusic', build)
        self.assertIn('--icon "$root/assets/zero_music.ico"', build)
        self.assertIn('--build-check', build)
        self.assertIn('ffmpeg', build)
        self.assertIn('_internal', build)
        self.assertIn('/DAppVersion=$appVer', build)
        self.assertTrue((ROOT / 'assets/zero_music.ico').is_file())

if __name__ == '__main__':
    unittest.main()
