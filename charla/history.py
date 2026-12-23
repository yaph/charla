"""Versioned chat storage and native model history."""

from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    UserPromptPart,
)

from charla.transcript import validate_transcript


def decode_history(data: dict) -> list[ModelMessage]:
    validate_transcript(data)
    return decode_messages(data['model_messages'])


def decode_messages(messages: list) -> list[ModelMessage]:
    try:
        return ModelMessagesTypeAdapter.validate_python(messages)
    except ValueError as err:
        message = 'Invalid native model messages'
        raise ValueError(message) from err


def encode_history(history: list[ModelMessage]) -> list:
    return ModelMessagesTypeAdapter.dump_python(history, mode='json')


def limit_history(history: list[ModelMessage], limit: int | None) -> list[ModelMessage]:
    """Keep complete user turns, including any intermediate tool exchanges.

    The limit counts native messages; the newest complete turn is retained
    even if it exceeds the limit. Zero disables conversation context.
    """
    if limit is None:
        return history[:]
    if limit <= 0 or not history:
        return []
    starts = [
        index
        for index, message in enumerate(history)
        if isinstance(message, ModelRequest) and any(isinstance(part, UserPromptPart) for part in message.parts)
    ]
    if not starts:
        return []
    start = starts[-1]
    for index in reversed(starts):
        if len(history) - index > limit:
            break
        start = index
    return history[start:]
