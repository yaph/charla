"""Configured MCP servers with explicit per-call approval."""

import json
from typing import TYPE_CHECKING, Any

from fastmcp.client.transports import StdioTransport, StreamableHttpTransport
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.mcp import MCPToolset

from charla.tool_config import validate_mcp_servers

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from charla.tools import ToolApproval


def build_mcp_servers(
    settings: dict,
    approve: ToolApproval,
) -> dict[str, MCPToolset]:
    validate_mcp_servers(settings)
    servers: dict[str, MCPToolset] = {}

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
        transport: StdioTransport | StreamableHttpTransport
        if 'command' in spec:
            transport = StdioTransport(
                spec['command'], args=spec.get('args', []), env=spec.get('env'), keep_alive=False
            )
        else:
            transport = StreamableHttpTransport(spec['url'], headers=spec.get('headers'))
        servers[name] = MCPToolset(transport, process_tool_call=approval_handler(name))
    return servers
