"""Local text embeddings via fastembed (M2).

Default model: ``intfloat/multilingual-e5-large`` — 1024-dim, multilingual,
ONNX/CPU (torch-free). Downloaded once (~2.2 GB) to the fastembed cache on first
use, then runs fully offline.

e5 models require an input-type prefix: ``query: `` for search queries and
``passage: `` for indexed documents. Mixing them up hurts recall, so passages and
queries go through separate entry points here. Returned vectors are L2-normalized
so cosine similarity equals dot product in the vector store.
"""

from __future__ import annotations

from functools import lru_cache

from .config import Config


def _needs_e5_prefix(model_name: str) -> bool:
    return "e5" in model_name.lower()


@lru_cache(maxsize=4)
def _model(model_name: str):
    # Imported lazily so importing this module (and starting the server) does not
    # pull in onnxruntime or trigger the model download.
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=model_name)


def _prepare(texts: list[str], kind: str, model_name: str) -> list[str]:
    if not _needs_e5_prefix(model_name):
        return texts
    tag = "query: " if kind == "query" else "passage: "
    return [tag + t for t in texts]


def _embed(texts: list[str], kind: str) -> list[list[float]]:
    import numpy as np

    cfg = Config.load()
    model = _model(cfg.embed_model)
    prepared = _prepare(texts, kind, cfg.embed_model)
    out: list[list[float]] = []
    for vec in model.embed(prepared):  # order-preserving
        v = np.asarray(vec, dtype="float32")
        n = float(np.linalg.norm(v))
        if n > 0.0:
            v = v / n
        out.append(v.tolist())
    return out


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Embed documents/passages for indexing (order preserved)."""
    if not texts:
        return []
    return _embed(list(texts), "passage")


def embed_query(text: str) -> list[float]:
    """Embed a single search query."""
    return _embed([text], "query")[0]


@lru_cache(maxsize=4)
def embedding_dim(model_name: str | None = None) -> int:
    """Vector dimension of the configured (or given) model."""
    from fastembed import TextEmbedding

    name = model_name or Config.load().embed_model
    for m in TextEmbedding.list_supported_models():
        if m["model"] == name:
            return int(m["dim"])
    raise ValueError(f"embed model '{name}' is not supported by fastembed")
