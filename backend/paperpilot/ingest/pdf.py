"""PDF -> structured Paper (title, sections, page-aware chunks, bibliography).

Layout heuristics use PyMuPDF's font information: the dominant font size is the
body text, larger or bold short lines are headings, text repeated on many pages
is a running header/footer and is dropped.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf as fitz

from .models import Chunk, Paper, Section
from .references import find_arxiv_id, find_doi, split_references

REFERENCES_RE = re.compile(r"^(?:\d+\.?\s*)?(references|bibliography|works cited|literature cited)\s*$", re.I)
ABSTRACT_RE = re.compile(r"^abstract\b[\s.:—–-]*", re.I)
NUMBERED_HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+){0,3}\.?|[IVX]{1,5}\.|[A-H]\.?)\s+[A-Z][^\n]{1,90}$")
KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "related work", "related works", "method",
    "methods", "methodology", "approach", "model", "experiments", "experimental setup",
    "results", "evaluation", "discussion", "conclusion", "conclusions", "limitations",
    "future work", "acknowledgments", "acknowledgements", "appendix", "references",
    "bibliography", "preliminaries", "analysis", "ablation study", "ablations",
}


@dataclass
class Block:
    page: int
    text: str
    size: float
    bold: float  # fraction of characters in a bold font
    heading: bool = False


def _clean(text: str) -> str:
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate line breaks
    text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _extract_blocks(doc: fitz.Document) -> list[Block]:
    blocks: list[Block] = []
    for pno, page in enumerate(doc, start=1):
        data = page.get_text("dict")
        for b in data.get("blocks", []):
            if b.get("type") != 0:
                continue
            lines, sizes, bold_chars, total = [], Counter(), 0, 0
            for line in b.get("lines", []):
                lines.append("".join(s.get("text", "") for s in line.get("spans", [])))
                for s in line.get("spans", []):
                    n = len(s.get("text", "").strip())
                    if not n:
                        continue
                    sizes[round(s.get("size", 0), 1)] += n
                    total += n
                    if s.get("flags", 0) & 16 or "bold" in s.get("font", "").lower():
                        bold_chars += n
            text = "\n".join(lines).strip()
            if not text or total == 0:
                continue
            blocks.append(
                Block(page=pno, text=text, size=sizes.most_common(1)[0][0], bold=bold_chars / total)
            )
    return blocks


def _drop_running_headers(blocks: list[Block], num_pages: int) -> list[Block]:
    if num_pages < 3:
        return [b for b in blocks if not b.text.strip().isdigit()]
    counts = Counter(re.sub(r"\d+", "#", b.text.strip().lower()) for b in blocks if len(b.text) < 120)
    repeated = {k for k, v in counts.items() if v >= max(3, num_pages // 2)}
    return [
        b
        for b in blocks
        if not b.text.strip().isdigit()
        and re.sub(r"\d+", "#", b.text.strip().lower()) not in repeated
    ]


def _mark_headings(blocks: list[Block], body: float) -> None:
    for b in blocks:
        t = b.text.strip()
        one_line = t.replace("\n", " ")
        if len(one_line) > 110 or t.count("\n") > 2 or one_line.endswith((",", ";")):
            continue
        name = re.sub(r"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s*", "", one_line).strip().lower().rstrip(".:")
        bigger = b.size >= body * 1.12
        boldish = b.bold > 0.75 and len(one_line) < 80
        numbered = bool(NUMBERED_HEADING_RE.match(one_line)) and (b.size >= body * 0.98) and (boldish or bigger)
        known = name in KNOWN_HEADINGS and (boldish or bigger or one_line.isupper())
        b.heading = bool(known or numbered or (bigger and len(one_line.split()) <= 14) or (boldish and len(one_line.split()) <= 8 and not one_line.endswith(".")))


def _split_long(text: str, size: int) -> list[str]:
    if len(text) <= size:
        return [text]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", text)
    out, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) > size:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def _chunk_sections(
    section_blocks: list[tuple[str, list[Block]]], size: int, overlap: int
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for title, blocks in section_blocks:
        if REFERENCES_RE.match(title):
            continue
        buf, start_page, end_page = "", None, None
        for b in blocks:
            for piece in _split_long(_clean(b.text), size):
                if start_page is None:
                    start_page = b.page
                if buf and len(buf) + len(piece) > size:
                    chunks.append(Chunk(id=f"c{len(chunks)}", text=buf, page=start_page, page_end=end_page or start_page, section=title))
                    tail = buf[-overlap:]
                    tail = tail[tail.find(" ") + 1 :] if " " in tail else tail
                    buf, start_page = f"{tail} {piece}".strip(), b.page
                else:
                    buf = f"{buf} {piece}".strip()
                end_page = b.page
        if buf.strip():
            chunks.append(Chunk(id=f"c{len(chunks)}", text=buf, page=start_page or 1, page_end=end_page or start_page or 1, section=title))
    return chunks


def paper_id_for(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:12]


def parse_pdf(path: str | Path, *, filename: str | None = None, chunk_chars: int = 1400, chunk_overlap: int = 200) -> Paper:
    path = Path(path)
    data = path.read_bytes()
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        num_pages = doc.page_count
        pages = [page.get_text("text") for page in doc]
        meta_title = (doc.metadata or {}).get("title") or ""
        blocks = _drop_running_headers(_extract_blocks(doc), num_pages)
    finally:
        doc.close()

    if not blocks:
        raise ValueError("No extractable text. The PDF may be scanned images; run OCR first.")

    size_weights = Counter()
    for b in blocks:
        size_weights[b.size] += len(b.text)
    body = size_weights.most_common(1)[0][0]
    _mark_headings(blocks, body)

    # Title: the largest text on page 1, unless the PDF metadata has a sensible one.
    first = [b for b in blocks if b.page == 1]
    title_block = max(first, key=lambda b: (b.size, -first.index(b))) if first else None
    title = _clean(title_block.text) if title_block and title_block.size > body * 1.15 else ""
    if len(meta_title) > 8 and not meta_title.lower().endswith((".pdf", ".dvi", ".tex")) and "untitled" not in meta_title.lower():
        title = meta_title.strip()
    title = title or (filename or path.stem)

    # Walk blocks into sections.
    authors = None
    abstract = None
    section_blocks: list[tuple[str, list[Block]]] = [("Front matter", [])]
    seen_title = False
    for b in blocks:
        if title_block is not None and b is title_block:
            seen_title = True
            continue
        text = b.text.strip()
        # Abstract written inline: "Abstract—We propose ..." / "Abstract. We ..."
        if ABSTRACT_RE.match(text) and len(text) > 40 and abstract is None:
            abstract = _clean(ABSTRACT_RE.sub("", text))
            section_blocks.append(("Abstract", [Block(b.page, abstract, b.size, b.bold)]))
            continue
        if b.heading:
            name = _clean(text)
            if name.lower().rstrip(".:") == "abstract" or len(name) > 2:
                section_blocks.append((name, []))
                continue
        if seen_title and authors is None and b.page == 1 and len(section_blocks) == 1 and len(text) < 400:
            authors = _clean(text)
        section_blocks[-1][1].append(b)

    sections: list[Section] = []
    references = []
    for name, blks in section_blocks:
        body_text = "\n".join(b.text for b in blks)
        if REFERENCES_RE.match(name):
            references.extend(split_references(body_text))
        if name.lower().rstrip(".:") == "abstract" and abstract is None:
            abstract = _clean(body_text)
        if body_text.strip():
            sections.append(Section(title=name, page=blks[0].page, text=_clean(body_text) if not REFERENCES_RE.match(name) else body_text))

    chunks = _chunk_sections(section_blocks, chunk_chars, chunk_overlap)
    head_text = "\n".join(pages[:1])
    return Paper(
        id=paper_id_for(data),
        filename=filename or path.name,
        title=title,
        authors=authors,
        abstract=abstract,
        num_pages=num_pages,
        pages=pages,
        sections=sections,
        chunks=chunks,
        references=references,
        doi=find_doi(head_text),
        arxiv_id=find_arxiv_id(head_text),
    )
