import asyncio

import pytest
from pydantic_ai import ModelRetry

from charla.tools import build_tools, calculate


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
    assert calls == [('read_file', 'hello.txt'), ('list_directory', '.')]


def test_opt_in():
    assert build_tools([]) == []
    with pytest.raises(ValueError, match='tool-root'):
        build_tools(['read_file'])
