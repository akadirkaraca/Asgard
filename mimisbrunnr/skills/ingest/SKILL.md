---
name: ingest
description: Ingest a domain expert's declared sources into the local vector DB. Use when the user runs `/ingest <expert>`, or asks to index/embed/refresh an expert's sources/knowledge base. Reads the expert's sources.yaml, fetches Drive/NotebookLM sources through their MCPs, and stores chunked embeddings locally so the expert can be answered with retrieval (M3).
---

# /ingest — index an expert's sources into the local RAG store

**Arguments:** `<expert-name>`

Populate the local vector DB with the sources an expert declares in its
`sources.yaml`. The mimisbrunnr server cannot reach Google Drive / NotebookLM
itself (an MCP server cannot call another), so **you** fetch remote content and
push it in; the server does chunking, embedding, dedup and storage. Sources are
stored **source-addressed**, so a source shared by several experts is embedded
only once, and unchanged sources are skipped on re-runs.

## Steps

1. **Load the declaration.** Call `mcp__mimisbrunnr__get_sources` with the expert
   name.
   - If `found` is false → the expert package isn't installed. Tell the user to
     run `/expert <name> ...` first (which downloads it), then re-run `/ingest`.
   - Otherwise read `drive_folders`, `drive_files`, `notebooklm`, `local_dirs`.

2. **Local dirs (server-side).** If `local_dirs` is non-empty, call
   `mcp__mimisbrunnr__ingest_local` with the expert name and the returned
   `sources_yaml`. The server reads those files directly — you do nothing else
   for them.

3. **Resolve remote source refs.** Build one list of refs for the sources you
   must fetch. **Google Drive is the primary source; NotebookLM is equally
   important, handled the same way through its own MCP.**
   - For each `drive_folders[].id`: use the Google Drive MCP `search_files` to
     list files **recursively** under that folder.
   - Add each `drive_files[].id` directly.
   - For each `drive` file, get its `id`, `name`, `mimeType` and **`modifiedTime`**
     (via `get_file_metadata` / the listing). The ref is:
     `{source_id: <file id>, version: <modifiedTime>, kind: "drive", title: <name>, mime: <mimeType>}`.
   - For each `notebooklm` entry: use the **notebooklm-mcp** (if the user has it
     connected) to enumerate the notebook's sources/notes. Ref:
     `{source_id: <notebook or source id>, version: <last-modified if available>, kind: "notebooklm", title: <name>}`.
     If no notebooklm MCP is connected, skip these and tell the user to connect
     it, but continue with Drive.

4. **Plan.** Call `mcp__mimisbrunnr__ingest_plan` with the expert and the full
   `sources` ref list. It links already-current sources immediately and returns
   `to_fetch` (ids that are new or changed). **Only fetch those.**

5. **Fetch + push each `to_fetch` id.**
   - **Drive plain files** (Markdown, txt, code, etc.): `download_file_content`
     and **base64-decode** to get the exact bytes as text — do NOT use
     `read_file_content` (it mangles content).
   - **Native Google Docs/Sheets/Slides**: use the Drive MCP's export/read path
     that returns **plain text** (they have no raw bytes to download).
   - **NotebookLM**: export the source/note text via the notebooklm-mcp.
   - Then call `mcp__mimisbrunnr__ingest_source` with `expert`, `source_id`,
     `text` (the decoded plain text), `kind`, `version`, `title`, `mime`. The
     server chunks, embeds and stores it. If `version` was unavailable, identical
     content is still deduped by hash (`action: reused-hash`).

6. **Report.** Summarize per-source `action`s (`embedded` / `replaced` /
   `reused-hash` / `current`) and the final index counts from
   `mcp__mimisbrunnr__status`.

## Notes

- **Skip nothing silently.** If a Drive folder id is empty or a file can't be
  fetched, say so per source; don't drop it quietly.
- Re-running `/ingest` is cheap: current sources are skipped and only changed
  ones are re-embedded. Run it again after editing sources on Drive.
- First run downloads the embedding model (~2.2 GB, multilingual-e5-large) once;
  after that everything is offline.
- To remove an expert's sources from the store, use
  `mcp__mimisbrunnr__deindex_expert` (keeps sources still used by other experts).
