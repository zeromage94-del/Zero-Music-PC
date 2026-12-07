"""Persistência atômica em disco da fila de downloads e da lista de retentativa de falhas."""
from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

STATE_VERSION = 1


def save_download_state(
    state_path: Path,
    *,
    pending_items: list[dict[str, Any]],
    failed_items: list[dict[str, Any]],
    failed_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        'version': STATE_VERSION,
        'savedAt': int(time.time()),
        'pending': [dict(x) for x in (pending_items or []) if isinstance(x, dict)],
        'failedItems': [dict(x) for x in (failed_items or []) if isinstance(x, dict)],
        'failedMeta': dict(failed_meta or {}),
    }
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(state_path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(state_path)
    return payload


def load_download_state(state_path: Path) -> dict[str, Any]:
    empty = {'version': STATE_VERSION, 'savedAt': 0, 'pending': [], 'failedItems': [], 'failedMeta': {}}
    if not state_path.is_file():
        return empty
    try:
        raw = json.loads(state_path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            return empty
        return {
            'version': int(raw.get('version') or STATE_VERSION),
            'savedAt': int(raw.get('savedAt') or 0),
            'pending': [x for x in (raw.get('pending') or []) if isinstance(x, dict)],
            'failedItems': [x for x in (raw.get('failedItems') or []) if isinstance(x, dict)],
            'failedMeta': raw.get('failedMeta') if isinstance(raw.get('failedMeta'), dict) else {},
        }
    except Exception:
        return empty


def clear_download_state(state_path: Path) -> None:
    try:
        if state_path.is_file():
            state_path.unlink()
    except OSError:
        pass
