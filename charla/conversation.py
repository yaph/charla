"""Conversation viewport and navigation."""

from bisect import bisect_right

from prompt_toolkit.data_structures import Point
from prompt_toolkit.layout.controls import UIContent, UIControl
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.utils import get_cwidth

from charla.render import TAB_SIZE, clip_fragments, render_markdown, wrap_prose

MAX_CACHED_ROWS = 20_000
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

        # Retain one layout for this viewport, never a history of streaming chunks.
        self._keys = []
        self._starts = []
        self._rows = []

    def _layout_key(self, index):
        message = self.messages[index]
        last = index == len(self.messages) - 1
        activity = ()
        if self.show_tools and message['role'] == 'assistant':
            activity = tuple(self.tool_activity if last and self.tool_activity else message.get('tool_activity', ()))
        return message['role'], message['text'], activity, self.raw or (last and self.streaming), self.width

    @staticmethod
    def message_rows(role, text, activities, literal, width):
        label = {'user': 'PROMPT', 'assistant': 'RESPONSE', 'system': 'SYSTEM PROMPT'}.get(role, role)
        rows = [[('class:role', label + ':')]]
        for activity in activities:
            rows.extend([[('class:tool', line)] for line in wrap_text(activity, width)])
        if role in ('assistant', 'system') and not literal:
            rendered = wrap_prose(render_markdown(text), width, wrap_code=False)
            while len(rendered) > 1 and not rendered[-1]:
                rendered.pop()
            rows.extend(rendered)
        else:
            rows.extend([[('', line)] for line in wrap_text(text, width)])
        rows.append([('', '')])
        return rows

    def rows(self):
        """Reuse the unchanged prefix and replace the tail on append, stream or cancellation."""
        count = len(self.messages)
        prefix = min(count, len(self._keys))
        for index in range(prefix):
            if self._layout_key(index) != self._keys[index]:
                prefix = index
                break
        if prefix < len(self._keys):
            del self._rows[self._starts[prefix] :]
            del self._starts[prefix:]
            del self._keys[prefix:]
        for index in range(prefix, count):
            key = self._layout_key(index)
            self._keys.append(key)
            self._starts.append(len(self._rows))
            self._rows.extend(self.message_rows(*key))
        rows, starts = self._rows, self._starts
        if len(rows) > MAX_CACHED_ROWS:
            self._rows, self._starts, self._keys = [], [], []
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
        position = None
        if width != self.width and not self.follow and self.anchor is None and self._starts:
            index = max(0, bisect_right(self._starts, self.top) - 1)
            position = index, self.top - self._starts[index]
        self.width, self.height = max(1, width), max(1, height)
        rows, starts = self.rows()
        if self.follow:
            self.top = max(0, len(rows) - height)
        elif self.anchor is not None and self.anchor < len(starts):
            self.top = starts[self.anchor]
        elif position and position[0] < len(starts):
            index, offset = position
            end = starts[index + 1] if index + 1 < len(starts) else len(rows)
            self.top = min(starts[index] + offset, end - 1)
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
