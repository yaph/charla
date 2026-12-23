"""Asynchronous full-screen terminal chat."""

import asyncio
from pathlib import Path

import pyperclip
from prompt_toolkit import Application
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.clipboard import ClipboardData, InMemoryClipboard
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory
from prompt_toolkit.layout import ConditionalContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style, merge_styles, style_from_pygments_cls
from prompt_toolkit.widgets import TextArea
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound

from charla.attachments import load_attachment
from charla.bindings import build_bindings
from charla.conversation import Conversation
from charla.models import discover_models
from charla.render import code_blocks
from charla.sessions import filter_sessions, scan_sessions
from charla.state import Mode, SessionState

MAX_REDRAWS_PER_SECOND = 60


def format_usage(usage: dict) -> str:
    """Format the last completed run, independently of transient status."""
    input_tokens = usage.get('input_tokens')
    output_tokens = usage.get('output_tokens')
    elapsed = usage.get('seconds')
    duration = f'{elapsed:.2f}s' if elapsed is not None else '—'
    return f'Last run: {input_tokens if input_tokens is not None else "—"} in / {output_tokens if output_tokens is not None else "—"} out tokens | {duration} elapsed'


class Screen:
    """One full-screen chat session and its prompt, inspector and viewport."""

    def __init__(self, argv, api_client, chat_file, get_content, save):
        self.argv = argv
        self.api_client = api_client
        self.chat_file = chat_file
        self.get_content = get_content
        self.save = save
        self.messages = [dict(message) for message in self.api_client.message_history]
        self.conversation = Conversation(self.messages)
        self.conversation.follow = True
        self.state = SessionState(multiline=self.argv.multiline)
        self.approval_view = TextArea(
            read_only=True, scrollbar=True, wrap_lines=True, height=Dimension(min=1, preferred=8)
        )

        self.prompt = TextArea(
            multiline=True,
            height=Dimension(min=1, max=6, preferred=3),
            history=FileHistory(self.argv.prompt_history),
            auto_suggest=AutoSuggestFromHistory(),
            prompt=self.state.label,
            wrap_lines=True,
        )
        self.app = self.build_application()

    def build_application(self):
        root = HSplit(
            [
                Window(content=self.conversation, wrap_lines=False, always_hide_cursor=True),
                Window(height=1, char='─', style='class:separator'),
                self.prompt,
                ConditionalContainer(
                    HSplit(
                        [
                            Window(
                                height=1,
                                content=FormattedTextControl(
                                    lambda: self.state.approval_text
                                    or (
                                        'Saved sessions'
                                        if self.state.mode is Mode.SESSIONS
                                        else 'Inspector | Esc: close'
                                    )
                                ),
                                style='class:status',
                            ),
                            self.approval_view,
                        ]
                    ),
                    filter=Condition(
                        lambda: bool(self.state.approval_text)
                        or self.state.mode is Mode.INSPECT
                        or self.state.mode is Mode.SESSIONS
                    ),
                ),
                Window(height=1, content=FormattedTextControl(self.status_text), style='class:status'),
                Window(height=1, content=FormattedTextControl(self.usage_text), style='class:status'),
                Window(
                    height=1,
                    content=FormattedTextControl(
                        'Ctrl+O: attach file/URL | PgUp/Dn: page | Alt+/: search | Alt+N/P: match | Alt+[/]: pan | Alt+C/B: copy | Alt+R: raw | Alt+T: tools | Alt+I: inspect'
                    ),
                ),
            ]
        )
        try:
            syntax_style = style_from_pygments_cls(get_style_by_name(self.argv.syntax_theme))
        except ClassNotFound:
            syntax_style = style_from_pygments_cls(get_style_by_name('default'))
            self.state.status = f'Unknown syntax theme: {self.argv.syntax_theme}; using default'
        return Application(
            layout=Layout(root, focused_element=self.prompt),
            key_bindings=build_bindings(self),
            full_screen=True,
            min_redraw_interval=1 / MAX_REDRAWS_PER_SECOND,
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

    def start_task(self, operation, *args, **kwargs):
        """Own one operation at a time, including cancellation before the first await."""
        if self.state.closed or self.state.task is not None:
            return
        task = self.app.create_background_task(operation(*args, **kwargs))
        self.state.task = task
        task.add_done_callback(self.task_finished)

    def task_finished(self, task):
        if self.state.task is task:
            self.state.task = None
            if not self.state.closed:
                self.app.invalidate()

    def cancel_task(self):
        if self.state.task is not None:
            self.state.task.cancel()
            self.state.status = 'Cancelled'

    async def close(self):
        self.state.closed = True
        if self.state.approval is not None:
            self.state.approval.cancel()
        task = self.state.task
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.state.task = None
        self.state.approved_calls.clear()

    async def approve_tool(self, name: str, argument: str) -> bool:
        async with self.state.approval_lock:
            if self.state.closed:
                return False
            if (name, argument) in self.state.approved_calls:
                return True
            self.state.approval_call = (name, argument)
            # Escape non-printable characters instead of allowing terminal controls.
            detail = f'{name}({argument})'
            detail = ''.join(char if char.isprintable() else ascii(char)[1:-1] for char in detail)
            self.state.approval = asyncio.get_running_loop().create_future()
            self.state.approval_text = 'Alt+Y once | Alt+A remember exact call | Alt+D deny | arrows/PgUp/PgDn scroll'
            self.approval_view.buffer.set_document(Document(detail, cursor_position=0), bypass_readonly=True)
            self.app.layout.focus(self.approval_view)
            self.app.invalidate()
            try:
                return await self.state.approval
            finally:
                self.state.approval = None
                self.state.approval_call = None
                self.state.approval_text = ''
                if not self.state.closed:
                    self.app.layout.focus(self.prompt)
                    self.app.invalidate()

    def usage_text(self):
        usage = next((message['usage'] for message in reversed(self.messages) if 'usage' in message), None)
        if usage is None:
            return 'Tokens: —'
        return format_usage(usage)

    def status_text(self):
        attachment = f' | Attachment: {self.state.location}' if self.state.location else ''
        return f'{self.api_client.provider}:{self.api_client.model} | {self.state.status or "Ready"}{attachment} | Follow: {"on" if self.conversation.follow else "off"} | {"Raw" if self.conversation.raw else "Markdown"}'

    async def submit(self, text, source):
        owner = asyncio.current_task()
        initial_length = len(self.messages)
        self.conversation.tool_activity.clear()
        try:
            attachment = None
            name = ''
            if source:
                attachment = await asyncio.to_thread(load_attachment, source)
                if attachment is not None:
                    name = Path(source).name
                else:
                    content = await asyncio.to_thread(self.get_content, source)
                    text = text.strip() + '\n\n' + content
            self.messages.append({'role': 'user', 'text': self.api_client.transcript_prompt(text, name)})
            response = {'role': 'assistant', 'text': ''}
            self.messages.append(response)
            self.conversation.streaming = self.argv.stream
            self.conversation.anchor = len(self.messages) - 1
            self.conversation.follow = self.state.follow_new
            self.state.status = (
                'Generating (tools enabled; Ctrl+C to cancel)'
                if self.api_client.has_tools
                else 'Generating (Ctrl+C to cancel)'
            )
            self.app.invalidate()

            def chunk(value):
                if self.state.closed or self.state.task is not owner or owner.cancelling():
                    return
                response['text'] += value
                self.app.invalidate()

            def tool_event(kind, preview):
                if self.state.closed or self.state.task is not owner or owner.cancelling():
                    return
                self.conversation.tool_activity.append(f'Tool {kind}: {preview}')
                self.state.status = 'Running tool' if kind == 'call' else 'Waiting for model'
                self.app.invalidate()

            response['text'] = await self.api_client.generate_async(
                text,
                on_chunk=chunk if self.argv.stream else None,
                attachment=attachment,
                attachment_name=name,
                on_tool=tool_event if self.api_client.has_tools else None,
            )
            if self.state.closed:
                return
            response.update(self.api_client.message_history[-1])
            self.state.location = ''
            self.state.status = 'Ready'
            self.save(self.chat_file, self.api_client)
        except asyncio.CancelledError:
            del self.messages[initial_length:]
            self.conversation.anchor = None
            self.state.status = 'Cancelled'
            raise
        except Exception as err:  # noqa: BLE001 - keep the interactive session alive
            # A failed save must not discard a completed model response.
            if len(self.api_client.message_history) <= initial_length:
                del self.messages[initial_length:]
                self.conversation.anchor = None
                self.state.status = f'Error: {err}'
            else:
                self.state.status = 'Save failed. Reply retained in memory. Check file access before exiting.'
        finally:
            self.conversation.streaming = False
            self.conversation.tool_activity.clear()

    def copy_text(self, text):
        self.app.clipboard.set_data(ClipboardData(text))
        try:
            pyperclip.copy(text)
        except pyperclip.PyperclipException, OSError:
            self.state.status = 'System clipboard unavailable; copied internally (Ctrl+Y)'
        else:
            self.state.status = 'Copied to system clipboard'

    def accept(self):
        text = self.prompt.text
        if self.state.mode is Mode.INSPECT or self.state.approval is not None:
            return
        if self.state.mode is Mode.SESSIONS:
            self.accept_session(text)
            return
        if self.state.mode is Mode.MODEL:
            self.accept_model(text)
            return
        if self.state.mode is Mode.SEARCH or self.state.mode is Mode.COPY:
            if self.state.mode is Mode.SEARCH:
                self.conversation.query = text.strip()
                self.state.status = 'Match found' if self.conversation.search(include_current=True) else 'No match'
            else:
                index = self.conversation.current_message()
                blocks = code_blocks(self.messages[index]['text']) if index is not None else []
                try:
                    number = int(text)
                    if not 1 <= number <= len(blocks):
                        raise ValueError  # noqa: TRY301
                    self.copy_text(blocks[number - 1])
                except ValueError:
                    self.state.status = 'Invalid code block number'
            self.state.restore(self.prompt)
            return
        if self.state.task is not None or self.state.mode is Mode.INSPECT:
            return
        if not text.strip():
            return
        self.prompt.buffer.append_to_history()
        self.prompt.buffer.reset()
        if self.state.mode is Mode.ATTACH:
            self.state.location = text.strip()
            self.state.restore(self.prompt)
            return
        self.state.status = 'Preparing prompt'
        self.start_task(self.submit, text, self.state.location)

    def accept_session(self, text):
        if self.state.task is not None:
            return
        self.prompt.buffer.reset()
        text = text.strip()
        pending = self.state.pending_delete
        self.state.pending_delete = None
        if pending:
            if text == 'DELETE':
                self.start_task(self.session_action, pending, delete=True)
            else:
                self.state.status = 'Deletion cancelled'
            return
        delete = text.startswith('delete ')
        number = text.removeprefix('delete ').strip()
        if not delete and not number.isdecimal():
            self.show_sessions(text)
            return
        if (
            not number.isdecimal()
            or len(number) > len(str(len(self.state.session_choices)))
            or not 1 <= int(number) <= len(self.state.session_choices)
        ):
            self.state.status = 'Invalid session number'
            return
        entry = self.state.session_choices[int(number) - 1]
        if delete:
            if entry.active:
                self.state.status = 'Cannot delete the active session'
            else:
                self.state.pending_delete = entry
                self.state.status = f'Type DELETE to confirm removal of {entry.path.name}'
        else:
            self.start_task(self.session_action, entry)

    async def session_action(self, entry=None, *, delete=False):
        try:
            if entry is None:
                entries = await asyncio.to_thread(scan_sessions, Path(self.argv.chats_path), self.chat_file)
                if self.state.closed or self.state.mode is not Mode.SESSIONS:
                    return
                self.state.sessions = entries
            else:
                await asyncio.to_thread(entry.check, delete=delete)
                if self.state.closed or self.state.mode is not Mode.SESSIONS:
                    return
                if not delete:
                    self.app.exit(result=entry.path)
                    return
                self.state.sessions.remove(entry)
            self.show_sessions()
        except (OSError, ValueError, TypeError) as err:
            self.state.status = f'Session unavailable: {err}'

    def accept_model(self, text):
        try:
            if text.strip():
                self.api_client.select_model(text.strip())
                self.state.status = 'Model selected'
        except Exception as err:  # noqa: BLE001 - keep session alive
            self.state.status = f'Model selection failed: {err}'
        self.state.restore(self.prompt)

    def browse_sessions(self):
        if self.state.task is None and self.state.available():
            self.state.begin(Mode.SESSIONS, self.prompt)
            self.state.status = 'Loading sessions'
            self.approval_view.buffer.set_document(Document('Loading sessions…'), bypass_readonly=True)
            self.start_task(self.session_action)

    def show_sessions(self, query=''):
        self.state.session_choices = filter_sessions(self.state.sessions, query)
        detail = '\n'.join(f'{i}: {entry.label}' for i, entry in enumerate(self.state.session_choices, 1))
        self.approval_view.buffer.set_document(Document(detail or 'No sessions found'), bypass_readonly=True)
        self.state.status = 'Enter session number, search text, or delete NUMBER; Ctrl+C cancels'

    def open_inspector(self, *, models: bool):
        if self.state.task is not None or not self.state.available():
            return
        self.state.mode = Mode.INSPECT
        self.state.status = 'Discovering models' if models else 'Discovering tools'
        self.approval_view.buffer.set_document(Document(self.state.status + '…'), bypass_readonly=True)
        self.app.layout.focus(self.approval_view)
        self.start_task(self.inspect, models=models)

    def close_inspector(self):
        self.cancel_task()
        self.state.mode = Mode.CHAT
        self.app.layout.focus(self.prompt)
        self.state.status = 'Ready'

    async def inspect(self, *, models):
        try:
            if models:
                names = await discover_models(self.api_client.provider)
                detail = '\n'.join(names) or 'No models found'
                status = 'Models | Esc: close; Alt+S: select after closing'
            else:
                detail = await self.api_client.describe_tools()
                status = 'Tool inspector | Esc: close'
        except Exception as err:  # noqa: BLE001 - keep the terminal usable on discovery errors
            if not self.state.closed and self.state.mode is Mode.INSPECT:
                self.state.mode = Mode.CHAT
                self.app.layout.focus(self.prompt)
                kind = 'Model' if models else 'Tool'
                self.state.status = f'{kind} discovery failed: {err}'
            return
        if not self.state.closed and self.state.mode is Mode.INSPECT:
            self.approval_view.buffer.set_document(Document(detail, cursor_position=0), bypass_readonly=True)
            self.state.status = status


async def run_fullscreen(argv, api_client, chat_file, get_content, save):
    screen = Screen(argv, api_client, chat_file, get_content, save)
    api_client.approve_tool = screen.approve_tool

    def warm_up(buffer):
        if screen.state.mode is Mode.CHAT and buffer.text:
            buffer.on_text_changed -= warm_up
            api_client.warm_up()

    screen.prompt.buffer.on_text_changed += warm_up
    try:
        with patch_stdout():
            return await screen.app.run_async()
    finally:
        await api_client.stop_warmup()
        api_client.approve_tool = None
        await screen.close()
