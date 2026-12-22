"""Per-session terminal state."""

import asyncio
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import TYPE_CHECKING

from charla import ui

if TYPE_CHECKING:
    from charla.sessions import SessionEntry


class Mode(Enum):
    CHAT = auto()
    ATTACH = auto()
    SEARCH = auto()
    COPY = auto()
    MODEL = auto()
    SESSIONS = auto()
    INSPECT = auto()


LABELS = {
    Mode.SEARCH: 'SEARCH: ',
    Mode.SESSIONS: 'SESSION NUMBER (or search text): ',
    Mode.MODEL: 'MODEL: ',
    Mode.COPY: 'COPY BLOCK NUMBER: ',
    Mode.ATTACH: 'ATTACH FILE/URL: ',
}


@dataclass
class SessionState:
    multiline: bool = False
    mode: Mode = Mode.CHAT
    draft: str = ''
    location: str = ''
    status: str = ''
    follow_new: bool = False
    sessions: list[SessionEntry] = field(default_factory=list)
    session_choices: list[SessionEntry] = field(default_factory=list)
    pending_delete: SessionEntry | None = None
    task: asyncio.Task | None = None
    discovery_task: asyncio.Task | None = None
    approval_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    approval: asyncio.Future[bool] | None = None
    approval_text: str = ''
    approval_call: tuple[str, str] | None = None
    approved_calls: set[tuple[str, str]] = field(default_factory=set)

    def label(self) -> str:
        return LABELS.get(self.mode, ui.t_prompt_ml if self.multiline else ui.t_prompt)

    def available(self) -> bool:
        return self.mode is Mode.CHAT and self.approval is None

    def begin(self, mode: Mode, prompt) -> None:
        if not self.available():
            return
        self.draft = prompt.text
        prompt.buffer.reset()
        self.mode = mode

    def restore(self, prompt) -> None:
        self.mode = Mode.CHAT
        self.pending_delete = None
        self.sessions = []
        self.session_choices = []
        prompt.buffer.completer = None
        prompt.buffer.reset()
        prompt.text = self.draft
        self.draft = ''
