"""Versioned chat storage and native model history."""

import math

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


def validate_metadata(entry: dict) -> None:
    activity = entry.get('tool_activity', [])
    if not isinstance(activity, list) or not all(isinstance(item, str) for item in activity):
        message = 'Invalid transcript tool activity'
        raise ValueError(message)
    usage = entry.get('usage', {})
    if not isinstance(usage, dict):
        message = 'Invalid transcript usage'
        raise TypeError(message)
    for field in ('input_tokens', 'output_tokens'):
        value = usage.get(field)
        if value is not None and (type(value) is not int or value < 0):
            message = f'Invalid transcript {field}'
            raise ValueError(message)
    seconds = usage.get('seconds')
    if seconds is not None and (type(seconds) not in (int, float) or not 0 <= seconds < math.inf):
        message = 'Invalid transcript duration'
        raise ValueError(message)


def validate_transcript(data: dict) -> None:
    if not isinstance(data, dict):
        message = 'Chat must be a JSON object'
        raise TypeError(message)
    version = data.get('version', 1)
    if type(version) is not int or version not in (1, FORMAT_VERSION):
        message = f'Unsupported chat format version: {version}'
        raise ValueError(message)
    for key in ('model', 'provider'):
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            message = f'Invalid chat {key}'
            raise ValueError(message)
    if not isinstance(data.get('messages'), list):
        message = 'Chat must contain a message list'
        raise TypeError(message)
    for entry in data['messages']:
        if (
            not isinstance(entry, dict)
            or entry.get('role') not in ('user', 'assistant', 'system')
            or not isinstance(entry.get('text'), str)
        ):
            message = 'Invalid transcript message'
            raise ValueError(message)
        validate_metadata(entry)
    if version == FORMAT_VERSION and not isinstance(data.get('model_messages'), list):
        message = 'Version 2 chat requires a model_messages list'
        raise TypeError(message)


def decode_history(data: dict) -> list[ModelMessage]:
    validate_transcript(data)
    if data.get('version', 1) == 1:
        return legacy_history(data['messages'])
    try:
        return ModelMessagesTypeAdapter.validate_python(data['model_messages'])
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
