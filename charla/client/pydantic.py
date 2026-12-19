from pydantic_ai import Agent
from pydantic_ai.exceptions import AgentRunError, UserError
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from charla.client import Client, ClientError


class PydanticAIClient(Client):
    provider = 'pydantic-ai'

    def __init__(self, model: str, *, provider: str, **kwargs):
        super().__init__(model, **kwargs)
        self.provider = provider
        if self.think is not None:
            raise ClientError('--think is not supported by the new model backend yet.')
        if system := kwargs.get('system'):
            self.add_message(role='system', text=system)
        try:
            self.agent = Agent(f'{provider}:{model}')
        except (UserError, ValueError, ImportError) as err:
            raise ClientError(str(err)) from err

    def add_context(self, *, role: str, text: str):
        if role == 'system':
            self.system = text
        else:
            self.context.append({'role': role, 'content': text})

    def model_history(self) -> list[ModelMessage]:
        """Convert the bounded text transcript to Pydantic AI messages."""
        history: list[ModelMessage] = []
        for message in self.context:
            if message['role'] == 'user':
                history.append(ModelRequest(parts=[UserPromptPart(message['content'])]))
            elif message['role'] == 'assistant':
                history.append(ModelResponse(parts=[TextPart(message['content'])]))
        return history

    def generate(self, prompt: str) -> str:
        try:
            result = self.agent.run_sync(
                prompt,
                message_history=self.model_history(),
                instructions=self.system or None,
            )
        except (AgentRunError, UserError) as err:
            raise ClientError(str(err)) from err

        text = result.output.strip()
        self.add_message(role='user', text=prompt)
        self.add_message(role='assistant', text=text)
        return text
