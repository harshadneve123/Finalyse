"""In-process embedding cache and FAISS-backed chunk retrieval."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
import numpy as np

from app.config import settings
from app.schemas.document_schema import DocumentChunk

_CACHE: dict[str, "ChunkIndex"] = {}


def _embed(text: str) -> np.ndarray:
    vector = np.zeros(settings.EMBEDDING_DIMENSIONS, dtype=np.float32)
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        vector[int(hashlib.sha256(token.encode()).hexdigest(), 16) % len(vector)] += 1
    norm = np.linalg.norm(vector)
    return vector / norm if norm else vector


@dataclass
class ChunkIndex:
    chunks: list[DocumentChunk]
    vectors: np.ndarray

    def search_with_scores(self, query: str, limit: int) -> list[tuple[DocumentChunk, float]]:
        query_vector = _embed(query)
        try:
            import faiss
            index = faiss.IndexFlatIP(self.vectors.shape[1])
            index.add(self.vectors)
            scores, positions = index.search(query_vector.reshape(1, -1), min(limit, len(self.chunks)))
            return [(self.chunks[position], float(score)) for score, position in zip(scores[0], positions[0]) if position >= 0]
        except Exception:
            scores = self.vectors @ query_vector
            positions = np.argsort(scores)[::-1][:limit]
            return [(self.chunks[position], float(scores[position])) for position in positions]

    def search(self, query: str, limit: int) -> list[DocumentChunk]:
        return [chunk for chunk, _ in self.search_with_scores(query, limit)]


def build_index(chunks: list[DocumentChunk]) -> ChunkIndex:
    key = hashlib.sha256("\0".join(chunk.content for chunk in chunks).encode()).hexdigest()
    if key not in _CACHE:
        _CACHE[key] = ChunkIndex(chunks, np.vstack([_embed(chunk.content) for chunk in chunks]))
    return _CACHE[key]
