"""Drive the real prompt_toolkit application without a terminal or network."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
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
