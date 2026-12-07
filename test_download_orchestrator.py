"""Testes automatizados do DownloadOrchestrator (Qobuz principal + TIDAL reserva, deduplicação, 500 faixas)."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock

from download_orchestrator import DownloadOrchestrator
from qobuz_engine import (
    FORMAT_FLAC_HIRES_192,
    QobuzDownloadResult,
    TrackQuery,
)


class DownloadOrchestratorTests(unittest.TestCase):
    def test_orchestrator_qobuz_primary_and_tidal_reserve_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            qobuz = MagicMock()
            qobuz.is_configured.return_value = True

            def fake_qobuz_dl(query: TrackQuery, dest_root: Path, format_id: int, cancel_event=None):
                if query.title == 'OnlyOnTidal':
                    return QobuzDownloadResult(ok=False, error='Faixa não encontrada no Qobuz')
                out = dest_root / f'{query.artist} - {query.title}.flac'
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b'fLaC' + b'\x00' * 100)
                return QobuzDownloadResult(ok=True, path=out, codec='flac', bit_depth=24, sample_rate_hz=96000, size_bytes=104)

            qobuz.download_track.side_effect = fake_qobuz_dl

            def fake_tidal_fallback(query: TrackQuery, dest_root: Path, cancel_event=None):
                out = dest_root / f'{query.artist} - {query.title}.flac'
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b'fLaC' + b'\x00' * 120)
                return QobuzDownloadResult(ok=True, path=out, codec='flac', bit_depth=16, sample_rate_hz=44100, size_bytes=124)

            orch = DownloadOrchestrator(qobuz=qobuz, tidal_fallback=fake_tidal_fallback, max_workers=2)
            queries = [
                TrackQuery(title='TrackA', artist='Artist1', isrc='ISRC001'),
                TrackQuery(title='OnlyOnTidal', artist='Artist2', isrc='ISRC002'),
            ]
            snap = orch.download_playlist('Mix Teste', queries, tmp_path, format_id=FORMAT_FLAC_HIRES_192)
            self.assertEqual(snap.total, 2)
            self.assertEqual(snap.completed, 2)
            self.assertEqual(snap.failed, 0)
            by_title = {r.title: r for r in snap.results}
            self.assertEqual(by_title['TrackA'].engine_used, 'Qobuz')
            self.assertEqual(by_title['OnlyOnTidal'].engine_used, 'TIDAL')
            self.assertEqual(by_title['OnlyOnTidal'].attempts, ['Qobuz', 'TIDAL'])

    def test_orchestrator_deduplication_preserves_distinct_versions_and_scales_to_500_tracks(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            queries = [
                TrackQuery(title=f'Track {i}', artist=f'Artist {i % 25}', isrc=f'BRTST26{i:05d}')
                for i in range(1, 501)
            ]
            queries.append(TrackQuery(title='Track 1', artist='Artist 1', isrc='BRTST2600001'))
            queries.append(TrackQuery(title='Track 2', artist='Artist 2'))
            queries.append(TrackQuery(title='Track 2 (Live)', artist='Artist 2'))

            unique, dups = DownloadOrchestrator.deduplicate_queries(queries)
            self.assertEqual(len(unique), 501)
            self.assertEqual(dups, 2)

            qobuz = MagicMock()
            qobuz.is_configured.return_value = True
            qobuz.download_track.side_effect = lambda q, root, format_id, cancel_event=None: QobuzDownloadResult(
                ok=True, path=root / f'{q.title}.flac', codec='flac', size_bytes=1024
            )
            orch = DownloadOrchestrator(qobuz=qobuz, tidal_fallback=None, max_workers=4)
            snap = orch.download_playlist('Mega Playlist 500', unique, tmp_path)
            self.assertEqual(snap.total, 501)
            self.assertEqual(snap.completed, 501)
            self.assertEqual(snap.failed, 0)
            self.assertEqual(snap.progress_pct, 100.0)

    def test_orchestrator_cancel_and_failure_reporting(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            qobuz = MagicMock()
            qobuz.is_configured.return_value = True
            qobuz.download_track.return_value = QobuzDownloadResult(ok=False, error='Sem conexão')

            orch = DownloadOrchestrator(qobuz=qobuz, tidal_fallback=None, max_workers=1)
            snap = orch.download_playlist('Offline', [TrackQuery(title='X', artist='Y')], tmp_path)
            self.assertEqual(snap.failed, 1)
            self.assertEqual(snap.results[0].status, 'Falhou')
            self.assertIn('Sem conexão', snap.results[0].error)


if __name__ == '__main__':
    unittest.main()
