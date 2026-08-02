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

> **Status: M2 (ingestion + vector DB).** Ask a named expert via `/expert` (it is
> downloaded once from Google Drive, validated, and installed as a subagent).
> With `/ingest <expert>` its declared `sources.yaml` sources are fetched,
> chunked and embedded into a **local** vector DB — source-addressed, so a source
> shared by several experts is embedded once and unchanged sources are skipped on
> re-runs. Retrieval is exposed via the `search` tool; wiring it into the
> expert's answer at query time is **M3**.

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

## Ingestion (M2)

Once an expert is installed, index the sources it declares in `sources.yaml`:

```
/ingest <expert-name>
```

The `/ingest` skill reads the declaration via `get_sources`, then:

1. **`local_dirs`** are read **server-side** (`ingest_local`) — text files on this
   machine, no round-trip.
2. **Drive / NotebookLM** sources are fetched by the skill through their MCPs
   (Drive is primary; NotebookLM is equally first-class). It calls `ingest_plan`
   to skip sources already current, then pushes each new/changed one via
   `ingest_source`.

The server chunks (chonkie, token-based), embeds (multilingual-e5-large, local
CPU) and stores into LanceDB. Storage is **source-addressed**:

- a source shared by several experts is embedded **once** (`expert_sources` maps
  experts → sources; `chunks` are keyed by source);
- unchanged sources are skipped by version, and identical bytes are deduped by
  content hash even when a version isn't available;
- `deindex_expert` drops an expert's memberships and prunes only the sources no
  other expert still references.

Retrieval is available now via the `search` tool (vector + optional BM25 hybrid,
scoped to an expert's sources); grounding the expert's answer with it at query
time lands in **M3**.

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
│   ├── expert/SKILL.md     # /expert — consult a named expert
│   └── ingest/SKILL.md     # /ingest — index an expert's sources into the vector DB
├── hooks/                  # optional auto-enhance hook (post-v1)
└── examples/
    └── experts/            # ready-to-upload expert templates
```
