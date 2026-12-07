"""Extras de letras: romanização (japonês/coreano) e tradução por IA, sem Qt.

Equivale às 3 camadas do YumaPlayer (original + pronúncia + tradução). A tradução usa qualquer
API compatível com OpenAI (OpenAI, OpenRouter, Groq, Ollama local...), com a chave do próprio usuário.
"""
from __future__ import annotations

import json
import re

# --- Coreano: Romanização Revisada (decomposição das sílabas Hangul) -----------------------------
_L = ['g', 'kk', 'n', 'd', 'tt', 'r', 'm', 'b', 'pp', 's', 'ss', '', 'j', 'jj', 'ch', 'k', 't', 'p', 'h']
_V = ['a', 'ae', 'ya', 'yae', 'eo', 'e', 'yeo', 'ye', 'o', 'wa', 'wae', 'oe', 'yo', 'u', 'wo', 'we', 'wi', 'yu', 'eu', 'ui', 'i']
_T = ['', 'k', 'k', 'k', 'n', 'n', 'n', 't', 'l', 'k', 'm', 'l', 'l', 'l', 'p', 'l', 'm', 'p', 'p', 't', 't', 'ng', 't', 't',
      'k', 't', 'p', 't']


def has_hangul(text: str) -> bool:
    return any('가' <= ch <= '힣' for ch in text or '')


def romanize_korean(text: str) -> str:
    out = []
    for ch in text or '':
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            l_, rest = divmod(code, 588)
            v, t = divmod(rest, 28)
            out.append(_L[l_] + _V[v] + _T[t])
        else:
            out.append(ch)
    return ''.join(out)


# --- Japonês: pykakasi (opcional) ---------------------------------------------------------------
_KANA_KANJI = re.compile('[぀-ヿ一-鿿]')
_kks = None


def has_japanese(text: str) -> bool:
    return bool(_KANA_KANJI.search(text or '')) and not has_hangul(text)


def romanize_japanese(text: str) -> str:
    global _kks
    try:
        if _kks is None:
            import pykakasi  # dependência opcional
            _kks = pykakasi.kakasi()
        parts = _kks.convert(text)
        return ' '.join(p.get('hepburn', '') for p in parts if p.get('hepburn', '').strip()).strip()
    except Exception:
        return ''


def romanize(text: str) -> str:
    """Pronúncia em letras latinas; '' quando não se aplica (o texto já é latino)."""
    if has_hangul(text):
        return romanize_korean(text)
    if has_japanese(text):
        return romanize_japanese(text)
    return ''


def needs_romanization(lines: list[str]) -> bool:
    return any(has_hangul(t) or has_japanese(t) for t in lines)


# --- Tradução por IA ---------------------------------------------------------------------------
def translation_messages(lines: list[str], target_lang: str = 'português do Brasil') -> list[dict]:
    numbered = '\n'.join(f'{i + 1}. {ln}' for i, ln in enumerate(lines))
    return [
        {'role': 'system', 'content': 'Você traduz letras de música com naturalidade, mantendo o sentido e o tom. '
                                      'Responda somente com um array JSON de strings, uma por linha, na mesma ordem.'},
        {'role': 'user', 'content': f'Traduza para {target_lang}. São {len(lines)} linhas:\n{numbered}'},
    ]


def parse_translation(content: str, expected: int) -> list[str]:
    """Aceita o array JSON (mesmo dentro de ```json) ou linhas numeradas; completa/corta no tamanho certo."""
    txt = (content or '').strip()
    m = re.search(r'\[.*\]', txt, re.S)
    result: list[str] = []
    if m:
        try:
            arr = json.loads(m.group(0))
            if isinstance(arr, list):
                result = [str(x).strip() for x in arr]
        except ValueError:
            result = []
    if not result:
        result = [re.sub(r'^\s*\d+[.)]\s*', '', ln).strip() for ln in txt.splitlines() if ln.strip()]
    result = result[:expected]
    return result + [''] * (expected - len(result))


def translate_lines(lines: list[str], api_base: str, api_key: str, model: str, target_lang: str = 'português do Brasil',
                    session=None, timeout: int = 60) -> list[str]:
    import requests
    if not lines:
        return []
    http = session or requests
    headers = {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}
    if 'openrouter.ai' in (api_base or '').lower():
        headers['HTTP-Referer'] = 'https://github.com/zeromage94-del/Zero-Music-PC'
        headers['X-OpenRouter-Title'] = 'Zero Music Desktop'
    payload = {
        'model': model,
        'temperature': 0.25,
        'max_tokens': 4096,
        'messages': translation_messages(lines, target_lang),
    }
    last_err = ''
    for attempt in range(2):
        r = http.post(api_base.rstrip('/') + '/chat/completions', timeout=timeout, headers=headers, json=dict(payload))
        if r.status_code in (429, 502, 503, 504) and attempt == 0:
            last_err = f'HTTP {r.status_code}'
            continue
        if r.status_code != 200:
            raise RuntimeError(f'Serviço de tradução respondeu HTTP {r.status_code}')
        content = (((r.json().get('choices') or [{}])[0]).get('message') or {}).get('content', '')
        if content and str(content).strip():
            return parse_translation(str(content), len(lines))
        payload['max_tokens'] = 8192
        last_err = 'resposta vazia do modelo'
    raise RuntimeError(f'Serviço de tradução falhou: {last_err or "sem conteúdo"}')
