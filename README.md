# Asgard

A Claude Code **plugin marketplace** — the realm that houses the tools.
Each plugin is a self-contained subdirectory; the root
`.claude-plugin/marketplace.json` lists them all.

## Plugins

| Plugin | Description |
|---|---|
| [`mimisbrunnr`](./mimisbrunnr) | Local RAG + expert-agent MCP system (fully local embeddings). |

## Layout

```
Asgard/                          # git root = the marketplace
├── .claude-plugin/
│   └── marketplace.json         # lists every plugin (each with its own source subdir)
├── mimisbrunnr/
│   └── .claude-plugin/plugin.json
└── <future-plugin>/
    └── .claude-plugin/plugin.json
```

## Adding a plugin

1. Create a top-level `<plugin>/` directory containing its own
   `.claude-plugin/plugin.json` (and `.mcp.json`, `skills/`, etc. as needed).
2. Add an entry to `.claude-plugin/marketplace.json` with
   `"source": "./<plugin>"`.

Naming follows Norse mythology: **Asgard** is the home of the gods; each plugin
is one of them (e.g. *Mímisbrunnr*, the well of wisdom at a root of Yggdrasil).
