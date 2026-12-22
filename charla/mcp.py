"""Configured MCP servers with explicit per-call approval."""

import json
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.mcp import MCPServerStdio, MCPServerStreamableHTTP

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from charla.tools import ToolApproval


def validate_mcp_servers(settings: dict) -> None:
    if not isinstance(settings, dict):
        message = 'mcp_servers must be an object'
        raise TypeError(message)
    for name, spec in settings.items():
        if not isinstance(name, str) or not name.isascii() or not name.replace('_', '').isalnum():
            message = 'MCP server names must contain ASCII letters, digits or underscores'
            raise ValueError(message)
        if not isinstance(spec, dict):
            message = f'Invalid MCP server configuration: {name}'
            raise TypeError(message)
        if ('command' in spec) == ('url' in spec):
            message = f'MCP server {name} requires exactly one of command or url'
            raise ValueError(message)
        allowed = {'command', 'args', 'env'} if 'command' in spec else {'url', 'headers'}
        if set(spec) - allowed:
            message = f'Unknown MCP configuration fields for {name}'
            raise ValueError(message)
        for field in ('env', 'headers'):
            if field in spec and (
                not isinstance(spec[field], dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in spec[field].items())
            ):
                message = f'MCP {name}: {field} must map strings to strings'
                raise ValueError(message)
        if 'command' in spec:
            if not isinstance(spec['command'], str) or not spec['command'].strip():
                message = f'MCP {name}: command must be a nonempty string'
                raise ValueError(message)
            args = spec.get('args', [])
            if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
                message = f'MCP {name}: args must be a list of strings'
                raise ValueError(message)
        else:
            url = spec['url']
            if not isinstance(url, str):
                message = f'MCP {name}: url must be a string'
                raise ValueError(message)
            parsed = urlsplit(url)
            if parsed.scheme not in ('http', 'https') or not parsed.hostname:
                message = f'MCP {name}: expected an HTTP(S) URL'
                raise ValueError(message)


def build_mcp_servers(
    settings: dict,
    approve: ToolApproval,
) -> list[MCPServerStdio | MCPServerStreamableHTTP]:
    validate_mcp_servers(settings)
    servers: list[MCPServerStdio | MCPServerStreamableHTTP] = []

    def approval_handler(server_name: str):
        async def process(
            _ctx: RunContext[Any], call_tool: Callable[..., Awaitable[Any]], name: str, args: dict[str, Any]
        ) -> Any:
            if not await approve(f'{server_name}:{name}', json.dumps(args, ensure_ascii=False)):
                message = 'MCP tool access denied by user.'
                raise ModelRetry(message)
            return await call_tool(name, args)

        return process

    for name, spec in settings.items():
        handler = approval_handler(name)
        if 'command' in spec:
            servers.append(
                MCPServerStdio(
                    spec['command'],
                    args=spec.get('args', []),
                    env=spec.get('env'),
                    tool_prefix=name,
                    process_tool_call=handler,
                )
            )
        else:
            servers.append(
                MCPServerStreamableHTTP(
                    spec['url'],
                    headers=spec.get('headers'),
                    tool_prefix=name,
                    process_tool_call=handler,
                )
            )
    return servers
