"""Asynchronous full-screen terminal chat."""

import asyncio
from pathlib import Path

from prompt_toolkit import Application
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import PathCompleter
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.data_structures import Point
from prompt_toolkit.styles import Style
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea

from charla import ui
from charla.attachments import load_attachment
from charla.render import render_markdown, wrap_fragments


def wrap_text(text: str, width: int) -> list[str]:
    """Wrap by terminal cell width, preserving whitespace and explicit lines."""
    width = max(1, width)
    lines = []
    for line in text.expandtabs(4).split('\n'):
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
        self.width = 80
        self.height = 20
        self.streaming = False
        self.raw = False

    def rows(self):
        rows = []
        starts = []
        for message in self.messages:
            starts.append(len(rows))
            role = message['role']
            label = {'user': 'PROMPT', 'assistant': 'RESPONSE', 'system': 'SYSTEM PROMPT'}.get(role, role)
            rows.append([('class:role', label + ':')])
            live = self.streaming and message is self.messages[-1]
            if role in ('assistant', 'system') and not self.raw and not live:
                rendered = wrap_fragments(render_markdown(message['text']), self.width)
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

    def mouse_handler(self, event):
        if event.event_type == MouseEventType.SCROLL_UP:
            self.scroll(-3)
        elif event.event_type == MouseEventType.SCROLL_DOWN:
            self.scroll(3)
        else:
            return NotImplemented

    def create_content(self, width, height):
        self.width, self.height = max(1, width), max(1, height)
        rows, starts = self.rows()
        if self.follow:
            self.top = max(0, len(rows) - height)
        elif self.anchor is not None and self.anchor < len(starts):
            self.top = starts[self.anchor]
        self.top = max(0, min(self.top, max(0, len(rows) - 1)))
        visible = rows[self.top:self.top + height]
        return UIContent(
            get_line=lambda index: visible[index],
            line_count=len(visible),
            cursor_position=Point(x=0, y=0),
            show_cursor=False,
        )


async def run_fullscreen(argv, api_client, chat_file, get_content, save):
    messages = [dict(message) for message in api_client.message_history]
    conversation = Conversation(messages)
    conversation.follow = True
    opening = False
    location = ''
    multiline = argv.multiline
    follow_new = False
    status = ''
    task = None

    prompt = TextArea(
        multiline=True,
        height=Dimension(min=1, max=6, preferred=3),
        history=FileHistory(argv.prompt_history),
        auto_suggest=AutoSuggestFromHistory(),
        prompt=lambda: ui.t_open if opening else (ui.t_prompt_ml if multiline else ui.t_prompt),
        wrap_lines=True,
    )
    bindings = KeyBindings()

    def status_text():
        attachment = f' | Attachment: {location}' if location else ''
        return f'{argv.provider}:{argv.model} | {status or "Ready"}{attachment} | Follow: {"on" if conversation.follow else "off"} | {"Raw" if conversation.raw else "Markdown"}'

    async def submit(text, source):
        nonlocal status, location, task
        initial_length = len(messages)
        try:
            attachment = None
            name = ''
            if source:
                attachment = await asyncio.to_thread(load_attachment, source)
                if attachment is not None:
                    name = Path(source).name
                else:
                    content = await asyncio.to_thread(get_content, source)
                    if not content:
                        raise ValueError('Unable to read attachment or empty text file.')
                    text = text.strip() + '\n\n' + content
            messages.append({'role': 'user', 'text': api_client.transcript_prompt(text, name)})
            response = {'role': 'assistant', 'text': ''}
            messages.append(response)
            conversation.streaming = argv.stream
            conversation.anchor = len(messages) - 1
            conversation.follow = follow_new
            status = 'Generating (Ctrl+C to cancel)'
            app.invalidate()

            def chunk(value):
                response['text'] += value
                app.invalidate()

            response['text'] = await api_client.generate_async(
                text, on_chunk=chunk if argv.stream else None,
                attachment=attachment, attachment_name=name,
            )
            location = ''
            status = 'Ready'
            save(chat_file, api_client)
        except asyncio.CancelledError:
            del messages[initial_length:]
            conversation.anchor = None
            status = 'Cancelled'
            raise
        except Exception as err:
            # A failed save must not discard a completed model response.
            if len(api_client.message_history) <= initial_length:
                del messages[initial_length:]
                conversation.anchor = None
            status = f'Error: {err}'
        finally:
            conversation.streaming = False
            task = None
            app.invalidate()

    def accept():
        nonlocal opening, location, task, status
        if task is not None:
            return
        text = prompt.text
        if not text.strip():
            return
        prompt.buffer.append_to_history()
        prompt.buffer.reset()
        if opening:
            location = text.strip()
            opening = False
            prompt.buffer.completer = None
            return
        status = 'Preparing prompt'
        task = app.create_background_task(submit(text, location))

    @bindings.add('enter', filter=Condition(lambda: not multiline or opening), eager=True)
    @bindings.add('escape', 'enter')
    def send(_event):
        accept()

    @bindings.add('escape', 'm')
    def toggle_multiline(_event):
        nonlocal multiline
        multiline = not multiline

    @bindings.add('c-o')
    def open_file(_event):
        nonlocal opening
        if task is None:
            opening = not opening
            prompt.buffer.completer = PathCompleter(expanduser=True) if opening else None
            prompt.buffer.reset()

    @bindings.add('pageup')
    def up(_event):
        conversation.scroll(-max(1, conversation.height - 1))

    @bindings.add('pagedown')
    def down(_event):
        conversation.scroll(max(1, conversation.height - 1))

    @bindings.add('escape', 'up')
    def line_up(_event):
        conversation.scroll(-1)

    @bindings.add('escape', 'down')
    def line_down(_event):
        conversation.scroll(1)

    @bindings.add('escape', 'home')
    def first(_event):
        conversation.scroll(-len(conversation.rows()[0]))

    @bindings.add('escape', 'end')
    def last(_event):
        conversation.anchor = None
        conversation.follow = False
        conversation.top = max(0, len(conversation.rows()[0]) - conversation.height)

    @bindings.add('escape', 'left')
    def previous_message(_event):
        conversation.jump(-1)

    @bindings.add('escape', 'right')
    def next_message(_event):
        conversation.jump(1)

    @bindings.add('escape', 'r')
    def toggle_raw(_event):
        conversation.raw = not conversation.raw

    @bindings.add('escape', 'f')
    def toggle_follow(_event):
        nonlocal follow_new
        follow_new = not conversation.follow
        conversation.follow = follow_new
        conversation.anchor = None

    @bindings.add('c-c')
    def cancel(event):
        if task is not None:
            task.cancel()
        else:
            event.app.exit()

    @bindings.add('c-d')
    def quit_chat(event):
        if task is None:
            event.app.exit()

    root = HSplit([
        Window(content=conversation, wrap_lines=False, always_hide_cursor=True),
        Window(height=1, char='─', style='class:separator'),
        prompt,
        Window(height=1, content=FormattedTextControl(status_text), style='class:status'),
        Window(height=1, content=FormattedTextControl(
            'PgUp/Dn: page | Alt+←/→: message | Alt+F: follow | Alt+R: raw | Ctrl+O: attach | Ctrl+C: cancel/exit'
        )),
    ])
    app = Application(
        layout=Layout(root, focused_element=prompt),
        key_bindings=bindings,
        full_screen=True,
        mouse_support=True,
        style=Style.from_dict({'role': 'bold ansigreen', 'status': 'reverse', 'separator': 'ansigray', 'code': 'ansicyan', 'heading': 'ansigreen', 'link': 'ansiblue', 'quote': 'italic ansigray'}),
    )
    await app.run_async()
