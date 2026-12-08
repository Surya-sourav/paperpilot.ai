"""Data model for a parsed paper."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class Chunk(BaseModel):
    id: str  # "c12"
    text: str
    page: int  # 1-based page where the chunk starts
    page_end: int
    section: str


class Section(BaseModel):
    title: str
    page: int
    text: str


class Reference(BaseModel):
    """One entry of the paper's own bibliography."""

    index: int  # 1-based position in the bibliography
    label: str | None = None  # "[12]" style label when the paper uses one
    raw: str
    title: str | None = None
    year: int | None = None
    first_author: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None


class Paper(BaseModel):
    id: str
    filename: str
    title: str
    authors: str | None = None
    abstract: str | None = None
    num_pages: int
    pages: list[str]
    sections: list[Section]
    chunks: list[Chunk]
    references: list[Reference] = Field(default_factory=list)
    doi: str | None = None
    arxiv_id: str | None = None
    s2_paper_id: str | None = None  # filled in lazily by the Citation Scout
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def outline(self) -> list[str]:
        return [s.title for s in self.sections]

    def section_text(self, max_chars_per_section: int = 6000) -> list[tuple[str, str]]:
        return [(s.title, s.text[:max_chars_per_section]) for s in self.sections if s.text.strip()]

    def head(self, chars: int = 4000) -> str:
        """Title + abstract + start of the body: a cheap global context window."""
        parts = [f"Title: {self.title}"]
        if self.abstract:
            parts.append(f"Abstract: {self.abstract}")
        body = "\n".join(self.pages)
        parts.append(body[: max(0, chars - sum(len(p) for p in parts))])
        return "\n\n".join(parts)


class PaperSummary(BaseModel):
    """What the frontend needs to list a paper."""

    id: str
    filename: str
    title: str
    authors: str | None
    abstract: str | None
    num_pages: int
    num_references: int
    sections: list[str]
    created_at: datetime

    @classmethod
    def of(cls, p: Paper) -> "PaperSummary":
        return cls(
            id=p.id,
            filename=p.filename,
            title=p.title,
            authors=p.authors,
            abstract=p.abstract,
            num_pages=p.num_pages,
            num_references=len(p.references),
            sections=p.outline(),
            created_at=p.created_at,
        )
