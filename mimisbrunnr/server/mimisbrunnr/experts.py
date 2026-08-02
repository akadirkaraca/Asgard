"""Local expert-package management (M1).

Experts are small packages that live on Google Drive as
``experts/<name>/agent.md`` (the persona) plus ``experts/<name>/sources.yaml``
(the source declaration, consumed from M2 onward). Downloading from Drive is
orchestrated by the ``/expert`` skill through the already-connected Google Drive
MCP — this module only handles the LOCAL side: reporting what is installed and
safely installing downloaded content as a project subagent.

NOTE: Claude Code snapshots its subagent registry at startup. A freshly written
``.claude/agents/<name>.md`` is NOT hot-reloaded into the running session — the
user must restart ``claude`` before the just-installed expert becomes callable.
(Verified 2026-08-01: an agent written mid-session is absent from the Agent
tool's available list until restart.)
"""

from __future__ import annotations

import os
from pathlib import Path

from .config import Config
from .security import normalize_tools, validate_frontmatter


def project_dir() -> Path:
    """Root of the project the server was launched in."""
    return Path(os.getenv("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()


def agents_dir() -> Path:
    """Project-level ``.claude/agents`` — where subagents are loaded from at
    the start of each ``claude`` session (not hot-reloaded mid-session)."""
    return project_dir() / ".claude" / "agents"


def agent_file(name: str) -> Path:
    return agents_dir() / f"{name}.md"


def cache_dir(cfg: Config, name: str) -> Path:
    """Canonical local copy of the full package (agent.md + sources.yaml)."""
    return cfg.experts_dir / name


def is_installed(name: str) -> bool:
    return agent_file(name).exists()


def read_sources(name: str) -> str | None:
    """Raw sources.yaml from the expert's cached package, or None if absent.

    The package is written to the experts cache by ``install`` (M1); its
    ``sources.yaml`` is what the M2 ingest flow consumes.
    """
    cfg = Config.load()
    p = cache_dir(cfg, name) / "sources.yaml"
    return p.read_text(encoding="utf-8") if p.exists() else None


def list_installed() -> list[str]:
    d = agents_dir()
    if not d.exists():
        return []
    return sorted(p.stem for p in d.glob("*.md"))


def install(name: str, agent_md: str, sources_yaml: str | None = None) -> dict:
    """Validate and write a downloaded expert package locally.

    Writes the subagent to ``.claude/agents/<name>.md`` and keeps a canonical
    copy of the whole package in the experts cache. Raises ``FrontmatterError``
    on schema/allowlist violations.

    Claude Code loads subagents only at session start, so a freshly installed
    expert is NOT callable until ``claude`` is restarted. The return value flags
    this via ``requires_restart`` and a user-facing warning.
    """
    cfg = Config.load()
    fm = validate_frontmatter(agent_md)  # raises on allowlist / schema violation

    warnings: list[str] = []
    fm_name = str(fm.get("name"))
    if fm_name != name:
        warnings.append(
            f"frontmatter name '{fm_name}' differs from requested '{name}'; "
            f"installed as '{name}'."
        )

    adir = agents_dir()
    adir.mkdir(parents=True, exist_ok=True)
    af = agent_file(name)
    was_present = af.exists()
    af.write_text(agent_md, encoding="utf-8")

    requires_restart = not was_present
    if requires_restart:
        warnings.append(
            f"expert '{name}' was just installed but Claude Code loads subagents "
            f"only at startup — restart `claude` before consulting it."
        )

    cdir = cache_dir(cfg, name)
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / "agent.md").write_text(agent_md, encoding="utf-8")
    if sources_yaml is not None:
        (cdir / "sources.yaml").write_text(sources_yaml, encoding="utf-8")

    return {
        "name": name,
        "agent_path": str(af),
        "cache_path": str(cdir),
        "validated_tools": normalize_tools(fm.get("tools")),
        "has_sources_yaml": sources_yaml is not None,
        "requires_restart": requires_restart,
        "warnings": warnings,
    }
