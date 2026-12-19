from charla.client.pydantic import PydanticAIClient


class OllamaClient(PydanticAIClient):
    provider = 'ollama'

    def __init__(self, model: str, **kwargs):
        super().__init__(model, provider=self.provider, **kwargs)
