import asyncio
from importlib import import_module
from time import monotonic
from typing import TYPE_CHECKING, Any

from charla import config
from charla.client import ClientError, provider_error
from charla.transcript import FORMAT_VERSION

if TYPE_CHECKING:
    from collections.abc import AsyncIterable, Callable

    from pydantic_ai import Agent, BinaryContent, RunContext
    from pydantic_ai.messages import AgentStreamEvent, ModelMessage, UserContent
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.usage import RunUsage

    from charla.tools import ToolApproval

TOOL_DISCOVERY_TIMEOUT = 30
MAX_MODEL_REQUESTS = 10
MAX_TOOL_CALLS = 20


class PydanticAIClient:
    def __init__(self, model: str, *, provider: str, **kwargs):
        if not all(isinstance(value, str) and value.strip() for value in (model, provider)):
            message = 'Specify a valid provider and model name.'
            raise ClientError(message)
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
            self.tools = []
            if names := kwargs.get('tools'):
                from charla.tools import build_tools  # noqa: PLC0415 - optional tools

                self.tools = build_tools(names, kwargs.get('tool_root'), approve)
            self.mcp_servers = {}
            if servers := kwargs.get('mcp_servers'):
                from charla.mcp import build_mcp_servers  # noqa: PLC0415 - optional MCP runtime

                self.mcp_servers = build_mcp_servers(servers, approve)
            self.has_tools = bool(self.tools or self.mcp_servers)
        except (ValueError, TypeError, OSError) as err:
            raise ClientError(str(err)) from err
        # Hosted providers validate credentials here. MCP needs the agent context
        # before the terminal opens. Local chat can wait for the first prompt.
        self._warmup: asyncio.Future | None = None
        self._agent: Agent | None = None
        if provider != config.OLLAMA or self.mcp_servers:
            self._agent = self._create_agent()

    def warm_up(self) -> asyncio.Future | None:
        """Load the local SDK while the user types, without sending a request."""
        if self._agent is None and self._warmup is None:
            self._warmup = asyncio.get_running_loop().run_in_executor(None, import_module, 'charla.client.openai')
        return self._warmup

    async def stop_warmup(self) -> None:
        if self._warmup is not None:
            self._warmup.cancel()
            await asyncio.gather(self._warmup, return_exceptions=True)
            self._warmup = None

    @property
    def agent(self) -> Agent:
        if self._agent is None:
            self._agent = self._create_agent()
        return self._agent

    def _create_agent(self) -> Agent:
        from pydantic_ai import Agent  # noqa: PLC0415 - load the SDK on demand

        try:
            return Agent(
                self._build_model(self.model),
                tools=self.tools,
                toolsets=[server.prefixed(name) for name, server in self.mcp_servers.items()],
            )
        except Exception as err:
            raise provider_error(err) from err

    def _build_model(self, model: str) -> OpenAIChatModel | str:
        if self.provider not in (config.OPENAI, config.OLLAMA):
            return f'{self.provider}:{model}'
        from charla.client.openai import build_model  # noqa: PLC0415 - only OpenAI-compatible providers

        return build_model(self.provider, model)

    def select_model(self, model: str) -> None:
        if not isinstance(model, str) or not model.strip():
            message = 'Specify a valid model name.'
            raise ClientError(message)
        if self._agent is not None:
            from pydantic_ai.models import infer_model  # noqa: PLC0415

            try:
                self._agent.model = infer_model(self._build_model(model))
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
        for name, server in self.mcp_servers.items():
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
        from charla.history import limit_history  # noqa: PLC0415

        return limit_history(self.native_history, self.message_limit)

    def restore(self, data: dict) -> None:
        """Restore native history after read_chat has validated the transcript."""
        from charla.history import decode_messages  # noqa: PLC0415

        self.native_history = decode_messages(data['model_messages'])
        self.message_history = list(data['messages'])
        self.system = next(
            (message['text'] for message in reversed(self.message_history) if message['role'] == 'system'),
            '',
        )

    def serialize(self) -> dict:
        from charla.history import encode_history  # noqa: PLC0415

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
        if warmup := self.warm_up():
            # A cancelled prompt must not cancel the shared import for the next turn.
            await asyncio.shield(warmup)
            self._warmup = None
        agent = self.agent

        from pydantic_ai.messages import (  # noqa: PLC0415 - the agent SDK is now loaded
            FunctionToolCallEvent,
            FunctionToolResultEvent,
            PartDeltaEvent,
            PartStartEvent,
            TextPart,
            TextPartDelta,
        )
        from pydantic_ai.usage import UsageLimits  # noqa: PLC0415

        from charla.tools import tool_preview  # noqa: PLC0415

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
                run_result = await agent.run(
                    user_prompt,
                    message_history=history,
                    instructions=instructions,
                    usage_limits=limits,
                    event_stream_handler=handle_events if self.has_tools else None,
                )
                text, messages = run_result.output, run_result.new_messages()
                usage: RunUsage = run_result.usage
            else:
                async with agent.run_stream(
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
