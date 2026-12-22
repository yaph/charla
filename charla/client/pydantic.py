import asyncio
import os
from time import monotonic
from typing import TYPE_CHECKING, Any

from pydantic_ai import Agent, BinaryContent, RunContext
from pydantic_ai.messages import (
    AgentStreamEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserContent,
)
from pydantic_ai.models import infer_model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.usage import RunUsage, UsageLimits

from charla import config
from charla.client import ClientError, provider_error
from charla.history import FORMAT_VERSION, decode_history, encode_history, limit_history
from charla.mcp import build_mcp_servers
from charla.tools import build_tools, tool_preview

if TYPE_CHECKING:
    from collections.abc import AsyncIterable, Callable

    from charla.tools import ToolApproval

TOOL_DISCOVERY_TIMEOUT = 30
MAX_MODEL_REQUESTS = 10
MAX_TOOL_CALLS = 20


class PydanticAIClient:
    def __init__(self, model: str, *, provider: str, **kwargs):
        self.model = model
        self.system = kwargs.get('system') or ''
        self.message_history: list[dict] = []
        self.provider = provider
        self.native_history: list[ModelMessage] = []
        self.message_limit = kwargs.get('message_limit')
        if self.system:
            self.message_history.append({'role': 'system', 'text': self.system})
        self.approve_tool: ToolApproval | None = None

        async def approve(name: str, argument: str) -> bool:
            return self.approve_tool is not None and await self.approve_tool(name, argument)

        try:
            self.tools = build_tools(kwargs.get('tools'), kwargs.get('tool_root'), approve)
            self.mcp_servers = build_mcp_servers(kwargs.get('mcp_servers', {}), approve)
            self.mcp_names = list(kwargs.get('mcp_servers', {}))
            self.has_tools = bool(self.tools or self.mcp_servers)
        except (ValueError, TypeError, OSError) as err:
            raise ClientError(str(err)) from err
        try:
            self.agent = Agent(self._build_model(model), tools=self.tools, toolsets=self.mcp_servers)
        except Exception as err:
            raise provider_error(err) from err

    def _build_model(self, model: str) -> OpenAIChatModel | str:
        if (
            not isinstance(model, str)
            or not model.strip()
            or not isinstance(self.provider, str)
            or not self.provider.strip()
        ):
            message = 'Specify a valid provider and model name.'
            raise ValueError(message)
        if self.provider == config.OLLAMA:
            provider = OllamaProvider(base_url=config.provider_base_url(self.provider))
            return OpenAIChatModel(model, provider=provider)
        if self.provider == config.OPENAI:
            # An explicit URL without credentials makes OpenAIProvider invent a placeholder key.
            # Leave credential handling to the SDK in that case.
            if 'OPENAI_API_KEY' not in os.environ:
                return f'openai-chat:{model}'
            return OpenAIChatModel(model, provider=OpenAIProvider(base_url=config.provider_base_url(self.provider)))
        name = config.PROVIDER_ALIASES.get(self.provider, self.provider)
        return f'{name}:{model}'

    def select_model(self, model: str) -> None:
        try:
            self.agent.model = infer_model(self._build_model(model))
        except Exception as err:
            raise provider_error(err) from err
        self.model = model

    async def describe_tools(self) -> str:
        lines = ['Built-in tools:']
        lines.extend(f'  {tool.__name__}: {tool.__doc__ or ""}' for tool in self.tools)
        if not self.tools:
            lines.append('  None enabled')
        lines.append('MCP servers:')
        if not self.mcp_servers:
            lines.append('  None configured')
        for name, server in zip(self.mcp_names, self.mcp_servers, strict=True):
            try:
                async with asyncio.timeout(TOOL_DISCOVERY_TIMEOUT):
                    tools = await server.list_tools()
            except Exception as err:  # noqa: BLE001 - report individual discovery failures
                lines.append(f'  {name}: discovery failed ({type(err).__name__})')
                continue
            lines.append(f'  {name}: connected ({len(tools)} tools)')
            lines.extend(f'    {tool.name}: {tool.description or ""}' for tool in tools)
        return '\n'.join(lines)

    def model_history(self) -> list[ModelMessage]:
        return limit_history(self.native_history, self.message_limit)

    def restore(self, data: dict) -> None:
        self.native_history = decode_history(data)
        self.message_history = list(data['messages'])
        self.system = next(
            (message['text'] for message in reversed(self.message_history) if message['role'] == 'system'),
            '',
        )

    def serialize(self) -> dict:
        return {
            'version': FORMAT_VERSION,
            'model': self.model,
            'provider': self.provider,
            'messages': self.message_history,
            'model_messages': encode_history(self.native_history),
        }

    async def generate_async(
        self,
        prompt: str,
        *,
        on_chunk: Callable[[str], None] | None = None,
        attachment: BinaryContent | None = None,
        attachment_name: str = '',
        on_tool: Callable[[str, str], None] | None = None,
    ) -> str:
        user_prompt: str | list[UserContent] = [prompt, attachment] if attachment is not None else prompt
        history = self.model_history()
        instructions = self.system or None
        limits = (
            UsageLimits(request_limit=MAX_MODEL_REQUESTS, tool_calls_limit=MAX_TOOL_CALLS) if self.has_tools else None
        )
        activity: list[str] = []
        started = monotonic()

        async def handle_events(
            _ctx: RunContext[Any],
            events: AsyncIterable[AgentStreamEvent],
        ) -> None:
            async for event in events:
                if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                    if on_chunk is not None:
                        on_chunk(event.part.content)
                    continue
                if isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
                    if on_chunk is not None:
                        on_chunk(event.delta.content_delta)
                    continue
                if isinstance(event, FunctionToolCallEvent):
                    kind, detail = 'call', f'{event.part.tool_name}({event.part.args_as_json_str()})'
                elif isinstance(event, FunctionToolResultEvent):
                    kind, detail = 'result', f'{event.part.tool_name}: {event.part.content}'
                else:
                    continue
                preview = tool_preview(detail)
                activity.append(f'Tool {kind}: {preview}')
                if on_tool is not None:
                    on_tool(kind, preview)

        try:
            if on_chunk is None or self.has_tools:
                run_result = await self.agent.run(
                    user_prompt,
                    message_history=history,
                    instructions=instructions,
                    usage_limits=limits,
                    event_stream_handler=handle_events if self.has_tools else None,
                )
                text, messages = run_result.output, run_result.new_messages()
                usage: RunUsage = run_result.usage
                if callable(usage) and not hasattr(usage, 'input_tokens'):
                    usage = usage()
            else:
                async with self.agent.run_stream(
                    user_prompt,
                    message_history=history,
                    instructions=instructions,
                    usage_limits=limits,
                    event_stream_handler=handle_events if self.has_tools else None,
                ) as stream_result:
                    text = ''
                    async for current in stream_result.stream_text(debounce_by=None):
                        on_chunk(current[len(text) :])
                        text = current
                    messages = stream_result.new_messages()
                    usage = stream_result.usage
                    if callable(usage) and not hasattr(usage, 'input_tokens'):
                        usage = usage()
        except Exception as err:
            raise provider_error(err) from err
        output = self.record_response(self.transcript_prompt(prompt, attachment_name), text, messages)
        self.message_history[-1]['usage'] = {
            'input_tokens': usage.input_tokens,
            'output_tokens': usage.output_tokens,
            'seconds': round(monotonic() - started, 2),
        }
        if activity:
            self.message_history[-1]['tool_activity'] = activity
        return output

    @staticmethod
    def transcript_prompt(prompt: str, attachment_name: str) -> str:
        return f'{prompt}\n\n[Attachment: {attachment_name}]' if attachment_name else prompt

    def record_response(self, prompt: str, output: str, messages: list[ModelMessage]) -> str:
        text = output.strip()
        self.native_history.extend(messages)
        self.message_history.extend(
            [
                {'role': 'user', 'text': prompt},
                {'role': 'assistant', 'text': text},
            ]
        )
        return text
