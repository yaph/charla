from charla.fullscreen import Conversation
from charla.render import clip_fragments, code_blocks, render_markdown, wrap_fragments, wrap_prose


def test_markdown_styles():
    fragments = render_markdown('# Heading\n\n**bold** and `code`')
    assert any('heading' in style and 'Heading' in text for style, text in fragments)
    assert any('bold' in style and text == 'bold' for style, text in fragments)
    assert any('code' in style and text == 'code' for style, text in fragments)


def test_wrap_preserves_styles():
    assert wrap_fragments([('bold', '界ab')], 2) == [[('bold', '界')], [('bold', 'ab')]]


def test_navigation():
    pane = Conversation([{'role': 'user', 'text': 'one'}, {'role': 'assistant', 'text': '**two**'}])
    pane.create_content(30, 4)
    pane.jump(1)
    assert pane.top == pane.rows()[1][1]
    pane.jump(-1)
    assert pane.top == 0


def test_highlighting():
    fragments = render_markdown('```python\nreturn 42\n```')
    assert any('pygments.keyword' in style and text == 'return' for style, text in fragments)


def test_table_alignment():
    fragments = render_markdown('| A | B |\n|---|---|\n| long | x |')
    assert 'A    │ B' in ''.join(text for _, text in fragments)


def test_word_wrap():
    rows = wrap_prose([('', 'hello world')], 8)
    assert [''.join(text for _, text in row).strip() for row in rows] == ['hello', 'world']


def test_clip_and_code_blocks():
    assert ''.join(text for _, text in clip_fragments([('', 'abcdef')], 2, 3)) == 'cde'
    assert code_blocks('```python\nprint(1)\n```') == ['print(1)\n']


def test_search_and_raw_position():
    pane = Conversation([{'role': 'user', 'text': 'one'}, {'role': 'assistant', 'text': '**needle**'}])
    pane.create_content(30, 4)
    pane.query = 'needle'
    assert pane.search()
    assert pane.current_message() == 1
    pane.toggle_raw()
    assert pane.current_message() == 1


def test_inline_code_wraps_with_prose():
    rows = wrap_prose(render_markdown('Use `code` in a sentence.'), 10, wrap_code=False)
    assert all(len(''.join(text for _, text in row)) <= 10 for row in rows)


def test_wrap_fragments_without_width():
    fragments = [('bold', '界\ttext\n'), ('italic', 'next line')]
    assert wrap_fragments(fragments) == [[('bold', '界  text')], [('italic', 'next line')]]
