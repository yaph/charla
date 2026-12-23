# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/en/1.0.0/)
and this project adheres to [Semantic Versioning](http://semver.org/spec/v2.0.0.html).

<!-- insertion marker -->
## 4.0.0 - Unreleased

### Breaking changes and migration

- Charla now requires Python 3.14 or newer.
- Saved chats use format version 2. Before resuming a Charla 3 conversation
  or exporting it with `charla convert`, follow the
  [Bash and jq migration instructions](README.md#migrate-conversations-from-charla-3).
  Keep the original files until you have checked the converted copies.
- If you used `OLLAMA_HOST` to select a custom server, set `OLLAMA_BASE_URL`
  to its OpenAI-compatible base URL, including the `/v1` path.
- Remove `--think` from launch commands and `think` from settings.
  For Gemini, use `google` as the provider name in place of `google-gla`.
- `--message-limit` counts native model messages, including tool exchanges.
  Charla retains the latest complete turn even if it exceeds the limit.
  Set the limit to zero to omit prior turns from model requests.

### Added

- Chat with OpenAI, Anthropic and Google Gemini through Pydantic AI.
  Ollama remains the default provider.
- Stream replies, cancel generation, search conversations, browse saved
  sessions and switch models in the full-screen terminal interface.
- Attach local images and PDFs to prompts for supported models.
- Enable arithmetic, read-only file tools and MCP servers. Review file
  and MCP calls before execution and optionally remember exact approvals
  for the current session.
- View token counts, elapsed time and tool activity for completed replies.

### Changed

- Configuration precedence is CLI options, user configuration
  (`.charla.json` in the current directory), global configuration
  (`settings.json` for the account), then built-in defaults.
  Run `charla settings` to inspect the effective values.
- Chat and model discovery share the Ollama and OpenAI endpoint settings.
  HTTPX now includes SOCKS proxy support.
- Chat files retain both a readable transcript and native model history.
  Charla saves completed exchanges with an atomic file replacement.

### Fixed

- Interrupted requests no longer leave partial replies in conversation history.
- Provider errors distinguish credit and usage limits from authentication,
  connection and rate-limit failures.

## [3.1.0](https://github.com/yaph/charla/releases/tag/3.1.0) - 2026-10-01

<small>[Compare with 3.0.0](https://github.com/yaph/charla/compare/3.0.0...3.1.0)</small>

### Removed

- Remove github models support ([a6b5787](https://github.com/yaph/charla/commit/a6b578715447120d954449698d8291cd85fa4826) by Ramiro Gómez).

## [3.0.0](https://github.com/yaph/charla/releases/tag/3.0.0) - 2025-12-01

<small>[Compare with 2.3.0](https://github.com/yaph/charla/compare/2.3.0...3.0.0)</small>

### Added

- Add explicit exception chaining with 'raise ... from err' ([ebaa1c1](https://github.com/yaph/charla/commit/ebaa1c14a0c77c3df75949d46929b409c33994cd) by Ramiro Gómez).
- Add default settings for system_prompt and think. ([c0cd1b8](https://github.com/yaph/charla/commit/c0cd1b8eb6bbaf34a973f3a132c133b808a54cae) by Ramiro Gómez).
- Add convert command to convert chat files from JSON to Markdown. ([51787e0](https://github.com/yaph/charla/commit/51787e08b72193b52470849f35f482956431c7db) by Ramiro Gómez).
- Add example command. ([6c6ba96](https://github.com/yaph/charla/commit/6c6ba968215cfe109aa1cea866b0e67f822f5de4) by Ramiro Gómez).
- Add and edit features listed in README. Move ollama examples to ollama.md. Make sure model and provider are set. ([949e3b1](https://github.com/yaph/charla/commit/949e3b19da563e1c3d273bac0f8525ee9311296a) by Ramiro Gómez).
- Add and use ui.print_message function. ([de95eda](https://github.com/yaph/charla/commit/de95eda48d6d1e1822cdfc23ccf77e60d1328e2b) by Ramiro Gómez).
- Add and use ui.highlight function. Fix typing issues and code formatting. ([0b47514](https://github.com/yaph/charla/commit/0b475149d4dc5ad2db5a961cc5ff5424e57bc260) by Ramiro Gómez).
- Add abstract add_context method and make add_message not abstract. ([17cdd18](https://github.com/yaph/charla/commit/17cdd18a30e175963c8d5b5c8fbf5416cabda15e) by Ramiro Gómez).
- Add --continue-chat option to continue a previous chat. ([4ed9bc6](https://github.com/yaph/charla/commit/4ed9bc6a724e4f76b57ba8152036f554b30afef5) by Ramiro Gómez).

### Changed

- Change paths ([bb46199](https://github.com/yaph/charla/commit/bb46199d70627fe01e28c42db5eb2dcd88a9bbdb) by Ramiro Gómez).
- Change default chat file format to JSON. Change API chat requests to not stream and render Markdown in responses. Return response text in generate method. ([baeff0e](https://github.com/yaph/charla/commit/baeff0ec0c8175368bc443d642408eaca54eeef9) by Ramiro Gómez).

## [2.3.0](https://github.com/yaph/charla/releases/tag/2.3.0) - 2025-10-25

<small>[Compare with 2.2.1](https://github.com/yaph/charla/compare/2.2.1...2.3.0)</small>

### Added

- Add think argument/setting for Ollama models that support it. ([e058c3d](https://github.com/yaph/charla/commit/e058c3d66cc4a0e97c5891400209c900b3b50db7) by Ramiro Gómez).
- Add support for Ollama cloud models. Use deque for context and chat API in Ollama client. ([300bd0a](https://github.com/yaph/charla/commit/300bd0adad09ec9b38952ce3696ef6559260027f) by Ramiro Gómez).
- Add api example ([9d1db19](https://github.com/yaph/charla/commit/9d1db195d68186c8ca593a52251825989f18e505) by Ramiro Gómez).

### Fixed

- Fix KeyError: context is None when using Ollama cloud models. ([cb065f4](https://github.com/yaph/charla/commit/cb065f417c973e6b3bbda54df13847ffb23bc277) by Ramiro Gómez).

## [2.2.1](https://github.com/yaph/charla/releases/tag/2.2.1) - 2025-08-05

<small>[Compare with 2.2.0](https://github.com/yaph/charla/compare/2.2.0...2.2.1)</small>

## [2.2.0](https://github.com/yaph/charla/releases/tag/2.2.0) - 2025-01-16

<small>[Compare with 2.1.0](https://github.com/yaph/charla/compare/2.1.0...2.2.0)</small>

### Added

- Add save argument to settings subcommand. ([f00bf60](https://github.com/yaph/charla/commit/f00bf6061791c46ddb34137b6af3bc12777f93ad) by Ramiro Gómez).

### Removed

- Remove .charla.json from git ([6e7a39f](https://github.com/yaph/charla/commit/6e7a39fe4413781f8811224f0798e0a75f3f05ec) by Ramiro Gómez).

## [2.1.0](https://github.com/yaph/charla/releases/tag/2.1.0) - 2024-12-13

<small>[Compare with 2.0.0](https://github.com/yaph/charla/compare/2.0.0...2.1.0)</small>

### Added

- Add support for local settings file. ([87e8387](https://github.com/yaph/charla/commit/87e8387f424e5008575cd8a06a10cdea7fc2b2bf) by Ramiro Gómez).

### Removed

- Remove unused import. ([35b6ba5](https://github.com/yaph/charla/commit/35b6ba506bd5e7ccf6225ccf37e151b49ff9c17c) by Ramiro Gómez).
- Remove isinstance checks to prevent errors resulting from type changes. ([65a0005](https://github.com/yaph/charla/commit/65a0005ffccf2c869e333913b5b451bdb78408d2) by Ramiro Gómez).

## [2.0.0](https://github.com/yaph/charla/releases/tag/2.0.0) - 2024-10-16

<small>[Compare with 1.2.0](https://github.com/yaph/charla/compare/1.2.0...2.0.0)</small>

### Added

- Add CLI help text. ([42cdd55](https://github.com/yaph/charla/commit/42cdd55d395a1cd67c0b8d4786222a59fb2b89b9) by Ramiro Gómez).
- Add message_limit setting to limit number of messages sent to GitHub Models service. Add kwargs to Client constructors. Use deque for automatically managing context (number of messages) for GitHub Models. Update project info. ([818b07f](https://github.com/yaph/charla/commit/818b07f80aa070f296fd20b96b3443543e0af815) by Ramiro Gómez).
- Add CLI test. ([c48ec68](https://github.com/yaph/charla/commit/c48ec686c53b57e77c5b49b9a01c9308ed1dd3e1) by Ramiro Gómez).
- Add tests for client classes. ([05be788](https://github.com/yaph/charla/commit/05be788ef644e94ed2fabf7b9ad4b840f16b42e7) by Ramiro Gómez).
- Add todos. ([5e65e47](https://github.com/yaph/charla/commit/5e65e4799325d00a13e2c0edd48f0f6d1d77fce4) by Ramiro Gómez).
- Add support for Github models. Add provider setting. Add client module with clients for ollama and azure. ([d7b7359](https://github.com/yaph/charla/commit/d7b73593f584aefe299df5f91cc7c05a84193cd7) by Ramiro Gómez).

### Fixed

- Fix linting issues. ([05f147b](https://github.com/yaph/charla/commit/05f147b826f846f2a8fe5890a42b3589a72b3082) by Ramiro Gómez).
- Fix import and test. Add dependencies. ([95d2375](https://github.com/yaph/charla/commit/95d2375ea54b42f234b697df5d361b3fc1d1bcae) by Ramiro Gómez).
- Fix git command. ([d0ea71c](https://github.com/yaph/charla/commit/d0ea71c580d87d6314b2beccbc77f6c1ec2face5) by Ramiro Gómez).

### Changed

- Change Configuration to Settings. ([37a6cdc](https://github.com/yaph/charla/commit/37a6cdc7c59669418a248d3842447ff864787cd0) by Ramiro Gómez).
- Change sample config. ([7eb589c](https://github.com/yaph/charla/commit/7eb589c5698223d0bb98d07a780f1688039ca315) by Ramiro Gómez).

### Removed

- Remove dataclass and write __init__ method. Only call add_message in Client classes. ([4ac0d3b](https://github.com/yaph/charla/commit/4ac0d3bd95817887cf8df611e209721fc202e147) by Ramiro Gómez).
- Remove obsolete file. ([45a91c1](https://github.com/yaph/charla/commit/45a91c1d40c05a1a4d6151dfd0161d107d25f6f1) by Ramiro Gómez).
- Remove models sub command, model_list and available_models functions. Remove check for available models and unused code. Bump version. ([531b125](https://github.com/yaph/charla/commit/531b1258b074b86d3cf72855410ad9101b36adf4) by Ramiro Gómez).

## [1.2.0](https://github.com/yaph/charla/releases/tag/1.2.0) - 2024-07-24

<small>[Compare with 1.1.0](https://github.com/yaph/charla/compare/1.1.0...1.2.0)</small>

### Added

- Add commands to release task. ([f1a2634](https://github.com/yaph/charla/commit/f1a2634d14aa2d879adfb5f3988c6a0a600cce15) by Ramiro Gómez).
- Add info to help. ([428fd77](https://github.com/yaph/charla/commit/428fd7791b77f96c8863931582952157bc411e82) by Ramiro Gómez).
- Add type info. ([db33e43](https://github.com/yaph/charla/commit/db33e43bed2ede04f43379abe69cdbb34bc92c8a) by Ramiro Gómez).
- Add support for opening web pages. ([d0f6431](https://github.com/yaph/charla/commit/d0f6431631bcdccc7c5f2d177af7f763bbb1aa2a) by Ramiro Gómez).
- Add and improve documentation. ([849f4f2](https://github.com/yaph/charla/commit/849f4f2f0e8a08ad5aa4ec75f60ede100b7f2185) by Ramiro Gómez).
- Add CTRL-O keybinding to load content from a file into prompt. ([0a5bc98](https://github.com/yaph/charla/commit/0a5bc9819ce462991fd40621757187e57c076d87) by Ramiro Gómez).

### Fixed

- Fix linting issues. Add tests. ([485cf49](https://github.com/yaph/charla/commit/485cf497d0451520cf16b2799d8225637d94a24a) by Ramiro Gómez).
- Fix import and formatting. ([e722f26](https://github.com/yaph/charla/commit/e722f2694864ebab31984dc8868504ee8d5c4e60) by Ramiro Gómez).

## [1.1.0](https://github.com/yaph/charla/releases/tag/1.1.0) - 2024-07-12

<small>[Compare with 1.0.0](https://github.com/yaph/charla/compare/1.0.0...1.1.0)</small>

### Added

- Add CHANGELOG.md and generate it in publish task. Edit features. Bump version. ([57c8231](https://github.com/yaph/charla/commit/57c8231888f5a0747a05050c1dc8cbd7acda9626) by Ramiro Gómez).
- Add hatch scripts ([4341099](https://github.com/yaph/charla/commit/4341099c1c7f63ca53e322250c515b63e8c104c0) by Ramiro Gómez).
- Add multiline setting Less restrictive type annotations Add test_configy.py ([f26a30e](https://github.com/yaph/charla/commit/f26a30e46214a1a81ec0e1319333d747cba4e903) by Ramiro Gómez).
- Add models sub command to show info about models. Simplify settings sub command. ([1b68bd4](https://github.com/yaph/charla/commit/1b68bd46ec711d4531b9de7e7b8bac22f2d19baa) by Ramiro Gómez).

### Fixed

- Fix typing issues Rename env ([b09b5b0](https://github.com/yaph/charla/commit/b09b5b0df5aff716af8c9b4cc3340671db468d16) by Ramiro Gómez).
- Fix and ignore linting errors ([5af18a3](https://github.com/yaph/charla/commit/5af18a34462b6ddc868fa55dcb4f2c9dc6411801) by Ramiro Gómez).

### Removed

- Remove todo ([f5edef7](https://github.com/yaph/charla/commit/f5edef75b6499ac4a7232885c6f979a735f50e48) by Ramiro Gómez).
- Remove repeated settings processing. Add settings sub command. ([dc34e4d](https://github.com/yaph/charla/commit/dc34e4d2f3718c0f63b3f3a6cfeb03eeccd64ae3) by Ramiro Gómez).
- Remove todo and add more info ([9aec9ff](https://github.com/yaph/charla/commit/9aec9fff0595af7e84afa41304b689caf19fbae3) by Ramiro Gómez).
- Remove __name__ attribute Improve code ([4c78ae9](https://github.com/yaph/charla/commit/4c78ae93e11b7c715acc649b7a31c064e5fc0295) by Ramiro Gómez).

## [1.0.0](https://github.com/yaph/charla/releases/tag/1.0.0) - 2024-06-28

<small>[Compare with first commit](https://github.com/yaph/charla/compare/b7f1493840aab4b017d49cb55749fe4b50156275...1.0.0)</small>

### Added

- Add development documentation. Handle keyboard interrupt. Remove rich dependency. Add todo.md ([d18dc32](https://github.com/yaph/charla/commit/d18dc32c8392795073a7122a71e7b35cf0c1d225) by Ramiro Gómez).
- Add files for PyPI project. Move logic to util.py ([01be6de](https://github.com/yaph/charla/commit/01be6de6d2c52c6cc0946eefea8b22fb7ba2387f) by Ramiro Gómez).
- Add README ([b9fc3e7](https://github.com/yaph/charla/commit/b9fc3e70cbf5f80d1056b73f4186c27663a0c0bd) by Ramiro Gómez).

### Fixed

- Fix syntax ([1c683c3](https://github.com/yaph/charla/commit/1c683c3b6ba66f6707e2d24b53e42d1219cf6223) by Ramiro Gómez).
- Fix model check after type change ([05808ed](https://github.com/yaph/charla/commit/05808ed893711dc8353324aaaa70fb1bbf676c5e) by Ramiro Gómez).
- Fix test ([16d8664](https://github.com/yaph/charla/commit/16d8664682a055c4ed86ee3c3a0357728b189937) by Ramiro Gómez).
- Fix import ([74af167](https://github.com/yaph/charla/commit/74af167b51787ae2f1591629ec7007ad2489172e) by Ramiro Gómez).

