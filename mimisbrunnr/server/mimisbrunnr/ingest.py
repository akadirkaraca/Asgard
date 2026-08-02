"""Ingestion orchestration (M2).

The mimisbrunnr server cannot reach Google Drive / NotebookLM (an MCP server
cannot call another MCP), so remote sources are fetched by the ingest skill and
their bytes pushed back in via ``ingest_text``. Only ``local_dirs`` — which live
on this same machine — are read end-to-end server-side here.

Flow for remote sources:
1. skill lists source refs (id + version) via the Drive/NotebookLM MCP,
2. ``plan`` marks each ref reuse-vs-fetch (reused ones are linked immediately),
3. skill downloads only the ``to_fetch`` ids and calls ``ingest_text`` per file.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import yaml

from . import chunking, embed
from .store import Store

# Text-like files ingested from local_dirs. Binary formats (PDF, docx) are out of
# M2 scope — route those through Drive where the skill can export text.
TEXT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".rst", ".org", ".tex",
    ".py", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv",
    ".html", ".htm", ".xml",
}


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_sources(sources_yaml: str) -> dict:
    """Return the ``sources:`` mapping from a sources.yaml document."""
    data = yaml.safe_load(sources_yaml) or {}
    return data.get("sources") or {}


def _ingest(
    store: Store,
    expert: str,
    source_id: str,
    text: str,
    version: str | None,
    title: str,
    mime: str,
) -> dict:
    chunks = chunking.chunk(text)
    vectors = embed.embed_passages(chunks)
    res = store.replace_source(
        source_id, version, _hash(text), chunks, vectors, title=title, mime=mime
    )
    store.link(expert, source_id)
    return {"source_id": source_id, **res}


def ingest_text(
    expert: str,
    source_id: str,
    text: str,
    kind: str = "drive",
    version: str | None = None,
    title: str = "",
    mime: str = "",
) -> dict:
    """Chunk, embed and store one fetched source, then link it to the expert.

    ``kind`` (drive|notebooklm|local) documents provenance for the skill; storage
    is provenance-agnostic. Returns ``{source_id, num_chunks, action}``.
    """
    return _ingest(Store.open(), expert, source_id, text, version, title, mime)


def plan(expert: str, sources: list[dict]) -> dict:
    """Split declared source refs into reuse-vs-fetch.

    ``sources``: list of ``{source_id, version?, kind?, title?, mime?}``. A source
    already ingested at the same non-empty version is linked to the expert right
    away (``reused``); everything else is returned in ``to_fetch`` for the skill
    to download and push through ``ingest_text``.
    """
    store = Store.open()
    to_fetch: list[str] = []
    reused: list[str] = []
    for ref in sources:
        source_id = ref["source_id"]
        version = ref.get("version")
        if store.source_is_current(source_id, version):
            store.link(expert, source_id)
            reused.append(source_id)
        else:
            to_fetch.append(source_id)
    return {"expert": expert, "to_fetch": to_fetch, "reused": reused}


def ingest_local_dirs(expert: str, sources: dict) -> dict:
    """Ingest every text file under the expert's declared ``local_dirs``.

    Fully server-side (same machine). Files unchanged since last ingest (matched
    by mtime) are skipped; changed ones are re-embedded. Returns per-file results.
    """
    store = Store.open()
    results: list[dict] = []
    for entry in sources.get("local_dirs") or []:
        path = entry.get("path") if isinstance(entry, dict) else entry
        if not path:
            continue
        base = Path(os.path.expanduser(os.path.expandvars(str(path)))).resolve()
        if not base.exists():
            results.append({"path": str(base), "error": "not found"})
            continue
        for f in sorted(base.rglob("*")):
            if not (f.is_file() and f.suffix.lower() in TEXT_EXTENSIONS):
                continue
            source_id = str(f.resolve())
            version = str(f.stat().st_mtime_ns)
            if store.source_is_current(source_id, version):
                store.link(expert, source_id)
                results.append({"source_id": source_id, "action": "current"})
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
            results.append(
                _ingest(store, expert, source_id, text, version, f.name, "text/plain")
            )
    return {"expert": expert, "ingested": results}
