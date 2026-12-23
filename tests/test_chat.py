from argparse import Namespace

import pytest

from charla import chat, config
from charla.cli import main


def test_get_content_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        chat.get_content(str(tmp_path / 'missing'))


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


def test_mcp_startup_fallback(monkeypatch, capsys):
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


@pytest.mark.parametrize('args', [['convert'], ['--continue-chat']])
@pytest.mark.parametrize('contents', [None, '{', '{"version": 2, "model_messages":[]}'])
def test_chat_read_errors(tmp_path, args, contents):
    path = tmp_path / 'chat.json'
    if contents:
        path.write_text(contents)
    with pytest.raises(SystemExit, match='chat file'):
        main([*args, str(path)])


def test_save_and_convert(tmp_path, capsys, monkeypatch):
    path = tmp_path / 'chat.json'
    data = {'version': 2, 'model_messages': [], 'messages': [{'role': 'user', 'text': 'hello'}]}
    client = Namespace(serialize=lambda: data)
    chat.save(path, client)
    main(['convert', str(path)])
    assert 'hello' in capsys.readouterr().out
    data['messages'].append({'role': 'assistant', 'text': 'new'})

    def fail(_source, _target):
        raise PermissionError

    monkeypatch.setattr(type(path), 'replace', fail)
    with pytest.raises(PermissionError):
        chat.save(path, client)
    assert 'new' not in path.read_text()
    assert client.serialize()['messages'][-1]['text'] == 'new'
    assert list(tmp_path.iterdir()) == [path]


def test_empty_chat_exits_silently(monkeypatch, capsys, tmp_path):
    async def empty(*_args):
        pass

    monkeypatch.setattr(chat, 'run_fullscreen', empty)
    main(['-m', 'test'])
    assert not list((tmp_path / 'chats').glob('*.json'))
    assert capsys.readouterr().out == ''


@pytest.mark.parametrize('name', ['saved chat.json', 'saved\nchat.json'])
def test_switch_only_reports_final_chat(monkeypatch, capsys, tmp_path, name):
    target = tmp_path / name
    target.write_text('{"version":2,"model":"test","messages":[],"model_messages":[]}')

    async def switch(_argv, client, path, _read, save):
        if path != target:
            save(path, client)
            return target
        return None

    monkeypatch.setattr(chat, 'run_fullscreen', switch)
    main(['-m', 'test'])
    expected = str(target) if name.isprintable() else repr(str(target))
    assert capsys.readouterr().out == f'Chat saved to {expected}\n'


@pytest.mark.parametrize('retry', [False, True])
def test_last_save_controls_exit_message(monkeypatch, capsys, tmp_path, retry):
    path = tmp_path / 'existing.json'
    path.write_text('{"version":2,"model":"test","messages":[],"model_messages":[]}')

    def fail(_path, _client):
        raise PermissionError

    async def session(_argv, client, file, _read, save):
        with monkeypatch.context() as patch:
            patch.setattr(chat, 'save', fail)
            with pytest.raises(PermissionError):
                save(file, client)
        if retry:
            save(file, client)

    monkeypatch.setattr(chat, 'run_fullscreen', session)
    main(['-c', path.name])
    output = capsys.readouterr()
    if retry:
        assert output.out == f'Chat saved to {path}\n'
        assert output.err == ''
    else:
        assert output.out == ''
        assert output.err == f'Latest changes were not saved to {path}\n'
