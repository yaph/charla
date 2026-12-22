from unittest.mock import Mock

from charla.conversation import Conversation, wrap_text


def test_wrap_text():
    assert wrap_text('abcd\nef', 2) == ['ab', 'cd', 'ef']
    assert wrap_text('界界', 2) == ['界', '界']


def test_response_anchor_does_not_follow_growth():
    messages = [{'role': 'user', 'text': 'hello'}, {'role': 'assistant', 'text': 'first'}]
    pane = Conversation(messages)
    pane.anchor = 1
    pane.create_content(20, 4)
    top = pane.top
    messages[-1]['text'] += '\n' + '\n'.join(['more'] * 20)
    pane.create_content(20, 4)
    assert pane.top == top
    pane.scroll(3)
    pane.create_content(20, 4)
    assert pane.top == top + 3
    pane.follow = True
    pane.create_content(20, 4)
    assert pane.top == len(pane.rows()[0]) - 4


def test_tool_activity_visibility():
    pane = Conversation(
        [
            {
                'role': 'assistant',
                'text': 'reply',
                'tool_activity': ['Tool call: calculate(2+2)', 'Tool result: 4'],
            }
        ]
    )

    def displayed():
        return '\n'.join(''.join(text for _, text in row) for row in pane.rows()[0])

    assert 'Tool result: 4' in displayed()
    pane.show_tools = False
    assert 'Tool result: 4' not in displayed()
    assert 'reply' in displayed()


def test_usage_display():
    from charla.fullscreen import format_usage  # noqa: PLC0415

    assert format_usage({'input_tokens': 123, 'output_tokens': 45, 'seconds': 1.5}) == (
        'Last run: 123 in / 45 out tokens | 1.50s elapsed'
    )
    assert '— in / — out' in format_usage({})


def test_stream_completion_and_resize():
    messages = [{'role': 'assistant', 'text': '**first**'}]
    pane = Conversation(messages)
    pane.streaming = True
    pane.create_content(30, 5)
    assert pane.rows()[0][1] == [('', '**first**')]
    messages[-1]['text'] += ' second'
    pane.streaming = False
    pane.create_content(7, 5)
    rows, _ = pane.rows()
    assert rows[1] == [('bold', 'first')]
    assert rows[2] == [('', 'second')]
    pane.create_content(30, 5)
    assert len(pane.rows()[0]) == 3


def test_search_wrap_and_navigation():
    pane = Conversation([{'role': 'user', 'text': 'first match'}, {'role': 'assistant', 'text': 'last match'}])
    pane.query = 'match'
    assert pane.search(-1)
    assert pane.current_message() == 1
    assert pane.search()
    assert pane.current_message() == 0
    pane.scroll(-100)
    assert pane.top == 0
    pane.jump(1)
    pane.toggle_raw()
    assert pane.current_message() == 1


def test_layout_reuses_history_and_drops_cancelled_rows(monkeypatch):
    messages = [{'role': 'assistant', 'text': 'hello'}, {'role': 'assistant', 'text': 'response'}]
    pane = Conversation(messages)
    pane.streaming = True
    render = Mock(wraps=pane.message_rows)
    monkeypatch.setattr(pane, 'message_rows', render)
    pane.create_content(20, 4)
    render.reset_mock()
    pane.create_content(20, 4)
    render.assert_not_called()
    messages[-1]['text'] += ' chunk'
    pane.create_content(20, 4)
    render.assert_called_once()
    pane.tool_activity.append('activity')
    assert 'activity' in str(pane.rows())
    messages.pop()
    pane.streaming = False
    pane.tool_activity.clear()
    rows, starts = pane.rows()
    assert starts == [0]
    assert 'chunk' not in str(rows)


def test_resize_preserves_message_and_bounds_cache(monkeypatch):
    pane = Conversation([{'role': 'user', 'text': 'long ' * 50}, {'role': 'assistant', 'text': 'last'}])
    pane.create_content(10, 4)
    pane.jump(1)
    pane.create_content(40, 4)
    assert pane.current_message() == 1
    monkeypatch.setattr('charla.conversation.MAX_CACHED_ROWS', 1)
    previous = pane.rows()[0]
    assert pane.rows()[0] is not previous
