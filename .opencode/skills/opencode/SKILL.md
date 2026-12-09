---
name: opencode
description: Use this skill for any question about OpenCode itself, including how OpenCode works, using or configuring it, migrating from V1 to V2, troubleshooting it, developing plugins or integrations, using the OpenCode SDK, clients, server, or API, and contributing to the OpenCode codebase. Also use it for OpenCode agents, commands, skills, tools, permissions, MCP servers, providers, models, themes, keybinds, formatters, the CLI, TUI, desktop app, and web app.
---

# OpenCode

This is an index of core OpenCode concepts. Before answering a question or
editing config, fetch the linked page at <https://opencode.ai/docs/> and use it
as the source of truth. Follow links from that page for detail, or fetch
<https://opencode.ai/docs/llms.txt> to find the right page.

## Version policy

Answer for OpenCode V2. Use <https://opencode.ai/docs/> for V2, and do not use
web search when the V2 docs cover the question. Consult
<https://opencode.ai/v1/docs/> (V1) only when the user asks about V1 or as
migration input, and still produce V2 output unless they ask for V1.
<https://opencode.ai/config.json> still accepts deprecated V1 fields; never
recommend fields it marks deprecated. If V2 docs are missing or contradictory,
say so instead of falling back to V1.

## CLI

Terminal and TUI preferences (`run`, `mini`, themes, input, sessions, tabs,
diffs, alerts, keybindings, terminal plugins, debugging) live in global
`~/.config/opencode/cli.json` (or `$XDG_CONFIG_HOME/opencode/cli.json`).
There is no project-local CLI config. `OPENCODE_CLI_CONFIG_CONTENT` merges
inline JSON over it. Most settings are also under `Ctrl+P` → **Open settings**.

## OpenCode configuration

Server and project configuration uses JSON or JSONC with the published schema:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
}
```

Global config lives at `~/.config/opencode/opencode.json(c)`. Project config
lives in any directory as `opencode.json(c)` or `.opencode/opencode.json(c)`.
Discovery walks from the filesystem root down to the current Location directory,
merging direct `opencode.json(c)` files first, then `.opencode/opencode.json(c)`
files — so any `.opencode` config overrides any direct config, and both
override global config.

Common fields: `model`, `default_agent`, `permissions`, `agents`,
`commands`, `plugins`, `providers`, `mcp`, `skills`, `instructions`,
`references`, `formatter`, `lsp`.

Config changes apply live without a restart; OpenCode watches config files and
reloads agents, commands, skills, MCP servers, and plugins on save.
