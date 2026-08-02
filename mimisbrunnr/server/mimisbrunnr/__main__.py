"""FastMCP server entry point (stdio transport).

M0: ``status`` (health/config check).
M1: ``list_experts`` / ``get_expert`` / ``install_expert`` — the LOCAL half of
the "use local expert if present, else download once from Drive" flow. The Drive
download itself is done by the ``/expert`` skill via the Google Drive MCP, since
one MCP server cannot call another.
M2: ``ingest_plan`` / ``ingest_source`` / ``ingest_local`` / ``deindex_expert`` /
``search`` — source-addressed ingestion into the local vector DB. Remote sources
(Drive/NotebookLM) are fetched by the skill and pushed in; ``local_dirs`` are
read server-side. See ``ingest`` and ``store`` for the design.
"""

from __future__ import annotations

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from . import __version__, experts
from .config import Config
from .security import FrontmatterError

mcp = FastMCP("mimisbrunnr")


@mcp.tool
def status() -> dict:
    """Report mimisbrunnr's health and resolved configuration."""
    cfg = Config.load()
    # Report index counts only if a DB already exists — don't create one (and pull
    # in the embedding stack) just to answer a health check.
    index: dict | None = None
    if cfg.db_path.exists():
        try:
            from .store import Store

            index = Store.open().counts()
        except Exception as exc:  # missing dep / corrupt db — surface, don't crash
            index = {"error": str(exc)}
    return {
        "server": "mimisbrunnr",
        "version": __version__,
        "milestone": "M2 — ingestion + vector DB",
        "config": {
            "db_path": str(cfg.db_path),
            "db_exists": cfg.db_path.exists(),
            "experts_dir": str(cfg.experts_dir),
            "experts_dir_exists": cfg.experts_dir.exists(),
            "embed_model": cfg.embed_model,
            "drive_folder_set": cfg.drive_folder is not None,
        },
        "index": index,
        "agents_dir": str(experts.agents_dir()),
        "installed_experts": experts.list_installed(),
    }


@mcp.tool
def list_experts() -> dict:
    """List experts already installed locally (as project subagents)."""
    cfg = Config.load()
    return {
        "installed": experts.list_installed(),
        "agents_dir": str(experts.agents_dir()),
        "experts_cache": str(cfg.experts_dir),
    }


@mcp.tool
def get_expert(name: str) -> dict:
    """Check whether an expert is available locally, else describe how to fetch it.

    If ``installed`` is true the caller should delegate straight to the ``name``
    subagent. Otherwise the ``/expert`` skill should download
    ``<drive_folder>/<drive_relative_path>`` (agent.md + sources.yaml) from the
    Google Drive MCP and pass the contents to ``install_expert``.
    """
    cfg = Config.load()
    installed = experts.is_installed(name)
    return {
        "name": name,
        "installed": installed,
        "agent_path": str(experts.agent_file(name)) if installed else None,
        "next": "delegate" if installed else "download",
        "drive_folder": cfg.drive_folder,
        "drive_relative_path": f"experts/{name}/",
        "expected_files": ["agent.md", "sources.yaml"],
    }


@mcp.tool
def install_expert(
    name: str, agent_md: str, sources_yaml: str | None = None
) -> dict:
    """Validate and install a downloaded expert package locally.

    ``agent_md`` is the raw contents of the expert's agent.md; ``sources_yaml``
    is optional (used from M2). Fails loudly if the frontmatter is malformed or
    requests tools outside the allowlist.
    """
    try:
        return experts.install(name, agent_md, sources_yaml)
    except FrontmatterError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool
def get_sources(expert: str) -> dict:
    """Return an installed expert's sources.yaml declaration for ingestion.

    The ``/ingest`` skill calls this first to learn which Drive folders/files and
    NotebookLM notebooks to fetch (and any ``local_dirs`` to hand to
    ``ingest_local``). ``found`` is false if the expert package isn't cached yet.
    """
    from . import ingest

    raw = experts.read_sources(expert)
    if raw is None:
        return {"expert": expert, "found": False, "sources_yaml": None, "sources": {}}
    parsed = ingest.parse_sources(raw)
    return {
        "expert": expert,
        "found": True,
        "sources_yaml": raw,
        "sources": parsed,
        "drive_folders": parsed.get("drive_folders") or [],
        "drive_files": parsed.get("drive_files") or [],
        "notebooklm": parsed.get("notebooklm") or [],
        "local_dirs": parsed.get("local_dirs") or [],
    }


@mcp.tool
def ingest_plan(expert: str, sources: list[dict]) -> dict:
    """Decide which of an expert's declared sources need (re)fetching.

    ``sources`` is a list of ``{source_id, version?, kind?, title?, mime?}`` — the
    refs the skill gathered from the Drive/NotebookLM MCP. Sources already indexed
    at the same version are linked to the expert immediately and returned under
    ``reused``; the rest come back under ``to_fetch``. The skill then downloads
    only ``to_fetch`` and pushes each through ``ingest_source``.
    """
    from . import ingest

    return ingest.plan(expert, sources)


@mcp.tool
def ingest_source(
    expert: str,
    source_id: str,
    text: str,
    kind: str = "drive",
    version: str | None = None,
    title: str = "",
    mime: str = "",
) -> dict:
    """Chunk, embed and store one fetched source, then link it to the expert.

    ``text`` is the source's decoded plain-text content (the skill fetches remote
    sources via the Drive/NotebookLM MCP). ``version`` is the source's revision
    (Drive ``modifiedTime``/``md5Checksum``); when absent, identical content is
    still deduped by hash. Returns ``{source_id, num_chunks, action}``.
    """
    from . import ingest

    return ingest.ingest_text(expert, source_id, text, kind, version, title, mime)


@mcp.tool
def ingest_local(expert: str, sources_yaml: str) -> dict:
    """Ingest an expert's ``local_dirs`` sources fully server-side.

    Reads text files on this machine directly (no skill/Drive round-trip). Pass
    the expert's raw sources.yaml; only its ``local_dirs`` section is used.
    """
    from . import ingest

    return ingest.ingest_local_dirs(expert, ingest.parse_sources(sources_yaml))


@mcp.tool
def deindex_expert(expert: str) -> dict:
    """Remove an expert's source memberships and prune now-orphaned chunks.

    A source still referenced by another expert is kept; only sources with zero
    remaining referrers have their chunks + manifest deleted.
    """
    from .store import Store

    return Store.open().unlink_expert(expert)


@mcp.tool
def search(expert: str, query: str, k: int = 8, hybrid: bool = True) -> dict:
    """Retrieve the chunks most relevant to a query within an expert's sources.

    Vector search by default; ``hybrid`` also blends BM25 full-text scoring. This
    is the retrieval primitive the expert subagent uses to ground its answer (M3).
    """
    from . import embed
    from .store import Store

    store = Store.open()
    qv = embed.embed_query(query)
    hits = store.search(expert, qv, query_text=query if hybrid else None, k=k)
    return {"expert": expert, "query": query, "hits": hits}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
