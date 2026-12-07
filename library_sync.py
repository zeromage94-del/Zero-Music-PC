"""Exportação e importação portável de Favoritos e Playlists compatível entre Zero Music PC e Zero Player Android.

Formato aberto e versionado (`ZeroMusicSync` v1):
{
  "app": "ZeroMusicSync",
  "version": 1,
  "source": "pc" | "android",
  "exportedAt": 1796650000,
  "favorites": [{"title": "...", "artist": "...", "album": "...", "isrc": "...", "url": "..."}],
  "playlists": [{"name": "...", "tracks": [...]}]
}
Nunca inclui credenciais, tokens ou caminhos privados do sistema, e a importação faz mesclagem
não destrutiva (preserva sempre tudo o que o usuário já tem).
"""
from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

SYNC_APP_ID = 'ZeroMusicSync'
SYNC_VERSION = 1


def _norm_track(item: dict[str, Any]) -> dict[str, str]:
    return {
        'title': str(item.get('title') or '').strip(),
        'artist': str(item.get('artist') or '').strip(),
        'album': str(item.get('album') or '').strip(),
        'isrc': str(item.get('isrc') or '').strip().upper(),
        'url': str(item.get('url') or '').strip(),
    }


def _track_key(item: dict[str, str]) -> str:
    if item.get('isrc'):
        return f"isrc:{item['isrc']}"
    return f"txt:{item.get('artist', '').casefold()}|{item.get('title', '').casefold()}"


def build_sync_payload(
    favorites: list[dict[str, Any]],
    playlists: list[dict[str, Any]] | None = None,
    source: str = 'pc',
) -> dict[str, Any]:
    seen_fav: set[str] = set()
    clean_favs: list[dict[str, str]] = []
    for fav in favorites or []:
        t = _norm_track(fav)
        if not t['title']:
            continue
        k = _track_key(t)
        if k in seen_fav:
            continue
        seen_fav.add(k)
        clean_favs.append(t)

    clean_pls: list[dict[str, Any]] = []
    for pl in playlists or []:
        name = str(pl.get('name') or pl.get('title') or '').strip()
        if not name:
            continue
        seen_t: set[str] = set()
        tracks: list[dict[str, str]] = []
        for raw_t in pl.get('tracks') or []:
            t = _norm_track(raw_t)
            if not t['title']:
                continue
            k = _track_key(t)
            if k in seen_t:
                continue
            seen_t.add(k)
            tracks.append(t)
        clean_pls.append({'name': name, 'tracks': tracks})

    return {
        'app': SYNC_APP_ID,
        'version': SYNC_VERSION,
        'source': source,
        'exportedAt': int(time.time()),
        'favorites': clean_favs,
        'playlists': clean_pls,
    }


def export_portable_library(
    out_path: Path,
    favorites: list[dict[str, Any]],
    playlists: list[dict[str, Any]] | None = None,
    source: str = 'pc',
) -> dict[str, Any]:
    payload = build_sync_payload(favorites, playlists, source=source)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(out_path)
    return payload


def parse_portable_library(raw_text: str) -> dict[str, Any]:
    data = json.loads(raw_text)
    if not isinstance(data, dict) or data.get('app') != SYNC_APP_ID:
        raise ValueError('Arquivo não é um pacote compatível ZeroMusicSync.')
    favs = [_norm_track(x) for x in (data.get('favorites') or []) if isinstance(x, dict) and str(x.get('title') or '').strip()]
    pls: list[dict[str, Any]] = []
    for pl in data.get('playlists') or []:
        if not isinstance(pl, dict):
            continue
        name = str(pl.get('name') or '').strip()
        if not name:
            continue
        tracks = [_norm_track(x) for x in (pl.get('tracks') or []) if isinstance(x, dict) and str(x.get('title') or '').strip()]
        pls.append({'name': name, 'tracks': tracks})
    return {'version': int(data.get('version') or 1), 'source': str(data.get('source') or ''), 'favorites': favs, 'playlists': pls}


def merge_favorites_non_destructive(
    existing: list[dict[str, Any]],
    incoming: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Mescla favoritos sem apagar nenhum existente; retorna (lista_mesclada, quantidade_adicionada)."""
    merged = [dict(x) for x in existing]
    seen = {_track_key(_norm_track(x)) for x in existing if x.get('title')}
    added = 0
    for item in incoming:
        norm = _norm_track(item)
        if not norm['title']:
            continue
        k = _track_key(norm)
        if k in seen:
            continue
        seen.add(k)
        merged.append(norm)
        added += 1
    return merged, added
