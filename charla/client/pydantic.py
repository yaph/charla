import asyncio
import os
from collections.abc import Callable

from pydantic_ai import Agent, BinaryContent
from pydantic_ai.exceptions import AgentRunError, UserError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider

from charla.client import Client, ClientError
from charla.tools import build_tools
from pydantic_ai.usage import UsageLimits
from charla.history import decode_history, encode_history, FORMAT_VERSION, legacy_history, limit_history


class PydanticAIClient(Client):
    provider = 'pydantic-ai'

    def __init__(self, model: str, *, provider: str, **kwargs):
        super().__init__(model, **kwargs)
        self.provider = provider
        self.native_history: list[ModelMessage] = []
        self.message_limit = kwargs.get('message_limit')
        if self.think is not None:
            raise ClientError('--think is not supported by the new model backend yet.')
        if system := kwargs.get('system'):
            self.add_message(role='system', text=system)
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

    def add_context(self, *, role: str, text: str):
        if role == 'system':
            self.system = text
        else:
            self.native_history.extend(legacy_history([{'role': role, 'text': text}]))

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
    ) -> str:
        user_prompt = [prompt, attachment] if attachment is not None else prompt
        options = dict(message_history=self.model_history(), instructions=self.system or None)
        if self.tools:
            options['usage_limits'] = UsageLimits(request_limit=10, tool_calls_limit=20)
        try:
            if on_chunk is None or self.tools:
                result = await self.agent.run(user_prompt, **options)
                text, messages = result.output, result.new_messages()
                if on_chunk is not None:
                    on_chunk(text)
            else:
                async with self.agent.run_stream(user_prompt, **options) as result:
                    text = ''
                    async for current in result.stream_text(debounce_by=None):
                        on_chunk(current[len(text):])
                        text = current
                    messages = result.new_messages()
        except (AgentRunError, UserError) as err:
            raise ClientError(str(err)) from err
        return self.record_response(self.transcript_prompt(prompt, attachment_name), text, messages)

    def generate(self, prompt: str, *, attachment: BinaryContent | None = None, attachment_name: str = '') -> str:
        return self.run_sync(self.generate_async(prompt, attachment=attachment, attachment_name=attachment_name))

    def generate_stream(
        self, prompt: str, on_chunk: Callable[[str], None], *,
        attachment: BinaryContent | None = None, attachment_name: str = '',
    ) -> str:
        return self.run_sync(self.generate_async(
            prompt, on_chunk=on_chunk, attachment=attachment, attachment_name=attachment_name,
        ))

    @staticmethod
    def run_sync(coroutine) -> str:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        return loop.run_until_complete(coroutine)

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
