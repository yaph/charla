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
