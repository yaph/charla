import asyncio
from contextlib import contextmanager

import httpx
import pytest
from pydantic_ai import Agent, BinaryContent
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models.test import TestModel

from charla.attachments import get_content, load_attachment
from charla.client.pydantic import PydanticAIClient
from charla.history import decode_history


def test_load_attachment(tmp_path):
    path = tmp_path / 'image.PNG'
    path.write_bytes(b'example')
    attachment = load_attachment(str(path))
    assert attachment == BinaryContent(data=b'example', media_type='image/png')
    assert load_attachment('https://example.com/image.png') is None
    assert load_attachment('notes.txt') is None


def test_attachment_limits(tmp_path, monkeypatch):
    monkeypatch.setattr('charla.attachments.MAX_ATTACHMENT_BYTES', 3)
    path = tmp_path / 'file.pdf'
    path.touch()
    with pytest.raises(ValueError, match='empty'):
        load_attachment(str(path))
    path.write_bytes(b'1234')
    with pytest.raises(ValueError, match='size limit'):
        load_attachment(str(path))


@pytest.mark.parametrize('stream', [False, True])
def test_attachment_history(monkeypatch, stream):
    monkeypatch.setattr(
        'charla.client.pydantic.Agent', lambda _, **_kwargs: Agent(TestModel(custom_output_text='reply'))
    )
    client = PydanticAIClient('example', provider='openai')
    attachment = BinaryContent(data=b'example', media_type='image/png')
    kwargs = {'attachment': attachment, 'attachment_name': 'image.png'}
    if stream:
        assert asyncio.run(client.generate_async('Describe', on_chunk=lambda _: None, **kwargs)) == 'reply'
    else:
        assert asyncio.run(client.generate_async('Describe', **kwargs)) == 'reply'
    history = decode_history(client.serialize())
    request = history[0]
    assert isinstance(request, ModelRequest)
    part = next(part for part in request.parts if isinstance(part, UserPromptPart))
    assert not isinstance(part.content, str)
    assert attachment in part.content
    assert client.message_history[0]['text'] == 'Describe\n\n[Attachment: image.png]'


@pytest.mark.parametrize(('payload', 'error'), [(b'', 'empty'), (b'\xff', 'encoding'), (b'12345', 'limit')])
def test_local_text_boundary(tmp_path, monkeypatch, payload, error):
    monkeypatch.setattr('charla.attachments.MAX_TEXT_BYTES', 4)
    path = tmp_path / 'x.txt'
    path.write_bytes(b'1234')
    assert get_content(str(path)) == '1234'
    path.write_bytes(payload)
    with pytest.raises(ValueError, match=error):
        get_content(str(path))


def test_download_limit(monkeypatch):
    monkeypatch.setattr('charla.attachments.MAX_TEXT_BYTES', 4)

    def chunks():
        yield b'1234'
        yield b'5'
        pytest.fail('download continued past limit')

    monkeypatch.setattr(httpx, 'stream', lambda *_a, **_kw: stream_response(httpx.Response(200, content=chunks())))
    with pytest.raises(ValueError, match='limit'):
        get_content('https://example.org/')


@contextmanager
def stream_response(response):
    response.request = httpx.Request('GET', 'https://example.org')
    yield response


@pytest.mark.parametrize(('status', 'media', 'error'), [(404, 'text/plain', 'HTTP 404'), (200, 'image/jpeg', 'binary')])
def test_remote_errors(monkeypatch, status, media, error):
    response = httpx.Response(status, headers={'content-type': media}, content=b'x')
    monkeypatch.setattr(httpx, 'stream', lambda *_a, **_kw: stream_response(response))
    with pytest.raises(ValueError, match=error):
        get_content('https://example.org/')


def test_remote_html(monkeypatch):
    response = httpx.Response(200, headers={'content-type': 'text/html; charset=utf-8'}, content=b'<p>Hello</p>')
    monkeypatch.setattr(httpx, 'stream', lambda *_a, **_kw: stream_response(response))
    assert get_content('https://example.org/').strip() == 'Hello'
