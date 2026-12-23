import asyncio

import pytest
from pydantic_ai import ModelRetry

from charla.mcp import build_mcp_servers


@pytest.mark.parametrize(
    'settings',
    [
        [],
        {'bad-name': {'command': 'python'}},
        {'local': {}},
        {'local': {'command': 'python', 'url': 'https://example.org/mcp'}},
        {'local': {'command': ''}},
        {'local': {'command': 'python', 'args': 'script.py'}},
        {'remote': {'url': 'file:///tmp/server'}},
        {'remote': {'url': 'https://example.org/mcp', 'headers': {'key': 1}}},
        {'local': {'command': 'python', 'unexpected': True}},
    ],
)
def test_invalid_config(settings):
    async def approve(_name, _args):
        return True

    with pytest.raises((ValueError, TypeError), match=r'MCP|mcp_servers'):
        build_mcp_servers(settings, approve)


@pytest.mark.parametrize('allowed', [True, False])
def test_mcp_approval(allowed):
    calls = []

    async def approve(name, args):
        calls.append(('approval', name, args))
        return allowed

    async def call(name, args):
        calls.append(('execution', name, args))
        return 'result'

    servers = build_mcp_servers(
        {'local': {'command': 'python'}, 'remote': {'url': 'https://example.org/mcp', 'headers': {'X-Test': 'test'}}},
        approve,
    )
    assert servers['remote'].client.transport.headers['X-Test'] == 'test'
    process = servers['local'].process_tool_call
    if allowed:
        assert asyncio.run(process(None, call, 'read', {'path': 'a'})) == 'result'
        assert calls[-1] == ('execution', 'read', {'path': 'a'})
    else:
        with pytest.raises(ModelRetry, match='denied'):
            asyncio.run(process(None, call, 'read', {'path': 'a'}))
        assert len(calls) == 1
    assert calls[0] == ('approval', 'local:read', '{"path": "a"}')
