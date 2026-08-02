"""Local vector store on LanceDB (M2).

Three tables, embeddings kept **source-addressed** so a source shared by several
experts is chunked/embedded once (see the design note in the repo docs):

- ``chunks``          — deduped content: one row per chunk, keyed by ``source_id``.
- ``expert_sources``  — membership: which expert includes which ``source_id``.
- ``manifest``        — per-source ingest state (version + content hash) so a
                        source is only re-embedded when it actually changes.

Query time resolves an expert's ``source_id`` set from ``expert_sources`` and
vector-searches ``chunks`` prefiltered to those sources.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .config import Config


def _sql_str(value: str) -> str:
    """Quote a string as a SQL literal, escaping embedded single quotes."""
    return "'" + value.replace("'", "''") + "'"


def _sql_in(values: list[str]) -> str:
    return "(" + ", ".join(_sql_str(v) for v in values) + ")"


def _pair_id(expert: str, source_id: str) -> str:
    return f"{expert}\x00{source_id}"


class Store:
    """Thin wrapper over the LanceDB tables used by mimisbrunnr."""

    def __init__(self, db) -> None:
        self._db = db

    # -- lifecycle ---------------------------------------------------------
    @classmethod
    def open(cls) -> "Store":
        import lancedb

        cfg = Config.load()
        cfg.db_path.mkdir(parents=True, exist_ok=True)
        db = lancedb.connect(str(cfg.db_path))
        store = cls(db)
        store._ensure_tables()
        return store

    def _ensure_tables(self) -> None:
        import pyarrow as pa

        from . import embed

        names = set(self._db.table_names())
        if "chunks" not in names:
            dim = embed.embedding_dim()
            self._db.create_table(
                "chunks",
                schema=pa.schema(
                    [
                        ("chunk_id", pa.string()),
                        ("source_id", pa.string()),
                        ("source_version", pa.string()),
                        ("ordinal", pa.int32()),
                        ("text", pa.string()),
                        ("vector", pa.list_(pa.float32(), dim)),
                        ("title", pa.string()),
                        ("mime", pa.string()),
                    ]
                ),
            )
        if "expert_sources" not in names:
            self._db.create_table(
                "expert_sources",
                schema=pa.schema(
                    [
                        ("pair_id", pa.string()),
                        ("expert", pa.string()),
                        ("source_id", pa.string()),
                    ]
                ),
            )
        if "manifest" not in names:
            self._db.create_table(
                "manifest",
                schema=pa.schema(
                    [
                        ("source_id", pa.string()),
                        ("source_version", pa.string()),
                        ("content_hash", pa.string()),
                        ("ingested_at", pa.string()),
                        ("num_chunks", pa.int32()),
                    ]
                ),
            )

    @property
    def _chunks(self):
        return self._db.open_table("chunks")

    @property
    def _members(self):
        return self._db.open_table("expert_sources")

    @property
    def _manifest(self):
        return self._db.open_table("manifest")

    # -- manifest ----------------------------------------------------------
    def manifest_get(self, source_id: str) -> dict | None:
        rows = (
            self._manifest.search()
            .where(f"source_id = {_sql_str(source_id)}")
            .limit(1)
            .to_list()
        )
        return rows[0] if rows else None

    def source_is_current(self, source_id: str, version: str | None) -> bool:
        """True if this source is already ingested at ``version``.

        A missing/empty ``version`` is never "current" — such sources cannot be
        deduped without fetching, so they always re-fetch (content-hash dedup
        then avoids re-embedding identical bytes in ``replace_source``).
        """
        if not version:
            return False
        row = self.manifest_get(source_id)
        return bool(row) and row.get("source_version") == version

    # -- ingestion ---------------------------------------------------------
    def replace_source(
        self,
        source_id: str,
        version: str | None,
        content_hash: str,
        chunks: list[str],
        vectors: list[list[float]],
        title: str = "",
        mime: str = "",
    ) -> dict:
        """Replace all chunks for ``source_id`` with a freshly embedded set.

        If the manifest already holds this ``content_hash`` the content is byte
        identical, so chunks/vectors are left untouched and only the recorded
        version is refreshed. Returns ``{num_chunks, action}`` where action is
        ``reused-hash`` | ``replaced`` | ``embedded``.
        """
        prev = self.manifest_get(source_id)
        if prev and prev.get("content_hash") == content_hash:
            self._upsert_manifest(
                source_id, version, content_hash, int(prev.get("num_chunks") or 0)
            )
            return {"num_chunks": int(prev.get("num_chunks") or 0), "action": "reused-hash"}

        # Drop any previous chunks for this source, then insert the new set.
        self._chunks.delete(f"source_id = {_sql_str(source_id)}")
        rows = [
            {
                "chunk_id": f"{source_id}\x00{i}",
                "source_id": source_id,
                "source_version": version or "",
                "ordinal": i,
                "text": chunks[i],
                "vector": vectors[i],
                "title": title,
                "mime": mime,
            }
            for i in range(len(chunks))
        ]
        if rows:
            self._chunks.add(rows)
        self._upsert_manifest(source_id, version, content_hash, len(rows))
        return {"num_chunks": len(rows), "action": "replaced" if prev else "embedded"}

    def _upsert_manifest(
        self, source_id: str, version: str | None, content_hash: str, num_chunks: int
    ) -> None:
        self._manifest.merge_insert(
            "source_id"
        ).when_matched_update_all().when_not_matched_insert_all().execute(
            [
                {
                    "source_id": source_id,
                    "source_version": version or "",
                    "content_hash": content_hash,
                    "ingested_at": datetime.now(timezone.utc).isoformat(),
                    "num_chunks": num_chunks,
                }
            ]
        )

    # -- membership --------------------------------------------------------
    def link(self, expert: str, source_id: str) -> None:
        """Idempotently record that ``expert`` includes ``source_id``."""
        self._members.merge_insert(
            "pair_id"
        ).when_matched_update_all().when_not_matched_insert_all().execute(
            [
                {
                    "pair_id": _pair_id(expert, source_id),
                    "expert": expert,
                    "source_id": source_id,
                }
            ]
        )

    def linked_source_ids(self, expert: str) -> list[str]:
        rows = (
            self._members.search().where(f"expert = {_sql_str(expert)}").to_list()
        )
        return sorted({r["source_id"] for r in rows})

    def _referrers(self, source_id: str) -> list[str]:
        rows = (
            self._members.search()
            .where(f"source_id = {_sql_str(source_id)}")
            .to_list()
        )
        return [r["expert"] for r in rows]

    def unlink_expert(self, expert: str) -> dict:
        """Drop an expert's membership and prune now-orphaned sources.

        A source still referenced by another expert is kept; only sources with
        zero remaining referrers have their chunks + manifest removed.
        """
        owned = self.linked_source_ids(expert)
        self._members.delete(f"expert = {_sql_str(expert)}")
        pruned: list[str] = []
        for sid in owned:
            if not self._referrers(sid):
                self._chunks.delete(f"source_id = {_sql_str(sid)}")
                self._manifest.delete(f"source_id = {_sql_str(sid)}")
                pruned.append(sid)
        return {"expert": expert, "unlinked": owned, "pruned_sources": pruned}

    # -- retrieval ---------------------------------------------------------
    def search(
        self,
        expert: str,
        query_vector: list[float],
        query_text: str | None = None,
        k: int = 8,
    ) -> list[dict]:
        """Vector (or hybrid) search over the chunks this expert can see."""
        source_ids = self.linked_source_ids(expert)
        if not source_ids:
            return []
        where = f"source_id IN {_sql_in(source_ids)}"
        if query_text:
            self._ensure_fts()
            q = (
                self._chunks.search(query_type="hybrid")
                .vector(query_vector)
                .text(query_text)
            )
        else:
            q = self._chunks.search(query_vector)
        hits = q.where(where, prefilter=True).limit(k).to_list()
        return [
            {
                "text": h["text"],
                "source_id": h["source_id"],
                "title": h.get("title") or "",
                "ordinal": h.get("ordinal"),
                "score": h.get("_relevance_score", h.get("_distance")),
            }
            for h in hits
        ]

    def _ensure_fts(self) -> None:
        try:
            self._chunks.create_fts_index("text", replace=False)
        except Exception:
            # Index already present (or created concurrently) — fine.
            pass

    # -- introspection -----------------------------------------------------
    def counts(self) -> dict:
        return {
            "chunks": self._chunks.count_rows(),
            "sources": self._manifest.count_rows(),
            "memberships": self._members.count_rows(),
        }
