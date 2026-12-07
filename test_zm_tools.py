import unittest
from pathlib import Path

from zm_tools import resolve_tool


class ResolveToolTest(unittest.TestCase):
    def test_nome_do_executavel_escolhe_a_ferramenta(self):
        self.assertEqual(resolve_tool(r'C:\Zero\_internal\tools\spotdl.exe', ['save', 'x']), ('spotdl', ['save', 'x']))
        self.assertEqual(resolve_tool('/opt/tools/yt-dlp.exe', ['--version']), ('yt-dlp', ['--version']))
        self.assertEqual(resolve_tool('YT_DLP.EXE', []), ('yt-dlp', []))

    def test_lancador_generico_usa_o_primeiro_argumento(self):
        self.assertEqual(resolve_tool('zm-tools.exe', ['spotdl', '--version']), ('spotdl', ['--version']))
        self.assertEqual(resolve_tool('zm-tools.exe', ['--version']), (None, ['--version']))


class BuildScriptTest(unittest.TestCase):
    def test_build_empacota_e_confere_spotdl_e_ytdlp(self):
        script = Path(__file__).with_name('build_windows.ps1').read_text(encoding='utf-8')
        self.assertIn('zm_tools.py', script)
        self.assertIn("--collect-all spotdl", script)
        self.assertIn("@('spotdl', 'yt-dlp')", script)
        self.assertIn('--version', script)
        app = Path(__file__).with_name('app.py').read_text(encoding='utf-8')
        self.assertIn("py_dir / '_internal' / 'tools'", app)
        self.assertIn('tool_problems = check_bundled_tools()', app)


if __name__ == '__main__':
    unittest.main()
