import json
from pathlib import Path

import pytest

from charla import config
from charla.cli import main


def test_mutable_settings_are_isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, 'path_settings', tmp_path / 'settings.json')
    first, _ = config.resolve_settings({})
    first['tools'].append('calculate')
    first['mcp_servers']['test'] = {}
    second, _ = config.resolve_settings({})
    assert second['tools'] == []
    assert second['mcp_servers'] == {}
    supplied = {'mcp_servers': {'user': {'command': 'python', 'args': ['script.py']}}}
    config.resolve_settings(supplied)[0]['mcp_servers']['user']['args'].clear()
    assert supplied['mcp_servers']['user']['args'] == ['script.py']


def test_settings_precedence(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    global_file = tmp_path / 'settings.json'
    monkeypatch.setattr(config, 'path_settings', global_file)
    global_file.write_text(json.dumps({'model': 'global', 'stream': True, 'multiline': True}))
    Path('.charla.json').write_text(json.dumps({'model': 'user', 'stream': False, 'tools': ['calculate']}))
    main(['settings'])
    settings = json.loads(capsys.readouterr().out)
    assert settings['model'] == 'user'
    assert settings['stream'] is False
    assert settings['multiline'] is True
    assert settings['provider'] == 'ollama'
    main(['--model', 'cli', '--stream', '--no-multiline', '--no-tools', 'settings', '--save'])
    saved = json.loads(Path('.charla.json').read_text())
    assert saved['model'] == 'cli'
    assert saved['stream'] is True
    assert saved['multiline'] is False
    assert saved['tools'] == []
    assert json.loads(global_file.read_text())['model'] == 'global'


@pytest.mark.parametrize(
    ('key', 'value'),
    [
        ('message_limit', -1),
        ('message_limit', True),
        ('message_limit', '2'),
        ('tools', ['unknown']),
        ('tools', ['read_file']),
        ('tool_root', 'missing'),
        ('mcp_servers', []),
        ('mcp_servers', {'user': {'command': ''}}),
        ('stream', 1),
        ('provider', ' '),
        ('model', None),
    ],
)
def test_bad_settings(tmp_path, monkeypatch, capsys, key, value):
    monkeypatch.chdir(tmp_path)
    Path('.charla.json').write_text(json.dumps({key: value}))
    with pytest.raises(SystemExit):
        main(['settings'])
    error = capsys.readouterr().err
    assert str(tmp_path / '.charla.json') in error
    assert key in error


def test_settings_override(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path('.charla.json').write_text('{"message_limit":-1,"mcp_servers":false}')
    main(['--message-limit', '0', '--no-mcp', 'settings'])
    assert json.loads(capsys.readouterr().out)['message_limit'] == 0
    Path('.charla.json').write_text('{')
    with pytest.raises(SystemExit):
        main(['settings'])
    assert '.charla.json' in capsys.readouterr().err
    main(['settings', '--location'])
    assert capsys.readouterr().out.strip() == str(config.path_settings)
