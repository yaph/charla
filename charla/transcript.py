"""Read and export versioned chat transcripts without loading model SDKs."""

import json
import math
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from charla import ui

if TYPE_CHECKING:
    import argparse


FORMAT_VERSION = 2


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
    version = data.get('version')
    if type(version) is not int or version != FORMAT_VERSION:
        message = f'Unsupported chat format. Version {FORMAT_VERSION} required. See README for migration instructions.'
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
    if not isinstance(data.get('model_messages'), list):
        message = 'Version 2 chat requires a model_messages list'
        raise TypeError(message)


def read_chat(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        validate_transcript(data)
    except OSError as err:
        sys.exit(f'Cannot read chat file {path}: {err.strerror}')
    except (ValueError, KeyError, TypeError) as err:
        sys.exit(f'Invalid chat file {path}: {err}')
    return data


def convert(argv: argparse.Namespace) -> None:
    """Convert chat file to markdown."""

    data = read_chat(Path(argv.chatfile))
    for msg in data['messages']:
        text = msg['text']
        match msg['role']:
            case 'user':
                print(f'{ui.t_prompt}{text}\n')
            case 'assistant':
                print(f'{ui.t_response}\n\n{text}\n')
            case 'system':
                print(f'{ui.t_system}\n\n{text}')
