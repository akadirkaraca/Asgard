---
name: expert
description: Consult a named domain expert. Use when the user runs `/expert <name> <question>`, or asks to ask/route/consult a specific expert (e.g. "ask the SLAM expert ..."). Ensures the expert subagent is installed locally — downloading it once from Google Drive if missing — then delegates the question to that subagent.
---

# /expert — consult a domain expert

**Arguments:** `<expert-name> <question>`

Route a question to a domain expert. If the expert exists locally, use it; if
not, download it once from Google Drive, install it, then use it. In M1 the
expert answers **from its persona only** — RAG retrieval over sources is added
in M3.

## Steps

1. **Check locally.** Call `mcp__mimisbrunnr__get_expert` with the expert name.
   - If `installed` is `true` → go to step 4.
   - If `installed` is `false` → continue to step 2 (download).

2. **Download from Google Drive.** Using the connected Google Drive MCP:
   - Locate the expert folder. The response's `drive_folder` +
     `drive_relative_path` tell you where to look (e.g. the configured Drive
     folder, then `experts/<name>/`). Use `search_files` to find the
     `<name>` folder, then `agent.md` (and `sources.yaml` if present) inside it.
   - **Fetch each file with `download_file_content` and base64-decode it** — do
     NOT use `read_file_content`, which escapes Markdown and mangles the `---`
     frontmatter, breaking installation. `download_file_content` returns the
     exact bytes.
   - If you cannot find the expert on Drive, stop and tell the user the exact
     path you searched, so they can confirm the layout.

3. **Install.** Call `mcp__mimisbrunnr__install_expert` with `name`, the
   `agent_md` contents, and `sources_yaml` if you fetched it.
   - If it fails with a tool-allowlist error, **STOP** and report the offending
     tools to the user — do not try to work around it. The package is untrusted.
   - If the result has `requires_restart: true`, the expert was just written but
     Claude Code only loads subagents at **session start**. **STOP** and tell the
     user to restart `claude`, then re-run `/expert <name> <question>`. Do NOT
     attempt to delegate this session — the subagent is not yet callable.

4. **Delegate to the subagent.** Only when the expert was already installed
   (`get_expert` returned `installed: true`, i.e. loaded at this session's start):
   invoke the subagent named `<name>` with the user's question and return its
   answer, attributed to the expert.

## Notes

- Downloading happens **once** per machine; subsequent calls use the local copy.
- Subagents are loaded at session start, **not** hot-reloaded. A freshly
  downloaded expert becomes callable only after restarting `claude`.
- Never edit the downloaded `agent.md` to bypass the tool allowlist.
