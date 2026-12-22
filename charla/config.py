import json
import os
import sys
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

from platformdirs import user_cache_dir, user_config_path, user_documents_dir

if TYPE_CHECKING:
    import argparse

NAME = 'charla'
LOCAL_SETTINGS_FILE = f'.{NAME}.json'
OLLAMA = 'ollama'
OPENAI = 'openai'
DEFAULT_PROVIDER = OLLAMA
DEFAULT_MESSAGE_LIMIT = 20
PROVIDER_NAMES = (OLLAMA, OPENAI, 'anthropic', 'google-gla')
DEFAULT_OPENAI_BASE_URL = 'https://api.openai.com/v1'
DEFAULT_OLLAMA_BASE_URL = 'http://127.0.0.1:11434/v1'

default_settings: dict = {
    'chats_path': user_documents_dir() + f'/{NAME}/chats',
    'message_limit': DEFAULT_MESSAGE_LIMIT,
    'model': '',
    'multiline': False,
    'prompt_history': user_cache_dir(appname=NAME) + '/prompt-history.txt',
    'provider': DEFAULT_PROVIDER,
    'stream': False,
    'syntax_theme': 'default',
    'system_prompt': '',
    'tools': [],
    'mcp_servers': {},
    'tool_root': '',
}
path_settings = user_config_path(NAME).joinpath('settings.json')


def provider_base_url(provider: str) -> str:
    """Resolve the OpenAI-compatible endpoint when a client is created."""
    if provider == OLLAMA:
        base = os.getenv('OLLAMA_BASE_URL', DEFAULT_OLLAMA_BASE_URL)
    elif provider == OPENAI:
        base = os.getenv('OPENAI_BASE_URL', DEFAULT_OPENAI_BASE_URL)
    else:
        message = f'Model discovery is not supported for {provider}; specify a model manually.'
        raise ValueError(message)
    return base.rstrip('/')


def load_settings(file: Path) -> dict:
    """Load settings from given JSON file and return them as a dict."""
    if file.exists():
        try:
            data = json.loads(file.read_text(encoding='utf-8'))
        except (OSError, ValueError) as err:
            print(f'Settings could not be read. {err}')
        else:
            if isinstance(data, dict):
                return data
            print('Settings must be a JSON object')
    return {}


def manage(argv: argparse.Namespace) -> None:
    """Handler for settings subcommand."""

    if argv.location:
        print(path_settings)
    else:
        current_settings = {k: v for k, v in vars(argv).items() if (k in default_settings) and (v not in (None, ''))}
        out = json.dumps(current_settings, indent=4)
        print(out)
        if argv.save:
            filename = LOCAL_SETTINGS_FILE
            Path(filename).write_text(out)
            print(f'\nSaved settings in {filename}.')


def mkdir(path: Path, **kwds):
    """Wrapper for pathlib's mkdir."""

    try:
        path.mkdir(**kwds)
    except PermissionError as err:
        sys.exit(str(err))


def settings(current_settings: dict) -> dict:
    """Return settings based on user input."""

    return deepcopy({key: current_settings.get(key, default) for key, default in default_settings.items()})


def user_settings() -> dict:
    """Return settings from user config and current directory settings files, if they exist."""

    settings = load_settings(path_settings)
    settings.update(load_settings(Path(LOCAL_SETTINGS_FILE)))
    return settings
