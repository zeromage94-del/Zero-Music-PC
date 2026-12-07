"""Testes de auditoria e auto-reparo da biblioteca local do Zero Music PC."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import app as mlm
import library_repair


class LibraryRepairTests(unittest.TestCase):
    def test_detects_zero_byte_corrupt_and_orphan_parts_and_extracts_retry(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            z = root / '01 - Daft Punk - Instant Crush.flac'
            z.write_bytes(b'')
            c = root / 'Pink Floyd - Time.mp3'
            c.write_bytes(b'ID3\x03\x00brokenbytes')
            part = root / 'incomplete.flac.part'
            part.write_bytes(b'partial')

            report = library_repair.scan_library_for_repair(root, mlm.flac_audit)
            self.assertEqual(report.scanned_audio, 2)
            self.assertEqual(report.zero_byte_files, [z])
            self.assertEqual(report.corrupt_files, [c])
            self.assertEqual(report.orphan_part_files, [part])
            self.assertEqual(report.total_issues, 3)

            removed = library_repair.remove_orphan_parts(report.orphan_part_files)
            self.assertEqual(removed, 1)
            self.assertFalse(part.exists())

            retries = library_repair.extract_retry_tracks(report.broken_audio_files)
            self.assertEqual(len(retries), 2)
            self.assertEqual(retries[0]['artist'], 'Daft Punk')
            self.assertEqual(retries[0]['title'], 'Instant Crush')
            self.assertEqual(retries[1]['artist'], 'Pink Floyd')
            self.assertEqual(retries[1]['title'], 'Time')


if __name__ == '__main__':
    unittest.main()
