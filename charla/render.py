"""Convert Markdown to safe, styled terminal fragments."""

import re
from functools import lru_cache
from html import escape, unescape
from html.parser import HTMLParser
from typing import ClassVar

from markdown import markdown
from prompt_toolkit.styles import pygments_token_to_classname
from prompt_toolkit.utils import get_cwidth
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

MARKDOWN_CACHE_SIZE = 128
TAB_SIZE = 4


class MarkdownFragments(HTMLParser):
    styles: ClassVar[dict[str, str]] = {
        'strong': 'bold',
        'b': 'bold',
        'em': 'italic',
        'i': 'italic',
        'code': 'class:code',
        'pre': 'class:code',
        'a': 'underline class:link',
        'blockquote': 'class:quote',
        'th': 'bold',
        **{f'h{i}': 'bold class:heading' for i in range(1, 7)},
    }

    def __init__(self):
        super().__init__()
        self.fragments = []
        self.stack = []
        self.lists = []
        self.pre = False
        self.language = ''
        self.code = []

    def emit(self, text):
        if text:
            self.fragments.append((' '.join(self.styles.get(tag, '') for tag in self.stack).strip(), text))

    def newline(self, count=1):
        tail = ''.join(text for _, text in self.fragments[-3:])
        if tail:
            self.emit('\n' * max(0, count - (len(tail) - len(tail.rstrip('\n')))))

    def handle_starttag(self, tag, attrs):
        if tag in ('p', 'pre', 'blockquote', 'table') or tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            self.newline(2)
        if tag in ('ul', 'ol'):
            self.newline()
            self.lists.append([tag, 0])
        if tag == 'li':
            self.newline()
            if self.lists:
                self.lists[-1][1] += 1
                kind, number = self.lists[-1]
                self.emit('  ' * (len(self.lists) - 1) + (f'{number}. ' if kind == 'ol' else '• '))
        if tag == 'br':
            self.emit('\n')
        if tag == 'hr':
            self.newline()
            self.emit('────────')
            self.newline()
        if tag == 'tr':
            self.newline()
        if tag in ('td', 'th'):
            self.emit(' | ')
        if tag == 'pre':
            self.pre = True
            self.language = ''
            self.code = []
        if tag == 'code' and self.pre:
            self.language = next(
                (value[9:] for value in dict(attrs).get('class', '').split() if value.startswith('language-')), ''
            )
        if tag in self.styles:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            self.stack.remove(tag)
        if tag == 'pre':
            self.pre = False
            code = ''.join(self.code)
            try:
                lexer = get_lexer_by_name(self.language)
            except ClassNotFound:
                self.fragments.append(('class:code class:literal', code))
            else:
                self.fragments.extend(
                    ('class:literal class:' + pygments_token_to_classname(token), value)
                    for _, token, value in lexer.get_tokens_unprocessed(code)
                )
        if tag in ('ul', 'ol') and self.lists:
            self.lists.pop()
        if tag in ('p', 'pre', 'blockquote', 'table') or tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            self.newline(2)
        elif tag in ('li', 'tr'):
            self.newline()

    def handle_data(self, data):
        if self.pre:
            self.code.append(data)
            return
        if not self.pre:
            if not data.strip() and '\n' in data:
                return
            data = data.replace('\n', ' ')
        self.emit(data)


@lru_cache(maxsize=MARKDOWN_CACHE_SIZE)
def render_markdown(text):
    parser = MarkdownFragments()
    parser.feed(align_tables(markdown(text, extensions=['extra'])))
    parser.close()
    return tuple(parser.fragments)


def wrap_fragments(fragments, width: int | None = None):
    """Split styled text at newlines and optionally wrap to a terminal cell width."""
    if width is not None:
        width = max(1, width)
    rows: list[list[tuple[str, str]]] = [[]]
    cells = 0
    for style, text in fragments:
        for char in text:
            if char == '\n':
                rows.append([])
                cells = 0
                continue
            if char == '\t':
                chars = ' ' * (TAB_SIZE - cells % TAB_SIZE)
            elif char.isprintable():
                chars = char
            else:
                continue
            for value in chars:
                size = get_cwidth(value)
                if width is not None and cells and cells + size > width:
                    rows.append([])
                    cells = 0
                if rows[-1] and rows[-1][-1][0] == style:
                    old_style, old_text = rows[-1][-1]
                    rows[-1][-1] = (old_style, old_text + value)
                else:
                    rows[-1].append((style, value))
                cells += size
    return rows


def align_tables(source):
    """Render HTML tables as padded plain-text blocks, preserving cell text."""

    def table(match):
        rows = []
        for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', match.group(), re.DOTALL):
            cells = re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>', row, re.DOTALL)
            rows.append([' '.join(unescape(re.sub(r'<[^>]+>', '', cell)).split()) for cell in cells])
        if not rows:
            return match.group()
        count = max(map(len, rows))
        widths = [max(get_cwidth(row[i]) if i < len(row) else 0 for row in rows) for i in range(count)]
        lines = []
        for index, row in enumerate(rows):
            cells = [row[i] if i < len(row) else '' for i in range(count)]
            lines.append(
                ' │ '.join(cell + ' ' * (width - get_cwidth(cell)) for cell, width in zip(cells, widths, strict=False))
            )
            if index == 0:
                lines.append('─┼─'.join('─' * width for width in widths))
        return '<pre><code>' + escape('\n'.join(lines)) + '</code></pre>'

    return re.sub(r'<table\b[^>]*>.*?</table>', table, source, flags=re.DOTALL)


def wrap_prose(fragments, width, *, wrap_code=True):
    """Prefer word boundaries for prose; keep code and table rows literal."""
    rows = []
    for line in wrap_fragments(fragments):
        if any('class:literal' in style for style, _ in line):
            rows.extend(wrap_fragments(line, width) if wrap_code else [line])
            continue
        words = []
        current = []
        for style, text in line:
            for char in text:
                if char.isspace():
                    if current:
                        words.append(current)
                        current = []
                    words.append([(style, char)])
                else:
                    current.append((style, char))
        if current:
            words.append(current)
        output = []
        spaces = []
        size = 0
        for word in words:
            if word[0][1].isspace():
                if output:
                    spaces.extend(word)
                continue
            length = sum(get_cwidth(text) for _, text in word)
            gap = sum(get_cwidth(text) for _, text in spaces)
            if output and size + gap + length > width:
                rows.extend(wrap_fragments(output, width))
                output, size = [], 0
            else:
                output.extend(spaces)
                size += gap
            spaces.clear()
            output.extend(word)
            size += length
        rows.extend(wrap_fragments(output, width))
    return rows


def clip_fragments(row, offset, width, query=''):
    """Clip by terminal cells and highlight literal search matches."""
    text = ''.join(value for _, value in row)
    matches = list(re.finditer(re.escape(query), text, re.IGNORECASE)) if query else []
    result = []
    position = cells = 0
    for style, value in row:
        for char in value:
            size = get_cwidth(char)
            if cells >= offset and cells + size <= offset + width:
                selected = any(match.start() <= position < match.end() for match in matches)
                result.append((style + (' reverse' if selected else ''), char))
            elif cells < offset < cells + size:
                result.append((style, ' ' * (cells + size - offset)))
            cells += size
            position += 1
    return result


def code_blocks(text):
    """Extract fenced code blocks in source order."""
    return [
        match.group(2)
        for match in re.finditer(r'^ {0,3}(`{3,}|~{3,})[^\n]*\n(.*?)^ {0,3}\1[ \t]*$', text, re.MULTILINE | re.DOTALL)
    ]
