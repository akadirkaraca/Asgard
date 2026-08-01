"""FastMCP server entry point (stdio transport).

M0: ``status`` (health/config check).
M1: ``list_experts`` / ``get_expert`` / ``install_expert`` — the LOCAL half of
the "use local expert if present, else download once from Drive" flow. The Drive
download itself is done by the ``/expert`` skill via the Google Drive MCP, since
one MCP server cannot call another.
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
    return {
        "server": "mimisbrunnr",
        "version": __version__,
        "milestone": "M1 — experts (persona only, no RAG yet)",
        "config": {
            "db_path": str(cfg.db_path),
            "db_exists": cfg.db_path.exists(),
            "experts_dir": str(cfg.experts_dir),
            "experts_dir_exists": cfg.experts_dir.exists(),
            "embed_model": cfg.embed_model,
            "drive_folder_set": cfg.drive_folder is not None,
        },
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


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
