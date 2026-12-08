"""Hybrid retrieval over a paper's chunks.

BM25 is always on (no API needed). If PAPERPILOT_EMBEDDINGS is set, dense
vectors are added and the two rankings are merged with reciprocal-rank fusion.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache

import numpy as np
from rank_bm25 import BM25Okapi

from .config import get_settings
from .ingest.models import Chunk, Paper

log = logging.getLogger(__name__)

_STOP = set(
    "a an the of to in on for and or is are was were be been by with as at from that this these those it its "
    "we our they their which what how why does do did can could would should into than then there here about "
    "paper authors author section".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower()) if t not in _STOP and len(t) > 1]


class PaperIndex:
    def __init__(self, paper: Paper):
        self.paper = paper
        self.chunks: list[Chunk] = paper.chunks
        self._bm25 = BM25Okapi([tokenize(f"{c.section} {c.text}") or ["_"] for c in self.chunks]) if self.chunks else None
        self._vectors: np.ndarray | None = None
        self._embedder = None
        settings = get_settings()
        if settings.embeddings and self.chunks:
            try:
                from langchain.embeddings import init_embeddings

                self._embedder = init_embeddings(settings.embeddings)
                vecs = np.array(self._embedder.embed_documents([c.text for c in self.chunks]), dtype=np.float32)
                self._vectors = vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9)
            except Exception as exc:  # embeddings are an optional upgrade
                log.warning("embeddings disabled: %s", exc)

    def search(self, query: str, k: int = 6) -> list[tuple[Chunk, float]]:
        if not self.chunks or self._bm25 is None:
            return []
        q = tokenize(query)
        bm25 = self._bm25.get_scores(q) if q else np.zeros(len(self.chunks))
        rankings = [np.argsort(-bm25)]
        if self._vectors is not None and self._embedder is not None:
            try:
                qv = np.array(self._embedder.embed_query(query), dtype=np.float32)
                qv /= np.linalg.norm(qv) + 1e-9
                rankings.append(np.argsort(-(self._vectors @ qv)))
            except Exception as exc:
                log.warning("query embedding failed: %s", exc)
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, idx in enumerate(ranking[: max(k * 4, 20)]):
                fused[int(idx)] = fused.get(int(idx), 0.0) + 1.0 / (60 + rank)
        # Keep chunks with no lexical overlap out when only BM25 is available.
        ordered = sorted(fused, key=lambda i: -fused[i])
        results = []
        for i in ordered:
            if len(rankings) == 1 and bm25[i] <= 0:
                continue
            results.append((self.chunks[i], float(bm25[i])))
            if len(results) >= k:
                break
        return results


@lru_cache(maxsize=16)
def _index_for(paper_id: str, created: str) -> PaperIndex:
    from .store import get_store

    return PaperIndex(get_store().get(paper_id))


def index_for(paper: Paper) -> PaperIndex:
    return _index_for(paper.id, paper.created_at.isoformat())
