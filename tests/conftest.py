"""Keep tests independent of the caller's settings, credentials and model services."""

import os

import httpx
import pytest
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from charla import config


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, 'path_settings', tmp_path / 'settings.json')
    monkeypatch.setitem(config.default_settings, 'chats_path', str(tmp_path / 'chats'))
    monkeypatch.setitem(config.default_settings, 'prompt_history', str(tmp_path / 'history'))
    for key in list(os.environ):
        if key.startswith(('OPENAI_', 'ANTHROPIC_', 'GOOGLE_', 'GEMINI_', 'OLLAMA_')):
            monkeypatch.delenv(key)
    monkeypatch.setenv('NO_PROXY', '*')
    monkeypatch.setenv('no_proxy', '*')

    def unexpected_request(_transport, request):
        pytest.fail(f'Unexpected HTTP request to {request.url.host}')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', unexpected_request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', unexpected_request)


@pytest.fixture
def reply_model(monkeypatch):
    monkeypatch.setattr(
        'charla.client.pydantic.Agent', lambda _, **kwargs: Agent(TestModel(custom_output_text='reply'), **kwargs)
    )
