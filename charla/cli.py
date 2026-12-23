import argparse

from charla import config, transcript
from charla.__about__ import __version__
from charla.tool_config import TOOL_NAMES


def run_chat(argv: argparse.Namespace) -> None:
    from charla import chat  # noqa: PLC0415 - load the model and terminal only for chat

    chat.run(argv)


def build_parser() -> argparse.ArgumentParser:
    """Build the parser shared by the CLI and README generator."""

    parser = argparse.ArgumentParser(
        prog="charla", argument_default=argparse.SUPPRESS, description='Chat with language models.'
    )
    parser.add_argument('--model', '-m', type=str, help='Name of language model to chat with.')
    parser.add_argument('--chats-path', type=str, help='Directory to store chats.')
    parser.add_argument(
        '--continue-chat',
        '-c',
        default=None,
        type=str,
        help='Resume a saved JSON chat with its stored provider and model.',
    )
    parser.add_argument('--prompt-history', type=str, help='File to store prompt history.')
    parser.add_argument('--provider', type=str, help=f'Provider name ({", ".join(config.PROVIDER_NAMES)}).')
    parser.add_argument(
        '--message-limit',
        type=int,
        help=f'Context size in native messages (default {config.DEFAULT_MESSAGE_LIMIT}). Keep the latest full turn. Use 0 for no history.',
    )
    parser.add_argument('--multiline', action=argparse.BooleanOptionalAction, help='Use multiline mode.')
    parser.add_argument('--tools', nargs='+', choices=TOOL_NAMES, help='Enable built-in tools.')
    parser.add_argument('--no-tools', dest='tools', action='store_const', const=[], help='Disable built-in tools only.')
    parser.add_argument(
        '--no-mcp', dest='mcp_servers', action='store_const', const={}, help='Disable configured MCP servers.'
    )
    parser.add_argument('--tool-root', help='Explicit directory accessible to file tools.')
    parser.add_argument('--syntax-theme', help='Pygments syntax highlighting theme.')
    parser.add_argument('--stream', action=argparse.BooleanOptionalAction, help='Stream responses as plain text.')
    parser.add_argument('--system-prompt', '-sp', type=str, help='File that contains system prompt to use.')
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')

    parser.set_defaults(func=run_chat)
    subparsers = parser.add_subparsers(title='commands')

    # Convert command
    parser_convert = subparsers.add_parser('convert', help='Print a saved chat as Markdown.')
    parser_convert.add_argument('chatfile', type=str, help='Path to a JSON chat file.')
    parser_convert.set_defaults(func=transcript.convert)

    # Settings command
    parser_settings = subparsers.add_parser('settings', help='Show effective settings.')
    parser_settings.add_argument('--location', action='store_true', help='Show the global configuration file path.')
    parser_settings.add_argument(
        '--save', action='store_true', help=f'Save settings in "{config.LOCAL_SETTINGS_FILE}" file.'
    )
    parser_settings.set_defaults(func=config.manage)

    return parser


def main(args=None) -> None:
    parser = build_parser()
    argv = parser.parse_args(args)

    if argv.func is transcript.convert or getattr(argv, 'location', False):
        argv.func(argv)
        return
    try:
        values, sources = config.resolve_settings(vars(argv))
    except (ValueError, TypeError) as err:
        parser.error(str(err))
    vars(argv).update(values)
    argv.local_mcp = sources.get('mcp_servers') == config.LOCAL_SETTINGS_FILE
    argv.func(argv)


if __name__ == '__main__':
    main()
