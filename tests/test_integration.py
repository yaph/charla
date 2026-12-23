"""Exercise the provider SDKs in memory and a local MCP server over stdio."""

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from pydantic_ai.models.test import TestModel

from charla import chat
from charla.__about__ import __version__
from charla.cli import main
from charla.client import ClientError
from charla.client.pydantic import PydanticAIClient


@pytest.fixture
def mock_http(monkeypatch):
    for key in ('OPENAI_API_KEY', 'GOOGLE_API_KEY', 'ANTHROPIC_API_KEY'):
        monkeypatch.setenv(key, 'test-key')

    def install(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', transport.handle_async_request)

    return install


@pytest.fixture
def requests_sent(mock_http):
    requests = []

    def respond(request):
        requests.append(request)
        if 'generateContent' in request.url.path:
            return httpx.Response(
                200,
                json={
                    'candidates': [
                        {'content': {'role': 'model', 'parts': [{'text': 'reply'}]}, 'finishReason': 'STOP'}
                    ],
                    'usageMetadata': {'promptTokenCount': 3, 'candidatesTokenCount': 1, 'totalTokenCount': 4},
                },
            )
        if request.url.path.endswith('/messages'):
            return httpx.Response(
                200,
                json={
                    'id': 'msg_test',
                    'type': 'message',
                    'role': 'assistant',
                    'model': 'claude-sonnet-4-5',
                    'content': [{'type': 'text', 'text': 'reply'}],
                    'stop_reason': 'end_turn',
                    'usage': {'input_tokens': 3, 'output_tokens': 1},
                },
            )
        return httpx.Response(
            200,
            json={
                'id': 'chatcmpl-test',
                'created': 1,
                'model': json.loads(request.content)['model'],
                'object': 'chat.completion',
                'choices': [
                    {'index': 0, 'message': {'role': 'assistant', 'content': 'reply'}, 'finish_reason': 'stop'}
                ],
                'usage': {'prompt_tokens': 3, 'completion_tokens': 1, 'total_tokens': 4},
            },
        )

    mock_http(respond)
    return requests


@pytest.mark.parametrize(
    ('provider', 'model', 'endpoint'),
    [
        ('ollama', 'llama3', '/chat/completions'),
        ('openai', 'gpt-4o', '/chat/completions'),
        ('anthropic', 'claude-sonnet-4-5', '/messages'),
        ('google', 'gemini-2.5-flash', ':generateContent'),
    ],
)
def test_provider(requests_sent, provider, model, endpoint):
    client = PydanticAIClient(model, provider=provider)
    assert asyncio.run(client.generate_async('hello')) == 'reply'
    (request,) = requests_sent
    assert request.method == 'POST'
    assert request.url.path.endswith(endpoint)
    assert b'hello' in request.content
    assert model in request.url.path or json.loads(request.content)['model'] == model
    usage = client.message_history[-1]['usage']
    assert usage['input_tokens'] == 3
    assert usage['output_tokens'] == 1


def test_cli_lifecycle(monkeypatch, requests_sent, capsys):
    Path('system.txt').write_text('Be brief.')
    prompts = iter(['first', 'second'])

    async def session(_argv, client, path, _read, save):
        await client.generate_async(next(prompts))
        save(path, client)

    monkeypatch.setattr(chat, 'run_fullscreen', session)
    main(['-m', 'gpt-4o', '--provider', 'openai', '-sp', 'system.txt'])
    (path,) = Path('chats').glob('*.json')
    notice = f'Chat saved to {path.absolute()}\n'
    assert capsys.readouterr().out == notice
    main(['-c', str(path)])
    assert capsys.readouterr().out == notice
    assert b'first' in requests_sent[1].content
    assert b'Be brief.' in requests_sent[1].content
    assert [m['text'] for m in chat.read_chat(path)['messages']] == ['Be brief.', 'first', 'reply', 'second', 'reply']
    main(['convert', str(path)])
    assert capsys.readouterr().out == (
        'SYSTEM PROMPT:\n\nBe brief.\nPROMPT: first\n\nRESPONSE:\n\nreply\n\nPROMPT: second\n\nRESPONSE:\n\nreply\n\n'
    )


@pytest.mark.parametrize(
    ('args', 'code', 'message'),
    [
        (['--version'], 0, __version__),
        (['--help'], 0, '--model'),
        (['convert'], 2, 'chatfile'),
        ([], None, 'model or provider'),
        (['-sp', 'missing'], None, 'System prompt file'),
        (['--provider', 'openai', '-m', 'example'], None, 'API key'),
        (['-c', 'missing'], None, 'Cannot read chat file'),
    ],
)
def test_cli_exit(args, code, message, capsys):
    with pytest.raises(SystemExit) as exc:
        main(args)
    output = capsys.readouterr()
    if code is None:
        assert message in str(exc.value.code)
    else:
        assert exc.value.code == code
        assert message in (output.err if code else output.out)


@pytest.mark.parametrize(
    ('status', 'detail', 'message'),
    [(402, 'no credits', 'Credit'), (400, 'daily usage limit', 'Usage limit'), (401, 'bad key', 'Authentication')],
)
def test_error_response(mock_http, status, detail, message):
    mock_http(lambda _: httpx.Response(status, json={'error': {'message': detail + ' private'}}))
    client = PydanticAIClient('gpt-4o', provider='openai')
    with pytest.raises(ClientError, match=message) as exc:
        asyncio.run(client.generate_async('hello'))
    assert 'private' not in str(exc.value)
    assert not client.native_history


@pytest.mark.parametrize('interrupt', [False, True])
def test_stream(mock_http, interrupt):
    class ResponseStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for word in ('hello', ' world'):
                event = {
                    'id': 'chatcmpl-test',
                    'model': 'gpt-4o',
                    'object': 'chat.completion.chunk',
                    'created': 1,
                    'choices': [{'index': 0, 'delta': {'content': word}}],
                }
                yield f'data: {json.dumps(event)}\n\n'.encode()
            if interrupt:
                message = 'disconnected'
                raise httpx.ReadError(message)
            yield b'data: [DONE]\n\n'

    def respond(request):
        assert json.loads(request.content)['stream']
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=ResponseStream())

    mock_http(respond)
    client = PydanticAIClient('example', provider='ollama')
    chunks = []
    request = client.generate_async('hello', on_chunk=chunks.append)
    if interrupt:
        with pytest.raises(ClientError):
            asyncio.run(request)
        assert chunks
        assert not client.native_history
        assert not client.message_history
    else:
        assert asyncio.run(request) == 'hello world'
        assert ''.join(chunks) == 'hello world'


def test_stdio_tool(tmp_path):
    script = tmp_path / 'server.py'
    script.write_text("""from mcp.server.fastmcp import FastMCP
server = FastMCP('test')

@server.tool()
def ping() -> str:
    return 'pong'

server.run()
""")
    approvals = []

    async def approve(name, args):
        approvals.append((name, json.loads(args)))
        return True

    async def run():
        client = PydanticAIClient(
            'example', provider='ollama', mcp_servers={'local': {'command': sys.executable, 'args': [str(script)]}}
        )
        client.approve_tool = approve
        client.agent.model = TestModel(call_tools=['local_ping'])
        async with asyncio.timeout(30), client.agent:
            assert 'ping' in await client.describe_tools()
            assert 'pong' in await client.generate_async('ping')

    asyncio.run(run())
    assert approvals == [('local:ping', {})]
