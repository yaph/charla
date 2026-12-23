import asyncio
import json
import re
import sys
from contextlib import AsyncExitStack
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from charla import client, config
from charla.attachments import get_content
from charla.client.pydantic import PydanticAIClient
from charla.fullscreen import run_fullscreen
from charla.transcript import read_chat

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


def run(argv: argparse.Namespace) -> None:
    """Run chat sessions until the user exits."""
    while (selected := run_session(argv)) is not None:
        argv.continue_chat = str(selected)


def session_servers(argv: argparse.Namespace) -> dict:
    """Ask before constructing any server from a directory-local configuration."""
    if not argv.mcp_servers or not argv.local_mcp:
        return argv.mcp_servers
    source = Path(config.LOCAL_SETTINGS_FILE).absolute()
    print(f'MCP configuration from {str(source)!a} can run commands or contact servers.')
    for name, spec in argv.mcp_servers.items():
        if 'command' in spec:
            details = ascii([spec['command'], *spec.get('args', [])])
        else:
            url = urlsplit(spec['url'])
            details = ascii(f'{url.scheme}://{url.netloc.rsplit("@", 1)[-1]}')
        print(f'  {name}: {details}')
    try:
        answer = input('Allow these MCP servers for this session? [y/N] ')
    except EOFError, OSError:
        return {}
    return argv.mcp_servers if answer.strip().lower() in ('y', 'yes') else {}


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
        previous_chat = read_chat(chat_file)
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

    def create_client(servers):
        instance = PydanticAIClient(
            argv.model,
            provider=argv.provider,
            system=system_prompt,
            message_limit=argv.message_limit,
            tools=argv.tools,
            tool_root=argv.tool_root,
            mcp_servers=servers,
        )
        if previous_chat:
            try:
                instance.restore(previous_chat)
            except (ValueError, KeyError, TypeError) as err:
                sys.exit(f'Invalid chat file {chat_file}: {err}')
        return instance

    config.mkdir(Path(argv.prompt_history).parent, exist_ok=True, parents=True)
    servers = session_servers(argv)

    # An earlier save can leave a file on disk even if the latest write fails.
    save_failed = False

    def save_exchange(path: Path, api_client: PydanticAIClient) -> None:
        nonlocal save_failed
        save_failed = True
        save(path, api_client)
        save_failed = False

    async def session():
        async with AsyncExitStack() as stack:
            if servers:
                api_client = create_client(servers)
                try:
                    await stack.enter_async_context(api_client.agent)
                except Exception:  # noqa: BLE001 - isolate transport and SDK startup failures
                    print('MCP startup failed. Continuing without MCP servers.', file=sys.stderr)
                    api_client = create_client({})
            else:
                api_client = create_client({})
            return await run_fullscreen(argv, api_client, chat_file, get_content, save_exchange)

    try:
        selected = asyncio.run(session())
    except client.ClientError as err:
        sys.exit(f'Error: {err}')

    if selected is None:
        location = str(chat_file.absolute())
        if not location.isprintable():
            location = repr(location)
        if save_failed:
            print(f'Latest changes were not saved to {location}', file=sys.stderr)
        elif chat_file.is_file():
            print(f'Chat saved to {location}')
    return selected


def save(chat_file: Path, api_client: PydanticAIClient) -> None:
    """Save chat as JSON file."""

    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=chat_file.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(api_client.serialize(), stream)
        temporary.replace(chat_file)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
