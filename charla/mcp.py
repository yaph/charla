"""Configured MCP servers with explicit per-call approval."""

import json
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
