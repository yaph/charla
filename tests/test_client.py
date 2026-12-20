import pytest

from charla.client import Client
from charla.client.ollama import OllamaClient


def test_client_init_error():
    """Ensure Client class cannot be instantiated directly."""

    with pytest.raises(TypeError):
        Client(model='phi3')


def test_client_ollama_init():
    client = OllamaClient(model='phi3')
    assert hasattr(client, 'context')


def test_pydantic_chat(monkeypatch):
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel

    from charla.client.pydantic import PydanticAIClient

    monkeypatch.setattr('charla.client.pydantic.Agent', lambda _: Agent(TestModel(custom_output_text='reply')))
    client = PydanticAIClient('example', provider='openai', system='Be concise.', message_limit=2)
    assert client.generate('hello') == 'reply'
    assert client.generate('again') == 'reply'
    assert client.system == 'Be concise.'
    assert len(client.native_history) == 4
    assert len(client.message_history) == 5
    assert len(client.model_history()) == 2
    assert client.provider == 'openai'


def test_native_history_round_trip(monkeypatch):
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel

    from charla.client.pydantic import PydanticAIClient

    monkeypatch.setattr('charla.client.pydantic.Agent', lambda _: Agent(TestModel(custom_output_text='reply')))
    client = PydanticAIClient('example', provider='openai', system='Be concise.', message_limit=2)
    client.generate('hello')
    restored = PydanticAIClient('example', provider='openai', message_limit=2)
    restored.restore(client.serialize())
    assert restored.serialize() == client.serialize()
    assert restored.system == 'Be concise.'
    restored.generate('again')
    assert len(restored.native_history) == 4


def test_stream_history(monkeypatch):
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel
    from pydantic_ai.messages import ModelResponse, TextPart

    from charla.client.pydantic import PydanticAIClient

    monkeypatch.setattr('charla.client.pydantic.Agent', lambda _: Agent(TestModel(custom_output_text='hello world')))
    client = PydanticAIClient('example', provider='openai', message_limit=2)
    chunks = []
    assert client.generate_stream('hello', chunks.append) == 'hello world'
    assert ''.join(chunks) == 'hello world'
    assert len(client.native_history) == 2
    response = client.native_history[-1]
    assert isinstance(response, ModelResponse)
    assert any(isinstance(part, TextPart) and part.content == 'hello world' for part in response.parts)
    assert client.message_history[-1]['text'] == 'hello world'
    client.generate('again')
    assert len(client.native_history) == 4
