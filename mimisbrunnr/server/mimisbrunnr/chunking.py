"""Token-based recursive chunking via chonkie (M2).

Chunks are measured in the *embedding model's own tokens* — chonkie loads the
configured model's HF tokenizer — so a chunk never exceeds what the model
actually encodes. The default cap stays under e5's 512-token window, leaving
margin for the ``passage: `` prefix that embed.py prepends.
"""

from __future__ import annotations

from functools import lru_cache

from .config import Config

# Tokens per chunk. Under the e5 512-token limit (prefix + safety margin).
DEFAULT_CHUNK_SIZE = 480


@lru_cache(maxsize=8)
def _chunker(tokenizer: str, chunk_size: int):
    from chonkie import RecursiveChunker

    try:
        return RecursiveChunker(tokenizer=tokenizer, chunk_size=chunk_size)
    except Exception:
        # Model tokenizer unavailable — fall back to a generic BPE tokenizer so
        # chunking still works (token counts become approximate).
        return RecursiveChunker(tokenizer="gpt2", chunk_size=chunk_size)


def chunk(text: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> list[str]:
    """Split text into token-bounded chunks; blank input yields ``[]``."""
    text = (text or "").strip()
    if not text:
        return []
    chunker = _chunker(Config.load().embed_model, chunk_size)
    return [c.text for c in chunker(text)]
