# Charla: Chat with Language Models in a Terminal

[![PyPI - Version](https://img.shields.io/pypi/v/charla.svg)](https://pypi.org/project/charla)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/charla.svg)](https://pypi.org/project/charla)

**Charla** is a terminal based application for chatting with language models. Charla uses Pydantic AI for exchanging messages with model services.

![preview](https://geeksta.net/img/tools/charla-chat-demo.gif)

## Features

* Terminal-based chat system that supports context aware conversations with language models.
* Support for Ollama, OpenAI, Anthropic and Google Gemini.
* Chat messages are automatically saved during and at the end of chat sessions.
* Saved chat sessions can be continued.
* Prompt history is saved and previously entered prompts are auto-suggested.
* Switch between single-line and multi-line input modes without interrupting the chat session.
* Set global preferences and override them in each directory.
* Provide a system prompt for a chat session.
* Load content from local files and web pages to append to prompts.
* Markdown in assistant responses and system prompts is rendered in the terminal.

## Installation

Charla requires Python 3.14 or newer. To use Charla with models on your computer, you need a running installation of the [Ollama server](https://ollama.com/download) and at least one supported language model must be installed.

Install Charla using `pipx`:

```console
pipx install charla
```
## Usage

After successful installation and setup you can launch the chat console with the `charla` command in your terminal.

If you use Charla with Ollama, the default provider, you only need to specify the model to use, e.g.:

```console
charla -m gpt-oss
```

To use Ollama cloud models, you need to run them once with the `ollama` command and then you can use them, e.g.:

```console
ollama run gpt-oss:cloud
charla -m gpt-oss:cloud
```

For hosted models, set the corresponding API key in your environment and select a provider:

```console
export OPENAI_API_KEY=...
charla --provider openai --model gpt-4o-mini
export ANTHROPIC_API_KEY=...
charla --provider anthropic --model claude-sonnet-4-5
export GEMINI_API_KEY=...
charla --provider google --model gemini-2.5-flash
```

Use `google` as the provider name in settings and on the command line.

Model discovery and chat use the same OpenAI-compatible endpoints.
To override an endpoint, set its environment variable to the full base URL,
including the API version (usually `/v1`).

| Provider | Environment variable | Default base URL |
| --- | --- | --- |
| Ollama | `OLLAMA_BASE_URL` | `http://127.0.0.1:11434/v1` |
| OpenAI | `OPENAI_BASE_URL` | `https://api.openai.com/v1` |

You can set a default model in your global configuration file.

## Full-screen interface

Charla uses a full-screen interface. New responses are anchored
at their beginning instead of scrolling automatically as they grow.
Use Page Up / Page Down to scroll, Alt+Up / Alt+Down for single lines,
and Alt+F to toggle automatic following. Ctrl+C cancels generation or
exits when idle. Ctrl+D exits when idle. Ctrl+O attaches a file or URL and
Alt+M toggles multiline input (Alt+Enter submits).

Completed responses and system prompts are rendered as Markdown, with
Pygments syntax highlighting for labeled code fences, aligned tables and
word-aware prose wrapping. Wide tables and code lines scroll horizontally with Alt+[ and Alt+].
Alt+/ searches visible conversation text; Alt+N/P finds next/previous matches.
Alt+C copies the message at the top of the viewport, and Alt+B selects a
numbered fenced code block from that message. Copy uses the application
clipboard as a fallback and the system clipboard via pyperclip.
Ctrl+Y explicitly pastes into the prompt. On Linux, install wl-clipboard
(Wayland) or xclip/xsel (X11) if system clipboard access is unavailable.
Alt+R preserves the approximate position within the current message.
Set the highlighting theme with `--syntax-theme monokai` or the
`syntax_theme` setting. Unknown themes fall back to default. Streaming
text remains literal until generation finishes. Alt+R toggles raw Markdown.
Mouse wheel scrolls the conversation; Alt+Left/Right jumps between messages,
and Alt+Home/End jumps to the beginning/end. Use Shift with mouse selection
if your terminal supports bypassing application mouse capture.

## Model tools

Tools are disabled by default. Enable basic arithmetic with:

```console
charla -m ministral-3 --tools calculate
```

To allow a compatible model to read UTF-8 files and list directories:

```console
charla -m ministral-3 --tools calculate read_file list_directory --tool-root ./shared
```

Only grant access to a directory whose contents you are willing to send to
the configured model provider. File tools reject paths resolving outside
the root, limit reads to 64 KiB and directory listings to 200 entries.
This is a path restriction, not an operating-system sandbox. Tools are
read-only. File and directory access requires approval for each call
(Alt+Y to allow, Alt+D to deny). Alt+A remembers approval for the exact tool name and arguments for the
current session only. Alt+V clears remembered approvals. Changed arguments
require a new approval. Arithmetic runs automatically. Tool results are saved in native chat history.
Use settings keys `tools` (list of names) and `tool_root`, or
`--no-tools` to override configured tools. Tool calls and bounded result previews appear during generation and remain
in the saved conversation. Alt+T toggles their visibility.
Tool-enabled runs display live tool activity and stream text with `--stream`.
Intermediate model text may appear during generation; the completed response
replaces the live preview when the full agent run finishes. Runs are limited to 10
model requests and 20 tool calls. Model support for tool calling is required.

## Attachments

Press Ctrl+O, enter a local file path or URL, then enter your prompt.
Manual attachments do not require tool approval: selecting the source is
an explicit user action. They do not use the model tool root. JPEG, PNG,
WebP, GIF and PDF files are sent as native binary attachments to models
that support the respective media type. Other local files and web pages
continue to be appended as text. Remote images are not supported yet.

Attach one source per prompt. Local UTF-8 text files and downloaded text
are limited to 5 MiB each. Charla checks web responses as they arrive,
including when the server omits the content length. Remote binary files
are unsupported. The limit for supported local binary files is 20 MiB.
Provider-specific limits may be lower. Binary contents are embedded in
saved chat history, so chat files can grow and may contain sensitive
file contents. Attachments are sent to the configured model provider
and may be resent as part of conversation context.

## Streaming responses

Use `charla --stream -m gpt-oss` to display text as it arrives.
Set `"stream": true` in your settings to enable streaming by default,
or use `--no-stream` to override it. Streaming displays plain text;
completed responses are rendered as Markdown in both modes. Only completed
responses are saved to chat history.

## Chat storage

Charla requires format version 2, retaining the readable text transcript
in `messages` and the complete Pydantic AI history in `model_messages`.
The context limit applies to native
messages, retaining complete user turns even when the newest turn exceeds
the limit. A limit of zero disables history in model requests.

### Migrate conversations from Charla 3

Charla 4 requires version 2 chat files for both `--continue-chat` and
`charla convert` (Markdown export). To migrate an unversioned or version 1
text chat, install `jq` and paste this function into Bash. It keeps the
model, provider and transcript, including the system prompt. Charla reads
the system prompt separately, so only user and assistant messages go into
the model history.

```bash
migrate_chat() (
    set -o noclobber
    umask 077
    result=$(jq -es '
      if length != 1 then error("Expected one conversation") else .[0] end
      | if ((has("version") and .version != 1) or (.messages | type) != "array")
        then error("Expected a Charla 3 chat") else . end
      | .version = 2
      | .model_messages = [.messages[] |
          if (.text | type) != "string" then error("Missing message text")
          elif .role == "user" then
            {kind:"request", parts:[{part_kind:"user-prompt", content:.text}]}
          elif .role == "assistant" then
            {kind:"response", parts:[{part_kind:"text", content:.text}]}
          elif .role == "system" then empty
          else error("Unknown message role") end]
    ' < "$1") || return 1
    printf '%s\n' "$result" > "$2"
)
```

For one conversation, write a new file and check its Markdown export.

```bash
migrate_chat old.json new.json && charla convert new.json
```

For a directory of old chats, use the same function in the same shell.
Replace `./old-chats` with your source directory. Originals stay in place.
Existing output files, invalid inputs and already migrated chats are skipped
with a diagnostic.

```bash
mkdir -p ./converted && for file in ./old-chats/*.json; do
    [[ -f "$file" ]] || continue
    migrate_chat "$file" "./converted/${file##*/}" || printf 'Skipped %s\n' "$file" >&2
done
```

Review the converted files before moving them into your chats directory.
Resume one with `charla --continue-chat new.json`.

## Settings

For each setting, the first source that supplies a value wins.

1. **CLI** options
2. **User configuration** in `.charla.json` in the current directory
3. **Global configuration** in your account's `settings.json`
4. Built-in defaults

Run `charla settings --location` to find the global configuration file.
On Linux it defaults to `~/.config/charla/settings.json`. Lists and objects
are replaced as a whole. For example, `--no-tools` clears the tool list
even if both files enable tools.

Charla reads `.charla.json` automatically. Review this file before starting
a chat in an unfamiliar directory. Configured MCP servers can start local
commands before individual tool calls are approved.

The repository includes `.charla.example.json` as a starting point.
Copy it to `.charla.json` and replace `gpt-oss` with an installed Ollama model.

```json
{
    "provider": "ollama",
    "model": "gpt-oss",
    "message_limit": 20,
    "multiline": false
}
```

Run `charla settings` to review the effective settings. To write them to
`.charla.json` in the current directory, run `charla settings --save`.
This replaces any existing local settings file.

## CLI Help

Output of `charla -h` with information on all available command line options.

Run `charla -h` for the current CLI options.

## Development

With Python 3.14 and Hatch installed, run the same lint, formatting, type
and test checks used in CI. Hatch sets up the development environment
and reports combined statement and branch coverage. QA fails below 90%.

```console
hatch run charla-dev:qa
```

Run the command-line interface directly from the project source without installing the package:

```console
python -m charla.cli -m gpt-oss
```

## License

Charla is distributed under the terms of the [MIT](https://spdx.org/licenses/MIT.html) license.


## MCP servers

Configure trusted MCP servers in your global configuration file or `.charla.json`.

```json
{
  "mcp_servers": {
    "local": {
      "command": "python",
      "args": ["/path/to/server.py"]
    },
    "remote": {
      "url": "https://example.org/mcp"
    }
  }
}
```

Charla starts servers from your global configuration automatically. If the current
directory's `.charla.json` supplies `mcp_servers`, Charla shows the file path,
commands and remote origins before starting them. Review the file, including
any environment variables and headers. Type `y` or `yes` to allow startup for
this session. Enter, refusal or unavailable input continues without MCP.
Charla asks again when you open another session. Use `--no-mcp` to skip
startup and the prompt. If startup fails, the chat continues without MCP.

Local servers use stdio; remote servers use Streamable HTTP. Optional
`env` and `headers` objects are supported respectively. Server names prefix
their tool names. Each MCP tool call requires Alt+Y approval or Alt+D denial.
Tool activity is displayed and saved like built-in tool activity.

Use `--no-mcp` to disable configured servers; `--no-tools` disables only
built-in tools. Approval requests display the complete arguments in a scrollable
read-only pane. Use arrow keys or Page Up/Down to inspect them; Alt+Y allows
and Alt+D denies the call. Alt+A remembers the exact call for this session;
Alt+V clears remembered approvals when no approval is pending.
Non-printable characters are escaped.
Only use trusted configuration
files and servers: starting a local server executes its command before any
tool approval, and connecting to a remote server sends protocol requests.
Do not store secrets in shared project configuration.

Press Alt+I while idle to inspect enabled built-in tools and discover MCP
server tools and descriptions. Esc closes the inspector. Discovery contacts
configured servers but does not execute their tools or request a model response.

Use Alt+L to list models from Ollama or OpenAI, and Alt+S to enter a model
name for the current provider. Switching models retains conversation history.

Alt+J browses saved sessions. Enter search text to filter by filename or first
prompt, or a session number to resume it. Ctrl+C cancels the selection.

In the session browser, type `delete NUMBER` and then `DELETE` to confirm removal of a saved conversation.
The active session cannot be deleted. Completed responses store input/output
token counts and elapsed seconds; the latest counts appear in the status bar.

The separate last-run usage line reports total input/output tokens across model
requests, including tool exchanges. Elapsed time includes tool approval waits.
File reads require relative paths; approvals display the resolved absolute path.
Tool activity previews are truncated, not the actual file contents sent to the model.
