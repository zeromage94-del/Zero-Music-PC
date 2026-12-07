"""Verificador de atualizações via GitHub Releases para o Zero Music PC."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any
from urllib.request import Request, urlopen

from version import APP_VERSION, GITHUB_LATEST_API_URL, GITHUB_RELEASES_URL


@dataclass(frozen=True)
class UpdateReleaseInfo:
    tag_name: str
    version: str
    title: str
    notes: str
    html_url: str
    setup_url: str = ''
    portable_url: str = ''


def parse_semver(raw: str) -> tuple[int, int, int]:
    cleaned = str(raw or '').strip().lstrip('vV')
    m = re.match(r'^(\d+)(?:\.(\d+))?(?:\.(\d+))?', cleaned)
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    return parse_semver(latest) > parse_semver(current)


def parse_github_release(data: dict[str, Any]) -> UpdateReleaseInfo | None:
    if not isinstance(data, dict):
        return None
    tag = str(data.get('tag_name') or '').strip()
    if not tag:
        return None
    setup_url = ''
    portable_url = ''
    for asset in data.get('assets') or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get('name') or '').lower()
        dl = str(asset.get('browser_download_url') or '').strip()
        if not dl:
            continue
        if name.endswith('.exe') and ('setup' in name or not setup_url):
            setup_url = dl
        elif name.endswith('.zip') and ('portatil' in name or 'portable' in name or not portable_url):
            portable_url = dl
    return UpdateReleaseInfo(
        tag_name=tag,
        version=tag.lstrip('vV'),
        title=str(data.get('name') or f'Zero Music {tag}').strip(),
        notes=str(data.get('body') or '').strip(),
        html_url=str(data.get('html_url') or GITHUB_RELEASES_URL).strip(),
        setup_url=setup_url,
        portable_url=portable_url,
    )


def fetch_latest_release(
    api_url: str = GITHUB_LATEST_API_URL,
    timeout_s: float = 6.0,
) -> UpdateReleaseInfo | None:
    req = Request(
        api_url,
        headers={
            'Accept': 'application/vnd.github+json',
            'User-Agent': f'ZeroMusicPC/{APP_VERSION}',
        },
    )
    with urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode('utf-8', errors='replace')
    return parse_github_release(json.loads(raw))


def check_for_update(
    current_version: str = APP_VERSION,
    api_url: str = GITHUB_LATEST_API_URL,
    timeout_s: float = 6.0,
) -> UpdateReleaseInfo | None:
    """Retorna UpdateReleaseInfo se houver versão mais nova no GitHub; caso contrário None."""
    try:
        info = fetch_latest_release(api_url=api_url, timeout_s=timeout_s)
    except Exception:
        return None
    if info and is_newer_version(info.version, current_version):
        return info
    return None


def download_installer(
    setup_url: str,
    dest_dir,
    *,
    filename: str = 'ZeroMusic_Update_Setup.exe',
    timeout_s: float = 45.0,
):
    """Baixa o instalador Windows (.exe) validando cabeçalho PE ('MZ') antes de salvar."""
    from pathlib import Path
    if not setup_url or not setup_url.startswith(('https://', 'http://')):
        raise ValueError('URL do instalador inválida.')
    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / filename
    tmp = target.with_suffix('.exe.part')
    req = Request(setup_url, headers={'User-Agent': f'ZeroMusicPC/{APP_VERSION}'})
    total = 0
    first_chunk = b''
    try:
        with urlopen(req, timeout=timeout_s) as resp, tmp.open('wb') as fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                if not first_chunk:
                    first_chunk = chunk[:2]
                fh.write(chunk)
                total += len(chunk)
        if total < 2 or first_chunk != b'MZ':
            raise ValueError('Arquivo baixado não é um executável Windows válido (cabeçalho MZ ausente).')
        tmp.replace(target)
        return target
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise
