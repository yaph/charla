import argparse

from charla import chat, config
from charla.__about__ import __version__
from charla.tools import TOOL_NAMES


def main(args=None) -> None:
    """Create and execute command line interface."""

    parser = argparse.ArgumentParser(argument_default=argparse.SUPPRESS, description='Chat with language models.')
    parser.add_argument('--model', '-m', type=str, help='Name of language model to chat with.')
    parser.add_argument('--chats-path', type=str, help='Directory to store chats.')
    parser.add_argument('--continue-chat', '-c', default=None, type=str, help='File that contains chat to continue.')
    parser.add_argument('--prompt-history', type=str, help='File to store prompt history.')
    parser.add_argument('--provider', type=str, help='Name of the provider to use.')
    parser.add_argument('--message-limit', type=int, help='Maximum number of messages to use for context.')
    parser.add_argument('--multiline', action=argparse.BooleanOptionalAction, help='Use multiline mode.')
    parser.add_argument('--tools', nargs='+', choices=TOOL_NAMES, help='Enable read-only model tools.')
    parser.add_argument('--no-tools', dest='tools', action='store_const', const=[], help='Disable model tools.')
    parser.add_argument(
        '--no-mcp', dest='mcp_servers', action='store_const', const={}, help='Disable configured MCP servers.'
    )
    parser.add_argument('--tool-root', help='Explicit directory accessible to file tools.')
    parser.add_argument('--syntax-theme', help='Pygments syntax highlighting theme.')
    parser.add_argument('--stream', action=argparse.BooleanOptionalAction, help='Stream responses as plain text.')
    parser.add_argument('--system-prompt', '-sp', type=str, help='File that contains system prompt to use.')
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    parser.set_defaults(func=chat.run)

    subparsers = parser.add_subparsers(help='Sub Commands')

    # Convert command
    parser_convert = subparsers.add_parser('convert', help='Convert chat file to markdown.')
    parser_convert.add_argument('chatfile', type=str, help='JSON File with chat.')
    parser_convert.set_defaults(func=chat.convert)

    # Settings command
    parser_settings = subparsers.add_parser('settings', help='Show current settings.')
    parser_settings.add_argument('--location', action='store_true', help='Show the global configuration file path.')
    parser_settings.add_argument(
        '--save', action='store_true', help=f'Save settings in "{config.LOCAL_SETTINGS_FILE}" file.'
    )
    parser_settings.set_defaults(func=config.manage)

    argv = parser.parse_args(args)

    if argv.func is not chat.convert and not getattr(argv, 'location', False):
        try:
            values, sources = config.resolve_settings(vars(argv))
        except (ValueError, TypeError) as err:
            parser.error(str(err))
        vars(argv).update(values)
        argv.local_mcp = sources.get('mcp_servers') == config.LOCAL_SETTINGS_FILE
    argv.func(argv)


if __name__ == '__main__':
    main()
