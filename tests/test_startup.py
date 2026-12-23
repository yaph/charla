"""Check startup in fresh interpreters, independent of pytest's own imports."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROBE = """
import sys
sys.path.insert(0, sys.argv[1])
from charla.cli import main

args = sys.argv[2:]
if args[0] == '-m':
    from charla import chat
    async def idle(_argv, client, *_args):
        assert client.model == 'test'
    chat.run_fullscreen = idle

try:
    main(args)
except SystemExit as exc:
    if exc.code != 0:
        raise

blocked = {'pydantic_ai', 'openai', 'anthropic', 'google.genai', 'fastmcp', 'charla.mcp'}
if args[0] != '-m':
    blocked.update({'charla.chat', 'charla.fullscreen', 'prompt_toolkit', 'pygments', 'httpx'})
loaded = blocked.intersection(sys.modules)
assert not loaded, sorted(loaded)
"""


@pytest.mark.parametrize(
    'args',
    [
        ('--help',),
        ('--version',),
        ('settings',),
        ('settings', '--location'),
        ('convert', 'chat.json'),
        ('-m', 'test', '--no-mcp'),
    ],
)
def test_command_imports(tmp_path, args):
    # Even a configured MCP server should not load the transport on these paths.
    (tmp_path / '.charla.json').write_text('{"mcp_servers":{"local":{"command":"unused"}}}')
    (tmp_path / 'chat.json').write_text('{"version":2,"messages":[],"model_messages":[]}')
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, '-I', '-c', PROBE, str(root), *args],
        cwd=tmp_path,
        env={**os.environ, 'HOME': str(tmp_path), 'XDG_CONFIG_HOME': str(tmp_path)},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
