import asyncio

import httpx
import pytest

from charla import config
from charla.client import ClientError
from charla.models import discover_models


@pytest.mark.parametrize(
    ('provider', 'variable', 'default'),
    [
        ('ollama', 'OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1'),
        ('openai', 'OPENAI_BASE_URL', 'https://api.openai.com/v1'),
    ],
)
def test_provider_endpoints(monkeypatch, provider, variable, default):
    monkeypatch.delenv(variable, raising=False)
    assert config.provider_base_url(provider) == default
    monkeypatch.setenv(variable, 'https://example.org/custom/v1/')
    monkeypatch.setenv('OPENAI_API_KEY', 'example')

    def respond(request):
        assert str(request.url) == 'https://example.org/custom/v1/models'
        assert request.headers.get('Authorization') == ('Bearer example' if provider == 'openai' else None)
        return httpx.Response(200, json={'data': [{'id': 'b'}, {'id': 'a'}, {'id': 'a'}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    assert asyncio.run(discover_models(provider)) == ['a', 'b']


def test_unsupported_discovery():
    with pytest.raises(ValueError, match='specify a model manually'):
        asyncio.run(discover_models('anthropic'))


def test_discovery_requires_key():
    with pytest.raises(ClientError, match='OPENAI_API_KEY'):
        asyncio.run(discover_models('openai'))


@pytest.mark.parametrize('response', [httpx.Response(200, json={'data': [{}]}), httpx.Response(403)])
def test_discovery_failure(monkeypatch, response):
    monkeypatch.setattr(
        httpx.AsyncHTTPTransport, 'handle_async_request', httpx.MockTransport(lambda _: response).handle_async_request
    )
    with pytest.raises(ClientError):
        asyncio.run(discover_models('ollama'))
