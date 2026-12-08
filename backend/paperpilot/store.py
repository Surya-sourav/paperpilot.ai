"""On-disk paper store: data/papers/<id>/{paper.pdf, paper.json}."""

from __future__ import annotations

import json
import threading
from functools import lru_cache
from pathlib import Path

from .config import get_settings
from .ingest.models import Paper, PaperSummary
from .ingest.pdf import paper_id_for, parse_pdf


class PaperNotFound(KeyError):
    pass


class PaperStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, Paper] = {}
        self._lock = threading.Lock()

    def _dir(self, paper_id: str) -> Path:
        if not paper_id.isalnum():
            raise PaperNotFound(paper_id)
        return self.root / paper_id

    def pdf_path(self, paper_id: str) -> Path:
        path = self._dir(paper_id) / "paper.pdf"
        if not path.exists():
            raise PaperNotFound(paper_id)
        return path

    def add(self, data: bytes, filename: str) -> Paper:
        settings = get_settings()
        pid = paper_id_for(data)
        folder = self._dir(pid)
        if (folder / "paper.json").exists():
            return self.get(pid)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "paper.pdf").write_bytes(data)
        paper = parse_pdf(folder / "paper.pdf", filename=filename, chunk_chars=settings.chunk_chars, chunk_overlap=settings.chunk_overlap)
        self.save(paper)
        return paper

    def save(self, paper: Paper) -> None:
        with self._lock:
            folder = self._dir(paper.id)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "paper.json").write_text(paper.model_dump_json())
            self._cache[paper.id] = paper

    def get(self, paper_id: str) -> Paper:
        if paper_id in self._cache:
            return self._cache[paper_id]
        path = self._dir(paper_id) / "paper.json"
        if not path.exists():
            raise PaperNotFound(paper_id)
        paper = Paper.model_validate(json.loads(path.read_text()))
        self._cache[paper_id] = paper
        return paper

    def list(self) -> list[PaperSummary]:
        out = []
        for folder in sorted(self.root.iterdir()):
            if (folder / "paper.json").exists():
                try:
                    out.append(PaperSummary.of(self.get(folder.name)))
                except Exception:
                    continue
        return sorted(out, key=lambda p: p.created_at, reverse=True)


@lru_cache
def get_store() -> PaperStore:
    return PaperStore(get_settings().papers_dir)
