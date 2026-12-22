"""Asynchronous full-screen terminal chat."""

import asyncio
from bisect import bisect_right
from pathlib import Path

import pyperclip
from prompt_toolkit import Application
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.clipboard import ClipboardData, InMemoryClipboard
from prompt_toolkit.completion import PathCompleter
from prompt_toolkit.data_structures import Point
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import ConditionalContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style, merge_styles, style_from_pygments_cls
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound

from charla import ui
from charla.attachments import load_attachment
from charla.models import discover_models
from charla.render import TAB_SIZE, clip_fragments, code_blocks, render_markdown, wrap_prose
from charla.sessions import list_sessions

MAX_TOOL_PREVIEW = 1000
DEFAULT_VIEWPORT_WIDTH = 80
DEFAULT_VIEWPORT_HEIGHT = 20


def format_usage(usage: dict) -> str:
    """Format the last completed run, independently of transient status."""
    input_tokens = usage.get('input_tokens')
    output_tokens = usage.get('output_tokens')
    elapsed = usage.get('seconds')
    duration = f'{elapsed:.2f}s' if elapsed is not None else '—'
    return f'Last run: {input_tokens if input_tokens is not None else "—"} in / {output_tokens if output_tokens is not None else "—"} out tokens | {duration} elapsed'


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


async def run_fullscreen(argv, api_client, chat_file, get_content, save):
    messages = [dict(message) for message in api_client.message_history]
    conversation = Conversation(messages)
    conversation.follow = True
    opening = False
    searching = False
    copying = False
    selecting_model = False
    selecting_session = False
    session_choices: list[tuple[Path, str]] = []
    pending_delete: Path | None = None
    draft = ''
    location = ''
    multiline = argv.multiline
    follow_new = False
    status = ''
    task = None
    approval_lock = asyncio.Lock()
    approval: asyncio.Future[bool] | None = None
    approval_text = ''
    inspecting_tools = False
    discovery_task: asyncio.Task | None = None
    approved_calls: set[tuple[str, str]] = set()
    approval_call: tuple[str, str] | None = None
    approval_view = TextArea(read_only=True, scrollbar=True, wrap_lines=True, height=Dimension(min=1, preferred=8))

    async def approve_tool(name: str, argument: str) -> bool:
        nonlocal approval, approval_text, approval_call
        async with approval_lock:
            if (name, argument) in approved_calls:
                return True
            approval_call = (name, argument)
            # Escape non-printable characters instead of allowing terminal controls.
            detail = f'{name}({argument})'
            detail = ''.join(char if char.isprintable() else ascii(char)[1:-1] for char in detail)
            approval = asyncio.get_running_loop().create_future()
            approval_text = 'Alt+Y once | Alt+A remember exact call | Alt+D deny | arrows/PgUp/PgDn scroll'
            approval_view.buffer.set_document(Document(detail, cursor_position=0), bypass_readonly=True)
            app.layout.focus(approval_view)
            app.invalidate()
            try:
                return await approval
            finally:
                approval = None
                approval_call = None
                approval_text = ''
                app.layout.focus(prompt)
                app.invalidate()

    api_client.approve_tool = approve_tool

    prompt = TextArea(
        multiline=True,
        height=Dimension(min=1, max=6, preferred=3),
        history=FileHistory(argv.prompt_history),
        auto_suggest=AutoSuggestFromHistory(),
        prompt=lambda: 'SEARCH: '
        if searching
        else (
            'SESSION NUMBER (or search text): '
            if selecting_session
            else ('MODEL: ' if selecting_model else 'COPY BLOCK NUMBER: ')
            if copying or selecting_model or selecting_session
            else ('ATTACH FILE/URL: ' if opening else (ui.t_prompt_ml if multiline else ui.t_prompt))
        ),
        wrap_lines=True,
    )
    bindings = KeyBindings()

    def has_prompt_suggestion():
        buffer = prompt.buffer
        return (
            not opening
            and not searching
            and not copying
            and not selecting_model
            and not selecting_session
            and not inspecting_tools
            and approval is None
            and buffer.document.is_cursor_at_the_end
            and buffer.suggestion is not None
            and bool(buffer.suggestion.text)
        )

    @bindings.add('right', filter=Condition(has_prompt_suggestion), eager=True)
    @bindings.add('tab', filter=Condition(has_prompt_suggestion), eager=True)
    def accept_suggestion(_event):
        suggestion = prompt.buffer.suggestion
        if suggestion is not None:
            prompt.buffer.insert_text(suggestion.text)

    def usage_text():
        usage = next((message['usage'] for message in reversed(messages) if 'usage' in message), None)
        if usage is None:
            return 'Tokens: —'
        return format_usage(usage)

    def status_text():
        attachment = f' | Attachment: {location}' if location else ''
        return f'{api_client.provider}:{api_client.model} | {status or "Ready"}{attachment} | Follow: {"on" if conversation.follow else "off"} | {"Raw" if conversation.raw else "Markdown"}'

    async def submit(text, source):
        nonlocal status, location, task
        initial_length = len(messages)
        conversation.tool_activity.clear()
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
                        message = 'Unable to read attachment or empty text file.'
                        raise OSError(message)  # noqa: TRY301
                    text = text.strip() + '\n\n' + content
            messages.append({'role': 'user', 'text': api_client.transcript_prompt(text, name)})
            response = {'role': 'assistant', 'text': ''}
            messages.append(response)
            conversation.streaming = argv.stream
            conversation.anchor = len(messages) - 1
            conversation.follow = follow_new
            status = (
                'Generating (tools enabled; Ctrl+C to cancel)'
                if api_client.has_tools
                else 'Generating (Ctrl+C to cancel)'
            )
            app.invalidate()

            def chunk(value):
                response['text'] += value
                app.invalidate()

            def tool_event(kind, detail):
                nonlocal status
                # Keep the live preview bounded; full results remain in native history.
                preview = detail[:MAX_TOOL_PREVIEW] + ('…' if len(detail) > MAX_TOOL_PREVIEW else '')
                conversation.tool_activity.append(f'Tool {kind}: {preview}')
                status = 'Running tool' if kind == 'call' else 'Waiting for model'
                app.invalidate()

            response['text'] = await api_client.generate_async(
                text,
                on_chunk=chunk if argv.stream else None,
                attachment=attachment,
                attachment_name=name,
                on_tool=tool_event if api_client.has_tools else None,
            )
            response.update(api_client.message_history[-1])
            location = ''
            status = 'Ready'
            save(chat_file, api_client)
        except asyncio.CancelledError:
            del messages[initial_length:]
            conversation.anchor = None
            status = 'Cancelled'
            raise
        except Exception as err:  # noqa: BLE001 - keep the interactive session alive
            # A failed save must not discard a completed model response.
            if len(api_client.message_history) <= initial_length:
                del messages[initial_length:]
                conversation.anchor = None
            status = f'Error: {err}'
        finally:
            conversation.streaming = False
            conversation.tool_activity.clear()
            task = None
            app.invalidate()

    def copy_text(text):
        nonlocal status
        app.clipboard.set_data(ClipboardData(text))
        try:
            pyperclip.copy(text)
        except pyperclip.PyperclipException, OSError:
            status = 'System clipboard unavailable; copied internally (Ctrl+Y)'
        else:
            status = 'Copied to system clipboard'

    @bindings.add('c-y', filter=Condition(lambda: approval is None and not inspecting_tools), eager=True)
    def paste(_event):
        nonlocal status
        try:
            text = pyperclip.paste()
        except pyperclip.PyperclipException, OSError:
            text = app.clipboard.get_data().text
        if text:
            prompt.buffer.insert_text(text.replace('\r\n', '\n').replace('\r', '\n'))
            status = 'Pasted from clipboard'
        else:
            status = 'Clipboard is empty'

    def prompt_mode_available():
        return (
            not any((opening, searching, copying, selecting_model, selecting_session, inspecting_tools))
            and approval is None
        )

    def accept():
        nonlocal \
            opening, \
            location, \
            task, \
            status, \
            searching, \
            copying, \
            selecting_model, \
            selecting_session, \
            session_choices, \
            pending_delete
        text = prompt.text
        if inspecting_tools or approval is not None:
            return
        if selecting_session:
            if pending_delete is not None:
                if text.strip() == 'DELETE':
                    try:
                        pending_delete.unlink()
                    except OSError as err:
                        status = f'Delete failed: {err}'
                    else:
                        session_choices = list_sessions(Path(argv.chats_path))
                        show_sessions()
                else:
                    status = 'Deletion cancelled'
                pending_delete = None
                prompt.buffer.reset()
                return
            if text.startswith('delete '):
                number = text.removeprefix('delete ').strip()
                if number.isdigit() and 0 <= int(number) - 1 < len(session_choices):
                    selected_path = session_choices[int(number) - 1][0]
                    if selected_path.resolve() == chat_file.resolve():
                        status = 'Cannot delete the active session'
                    else:
                        pending_delete = selected_path
                        status = f'Type DELETE to confirm removal of {selected_path.name}'
                else:
                    status = 'Invalid session number'
                prompt.buffer.reset()
                return
            if text.strip().isdigit():
                index = int(text.strip()) - 1
                if 0 <= index < len(session_choices):
                    app.exit(result=session_choices[index][0])
                    return
                status = 'Invalid session number'
            else:
                session_choices = list_sessions(Path(argv.chats_path), text.strip())
                show_sessions()
            prompt.buffer.reset()
            return
        if selecting_model:
            try:
                if text.strip():
                    api_client.select_model(text.strip())
                    status = 'Model selected'
            except Exception as err:  # noqa: BLE001 - keep session alive
                status = f'Model selection failed: {err}'
            selecting_model = False
            prompt.buffer.reset()
            prompt.text = draft
            return
        if searching or copying:
            if searching:
                conversation.query = text.strip()
                status = 'Match found' if conversation.search(include_current=True) else 'No match'
            else:
                index = conversation.current_message()
                blocks = code_blocks(messages[index]['text']) if index is not None else []
                try:
                    number = int(text)
                    if not 1 <= number <= len(blocks):
                        raise ValueError  # noqa: TRY301
                    copy_text(blocks[number - 1])
                except ValueError:
                    status = 'Invalid code block number'
            searching = copying = False
            prompt.buffer.reset()
            prompt.text = draft
            return
        if task is not None or inspecting_tools:
            return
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

    @bindings.add(
        'enter',
        filter=Condition(
            lambda: approval is None
            and (not multiline or opening or searching or copying or selecting_model or selecting_session)
        ),
        eager=True,
    )
    @bindings.add('escape', 'enter', filter=Condition(lambda: approval is None))
    def send(_event):
        accept()

    def show_sessions():
        nonlocal status
        detail = '\n'.join(f'{i}: {label}' for i, (_, label) in enumerate(session_choices, 1))
        approval_view.buffer.set_document(Document(detail or 'No sessions found'), bypass_readonly=True)
        status = 'Enter session number, search text, or delete NUMBER; Ctrl+C cancels'

    @bindings.add('escape', 'j')
    def browse_sessions(_event):
        nonlocal selecting_session, session_choices, draft, status
        if task is None and prompt_mode_available():
            draft = prompt.text
            prompt.buffer.reset()
            selecting_session = True
            session_choices = list_sessions(Path(argv.chats_path))
            show_sessions()

    @bindings.add('escape', 's')
    def select_model(_event):
        nonlocal selecting_model, draft
        if task is None and prompt_mode_available():
            draft = prompt.text
            prompt.buffer.reset()
            selecting_model = True

    async def list_models():
        nonlocal discovery_task, status, inspecting_tools
        try:
            models = await discover_models(api_client.provider)
            if inspecting_tools:
                approval_view.buffer.set_document(
                    Document('\n'.join(models) or 'No models found'), bypass_readonly=True
                )
                status = 'Models | Esc: close; Alt+S: select after closing'
        except Exception as err:  # noqa: BLE001 - keep session alive
            inspecting_tools = False
            app.layout.focus(prompt)
            status = f'Model discovery failed: {err}'
        finally:
            discovery_task = None
            app.invalidate()

    @bindings.add('escape', 'l')
    def show_models(_event):
        nonlocal inspecting_tools, discovery_task, status
        if task is None and prompt_mode_available() and (discovery_task is None or discovery_task.done()):
            inspecting_tools = True
            status = 'Discovering models'
            approval_view.buffer.set_document(Document('Discovering models…'), bypass_readonly=True)
            app.layout.focus(approval_view)
            discovery_task = app.create_background_task(list_models())

    @bindings.add('escape', 'm')
    def toggle_multiline(_event):
        nonlocal multiline
        multiline = not multiline

    @bindings.add('c-o')
    def open_file(_event):
        nonlocal opening
        if task is None and (opening or prompt_mode_available()):
            opening = not opening
            prompt.buffer.completer = PathCompleter(expanduser=True) if opening else None
            prompt.buffer.reset()

    @bindings.add('pageup', filter=Condition(lambda: approval is None and not inspecting_tools))
    def up(_event):
        conversation.scroll(-max(1, conversation.height - 1))

    @bindings.add('pagedown', filter=Condition(lambda: approval is None and not inspecting_tools))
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
        conversation.toggle_raw()

    @bindings.add('escape', '/')
    def search_prompt(_event):
        nonlocal searching, draft
        if prompt_mode_available():
            draft = prompt.text
            prompt.buffer.reset()
            searching = True

    @bindings.add('escape', 'n')
    def next_match(_event):
        nonlocal status
        status = 'Match found' if conversation.search() else 'No match'

    @bindings.add('escape', 'p')
    def previous_match(_event):
        nonlocal status
        status = 'Match found' if conversation.search(-1) else 'No match'

    @bindings.add('escape', '[')
    def pan_left(_event):
        conversation.pan(-8)

    @bindings.add('escape', ']')
    def pan_right(_event):
        conversation.pan(8)

    @bindings.add('escape', 'c')
    def copy_message(_event):
        nonlocal status
        index = conversation.current_message()
        if index is not None:
            copy_text(messages[index]['text'])

    @bindings.add('escape', 'b')
    def copy_block(_event):
        nonlocal copying, draft, status
        index = conversation.current_message()
        blocks = code_blocks(messages[index]['text']) if index is not None else []
        if not blocks:
            status = 'No fenced code blocks in current message'
        elif prompt_mode_available():
            draft = prompt.text
            prompt.buffer.reset()
            copying = True
            status = f'Enter code block number (1-{len(blocks)})'

    @bindings.add('escape', 'f')
    def toggle_follow(_event):
        nonlocal follow_new
        follow_new = not conversation.follow
        conversation.follow = follow_new
        conversation.anchor = None

    @bindings.add('escape', 'y', filter=Condition(lambda: approval is not None), eager=True)
    def allow_tool(_event):
        if approval is not None and not approval.done():
            approval.set_result(True)

    @bindings.add('escape', 'a', filter=Condition(lambda: approval is not None), eager=True)
    def remember_tool(_event):
        if approval is not None and not approval.done() and approval_call is not None:
            approved_calls.add(approval_call)
            approval.set_result(True)

    @bindings.add('escape', 'v', filter=Condition(lambda: approval is None), eager=True)
    def revoke_approvals(_event):
        nonlocal status
        approved_calls.clear()
        status = 'Remembered tool approvals cleared'

    @bindings.add('escape', 'd', filter=Condition(lambda: approval is not None), eager=True)
    def deny_tool(_event):
        if approval is not None and not approval.done():
            approval.set_result(False)

    async def inspect_tools():
        nonlocal inspecting_tools, status, discovery_task
        try:
            detail = await api_client.describe_tools()
            if not inspecting_tools:
                return
            approval_view.buffer.set_document(Document(detail, cursor_position=0), bypass_readonly=True)
            app.layout.focus(approval_view)
            status = 'Tool inspector | Esc: close'
        except Exception as err:  # noqa: BLE001 - keep the interactive session alive
            inspecting_tools = False
            app.layout.focus(prompt)
            status = f'Tool discovery failed: {err}'
        finally:
            discovery_task = None
            app.invalidate()

    @bindings.add('escape', 'i')
    def show_tool_inspector(_event):
        nonlocal inspecting_tools, discovery_task, status
        if task is None and (discovery_task is None or discovery_task.done()) and prompt_mode_available():
            inspecting_tools = True
            status = 'Discovering tools'
            approval_view.buffer.set_document(Document('Discovering tools…'), bypass_readonly=True)
            app.layout.focus(approval_view)
            discovery_task = app.create_background_task(inspect_tools())

    @bindings.add('escape', filter=Condition(lambda: inspecting_tools), eager=True)
    def close_tool_inspector(_event):
        nonlocal inspecting_tools, status
        inspecting_tools = False
        if discovery_task is not None:
            discovery_task.cancel()
        app.layout.focus(prompt)
        status = 'Ready'

    @bindings.add('escape', 't')
    def toggle_tools(_event):
        index = conversation.current_message()
        conversation.show_tools = not conversation.show_tools
        conversation.anchor = index
        conversation.follow = False

    @bindings.add('c-c')
    def cancel(event):
        nonlocal searching, copying, selecting_model, selecting_session, status, pending_delete, opening
        if selecting_session:
            pending_delete = None
            selecting_session = False
            prompt.buffer.reset()
            prompt.text = draft
            status = 'Ready'
        elif selecting_model:
            selecting_model = False
            prompt.buffer.reset()
            prompt.text = draft
        elif inspecting_tools:
            close_tool_inspector(event)
        elif approval is not None and task is not None:
            task.cancel()
        elif opening:
            opening = False
            prompt.buffer.completer = None
            prompt.buffer.reset()
        elif searching or copying:
            searching = copying = False
            prompt.buffer.reset()
            prompt.text = draft
        elif task is not None:
            task.cancel()
        else:
            event.app.exit()

    @bindings.add('c-d')
    def quit_chat(event):
        if task is None and not inspecting_tools:
            event.app.exit()

    root = HSplit(
        [
            Window(content=conversation, wrap_lines=False, always_hide_cursor=True),
            Window(height=1, char='─', style='class:separator'),
            prompt,
            ConditionalContainer(
                HSplit(
                    [
                        Window(
                            height=1,
                            content=FormattedTextControl(
                                lambda: approval_text
                                or ('Saved sessions' if selecting_session else 'Inspector | Esc: close')
                            ),
                            style='class:status',
                        ),
                        approval_view,
                    ]
                ),
                filter=Condition(lambda: bool(approval_text) or inspecting_tools or selecting_session),
            ),
            Window(height=1, content=FormattedTextControl(status_text), style='class:status'),
            Window(height=1, content=FormattedTextControl(usage_text), style='class:status'),
            Window(
                height=1,
                content=FormattedTextControl(
                    'Ctrl+O: attach file/URL | PgUp/Dn: page | Alt+/: search | Alt+N/P: match | Alt+[/]: pan | Alt+C/B: copy | Alt+R: raw | Alt+T: tools | Alt+I: inspect'
                ),
            ),
        ]
    )
    try:
        syntax_style = style_from_pygments_cls(get_style_by_name(argv.syntax_theme))
    except ClassNotFound:
        syntax_style = style_from_pygments_cls(get_style_by_name('default'))
        status = f'Unknown syntax theme: {argv.syntax_theme}; using default'
    app = Application(
        layout=Layout(root, focused_element=prompt),
        key_bindings=bindings,
        full_screen=True,
        mouse_support=True,
        include_default_pygments_style=False,
        clipboard=InMemoryClipboard(),
        style=merge_styles(
            [
                syntax_style,
                Style.from_dict(
                    {
                        'role': 'bold ansigreen',
                        'tool': 'ansicyan',
                        'status': 'reverse',
                        'separator': 'ansigray',
                        'code': 'ansicyan',
                        'heading': 'ansigreen',
                        'link': 'ansiblue',
                        'quote': 'italic ansigray',
                    }
                ),
            ]
        ),
    )
    try:
        with patch_stdout():
            return await app.run_async()
    finally:
        api_client.approve_tool = None
