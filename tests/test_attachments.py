import asyncio

import pytest
from pydantic_ai import Agent, BinaryContent
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models.test import TestModel

from charla.attachments import load_attachment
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
