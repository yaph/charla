from charla.render import render_markdown, wrap_fragments
from charla.fullscreen import Conversation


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
