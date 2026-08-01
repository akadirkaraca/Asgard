"""Security checks applied to downloaded expert packages.

Expert ``agent.md`` files are fetched from Google Drive and written into the
project's ``.claude/agents/`` where Claude Code loads them as subagents. Because
a subagent's frontmatter can request tools, we validate those requests against
an allowlist before installing — an untrusted package must not be able to grant
itself Bash / Write / arbitrary MCP access.
"""

from __future__ import annotations

import fnmatch
import re

import yaml

# Tools an expert subagent is allowed to request. Matched with fnmatch, so
# patterns may contain wildcards.
ALLOWED_TOOL_PATTERNS: tuple[str, ...] = (
    "mcp__mimisbrunnr__*",  # our own RAG tools (search etc. — added in M3)
    "Read",
    "Grep",
    "Glob",
)


class FrontmatterError(ValueError):
    """Raised when an expert package's frontmatter is missing or unsafe."""


_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


def parse_frontmatter(agent_md: str) -> dict:
    """Extract and parse the YAML frontmatter block from an agent.md string."""
    m = _FRONTMATTER_RE.match(agent_md)
    if not m:
        raise FrontmatterError("agent.md has no YAML frontmatter (--- block).")
    data = yaml.safe_load(m.group(1)) or {}
    if not isinstance(data, dict):
        raise FrontmatterError("Frontmatter did not parse to a mapping.")
    return data


def normalize_tools(raw: object) -> list[str]:
    """Accept either a comma-separated string or a list; return a clean list."""
    if raw is None:
        return []
    if isinstance(raw, str):
        return [t.strip() for t in raw.split(",") if t.strip()]
    if isinstance(raw, list):
        return [str(t).strip() for t in raw if str(t).strip()]
    raise FrontmatterError(f"Unexpected 'tools' type: {type(raw).__name__}")


def tool_allowed(tool: str) -> bool:
    return any(fnmatch.fnmatch(tool, pattern) for pattern in ALLOWED_TOOL_PATTERNS)


def validate_frontmatter(agent_md: str) -> dict:
    """Validate a downloaded agent.md and return its parsed frontmatter.

    Raises ``FrontmatterError`` when ``name`` is missing or any requested tool
    falls outside :data:`ALLOWED_TOOL_PATTERNS`.
    """
    fm = parse_frontmatter(agent_md)
    if not fm.get("name"):
        raise FrontmatterError("Frontmatter is missing the required 'name' field.")
    offending = [t for t in normalize_tools(fm.get("tools")) if not tool_allowed(t)]
    if offending:
        raise FrontmatterError(
            "Expert requests tools outside the allowlist: "
            + ", ".join(offending)
            + ". Allowed patterns: "
            + ", ".join(ALLOWED_TOOL_PATTERNS)
            + "."
        )
    return fm
