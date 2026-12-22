import asyncio
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
from html2text import html2text

from charla import client, config, ui
from charla.client.pydantic import PydanticAIClient
from charla.fullscreen import run_fullscreen
from charla.history import decode_history

if TYPE_CHECKING:
    import argparse


def get_chat_path(argv: argparse.Namespace) -> Path:
    """Get path to store chat file."""

    if argv.continue_chat:
        return Path(argv.continue_chat)

    chats_path = Path(argv.chats_path)
    config.mkdir(chats_path, exist_ok=True, parents=True)
    now = datetime.strftime(datetime.now(), '%Y-%m-%d-%H-%M-%S-%f')
    slug = re.sub(r'\W', '-', argv.model)
    return chats_path / f'{now}-{slug}.json'


def get_content(location: str) -> str:
    """Return content of the given source or empty string.

    Args:
        location (str): The URL or file path to fetch content from.
    """

    content = ''

    if location.startswith(('http://', 'https://')):
        try:
            resp = httpx.get(location, follow_redirects=True)
            resp.raise_for_status()
            content = (
                html2text(resp.text, baseurl=location)
                if resp.headers.get('content-type', '').split(';')[0].strip().lower() == 'text/html'
                else resp.text
            )
        except httpx.HTTPError:
            return ''
    else:
        try:
            content = Path(location).expanduser().read_text()
        except (OSError, UnicodeError):
            return ''

    return content


def run(argv: argparse.Namespace) -> None:
    """Run chat sessions until the user exits."""
    while (selected := run_session(argv)) is not None:
        argv.continue_chat = str(selected)


def run_session(argv: argparse.Namespace) -> Path | None:
    """Run one chat session."""

    # Location to store chat as JSON file.
    chat_file = get_chat_path(argv)

    # System prompt with directions for the model at the beginning of the chat.
    system_prompt = ''

    # Previous chat data from JSON file.
    previous_chat = None

    # Override settings when continuing chats.
    if argv.continue_chat:
        try:
            previous_chat = json.loads(chat_file.read_text(encoding='utf-8'))
            decode_history(previous_chat)
        except (OSError, ValueError, KeyError, TypeError) as err:
            sys.exit(f'Error: Invalid chat file: {err}')
        argv.model = previous_chat.get('model', argv.model)
        argv.provider = previous_chat.get('provider', argv.provider)
    # Only set system prompt for new chats.
    elif argv.system_prompt and (p_system := Path(argv.system_prompt).expanduser()):
        if not p_system.exists() or not p_system.is_file():
            sys.exit(f'Error: System prompt file does not exist: {p_system}')
        system_prompt = p_system.read_text()

    # Make sure model and provider are set.
    if not (argv.model and argv.provider):
        sys.exit('Error: model or provider are not specified.')

    try:
        api_client = PydanticAIClient(
            argv.model,
            provider=argv.provider,
            system=system_prompt,
            message_limit=argv.message_limit,
            tools=argv.tools,
            tool_root=argv.tool_root,
            mcp_servers=argv.mcp_servers,
        )
    except client.ClientError as err:
        sys.exit(f'Error: {err}')

    # Prompt history used for auto completion.
    history = Path(argv.prompt_history)
    config.mkdir(history.parent, exist_ok=True, parents=True)

    if previous_chat:
        try:
            api_client.restore(previous_chat)
        except (ValueError, KeyError, TypeError) as err:
            sys.exit(f'Error: Invalid chat file: {err}')

    async def session():
        if api_client.mcp_servers:
            async with api_client.agent:
                return await run_fullscreen(argv, api_client, chat_file, get_content, save)
        else:
            return await run_fullscreen(argv, api_client, chat_file, get_content, save)

    return asyncio.run(session())


def convert(argv: argparse.Namespace) -> None:
    """Convert chat file to markdown."""

    data = json.loads(Path(argv.chatfile).read_text())
    try:
        decode_history(data)
    except (ValueError, KeyError, TypeError) as err:
        sys.exit(f'Error: Invalid chat file: {err}')
    for msg in data['messages']:
        text = msg['text']
        match msg['role']:
            case 'user':
                print(f'{ui.t_prompt}{text}\n')
            case 'assistant':
                print(f'{ui.t_response}\n\n{text}\n')
            case 'system':
                print(f'{ui.t_system}\n\n{text}')


def save(chat_file: Path, api_client: PydanticAIClient) -> None:
    """Save chat as JSON file."""

    temporary = chat_file.with_suffix(chat_file.suffix + '.tmp')
    temporary.write_text(json.dumps(api_client.serialize()), encoding='utf-8')
    temporary.replace(chat_file)
