import os
from collections.abc import AsyncIterable, Callable
from typing import Any

from pydantic_ai import Agent, BinaryContent, RunContext
from pydantic_ai.exceptions import AgentRunError, UserError
from pydantic_ai.messages import (
    AgentStreamEvent, FunctionToolCallEvent, FunctionToolResultEvent,
    ModelMessage, UserContent,
)
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider

from charla.client import ClientError
from charla.tools import build_tools
from pydantic_ai.usage import UsageLimits
from charla.history import decode_history, encode_history, FORMAT_VERSION, limit_history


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
        try:
            self.tools = build_tools(kwargs.get('tools'), kwargs.get('tool_root'))
            if provider == 'ollama':
                self.agent = Agent(OpenAIChatModel(
                    model,
                    provider=OllamaProvider(
                        base_url=os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1'),
                    ),
                ), tools=self.tools)
            else:
                self.agent = Agent(f'{provider}:{model}', tools=self.tools)
        except (UserError, ValueError, ImportError, OSError) as err:
            raise ClientError(str(err)) from err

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
        self, prompt: str, *, on_chunk: Callable[[str], None] | None = None,
        attachment: BinaryContent | None = None, attachment_name: str = '',
        on_tool: Callable[[str, str], None] | None = None,
    ) -> str:
        user_prompt: str | list[UserContent] = [prompt, attachment] if attachment is not None else prompt
        history = self.model_history()
        instructions = self.system or None
        limits = UsageLimits(request_limit=10, tool_calls_limit=20) if self.tools else None
        async def handle_events(
            ctx: RunContext[Any], events: AsyncIterable[AgentStreamEvent],
        ) -> None:
            async for event in events:
                if on_tool is None:
                    continue
                if isinstance(event, FunctionToolCallEvent):
                    on_tool('call', f'{event.part.tool_name}({event.part.args_as_json_str()})')
                elif isinstance(event, FunctionToolResultEvent):
                    on_tool('result', f'{event.result.tool_name}: {event.result.content}')

        try:
            if on_chunk is None:
                run_result = await self.agent.run(
                    user_prompt, message_history=history, instructions=instructions, usage_limits=limits,
                    event_stream_handler=handle_events if on_tool is not None else None,
                )
                text, messages = run_result.output, run_result.new_messages()
            else:
                async with self.agent.run_stream(
                    user_prompt, message_history=history, instructions=instructions, usage_limits=limits,
                    event_stream_handler=handle_events if on_tool is not None else None,
                ) as stream_result:
                    text = ''
                    async for current in stream_result.stream_text(debounce_by=None):
                        on_chunk(current[len(text):])
                        text = current
                    messages = stream_result.new_messages()
        except (AgentRunError, UserError) as err:
            raise ClientError(str(err)) from err
        return self.record_response(self.transcript_prompt(prompt, attachment_name), text, messages)

    @staticmethod
    def transcript_prompt(prompt: str, attachment_name: str) -> str:
        return f'{prompt}\n\n[Attachment: {attachment_name}]' if attachment_name else prompt

    def record_response(self, prompt: str, output: str, messages: list[ModelMessage]) -> str:
        text = output.strip()
        self.native_history.extend(messages)
        self.message_history.extend([
            {'role': 'user', 'text': prompt},
            {'role': 'assistant', 'text': text},
        ])
        return text
