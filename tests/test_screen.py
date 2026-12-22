"""Drive the real prompt_toolkit application without a terminal or network."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.keys import Keys
from prompt_toolkit.output import DummyOutput

from charla.fullscreen import Screen


def make_screen(directory):
    args = SimpleNamespace(
        multiline=False,
        stream=True,
        syntax_theme='default',
        chats_path=str(directory),
        prompt_history=str(directory / 'history'),
    )
    client = SimpleNamespace(provider='ollama', model='example', message_history=[], has_tools=False)
    return Screen(args, client, directory / 'active.json', Mock(), Mock())


def test_keyboard_smoke(tmp_path):
    async def drive():
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            screen = make_screen(tmp_path)
            pipe.send_text('draft\x1bm\x1br\x04')
            await asyncio.wait_for(screen.app.run_async(), timeout=5)
            assert screen.prompt.text == 'draft'
            assert screen.state.multiline
            assert screen.conversation.raw

    asyncio.run(drive())


def test_task_cancel_before_start(tmp_path):
    async def drive():
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            screen = make_screen(tmp_path)
            screen.prompt.text = 'hello'
            screen.accept()
            task = screen.state.task
            screen.cancel_task()
            await asyncio.gather(task, return_exceptions=True)
            assert screen.state.task is None
            assert not screen.messages
            assert screen.state.status == 'Cancelled'

    asyncio.run(drive())


def test_discovery_ignores_late_results(tmp_path):
    async def drive():
        started = asyncio.Event()

        async def late():
            started.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                return 'late results'

        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            screen = make_screen(tmp_path)
            screen.api_client.describe_tools = late
            screen.open_inspector(models=False)
            await asyncio.wait_for(started.wait(), timeout=2)
            task = screen.state.task
            screen.open_inspector(models=True)
            assert screen.state.task is task
            screen.close_inspector()
            await task
            assert screen.state.status == 'Ready'
            assert 'late results' not in screen.approval_view.text
            assert screen.state.available()

    asyncio.run(drive())


@pytest.fixture
def screen(tmp_path):
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        yield make_screen(tmp_path)


def press(screen, *keys):
    handlers = [binding for binding in screen.app.key_bindings.get_bindings_for_keys(keys) if binding.filter()]
    assert len(handlers) == 1
    handlers[0].handler(SimpleNamespace(app=screen.app))


def test_search_navigation_and_selection(screen):
    screen.messages.extend([{'role': 'user', 'text': 'first'}, {'role': 'assistant', 'text': '**needle**'}])
    screen.prompt.text = 'draft'
    press(screen, Keys.Escape, '/')
    screen.prompt.text = 'needle'
    press(screen, Keys.ControlM)
    assert screen.prompt.text == 'draft'
    assert screen.conversation.current_message() == 1
    press(screen, Keys.Escape, Keys.Left)
    assert screen.conversation.top == screen.conversation.rows()[1][1]
    press(screen, Keys.Escape, Keys.Left)
    assert screen.conversation.current_message() == 0
    press(screen, Keys.Escape, Keys.Right)
    assert screen.conversation.current_message() == 1
    press(screen, Keys.Escape, 'r')
    assert screen.conversation.raw
    press(screen, Keys.Escape, 's')
    screen.api_client.select_model = Mock()
    screen.prompt.text = 'updated'
    press(screen, Keys.ControlM)
    screen.api_client.select_model.assert_called_once_with('updated')
    assert screen.prompt.text == 'draft'


def test_tool_decisions_and_shutdown(screen):
    async def drive():
        for key, expected in [('y', True), ('d', False), ('a', True)]:
            answer = asyncio.create_task(screen.approve_tool('read_file', 'file'))
            await asyncio.sleep(0)
            press(screen, Keys.Escape, key)
            assert await answer is expected
            assert screen.state.approval is None
        assert await asyncio.wait_for(screen.approve_tool('read_file', 'file'), timeout=1)
        other = asyncio.create_task(screen.approve_tool('read_file', 'other'))
        await asyncio.sleep(0)
        press(screen, Keys.Escape, 'd')
        assert not await other
        press(screen, Keys.Escape, 'v')
        assert not screen.state.approved_calls
        screen.start_task(screen.approve_tool, 'read_file', 'file')
        await asyncio.sleep(0)
        assert screen.state.approval is not None
        await screen.close()
        assert screen.state.approval is None
        assert not await screen.approve_tool('read_file', 'file')

    asyncio.run(drive())


def test_attachment_and_streaming(screen, tmp_path):
    async def generate(text, *, on_chunk, **kwargs):
        assert text == 'question'
        assert kwargs['attachment'].data == b'example'
        on_chunk('part')
        assert screen.messages[-1]['text'] == 'part'
        screen.api_client.message_history.extend([screen.messages[0], {'role': 'assistant', 'text': 'done'}])
        return 'done'

    async def drive():
        path = tmp_path / 'image.png'
        path.write_bytes(b'example')
        screen.api_client.transcript_prompt = lambda text, name: text + name
        screen.api_client.generate_async = generate
        screen.prompt.text = 'question'
        press(screen, Keys.ControlO)
        press(screen, Keys.ControlC)
        assert not screen.state.location
        assert screen.prompt.text == 'question'
        press(screen, Keys.ControlO)
        screen.prompt.text = str(path)
        press(screen, Keys.ControlM)
        assert screen.state.location == str(path)
        press(screen, Keys.ControlM)
        await screen.state.task
        assert screen.state.location == ''
        assert screen.messages[-1]['text'] == 'done'
        screen.save.assert_called_once_with(screen.chat_file, screen.api_client)

    asyncio.run(drive())


def test_cancel_stream_and_retry(screen):
    async def drive():
        started = asyncio.Event()

        async def generate(_text, *, on_chunk, **_kwargs):
            on_chunk('partial')
            started.set()
            await asyncio.Future()

        screen.api_client.transcript_prompt = lambda text, _name: text
        screen.api_client.generate_async = generate
        screen.prompt.text = 'first'
        press(screen, Keys.ControlM)
        await asyncio.wait_for(started.wait(), timeout=2)
        task = screen.state.task
        press(screen, Keys.ControlC)
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not screen.messages
        assert not screen.conversation.streaming
        screen.api_client.generate_async = AsyncMock(side_effect=ValueError('offline'))
        screen.prompt.text = 'retry'
        press(screen, Keys.ControlM)
        await screen.state.task
        assert 'offline' in screen.state.status
        assert not screen.messages
        screen.save.assert_not_called()

    asyncio.run(drive())


def test_session_browser(screen, tmp_path):
    async def drive():
        other = tmp_path / 'other.json'
        for path in (other, screen.chat_file):
            path.write_text('{"version":2,"model_messages":[],"messages":[]}')
        screen.prompt.text = 'draft'
        press(screen, Keys.Escape, 'j')
        await screen.state.task
        screen.accept_session('delete 2')
        assert screen.state.pending_delete is None
        screen.accept_session('other')
        assert len(screen.state.session_choices) == 1
        screen.accept_session('delete 1')
        screen.accept_session('no')
        assert other.exists()
        screen.accept_session('delete 1')
        screen.accept_session('DELETE')
        await screen.state.task
        assert not other.exists()
        assert screen.chat_file.exists()
        press(screen, Keys.ControlC)
        assert screen.prompt.text == 'draft'

    asyncio.run(drive())


def test_save_failure_keeps_completed_response(screen):
    async def generate(text, **_kwargs):
        screen.api_client.message_history.extend(
            [{'role': 'user', 'text': text}, {'role': 'assistant', 'text': 'done'}]
        )
        return 'done'

    async def drive():
        screen.api_client.transcript_prompt = lambda text, _name: text
        screen.api_client.generate_async = generate
        screen.save.side_effect = PermissionError
        screen.prompt.text = 'question'
        press(screen, Keys.ControlM)
        await screen.state.task
        assert 'Save failed' in screen.state.status
        assert screen.messages == screen.api_client.message_history

    asyncio.run(drive())


def test_model_inspection(screen, monkeypatch):
    async def drive():
        monkeypatch.setattr('charla.fullscreen.discover_models', AsyncMock(return_value=['one', 'two']))
        press(screen, Keys.Escape, 'l')
        await screen.state.task
        assert screen.approval_view.text == 'one\ntwo'
        press(screen, Keys.Escape)
        assert screen.state.available()

    asyncio.run(drive())
