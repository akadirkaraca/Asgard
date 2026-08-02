"""Environment-variable based configuration.

Everything user-specific arrives via env vars (the plugin's .mcp.json sets them).
Sensible defaults are used when a var is missing; for critical gaps the server
should fail loudly rather than guess.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _expand(p: str) -> Path:
    """Expand ~ and $VARs, then return an absolute Path."""
    return Path(os.path.expanduser(os.path.expandvars(p))).resolve()


@dataclass
class Config:
    # Local vector database folder (LanceDB) — used from M2 onward.
    db_path: Path = field(
        default_factory=lambda: _expand(
            os.getenv("MIMISBRUNNR_DB_PATH", "~/.mimisbrunnr/db")
        )
    )
    # Local copies of downloaded expert packages — used from M1 onward.
    experts_dir: Path = field(
        default_factory=lambda: _expand(
            os.getenv("MIMISBRUNNR_EXPERTS_DIR", "~/.mimisbrunnr/experts")
        )
    )
    # Embedding model (torch-free fastembed / ONNX) — used from M2 onward.
    # Must be a model fastembed supports; multilingual-e5-large is 1024-dim and
    # multilingual. NOTE: e5 models need 'query:'/'passage:' prefixes (handled in
    # embed.py). fastembed does NOT ship BAAI/bge-m3, so it is not the default.
    embed_model: str = field(
        default_factory=lambda: os.getenv(
            "MIMISBRUNNR_EMBED_MODEL", "intfloat/multilingual-e5-large"
        )
    )
    # Google Drive folder holding the experts (id or rclone remote path).
    drive_folder: str | None = field(
        default_factory=lambda: os.getenv("MIMISBRUNNR_DRIVE_FOLDER") or None
    )

    @classmethod
    def load(cls) -> "Config":
        return cls()
