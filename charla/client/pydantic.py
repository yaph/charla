import asyncio
import os
from collections.abc import Callable

from pydantic_ai import Agent, BinaryContent
from pydantic_ai.exceptions import AgentRunError, UserError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider

from charla.client import Client, ClientError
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
            if provider == 'ollama':
                self.agent = Agent(OpenAIChatModel(
                    model,
                    provider=OllamaProvider(
                        base_url=os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1'),
                    ),
                ))
            else:
                self.agent = Agent(f'{provider}:{model}')
        except (UserError, ValueError, ImportError) as err:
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

    def generate(self, prompt: str, *, attachment: BinaryContent | None = None, attachment_name: str = '') -> str:
        try:
            result = self.agent.run_sync(
                [prompt, attachment] if attachment is not None else prompt,
                message_history=self.model_history(),
                instructions=self.system or None,
            )
        except (AgentRunError, UserError) as err:
            raise ClientError(str(err)) from err

        return self.record_response(self.transcript_prompt(prompt, attachment_name), result.output, result.new_messages())

    def generate_stream(
        self, prompt: str, on_chunk: Callable[[str], None], *,
        attachment: BinaryContent | None = None, attachment_name: str = '',
    ) -> str:
        """Stream text and commit history only after successful completion."""
        async def run() -> tuple[str, list[ModelMessage]]:
            async with self.agent.run_stream(
                prompt,
                message_history=self.model_history(),
                instructions=self.system or None,
            ) as result:
                previous = ''
                async for text in result.stream_text(debounce_by=None):
                    on_chunk(text[len(previous):])
                    previous = text
                return previous, result.new_messages()

        try:
            # Reuse the event loop used by Pydantic AI's synchronous client.
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        try:
            text, messages = loop.run_until_complete(run())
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
