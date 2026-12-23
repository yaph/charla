"""Saved conversation discovery, with one snapshot per browser visit."""

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from charla.transcript import validate_transcript

if TYPE_CHECKING:
    from pathlib import Path

MAX_SESSION_TITLE_LENGTH = 100


def fingerprint(path: Path) -> tuple[int, int, int, int]:
    info = path.stat(follow_symlinks=False)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


@dataclass(frozen=True)
class SessionEntry:
    path: Path
    label: str
    search_text: str
    stamp: tuple[int, int, int, int]
    active: bool

    def check(self, *, delete: bool = False) -> None:
        if not self.path.is_file(follow_symlinks=False) or fingerprint(self.path) != self.stamp:
            message = 'Session changed. Reopen the session browser.'
            raise ValueError(message)
        if delete:
            if self.active:
                message = 'Cannot delete the active session'
                raise ValueError(message)
            self.path.unlink()
        else:
            from charla.history import decode_history  # noqa: PLC0415 - validate native history on selection

            decode_history(json.loads(self.path.read_text(encoding='utf-8')))


def scan_sessions(directory: Path, active: Path | None = None) -> list[SessionEntry]:
    entries = []
    current = active.resolve() if active else None
    for path in sorted(directory.glob('*.json'), reverse=True):
        if not path.is_file(follow_symlinks=False):
            continue
        try:
            stamp = fingerprint(path)
            data = json.loads(path.read_text(encoding='utf-8'))
            validate_transcript(data)
            title = next((msg['text'] for msg in data['messages'] if msg['role'] == 'user'), '')
            label = ' '.join(title.split())[:MAX_SESSION_TITLE_LENGTH]
            entries.append(
                SessionEntry(
                    path,
                    f'{path.name} | {label}',
                    (path.name + ' ' + title).casefold(),
                    stamp,
                    path.resolve() == current,
                )
            )
        except OSError, ValueError, KeyError, TypeError:
            continue
    return entries


def filter_sessions(entries: list[SessionEntry], query: str = '') -> list[SessionEntry]:
    needle = query.casefold()
    return [entry for entry in entries if needle in entry.search_text]


def list_sessions(directory: Path, query: str = '') -> list[tuple[Path, str]]:
    return [(entry.path, entry.label) for entry in filter_sessions(scan_sessions(directory), query)]
