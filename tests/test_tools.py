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
    tools = {tool.__name__: tool for tool in build_tools(['read_file', 'list_directory'], root)}
    assert tools['read_file']('hello.txt') == 'hello'
    assert tools['list_directory']() == ['hello.txt']
    with pytest.raises(ModelRetry):
        tools['read_file']('../outside.txt')
    (root / 'link').symlink_to(tmp_path / 'outside.txt')
    with pytest.raises(ModelRetry):
        tools['read_file']('link')


def test_opt_in():
    assert build_tools([]) == []
    with pytest.raises(ValueError):
        build_tools(['read_file'])
