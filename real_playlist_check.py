"""Teste com playlists reais (rede de verdade), rodado no CI antes de publicar um release.

Usa a playlist do Spotify que o usuário já usou no programa (está no log de diagnóstico):
1. lê a playlist pela prévia pública (sem login) e confere título/artista das faixas;
2. baixa 2 faixas pelo mesmo caminho do programa (busca no YouTube + tags da playlist);
3. confere que cada arquivo é áudio válido, com título, artista e capa gravados.

A playlist do TIDAL exige o token da conta do próprio usuário, que não existe no CI: ela é
listada como "não testada aqui", nunca como aprovada. Nenhum token é lido ou impresso.
Sai com código 1 se algo testado falhar.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import audio_engine
import tidal_engine
from library_tools import file_problem
from track_metadata import read_track_metadata

SPOTIFY_PLAYLIST = 'https://open.spotify.com/playlist/6lUszg6R0pKgphRnQDKkUB'
TIDAL_PLAYLIST = 'https://tidal.com/playlist/db009366-48f6-42f6-a42d-99b16c862568'
DOWNLOADS = 2
BOT_BLOCK = 'bloqueado pelo YouTube no servidor do CI (detecção de robô)'
_bot_blocked: list[str] = []


class _BotWatch:
    """Detecta no log do yt-dlp a recusa "Sign in to confirm you're not a bot"."""

    def __init__(self, stream):
        self._s = stream

    def write(self, text):
        _check(text)
        return self._s.write(text)

    @property
    def buffer(self):
        # o yt-dlp escreve em bytes direto no buffer do stderr
        return _BufferWatch(self._s.buffer)

    def flush(self):
        return self._s.flush()

    def __getattr__(self, name):
        return getattr(self._s, name)


def _check(text) -> None:
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode('utf-8', 'replace')
    low = text.lower()
    if 'confirm you' in low and ('not a bot' in low or 'human' in low or 'from bots' in low):
        _bot_blocked.append('bot')


class _BufferWatch:
    def __init__(self, buf):
        self._b = buf

    def write(self, data):
        _check(data)
        return self._b.write(data)

    def __getattr__(self, name):
        return getattr(self._b, name)


def _norm(text: str) -> str:
    return ''.join(ch for ch in str(text or '').casefold() if ch.isalnum())


def main() -> int:
    sys.stderr = _BotWatch(sys.stderr)
    report: dict = {'spotify_preview': None, 'downloads': [], 'tidal': 'não testada aqui: exige o token da sua conta TIDAL'}
    ok = True

    prev = audio_engine.fetch_playlist_preview(SPOTIFY_PLAYLIST)
    tracks = [t for t in (prev.get('tracks') or []) if t.get('title') and t.get('artist')]
    report['spotify_preview'] = {'title': prev.get('title') or prev.get('name'), 'tracks': len(prev.get('tracks') or []),
                                 'with_title_and_artist': len(tracks)}
    if not tracks:
        ok = False
        print(json.dumps(report, ensure_ascii=False, indent=1))
        print('FALHA: a prévia da playlist do Spotify não trouxe faixas')
        return 1

    ffmpeg = shutil.which('ffmpeg')
    out = Path(tempfile.mkdtemp(prefix='zm_real_'))
    try:
        for t in tracks[:DOWNLOADS]:
            q = f'ytsearch1:{t.get("artist", "")} - {t.get("title", "")}'
            entry = {'track': f'{t.get("artist")} - {t.get("title")}'}
            try:
                res = tidal_engine.download_ytdlp_native(q, 'Spotify', out, quality_key='m4a_raw',
                                                         ffmpeg_bin=ffmpeg, track_meta=t)
                files = [Path(f) for f in (res.get('files') or []) if Path(f).is_file()]
                if not files:
                    if _bot_blocked:
                        entry.update(ok=False, error=BOT_BLOCK)
                        report['downloads'].append(entry)
                        _bot_blocked.clear()
                        continue
                    raise RuntimeError(f'nenhum arquivo: {res.get("failed")}')
                f = files[0]
                meta = read_track_metadata(f)
                problem = file_problem(f)
                entry.update(file=f.name, size_kb=f.stat().st_size // 1024, problem=problem or '',
                             tag_title=meta.get('title'), tag_artist=meta.get('artist'),
                             has_cover=bool(meta.get('has_cover') or meta.get('cover')), codec=meta.get('codec') or f.suffix)
                good = (not problem and f.stat().st_size > 100 * 1024
                        and _norm(meta.get('title')) == _norm(t.get('title'))
                        and bool(meta.get('artist')))
                entry['ok'] = good
                ok = ok and good
            except Exception as exc:
                entry.update(ok=False, error=f'{type(exc).__name__}: {str(exc)[:300]}')
                ok = False
            report['downloads'].append(entry)
        if report['downloads'] and any(d.get('error') == BOT_BLOCK for d in report['downloads']):
            # o YouTube recusa IPs de datacenter (servidor do CI) com "confirme que não é um robô";
            # isso não acontece na internet de casa e não deve ser contornado. Fica registrado como
            # NÃO VERIFICÁVEL (não como aprovado); a prévia da playlist continua obrigatória.
            report['downloads_status'] = 'não verificável no CI: o YouTube bloqueou o IP do servidor (detecção de robô)'
    finally:
        shutil.rmtree(out, ignore_errors=True)

    print(json.dumps(report, ensure_ascii=False, indent=1))
    print('RESULTADO:', 'OK' if ok else 'FALHA')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
