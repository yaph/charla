"""Conversation viewport and navigation."""

from bisect import bisect_right

from prompt_toolkit.data_structures import Point
from prompt_toolkit.layout.controls import UIContent, UIControl
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.utils import get_cwidth

from charla.render import TAB_SIZE, clip_fragments, render_markdown, wrap_prose

DEFAULT_VIEWPORT_WIDTH = 80
DEFAULT_VIEWPORT_HEIGHT = 20


def wrap_text(text: str, width: int) -> list[str]:
    """Wrap by terminal cell width, preserving whitespace and explicit lines."""
    width = max(1, width)
    lines = []
    for line in text.expandtabs(TAB_SIZE).split('\n'):
        current = ''
        cells = 0
        for char in line:
            if not char.isprintable():
                continue
            size = get_cwidth(char)
            if current and cells + size > width:
                lines.append(current)
                current, cells = '', 0
            current += char
            cells += size
        lines.append(current)
    return lines


class Conversation(UIControl):
    """Render a manually controlled viewport, independent of input focus."""

    def __init__(self, messages):
        self.messages = messages
        self.top = 0
        self.anchor = None
        self.follow = False
        self.width = DEFAULT_VIEWPORT_WIDTH
        self.height = DEFAULT_VIEWPORT_HEIGHT
        self.streaming = False
        self.raw = False
        self.horizontal = 0
        self.query = ''
        self.tool_activity: list[str] = []
        self.show_tools = True

    def rows(self):
        rows = []
        starts = []
        for message in self.messages:
            starts.append(len(rows))
            role = message['role']
            label = {'user': 'PROMPT', 'assistant': 'RESPONSE', 'system': 'SYSTEM PROMPT'}.get(role, role)
            rows.append([('class:role', label + ':')])
            if role == 'assistant' and self.show_tools:
                activities = message.get('tool_activity', [])
                if message is self.messages[-1] and self.tool_activity:
                    activities = self.tool_activity
                for activity in activities:
                    rows.extend([[('class:tool', line)] for line in wrap_text(activity, self.width)])
            live = self.streaming and message is self.messages[-1]
            if role in ('assistant', 'system') and not self.raw and not live:
                rendered = wrap_prose(render_markdown(message['text']), self.width, wrap_code=False)
                while len(rendered) > 1 and not rendered[-1]:
                    rendered.pop()
                rows.extend(rendered)
            else:
                rows.extend([[('', line)] for line in wrap_text(message['text'], self.width)])
            rows.append([('', '')])
        return rows, starts

    def scroll(self, amount):
        self.anchor = None
        self.follow = False
        self.top = max(0, min(self.top + amount, max(0, len(self.rows()[0]) - 1)))

    def jump(self, direction):
        _, starts = self.rows()
        targets = [start for start in starts if (start - self.top) * direction > 0]
        if targets:
            self.scroll((min(targets) if direction > 0 else max(targets)) - self.top)

    def current_message(self):
        _, starts = self.rows()
        return max(0, bisect_right(starts, self.top) - 1) if starts else None

    def toggle_raw(self):
        rows, starts = self.rows()
        index = self.current_message()
        if index is None:
            self.raw = not self.raw
            return
        end = starts[index + 1] if index + 1 < len(starts) else len(rows)
        offset = self.top - starts[index]
        fraction = offset / max(1, end - starts[index] - 1)
        self.raw = not self.raw
        self.anchor = None
        self.follow = False
        self.horizontal = 0
        rows, starts = self.rows()
        end = starts[index + 1] if index + 1 < len(starts) else len(rows)
        offset = round(fraction * max(0, end - starts[index] - 1))
        self.top = starts[index] + offset

    def search(self, direction=1, *, include_current=False):
        if not self.query:
            return False
        rows, _ = self.rows()
        if not rows:
            return False
        start = self.top if include_current else self.top + direction
        for step in range(len(rows)):
            index = (start + step * direction) % len(rows)
            if self.query.casefold() in ''.join(text for _, text in rows[index]).casefold():
                self.scroll(index - self.top)
                return True
        return False

    def pan(self, amount):
        rows, _ = self.rows()
        maximum = max((sum(get_cwidth(text) for _, text in row) for row in rows), default=0)
        self.horizontal = max(0, min(self.horizontal + amount, max(0, maximum - self.width)))

    def mouse_handler(self, event):
        if event.event_type == MouseEventType.SCROLL_UP:
            self.scroll(-3)
        elif event.event_type == MouseEventType.SCROLL_DOWN:
            self.scroll(3)
        else:
            return NotImplemented
        return None

    def create_content(self, width, height):
        self.width, self.height = max(1, width), max(1, height)
        rows, starts = self.rows()
        if self.follow:
            self.top = max(0, len(rows) - height)
        elif self.anchor is not None and self.anchor < len(starts):
            self.top = starts[self.anchor]
        self.top = max(0, min(self.top, max(0, len(rows) - 1)))
        visible = [
            clip_fragments(
                row,
                self.horizontal if any('class:literal' in style for style, _ in row) else 0,
                self.width,
                self.query,
            )
            for row in rows[self.top : self.top + height]
        ]
        return UIContent(
            get_line=lambda index: visible[index],
            line_count=len(visible),
            cursor_position=Point(x=0, y=0),
            show_cursor=False,
        )
