import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart, ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.test import TestModel

from charla.client import ClientError
from charla.client.pydantic import PydanticAIClient


@pytest.mark.usefixtures("reply_model")
def test_pydantic_chat():
    client = PydanticAIClient('example', provider='openai', system='Be concise.', message_limit=2)
    assert asyncio.run(client.generate_async('hello')) == 'reply'
    assert asyncio.run(client.generate_async('again')) == 'reply'
    assert client.system == 'Be concise.'
    assert len(client.native_history) == 4
    assert len(client.message_history) == 5
    assert len(client.model_history()) == 2
    assert client.provider == 'openai'


@pytest.mark.usefixtures("reply_model")
def test_native_history_round_trip():
    client = PydanticAIClient('example', provider='openai', system='Be concise.', message_limit=2)
    asyncio.run(client.generate_async('hello'))
    restored = PydanticAIClient('example', provider='openai', message_limit=2)
    restored.restore(client.serialize())
    assert restored.serialize() == client.serialize()
    assert restored.system == 'Be concise.'
    asyncio.run(restored.generate_async('again'))
    assert len(restored.native_history) == 4


def test_stream_history(monkeypatch):
    monkeypatch.setattr('pydantic_ai.Agent', lambda _, **_kwargs: Agent(TestModel(custom_output_text='hello world')))
    client = PydanticAIClient('example', provider='openai', message_limit=2)
    chunks = []
    assert asyncio.run(client.generate_async('hello', on_chunk=chunks.append)) == 'hello world'
    assert ''.join(chunks) == 'hello world'
    assert len(client.native_history) == 2
    response = client.native_history[-1]
    assert isinstance(response, ModelResponse)
    assert any(isinstance(part, TextPart) and part.content == 'hello world' for part in response.parts)
    assert client.message_history[-1]['text'] == 'hello world'
    asyncio.run(client.generate_async('again'))
    assert len(client.native_history) == 4


def test_tool_execution(monkeypatch):
    async def model(messages, _info):
        if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            yield 're'
            yield 'ply'
        else:
            yield {0: DeltaToolCall(name='calculate', json_args='{"expression": "2+2"}')}

    monkeypatch.setattr(
        'pydantic_ai.Agent',
        lambda _, **kwargs: Agent(FunctionModel(stream_function=model), **kwargs),
    )
    client = PydanticAIClient('example', provider='openai', tools=['calculate'])
    chunks = []
    assert asyncio.run(client.generate_async('calculate', on_chunk=chunks.append)) == 'reply'
    assert ''.join(chunks) == 'reply'
    assert any(
        isinstance(part, ToolReturnPart) and part.content == 4.0
        for message in client.native_history
        for part in message.parts
    )
    assert len(chunks) > 1
    assert client.message_history[-1]['tool_activity']


def test_tool_discovery(monkeypatch):
    async def list_tools():
        return [SimpleNamespace(name='example_tool', description='Example description')]

    async def unavailable():
        raise OSError

    monkeypatch.setattr('pydantic_ai.Agent', lambda _, **_kwargs: Agent(TestModel()))
    client = PydanticAIClient('example', provider='openai', tools=['calculate'])
    monkeypatch.setattr(
        client,
        'mcp_servers',
        {'local': SimpleNamespace(list_tools=list_tools), 'offline': SimpleNamespace(list_tools=unavailable)},
    )
    description = asyncio.run(client.describe_tools())
    assert 'calculate' in description
    assert 'example_tool: Example description' in description
    assert 'offline: discovery failed (OSError)' in description
    assert not client.native_history


@pytest.mark.parametrize('error', [httpx.ConnectError('offline'), httpx.ReadTimeout('timeout')])
def test_failed_request_preserves_history(monkeypatch, error):
    def model(_messages, _info):
        raise error

    monkeypatch.setattr('pydantic_ai.Agent', lambda _, **kwargs: Agent(FunctionModel(model), **kwargs))
    client = PydanticAIClient('example', provider='openai')
    before = client.serialize()
    with pytest.raises(ClientError, match=r'Model (connection failed|request timed out)'):
        asyncio.run(client.generate_async('hello'))
    assert client.serialize() == before


def test_cancelled_request_preserves_history(monkeypatch):
    async def model(_messages, _info):
        raise asyncio.CancelledError

    monkeypatch.setattr('pydantic_ai.Agent', lambda _, **kwargs: Agent(FunctionModel(model), **kwargs))
    client = PydanticAIClient('example', provider='openai')
    before = client.serialize()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(client.generate_async('hello'))
    assert client.serialize() == before


@pytest.mark.parametrize(('provider', 'variable'), [('ollama', 'OLLAMA_BASE_URL'), ('openai', 'OPENAI_BASE_URL')])
def test_switch_model_preserves_session(monkeypatch, provider, variable):
    monkeypatch.setenv('OPENAI_API_KEY', 'example')
    monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr('charla.config.DEFAULT_' + variable, 'https://example.org/custom/v1/')
    client = PydanticAIClient(
        'first', provider=provider, tools=['calculate'], mcp_servers={'local': {'command': 'example'}}
    )
    agent = client.agent
    assert isinstance(agent.model, OpenAIChatModel)
    assert agent.model.model_name == 'first'
    assert str(agent.model.base_url).rstrip('/') == 'https://example.org/custom/v1'
    client.record_response('question', 'answer', [ModelResponse(parts=[TextPart('answer')])])
    before = client.serialize()
    tools = client.tools.copy()
    servers = client.mcp_servers.copy()

    monkeypatch.setenv(variable, 'https://example.org/other/v1')
    client.select_model('second')
    assert client.agent is agent
    assert isinstance(agent.model, OpenAIChatModel)
    assert agent.model.model_name == 'second'
    assert str(agent.model.base_url).rstrip('/') == 'https://example.org/other/v1'
    assert client.serialize() == {**before, 'model': 'second'}
    assert client.tools == tools
    assert client.mcp_servers == servers


@pytest.mark.parametrize(
    ('status', 'body', 'expected'),
    [
        (400, 'credit balance is too low', 'Credit'),
        (402, 'payment required', 'billing'),
        (429, 'insufficient_quota', 'billing'),
        (429, 'rate_limit_exceeded', 'Wait'),
        (429, 'daily usage limit', 'reset'),
        (429, 'unknown', 'Rate or usage'),
        (401, 'invalid', 'Authentication'),
        (403, 'forbidden', 'permissions'),
        (404, 'unknown', 'not found'),
        (503, 'unavailable', 'later'),
    ],
)
def test_provider_failure(monkeypatch, status, body, expected):
    def model(_messages, _info):
        raise ModelHTTPError(status, 'example', {'error': body, 'token': 'private-value'})

    monkeypatch.setattr('pydantic_ai.Agent', lambda _, **kwargs: Agent(FunctionModel(model), **kwargs))
    client = PydanticAIClient('example', provider='openai')
    with pytest.raises(ClientError, match=expected) as exc:
        asyncio.run(client.generate_async('hello'))
    assert 'private-value' not in str(exc.value)
    assert not client.message_history


def test_failed_switch(monkeypatch):
    monkeypatch.setattr('pydantic_ai.Agent', lambda _, **_kwargs: Agent(TestModel()))
    client = PydanticAIClient('example', provider='openai')
    old = client.agent.model
    with pytest.raises(ClientError):
        client.select_model(' ')
    assert client.agent.model is old
    assert client.model == 'example'


@pytest.mark.parametrize('provider', ['openai', 'anthropic', 'google'])
def test_missing_credentials(provider):
    with pytest.raises(ClientError, match='API key'):
        PydanticAIClient('example', provider=provider)


@pytest.mark.parametrize('limit', ['MAX_MODEL_REQUESTS', 'MAX_TOOL_CALLS'])
def test_tool_limits(monkeypatch, limit):
    async def model(_messages, _info):
        yield {0: DeltaToolCall(name='calculate', json_args='{"expression":"2+2"}')}

    monkeypatch.setattr('charla.client.pydantic.' + limit, 1)
    client = PydanticAIClient('example', provider='ollama', tools=['calculate'])
    client.agent.model = FunctionModel(stream_function=model)
    with pytest.raises(ClientError, match='request or tool limit'):
        asyncio.run(client.generate_async('calculate'))
    assert not client.native_history


def test_socks_proxy_initialization(monkeypatch):
    for key in (
        'NO_PROXY',
        'no_proxy',
        'ALL_PROXY',
        'all_proxy',
        'HTTP_PROXY',
        'http_proxy',
        'HTTPS_PROXY',
        'https_proxy',
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('ALL_PROXY', 'socks5://127.0.0.1:1080')
    client = PydanticAIClient('example', provider='ollama')
    assert isinstance(client.agent.model, OpenAIChatModel)


def test_cancel_during_sdk_import_and_switch_model(monkeypatch):
    async def drive():
        client = PydanticAIClient('first', provider='ollama')
        loop = asyncio.get_running_loop()
        loading = loop.create_future()
        start = Mock(return_value=loading)
        with monkeypatch.context() as patch:
            patch.setattr(loop, 'run_in_executor', start)
            client.warm_up()
            request = asyncio.create_task(client.generate_async('first prompt'))
            await asyncio.sleep(0)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
            assert not loading.cancelled()
            assert not client.message_history
            client.select_model('second')
            loading.set_result(None)
            start.assert_called_once()
        models = []

        def create(model, **kwargs):
            models.append(model.model_name)
            return Agent(TestModel(custom_output_text='ok'), **kwargs)

        monkeypatch.setattr('pydantic_ai.Agent', create)
        assert await client.generate_async('retry') == 'ok'
        assert await client.generate_async('again') == 'ok'
        assert models == ['second']
        await client.stop_warmup()

    asyncio.run(drive())
