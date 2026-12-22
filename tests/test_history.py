import pytest
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart

from charla.history import decode_history, encode_history, limit_history


def test_legacy_history():
    history = decode_history(
        {
            'messages': [
                {'role': 'system', 'text': 'Be concise.'},
                {'role': 'user', 'text': 'Hello'},
                {'role': 'assistant', 'text': 'Hi'},
            ]
        }
    )
    assert isinstance(history[0], ModelRequest)
    assert isinstance(history[1], ModelResponse)


def test_tool_turn_round_trip():
    history = [
        ModelRequest(parts=[UserPromptPart('Hello')]),
        ModelResponse(parts=[TextPart('Hi')]),
        ModelRequest(parts=[UserPromptPart('Use a tool')]),
        ModelResponse(parts=[ToolCallPart('example', {}, tool_call_id='call-1')]),
        ModelRequest(parts=[ToolReturnPart('example', 'result', tool_call_id='call-1')]),
        ModelResponse(parts=[TextPart('Done')]),
    ]
    restored = decode_history({'version': 2, 'messages': [], 'model_messages': encode_history(history)})
    assert encode_history(restored) == encode_history(history)
    assert limit_history(restored, 2) == restored[2:]
    assert limit_history(restored, 0) == []
    assert limit_history(restored, None) == restored


def test_unknown_version():
    with pytest.raises(ValueError, match='Unsupported chat format'):
        decode_history({'version': 99})


@pytest.mark.parametrize('data', [[], {'messages': {}}, {'messages': [{'role': 'user', 'text': 42}]}])
def test_invalid_transcript(data):
    with pytest.raises((ValueError, TypeError), match=r'Chat|transcript'):
        decode_history(data)


@pytest.mark.parametrize(
    'data',
    [
        {'version': 2, 'model_messages': []},
        {'version': 2, 'messages': []},
        {'version': 2, 'messages': [], 'model_messages': [{}]},
        {'messages': [], 'provider': []},
        *[
            {'messages': [{'role': 'assistant', 'text': 'ok', **extra}]}
            for extra in (
                {'usage': [1]},
                {'usage': {'seconds': 'bad'}},
                {'usage': {'input_tokens': -1}},
                {'tool_activity': [42]},
            )
        ],
    ],
)
def test_invalid_metadata(data):
    with pytest.raises((ValueError, TypeError)):
        decode_history(data)
