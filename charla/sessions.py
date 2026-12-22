"""Saved conversation discovery."""

import json
from typing import TYPE_CHECKING

from charla.history import decode_history

if TYPE_CHECKING:
    from pathlib import Path


MAX_SESSION_TITLE_LENGTH = 100


def list_sessions(directory: Path, query: str = '') -> list[tuple[Path, str]]:
    sessions = []
    for path in sorted(directory.glob('*.json'), reverse=True):
        if not path.is_file(follow_symlinks=False):
            continue
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                continue
            decode_history(data)
            title = next((msg['text'] for msg in data['messages'] if msg['role'] == 'user'), '')
            if not isinstance(title, str):
                continue
            if query.casefold() not in (path.name + ' ' + title).casefold():
                continue
            title = ' '.join(title.split())[:MAX_SESSION_TITLE_LENGTH]
            sessions.append((path, f'{path.name} | {title}'))
        except OSError, ValueError, KeyError, TypeError:
            continue
    return sessions
