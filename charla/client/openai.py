"""OpenAI-compatible models. Loading this module does not construct a client."""

import os

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider

from charla import config


def build_model(provider: str, model: str) -> OpenAIChatModel | str:
    if provider == config.OLLAMA:
        return OpenAIChatModel(model, provider=OllamaProvider(base_url=config.provider_base_url(provider)))
    # Let the SDK report missing credentials instead of inventing a placeholder.
    if 'OPENAI_API_KEY' not in os.environ:
        return f'openai-chat:{model}'
    return OpenAIChatModel(model, provider=OpenAIProvider(base_url=config.provider_base_url(provider)))
