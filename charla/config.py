import json
import os
import sys
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

from platformdirs import user_cache_dir, user_config_path, user_documents_dir

from charla.mcp import validate_mcp_servers
from charla.tools import FILE_TOOLS, TOOL_NAMES

if TYPE_CHECKING:
    import argparse
    from typing import Never

NAME = 'charla'
LOCAL_SETTINGS_FILE = f'.{NAME}.json'
OLLAMA = 'ollama'
OPENAI = 'openai'
DEFAULT_PROVIDER = OLLAMA
DEFAULT_MESSAGE_LIMIT = 20
GOOGLE = 'google'
PROVIDER_ALIASES = {'google-gla': GOOGLE}
PROVIDER_NAMES = (OLLAMA, OPENAI, 'anthropic', GOOGLE)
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
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as err:
        message = f'Cannot read settings in {file.absolute()}: {err}'
        raise ValueError(message) from err
    if not isinstance(data, dict):
        message = f'Settings in {file.absolute()} must be a JSON object.'
        raise TypeError(message)
    return data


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


def resolve_settings(overrides: dict) -> tuple[dict, dict]:
    """Validate only effective settings and retain their origins for local MCP consent."""
    values = settings({})
    sources = {}
    for source, layer in (
        (str(path_settings), load_settings(path_settings)),
        (LOCAL_SETTINGS_FILE, load_settings(Path(LOCAL_SETTINGS_FILE))),
        ('command line', overrides),
    ):
        for key in values.keys() & layer.keys():
            values[key] = layer[key]
            sources[key] = source

    def invalid(key: str, reason: str) -> Never:
        origin = sources.get(key, 'defaults')
        if origin == LOCAL_SETTINGS_FILE:
            origin = str(Path(origin).absolute())
        message = f'{origin}: {key} {reason}'
        raise ValueError(message)

    if isinstance(values['tools'], str):
        values['tools'] = values['tools'].split(',')
    for key, default in default_settings.items():
        if type(values[key]) is not type(default):
            invalid(key, f'must have type {type(default).__name__}')
        if isinstance(default, str) and (
            '\x00' in values[key] or ((values[key] or default) and not values[key].strip())
        ):
            invalid(key, 'must be a valid nonblank string')
    if values['message_limit'] < 0:
        invalid('message_limit', 'must be zero or greater')
    if any(name not in TOOL_NAMES for name in values['tools']):
        invalid('tools', f'must contain only {", ".join(TOOL_NAMES)}')
    if set(values['tools']).intersection(FILE_TOOLS) and not values['tool_root']:
        invalid('tools', 'requires --tool-root for file access')
    if values['tool_root']:
        try:
            root = Path(values['tool_root']).expanduser()
        except RuntimeError:
            invalid('tool_root', 'cannot be expanded')
        if not root.is_dir():
            invalid('tool_root', 'must be an existing directory')
    try:
        validate_mcp_servers(values['mcp_servers'])
    except (ValueError, TypeError) as err:
        invalid('mcp_servers', str(err))
    return values, sources
