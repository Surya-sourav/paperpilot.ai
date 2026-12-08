"""Small extractive helpers used by the offline fallbacks."""

from __future__ import annotations

import re
from collections import Counter

from ..retrieval import tokenize


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", text)
    return [p.strip() for p in parts if len(p.strip()) > 20]


def top_sentences(text: str, query: str = "", n: int = 3) -> list[str]:
    """Pick the n most informative sentences, in original order."""
    sents = sentences(text)
    if not sents:
        return []
    q = set(tokenize(query))
    freq = Counter(t for s in sents for t in tokenize(s))

    def score(i: int, s: str) -> float:
        toks = tokenize(s)
        if not toks:
            return 0.0
        overlap = len(q & set(toks)) * 3 if q else 0
        density = sum(freq[t] for t in toks) / len(toks)
        numbers = 1.5 if re.search(r"\d", s) else 0
        position = 1.0 if i == 0 else 0
        return overlap + density * 0.2 + numbers + position

    ranked = sorted(range(len(sents)), key=lambda i: -score(i, sents[i]))[:n]
    return [sents[i] for i in sorted(ranked)]


def keywords(text: str, n: int = 6) -> list[str]:
    counts = Counter(t for t in tokenize(text) if not t.isdigit() and len(t) > 3)
    return [w for w, _ in counts.most_common(n)]


def acronyms(text: str) -> list[tuple[str, str]]:
    """'Sparse Mixture Retrieval (SMR)' -> [('SMR', 'Sparse Mixture Retrieval')]."""
    found = []
    for m in re.finditer(r"((?:[A-Z][a-z\-]+\s+){1,5})\(([A-Z]{2,8}s?)\)", text):
        words, acro = m.group(1).split(), m.group(2)
        expansion = " ".join(words[-len(acro.rstrip("s")):])
        if acro not in {a for a, _ in found}:
            found.append((acro, expansion))
    return found


def clip(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"
