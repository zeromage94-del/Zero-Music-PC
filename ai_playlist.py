"""Integração IA OpenRouter (openrouter/free) para criação inteligente de playlists no Zero Music PC."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any, Optional

import requests

OPENROUTER_CHAT_ENDPOINT = 'https://openrouter.ai/api/v1/chat/completions'
OPENROUTER_MODELS_ENDPOINT = 'https://openrouter.ai/api/v1/models?output_modalities=text'
DEFAULT_OPENROUTER_MODEL = 'openrouter/free'

_FENCE_RE = re.compile(r'```(?:json)?\s*|\s*```', re.IGNORECASE)


class AiPlaylistError(RuntimeError):
    """Erro retornado pela integração OpenRouter / IA."""


@dataclass
class AiGeneratedPlaylist:
    title: str
    description: str
    model_used: str
    tracks: list[dict[str, Any]] = field(default_factory=list)


def _headers(api_key: str) -> dict[str, str]:
    key = (api_key or '').strip()
    if not key:
        raise AiPlaylistError('Chave OpenRouter não informada.')
    return {
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
        'HTTP-Referer': 'https://github.com/zeromage94-del/Zero-Music-PC',
        'X-OpenRouter-Title': 'Zero Music Desktop',
    }


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _FENCE_RE.sub('', str(raw_text or '')).strip()
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start == -1 or end == -1 or end <= start:
        raise AiPlaylistError('A IA não retornou um JSON válido de playlist.')
    try:
        obj = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise AiPlaylistError(f'JSON inválido retornado pela IA: {exc}') from exc
    if not isinstance(obj, dict):
        raise AiPlaylistError('Estrutura JSON inesperada retornada pela IA.')
    return obj


def _chat_complete(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    model: str = DEFAULT_OPENROUTER_MODEL,
    temperature: float = 0.35,
    max_tokens: int = 4096,
    timeout: float = 45.0,
    session: Optional[requests.Session] = None,
) -> tuple[str, str]:
    eff_model = (model or DEFAULT_OPENROUTER_MODEL).strip() or DEFAULT_OPENROUTER_MODEL
    payload = {
        'model': eff_model,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        'temperature': temperature,
        'max_tokens': max_tokens,
    }
    http = session or requests
    last_err: Optional[Exception] = None
    for attempt in range(2):
        resp = http.post(
            OPENROUTER_CHAT_ENDPOINT,
            headers=_headers(api_key),
            json=payload,
            timeout=timeout,
        )
        if resp.status_code in (429, 502, 503, 504) and attempt == 0:
            last_err = AiPlaylistError(f'OpenRouter HTTP {resp.status_code} (temporário)')
            continue
        if resp.status_code < 200 or resp.status_code >= 300:
            detail = ''
            try:
                err = resp.json().get('error')
                if isinstance(err, dict):
                    detail = str(err.get('message') or err)
                elif err:
                    detail = str(err)
            except Exception:
                detail = resp.text[:200]
            raise AiPlaylistError(f'OpenRouter HTTP {resp.status_code}: {detail or "falha na requisição"}')

        data = resp.json()
        actual_model = str(data.get('model') or eff_model)
        choices = data.get('choices') or []
        if not choices:
            last_err = AiPlaylistError('OpenRouter retornou resposta sem choices.')
            continue
        msg = (choices[0] or {}).get('message') or {}
        content = str(msg.get('content') or '').strip()
        if content:
            return content, actual_model
        # Modelos de raciocínio gratuitos podem consumir tokens em reasoning; tenta uma vez com mais tokens
        payload['max_tokens'] = max(int(payload['max_tokens']) * 2, 512)
        last_err = AiPlaylistError('OpenRouter retornou conteúdo vazio.')
    raise last_err or AiPlaylistError('OpenRouter não retornou resposta válida.')


def verify_openrouter_connection(
    api_key: str,
    model: str = DEFAULT_OPENROUTER_MODEL,
    timeout: float = 35.0,
    session: Optional[requests.Session] = None,
) -> dict[str, Any]:
    """Valida a chave OpenRouter com o roteador gratuito (openrouter/free)."""
    content, actual_model = _chat_complete(
        api_key=api_key,
        system_prompt='You are a health check endpoint. Reply with OK only.',
        user_prompt='Reply OK.',
        model=model,
        temperature=0.0,
        max_tokens=256,
        timeout=timeout,
        session=session,
    )
    cleaned = content.strip().strip('.! ').upper()
    if 'OK' not in cleaned:
        raise AiPlaylistError(f'Resposta inesperada no teste de conexão: {content[:80]}')
    return {
        'ok': True,
        'model_requested': (model or DEFAULT_OPENROUTER_MODEL).strip() or DEFAULT_OPENROUTER_MODEL,
        'model_used': actual_model,
        'reply': content[:40],
    }


def generate_ai_playlist(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_OPENROUTER_MODEL,
    max_tracks: int = 15,
    library_tracks: Optional[list[dict[str, Any]]] = None,
    timeout: float = 60.0,
    session: Optional[requests.Session] = None,
) -> AiGeneratedPlaylist:
    """Cria uma playlist estruturada via OpenRouter (prompt livre ou curadoria da biblioteca local)."""
    user_req = (prompt or '').strip()
    if not user_req:
        raise AiPlaylistError('Descreva o tema, humor ou estilo da playlist.')
    count = max(3, min(30, int(max_tracks or 15)))

    if library_tracks:
        sample = [
            {
                'id': idx,
                'title': str(t.get('title') or ''),
                'artist': str(t.get('artist') or ''),
                'album': str(t.get('album') or ''),
            }
            for idx, t in enumerate(library_tracks[:80])
            if t.get('title')
        ]
        by_id = {idx: library_tracks[idx] for idx in range(min(80, len(library_tracks)))}
        system_prompt = (
            'You are an expert music curator. '
            'Select tracks ONLY from the provided candidate library IDs matching the user request. '
            'Return ONLY valid JSON with schema: '
            '{"title":"Playlist title","description":"Short mood/genre description","trackIds":[0,1,2]}. '
            'No markdown, no explanations outside JSON.'
        )
        user_prompt = json.dumps(
            {'request': user_req, 'maxTracks': count, 'candidates': sample},
            ensure_ascii=False,
        )
        raw, actual_model = _chat_complete(
            api_key=api_key,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model=model,
            temperature=0.35,
            max_tokens=4096,
            timeout=timeout,
            session=session,
        )
        parsed = _extract_json_object(raw)
        ids = parsed.get('trackIds') or []
        seen: set[int] = set()
        selected: list[dict[str, Any]] = []
        for raw_id in ids:
            try:
                tid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if tid in by_id and tid not in seen:
                seen.add(tid)
                selected.append(dict(by_id[tid]))
                if len(selected) >= count:
                    break
        if not selected:
            raise AiPlaylistError('A IA não selecionou nenhuma faixa válida da biblioteca.')
        return AiGeneratedPlaylist(
            title=str(parsed.get('title') or f'Playlist IA: {user_req[:40]}').strip(),
            description=str(parsed.get('description') or 'Curadoria inteligente via OpenRouter').strip(),
            model_used=actual_model,
            tracks=selected,
        )

    system_prompt = (
        'You are an expert music curator for Zero Music. '
        f'Create a cohesive playlist of up to {count} real, well-known songs matching the user request. '
        'Avoid duplicate songs and avoid remix/live versions unless explicitly requested. '
        'Return ONLY valid JSON with schema: '
        '{"title":"Playlist title","description":"Short mood and genre description",'
        '"tracks":[{"title":"Song Title","artist":"Artist Name","album":"Album Name"}]}. '
        'Do not output markdown or text outside the JSON object.'
    )
    raw, actual_model = _chat_complete(
        api_key=api_key,
        system_prompt=system_prompt,
        user_prompt=f'Create a playlist for: {user_req}',
        model=model,
        temperature=0.4,
        max_tokens=4096,
        timeout=timeout,
        session=session,
    )
    parsed = _extract_json_object(raw)
    raw_tracks = parsed.get('tracks') or []
    seen_keys: set[str] = set()
    tracks_out: list[dict[str, Any]] = []
    for item in raw_tracks:
        if not isinstance(item, dict):
            continue
        title = str(item.get('title') or '').strip()
        artist = str(item.get('artist') or '').strip()
        album = str(item.get('album') or '').strip()
        if not title or not artist:
            continue
        k = f'{artist.casefold()}|{title.casefold()}'
        if k in seen_keys:
            continue
        seen_keys.add(k)
        tracks_out.append({
            'index': len(tracks_out) + 1,
            'title': title,
            'artist': artist,
            'album': album,
            'quality': 'IA • Qobuz/TIDAL',
            'url': '',
        })
        if len(tracks_out) >= count:
            break

    if not tracks_out:
        raise AiPlaylistError('A IA não retornou faixas válidas para esta playlist.')

    return AiGeneratedPlaylist(
        title=str(parsed.get('title') or f'Playlist IA: {user_req[:40]}').strip(),
        description=str(parsed.get('description') or 'Playlist criada via OpenRouter IA').strip(),
        model_used=actual_model,
        tracks=tracks_out,
    )
