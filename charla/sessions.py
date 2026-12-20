"""Saved conversation discovery."""

import json
from pathlib import Path


def list_sessions(directory: Path, query: str = '') -> list[tuple[Path, str]]:
    sessions = []
    for path in sorted(directory.glob('*.json'), reverse=True):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            title = next((msg['text'] for msg in data['messages'] if msg['role'] == 'user'), '')
            if query.casefold() not in (path.name + ' ' + title).casefold():
                continue
            title = ' '.join(title.split())[:100]
            sessions.append((path, f'{path.name} | {title}'))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sessions
