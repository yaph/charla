import asyncio

import pytest
from pydantic_ai import ModelRetry

from charla.tools import MAX_TOOL_PREVIEW, TOOL_NAMES, build_tools, calculate, tool_preview


def test_calculate():
    assert calculate('2 * (3 + 4)') == 14
    with pytest.raises(ModelRetry):
        calculate('__import__("os")')


def test_file_scope(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    (root / 'hello.txt').write_text('hello')
    (tmp_path / 'outside.txt').write_text('outside')

    async def approve(_name, _path):
        return True

    tools = {tool.__name__: tool for tool in build_tools(['read_file', 'list_directory'], root, approve)}
    assert asyncio.run(tools['read_file']('hello.txt')) == 'hello'
    assert asyncio.run(tools['list_directory']()) == ['hello.txt']
    with pytest.raises(ModelRetry):
        asyncio.run(tools['read_file']('../outside.txt'))
    (root / 'link').symlink_to(tmp_path / 'outside.txt')
    with pytest.raises(ModelRetry):
        asyncio.run(tools['read_file']('link'))


def test_approval(tmp_path):
    (tmp_path / 'hello.txt').write_text('hello')
    calls = []

    async def deny(name, path):
        calls.append((name, path))
        return False

    for callback in (None, deny):
        tools = {tool.__name__: tool for tool in build_tools(['read_file', 'list_directory'], tmp_path, callback)}
        with pytest.raises(ModelRetry, match='denied'):
            asyncio.run(tools['read_file']('hello.txt'))
        with pytest.raises(ModelRetry, match='denied'):
            asyncio.run(tools['list_directory']())
    assert calls == [('read_file', str((tmp_path / 'hello.txt').resolve())), ('list_directory', '.')]


def test_opt_in():
    assert build_tools([]) == []
    with pytest.raises(ValueError, match='tool-root'):
        build_tools(['read_file'])


def test_read_file_contents_and_limits(tmp_path):
    async def approve(_name, _path):
        return True

    read = build_tools(['read_file'], tmp_path, approve)[0]
    path = tmp_path / 'text.txt'
    content = 'ä\n' * 1000
    path.write_text(content, encoding='utf-8')
    assert asyncio.run(read('text.txt')) == content
    with pytest.raises(ModelRetry, match='relative'):
        asyncio.run(read(str(path)))
    path.write_bytes(b'')
    assert asyncio.run(read('text.txt')) == ''
    path.write_bytes(b'x' * (64 * 1024 + 1))
    with pytest.raises(ModelRetry, match='64 KiB'):
        asyncio.run(read('text.txt'))
    path.write_bytes(b'\xff')
    with pytest.raises(ModelRetry):
        asyncio.run(read('text.txt'))


def test_tool_registry(tmp_path):
    tools = build_tools(TOOL_NAMES, tmp_path)
    assert [tool.__name__ for tool in tools] == sorted(TOOL_NAMES)
    with pytest.raises(ValueError, match='Unknown tools'):
        build_tools(['unknown'])


@pytest.mark.parametrize('length', [0, MAX_TOOL_PREVIEW - 1, MAX_TOOL_PREVIEW, MAX_TOOL_PREVIEW + 1])
def test_preview_boundary(length):
    detail = 'a' * length
    expected = detail if length <= MAX_TOOL_PREVIEW else 'a' * MAX_TOOL_PREVIEW + '…'
    assert tool_preview(detail) == expected


@pytest.mark.parametrize('expression', ['1e309', '1/0', '1' * 257, 'True'])
def test_invalid_calculation(expression):
    with pytest.raises(ModelRetry):
        calculate(expression)


def test_directory_limits(tmp_path, monkeypatch):
    async def approve(_name, _path):
        return True

    monkeypatch.setattr('charla.tools.MAX_ENTRIES', 2)
    for name in ('a', 'b', 'c'):
        (tmp_path / name).touch()
    listing, read = build_tools(['list_directory', 'read_file'], tmp_path, approve)
    result = asyncio.run(listing())
    assert len(result) == 2
    assert result == sorted(result)
    with pytest.raises(ModelRetry):
        asyncio.run(listing('..'))
    with pytest.raises(ModelRetry, match='regular file'):
        asyncio.run(read('.'))
