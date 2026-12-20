"""Convert Markdown to safe, styled terminal fragments."""

from functools import lru_cache
from html.parser import HTMLParser

from markdown import markdown
from prompt_toolkit.utils import get_cwidth


class MarkdownFragments(HTMLParser):
    styles = {
        'strong': 'bold', 'b': 'bold', 'em': 'italic', 'i': 'italic',
        'code': 'class:code', 'pre': 'class:code', 'a': 'underline class:link',
        'blockquote': 'class:quote', 'th': 'bold',
        **{f'h{i}': 'bold class:heading' for i in range(1, 7)},
    }

    def __init__(self):
        super().__init__()
        self.fragments = []
        self.stack = []
        self.lists = []
        self.pre = False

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
        if tag in self.styles:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            self.stack.remove(tag)
        if tag == 'pre':
            self.pre = False
        if tag in ('ul', 'ol') and self.lists:
            self.lists.pop()
        if tag in ('p', 'pre', 'blockquote', 'table') or tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            self.newline(2)
        elif tag in ('li', 'tr'):
            self.newline()

    def handle_data(self, data):
        if not self.pre:
            if not data.strip():
                return
            data = data.replace('\n', ' ')
        self.emit(data)


@lru_cache(maxsize=128)
def render_markdown(text):
    parser = MarkdownFragments()
    parser.feed(markdown(text, extensions=['extra']))
    parser.close()
    return tuple(parser.fragments)


def wrap_fragments(fragments, width):
    """Wrap styled text by terminal cell width without losing formatting."""
    width = max(1, width)
    rows = [[]]
    cells = 0
    for style, text in fragments:
        for char in text:
            if char == '\n':
                rows.append([])
                cells = 0
                continue
            if char == '\t':
                chars = ' ' * (4 - cells % 4)
            elif char.isprintable():
                chars = char
            else:
                continue
            for value in chars:
                size = get_cwidth(value)
                if cells and cells + size > width:
                    rows.append([])
                    cells = 0
                if rows[-1] and rows[-1][-1][0] == style:
                    old_style, old_text = rows[-1][-1]
                    rows[-1][-1] = (old_style, old_text + value)
                else:
                    rows[-1].append((style, value))
                cells += size
    return rows
