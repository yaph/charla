from contextlib import suppress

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
