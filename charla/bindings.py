"""Keyboard shortcuts for the active screen."""

import pyperclip
from prompt_toolkit.completion import PathCompleter
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings

from charla.render import code_blocks
from charla.state import LABELS, Mode


def build_bindings(screen):
    prompt = screen.prompt
    state = screen.state
    conversation = screen.conversation
    messages = screen.messages
    bindings = KeyBindings()

    def has_prompt_suggestion():
        buffer = prompt.buffer
        return (
            state.available()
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

    @bindings.add(
        'c-y', filter=Condition(lambda: state.approval is None and state.mode is not Mode.INSPECT), eager=True
    )
    def paste(_event):
        try:
            text = pyperclip.paste()
        except pyperclip.PyperclipException, OSError:
            text = screen.app.clipboard.get_data().text
        if text:
            prompt.buffer.insert_text(text.replace('\r\n', '\n').replace('\r', '\n'))
            state.status = 'Pasted from clipboard'
        else:
            state.status = 'Clipboard is empty'

    @bindings.add(
        'enter',
        filter=Condition(lambda: state.approval is None and (not state.multiline or state.mode in LABELS)),
        eager=True,
    )
    @bindings.add('escape', 'enter', filter=Condition(lambda: state.approval is None))
    def send(_event):
        screen.accept()

    @bindings.add('escape', 'j')
    def browse_sessions(_event):
        screen.browse_sessions()

    @bindings.add('escape', 's')
    def select_model(_event):
        if state.task is None and state.available():
            state.begin(Mode.MODEL, prompt)

    @bindings.add('escape', 'l')
    def show_models(_event):
        if state.task is None and state.available() and (state.discovery_task is None or state.discovery_task.done()):
            state.mode = Mode.INSPECT
            state.status = 'Discovering models'
            screen.approval_view.buffer.set_document(Document('Discovering models…'), bypass_readonly=True)
            screen.app.layout.focus(screen.approval_view)
            state.discovery_task = screen.app.create_background_task(screen.list_models())

    @bindings.add('escape', 'm')
    def toggle_multiline(_event):
        state.multiline = not state.multiline

    @bindings.add('c-o')
    def open_file(_event):
        if state.task is not None:
            return
        if state.mode is Mode.ATTACH:
            state.restore(prompt)
        elif state.available():
            state.begin(Mode.ATTACH, prompt)
            prompt.buffer.completer = PathCompleter(expanduser=True)

    @bindings.add('pageup', filter=Condition(lambda: state.approval is None and state.mode is not Mode.INSPECT))
    def up(_event):
        conversation.scroll(-max(1, conversation.height - 1))

    @bindings.add('pagedown', filter=Condition(lambda: state.approval is None and state.mode is not Mode.INSPECT))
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
        if state.available():
            state.begin(Mode.SEARCH, prompt)

    @bindings.add('escape', 'n')
    def next_match(_event):
        state.status = 'Match found' if conversation.search() else 'No match'

    @bindings.add('escape', 'p')
    def previous_match(_event):
        state.status = 'Match found' if conversation.search(-1) else 'No match'

    @bindings.add('escape', '[')
    def pan_left(_event):
        conversation.pan(-8)

    @bindings.add('escape', ']')
    def pan_right(_event):
        conversation.pan(8)

    @bindings.add('escape', 'c')
    def copy_message(_event):
        index = conversation.current_message()
        if index is not None:
            screen.copy_text(messages[index]['text'])

    @bindings.add('escape', 'b')
    def copy_block(_event):
        index = conversation.current_message()
        blocks = code_blocks(messages[index]['text']) if index is not None else []
        if not blocks:
            state.status = 'No fenced code blocks in current message'
        elif state.available():
            state.begin(Mode.COPY, prompt)
            state.status = f'Enter code block number (1-{len(blocks)})'

    @bindings.add('escape', 'f')
    def toggle_follow(_event):
        state.follow_new = not conversation.follow
        conversation.follow = state.follow_new
        conversation.anchor = None

    @bindings.add('escape', 'y', filter=Condition(lambda: state.approval is not None), eager=True)
    def allow_tool(_event):
        if state.approval is not None and not state.approval.done():
            state.approval.set_result(True)

    @bindings.add('escape', 'a', filter=Condition(lambda: state.approval is not None), eager=True)
    def remember_tool(_event):
        if state.approval is not None and not state.approval.done() and state.approval_call is not None:
            state.approved_calls.add(state.approval_call)
            state.approval.set_result(True)

    @bindings.add('escape', 'v', filter=Condition(lambda: state.approval is None), eager=True)
    def revoke_approvals(_event):
        state.approved_calls.clear()
        state.status = 'Remembered tool approvals cleared'

    @bindings.add('escape', 'd', filter=Condition(lambda: state.approval is not None), eager=True)
    def deny_tool(_event):
        if state.approval is not None and not state.approval.done():
            state.approval.set_result(False)

    @bindings.add('escape', 'i')
    def show_tool_inspector(_event):
        if state.task is None and (state.discovery_task is None or state.discovery_task.done()) and state.available():
            state.mode = Mode.INSPECT
            state.status = 'Discovering tools'
            screen.approval_view.buffer.set_document(Document('Discovering tools…'), bypass_readonly=True)
            screen.app.layout.focus(screen.approval_view)
            state.discovery_task = screen.app.create_background_task(screen.inspect_tools())

    @bindings.add('escape', filter=Condition(lambda: state.mode is Mode.INSPECT), eager=True)
    def close_tool_inspector(_event):
        state.mode = Mode.CHAT
        if state.discovery_task is not None:
            state.discovery_task.cancel()
        screen.app.layout.focus(prompt)
        state.status = 'Ready'

    @bindings.add('escape', 't')
    def toggle_tools(_event):
        index = conversation.current_message()
        conversation.show_tools = not conversation.show_tools
        conversation.anchor = index
        conversation.follow = False

    @bindings.add('c-c')
    def cancel(event):
        if state.mode is Mode.INSPECT:
            close_tool_inspector(event)
        elif state.approval is not None and state.task is not None:
            state.task.cancel()
        elif state.mode is not Mode.CHAT:
            if state.discovery_task is not None:
                state.discovery_task.cancel()
            state.restore(prompt)
            state.status = 'Ready'
        elif state.task is not None:
            state.task.cancel()
        else:
            event.app.exit()

    @bindings.add('c-d')
    def quit_chat(event):
        if state.task is None and state.mode is not Mode.INSPECT:
            event.app.exit()

    return bindings
