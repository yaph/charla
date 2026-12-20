from charla.fullscreen import Conversation, wrap_text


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
