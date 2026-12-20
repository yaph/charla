"""Configured MCP servers with explicit per-call approval."""

import json
from urllib.parse import urlsplit
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.mcp import MCPServerStdio, MCPServerStreamableHTTP


def build_mcp_servers(
    settings: dict, approve: Callable[[str, str], Awaitable[bool]],
) -> list[MCPServerStdio | MCPServerStreamableHTTP]:
    if not isinstance(settings, dict):
        raise ValueError('mcp_servers must be an object')
    servers: list[MCPServerStdio | MCPServerStreamableHTTP] = []

    def approval_handler(server_name: str):
        async def process(ctx: RunContext[Any], call_tool: Callable[..., Awaitable[Any]],
                          name: str, args: dict[str, Any]) -> Any:
            if not await approve(f'{server_name}:{name}', json.dumps(args, ensure_ascii=False)):
                raise ModelRetry('MCP tool access denied by user.')
            return await call_tool(name, args)
        return process

    for name, spec in settings.items():
        if not isinstance(name, str) or not name.isascii() or not name.replace('_', '').isalnum():
            raise ValueError('MCP server names must contain ASCII letters, digits or underscores')
        if not isinstance(spec, dict):
            raise ValueError(f'Invalid MCP server configuration: {name}')
        if ('command' in spec) == ('url' in spec):
            raise ValueError(f'MCP server {name} requires exactly one of command or url')
        allowed = {'command', 'args', 'env'} if 'command' in spec else {'url', 'headers'}
        if set(spec) - allowed:
            raise ValueError(f'Unknown MCP configuration fields for {name}')
        for field in ('env', 'headers'):
            if field in spec and (
                not isinstance(spec[field], dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in spec[field].items())
            ):
                raise ValueError(f'MCP {name}: {field} must map strings to strings')
        if 'command' in spec:
            if not isinstance(spec['command'], str) or not spec['command'].strip():
                raise ValueError(f'MCP {name}: command must be a nonempty string')
            args = spec.get('args', [])
            if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
                raise ValueError(f'MCP {name}: args must be a list of strings')
        else:
            url = spec['url']
            if not isinstance(url, str):
                raise ValueError(f'MCP {name}: url must be a string')
            parsed = urlsplit(url)
            if parsed.scheme not in ('http', 'https') or not parsed.hostname:
                raise ValueError(f'MCP {name}: expected an HTTP(S) URL')
        handler = approval_handler(name)
        if 'command' in spec:
            servers.append(MCPServerStdio(
                spec['command'], args=spec.get('args', []), env=spec.get('env'),
                tool_prefix=name, process_tool_call=handler,
            ))
        else:
            servers.append(MCPServerStreamableHTTP(
                spec['url'], headers=spec.get('headers'),
                tool_prefix=name, process_tool_call=handler,
            ))
    return servers
