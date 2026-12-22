import json
from pathlib import Path

from charla import config
from charla.cli import main


def test_settings():
    model = 'dummy'
    settings = config.settings({'model': model})
    assert settings['model'] == model
    assert isinstance(settings['multiline'], bool)


def test_settings_do_not_mutate_defaults():
    original = config.default_settings.copy()
    assert config.settings({'fullscreen': False, 'think': True}) == original
    assert config.default_settings == original


def test_mutable_settings_are_isolated():
    first = config.settings({})
    first['tools'].append('calculate')
    first['mcp_servers']['test'] = {}
    second = config.settings({})
    assert second['tools'] == []
    assert second['mcp_servers'] == {}
    supplied = {'mcp_servers': {'local': {'args': ['script.py']}}}
    config.settings(supplied)['mcp_servers']['local']['args'].clear()
    assert supplied['mcp_servers']['local']['args'] == ['script.py']


def test_settings_precedence(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    user = tmp_path / 'user.json'
    monkeypatch.setattr(config, 'path_settings', user)
    user.write_text(json.dumps({'model': 'user', 'stream': True, 'multiline': True}))
    Path('.charla.json').write_text(json.dumps({'model': 'local', 'stream': False}))
    main(['settings'])
    settings = json.loads(capsys.readouterr().out)
    assert settings['model'] == 'local'
    assert settings['stream'] is False
    assert settings['multiline'] is True
    assert settings['provider'] == 'ollama'
    main(['--model', 'cli', '--stream', 'settings', '--save'])
    saved = json.loads(Path('.charla.json').read_text())
    assert saved['model'] == 'cli'
    assert saved['stream'] is True
    assert json.loads(user.read_text())['model'] == 'user'
