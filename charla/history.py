"""Versioned chat storage and native model history."""

from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)

FORMAT_VERSION = 2


def legacy_history(messages: list[dict]) -> list[ModelMessage]:
    history: list[ModelMessage] = []
    for message in messages:
        if message['role'] == 'user':
            history.append(ModelRequest(parts=[UserPromptPart(message['text'])]))
        elif message['role'] == 'assistant':
            history.append(ModelResponse(parts=[TextPart(message['text'])]))
    return history


def decode_history(data: dict) -> list[ModelMessage]:
    if not isinstance(data, dict):
        message = 'Chat must be a JSON object'
        raise ValueError(message)
    version = data.get('version', 1)
    if version not in (1, FORMAT_VERSION):
        message = f'Unsupported chat format version: {version}'
        raise ValueError(message)
    if not isinstance(data.get('messages', [] if version == FORMAT_VERSION else None), list):
        message = 'Chat must contain a message list'
        raise ValueError(message)
    for entry in data.get('messages', []):
        if (
            not isinstance(entry, dict)
            or entry.get('role') not in ('user', 'assistant', 'system')
            or not isinstance(entry.get('text'), str)
        ):
            message = 'Invalid transcript message'
            raise ValueError(message)
    if version == 1:
        return legacy_history(data['messages'])
    if version == FORMAT_VERSION:
        return ModelMessagesTypeAdapter.validate_python(data['model_messages'])
    message = f'Unsupported chat format version: {version}'
    raise ValueError(message)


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
