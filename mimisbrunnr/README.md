# mimisbrunnr

Local RAG + expert-agent system for Claude Code.

Named after **Mímisbrunnr** (Mímir's well), the Norse source of wisdom: your
Google Drive / NotebookLM sources flow in, distilled expert answers flow out —
**fully local**, with no cloud embedding API.

- **Embedding / search / storage run offline.** Only source fetching and the
  one-time model download touch the network.
- Experts are Claude Code **subagents** with an expert persona. Ask
  `@<expert>` a question and mimisbrunnr augments it with retrieved context.
- Distributed as a **Claude Code plugin** — install in two commands.

> **Status: M1 (experts, persona only).** You can ask a named expert via the
> `/expert` skill; if the expert isn't installed locally it is downloaded once
> from Google Drive, validated, and installed as a Claude Code subagent. RAG
> retrieval over sources is **not** wired yet — it arrives in M2 (ingestion +
> vector DB) and M3 (retrieval at query time).

## Stack

| Concern    | Choice                                                    |
| ---------- | --------------------------------------------------------- |
| MCP server | Python + [FastMCP](https://github.com/jlowin/fastmcp) (stdio) |
| Embedding  | fastembed / **multilingual-e5-large** (1024-dim, torch-free ONNX, CPU) |
| Vector DB  | **LanceDB** (embedded, hybrid BM25 + vector)             |
| Chunking   | chonkie (token-based recursive)                          |

> M0 only depends on `fastmcp`; the RAG dependencies are added in M2.

## Requirements

- Python ≥ 3.10 and [`uv`](https://docs.astral.sh/uv/) (provides `uvx`).
- Claude Code with plugin support.

## Install

```
/plugin marketplace add akadirkaraca/Asgard
/plugin install mimisbrunnr@asgard
```

mimisbrunnr ships inside the [**Asgard**](../) plugin marketplace monorepo; the
marketplace lives at the repo root and lists this plugin from `./mimisbrunnr`.

The MCP server is launched from the plugin folder via
`uvx --from ${CLAUDE_PLUGIN_ROOT}/server mimisbrunnr`.

### Verify (M0)

Once installed, ask Claude to call the `status` tool. It returns the server
version and the resolved configuration paths — if you see that, the plugin is
wired up correctly.

## Configuration

Everything user-specific is an environment variable. Defaults are applied when a
variable is unset.

| Variable                  | Default                | Purpose                                        |
| ------------------------- | ---------------------- | ---------------------------------------------- |
| `MIMISBRUNNR_DB_PATH`     | `~/.mimisbrunnr/db`    | Local LanceDB vector store (M2+).              |
| `MIMISBRUNNR_EXPERTS_DIR` | `~/.mimisbrunnr/experts` | Local cache of downloaded expert packages (M1+). |
| `MIMISBRUNNR_EMBED_MODEL` | `intfloat/multilingual-e5-large` | Embedding model, any fastembed-supported name (M2+). |
| `MIMISBRUNNR_DRIVE_FOLDER`| _(unset)_              | Google Drive folder holding the experts (M1+). |

Google auth (rclone OAuth / NotebookLM) is per-machine and manual; those steps
will be documented when M1/M2 land.

## Experts (M1)

An **expert** is a Claude Code subagent with a domain persona. Experts live on
Google Drive as small packages:

```
<MIMISBRUNNR_DRIVE_FOLDER>/
└── experts/
    └── <expert-name>/
        ├── agent.md       # subagent frontmatter + persona system prompt
        └── sources.yaml   # source declaration (used from M2; ignored in M1)
```

Ready-to-upload templates are in [`examples/experts/`](examples/experts) —
`robotic-arm-gripper-expert` and `slam-navigation-expert`.

### Asking an expert

```
/expert <expert-name> <question>
```

The `/expert` skill:

1. Calls `get_expert` — if the expert is already in `.claude/agents/`, it is used.
2. Otherwise it downloads `agent.md` (+ `sources.yaml`) from Drive via the Google
   Drive MCP and calls `install_expert`, which writes the subagent to
   `.claude/agents/`.
3. Delegates the question to the subagent.

Downloading happens **once** per machine. Note: Claude Code loads subagents only
at startup, so a **freshly installed** expert becomes callable after you restart
`claude` — `install_expert` returns `requires_restart: true` in that case.

### Security

Downloaded packages are untrusted. `install_expert` validates the agent
frontmatter and **rejects** any `tools:` entry outside the allowlist
(`mcp__mimisbrunnr__*`, `Read`, `Grep`, `Glob`) — a package cannot grant itself
Bash/Write/other MCP access.

### Access to Drive

M1 downloads experts through the **already-connected `claude.ai` Google Drive
MCP** (no extra install). A self-contained `rclone` path may be added in M2 for
bulk source ingestion.

## Repository layout

```
mimisbrunnr/                # one plugin inside the Asgard marketplace monorepo
├── .claude-plugin/
│   └── plugin.json         # plugin manifest (marketplace.json lives at the Asgard root)
├── .mcp.json               # MCP server definition (env-var parametric)
├── server/                 # FastMCP server (Python package: mimisbrunnr)
│   ├── pyproject.toml
│   └── mimisbrunnr/
├── agents/                 # (experts are installed into the project's .claude/agents at runtime)
├── skills/
│   └── expert/SKILL.md     # /expert — consult a named expert
├── hooks/                  # optional auto-enhance hook (post-v1)
└── examples/
    └── experts/            # ready-to-upload expert templates
```
