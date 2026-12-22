from argparse import Namespace

import pytest

from charla import chat, config
from charla.cli import main


def test_get_content_error(tmp_path):
    assert chat.get_content(str(tmp_path / 'missing')) == ''


def test_get_content_file(tmp_path):
    path = tmp_path / 'example.txt'
    path.write_text('hello')
    assert chat.get_content(str(path)) == 'hello'


@pytest.mark.parametrize(('answer', 'enabled'), [('y', True), ('YES', True), ('', False), ('no', False), (None, False)])
def test_local_mcp_consent(monkeypatch, capsys, answer, enabled):
    def respond(_prompt):
        if answer is None:
            raise EOFError
        return answer

    monkeypatch.setattr('builtins.input', respond)
    servers = {
        'one': {'command': 'python', 'args': ['server.py'], 'env': {'KEY': 'secret'}},
        'two': {'url': 'https://user:secret@example.org/mcp?token=secret'},
    }
    argv = Namespace(mcp_servers=servers, local_mcp=True)
    assert chat.session_servers(argv) == (servers if enabled else {})
    output = capsys.readouterr().out
    assert '.charla.json' in output
    assert 'server.py' in output
    assert 'example.org' in output
    assert 'secret' not in output


def test_mcp_startup_fallback(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, 'path_settings', tmp_path / 'settings.json')
    config.path_settings.write_text('{"mcp_servers":{"one":{"command":"example"}}}')
    calls = []

    class BrokenAgent:
        async def __aenter__(self):
            raise OSError

        async def __aexit__(self, *_args):
            pass

    def client(_model, *, mcp_servers, **_kwargs):
        calls.append(list(mcp_servers))
        return Namespace(agent=BrokenAgent())

    async def fullscreen(*_args):
        calls.append('chat')

    monkeypatch.setattr(chat, 'PydanticAIClient', client)
    monkeypatch.setattr(chat, 'run_fullscreen', fullscreen)
    monkeypatch.setattr('builtins.input', lambda _: pytest.fail('unexpected consent prompt'))
    args = ['-m', 'test', '--chats-path', '.', '--prompt-history', 'history']
    main(args)
    assert calls == [['one'], [], 'chat']
    assert 'Continuing without MCP' in capsys.readouterr().err
    calls.clear()
    main([*args, '--no-mcp'])
    assert calls == [[], 'chat']
