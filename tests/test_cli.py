import json
from contextlib import suppress
from pathlib import Path

import pytest

from charla.cli import main
from charla.tools import TOOL_NAMES


def test_cli_help(capsys):
    with suppress(SystemExit):
        main(['-h'])
    output = capsys.readouterr().out
    assert 'language model' in output


def test_cli_tool_choices(monkeypatch):
    received = []
    monkeypatch.setattr('charla.chat.run', lambda argv: received.extend(argv.tools))
    main(['--tool-root', '.', '--tools', *TOOL_NAMES])
    assert received == list(TOOL_NAMES)


def test_settings_validates_mcp_without_starting_servers(monkeypatch, capsys):
    monkeypatch.setattr('charla.mcp.build_mcp_servers', lambda *_: pytest.fail('unexpected server creation'))
    Path('.charla.json').write_text('{"mcp_servers":{"local":{"command":"test"}}}')
    main(['settings'])
    assert json.loads(capsys.readouterr().out)['mcp_servers']['local']['command'] == 'test'


def test_export_reads_transcript_but_resume_checks_native_messages(capsys):
    data = {'version': 2, 'model': 'test', 'messages': [{'role': 'user', 'text': 'hello'}], 'model_messages': [{}]}
    Path('chat.json').write_text(json.dumps(data))
    main(['convert', 'chat.json'])
    assert 'hello' in capsys.readouterr().out
    with pytest.raises(SystemExit, match='Invalid native model messages'):
        main(['-c', 'chat.json'])
