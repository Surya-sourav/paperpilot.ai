"""Bibliography parsing and in-text citation resolution.

Two jobs:
1. Split a paper's "References" section into structured entries.
2. Given a passage the user selected (e.g. "as shown in [12, 14-16]" or
   "(Vaswani et al., 2017)"), find which bibliography entries it cites.
"""

from __future__ import annotations

import re

from .models import Reference

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;)\]])", re.I)
ARXIV_RE = re.compile(
    r"(?:arxiv[:\s]*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(?:v\d+)?|\b(\d{4}\.\d{4,5})(?:v\d+)?\b",
    re.I,
)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)[a-z]?\b")
BRACKET_LABEL_RE = re.compile(r"^\s*\[(\d{1,3})\]\s*")
NUMBERED_RE = re.compile(r"^\s*(\d{1,3})\.\s+(?=[A-Z])")
QUOTED_TITLE_RE = re.compile(r"[\"“”]([^\"“”]{12,250})[\"“”]")


def find_doi(text: str) -> str | None:
    m = DOI_RE.search(text)
    return m.group(1) if m else None


def find_arxiv_id(text: str) -> str | None:
    for m in ARXIV_RE.finditer(text):
        ident = m.group(1) or m.group(2)
        if ident:
            yy, mm = int(ident[:2]), int(ident[2:4])
            if 7 <= yy <= 40 and 1 <= mm <= 12:  # plausible arXiv YYMM (2007+)
                return ident
    return None


_NAME = r"[A-Z][A-Za-z'\-À-ſ]+"
# "Ji, Z., Lee, N., and Frieske, R." / "Ji Z, Lee N" / "Z. Ji, N. Lee and R. Frieske" (+ "et al.")
AUTHOR_LIST_RES = [
    re.compile(rf"^(?:(?:and\s+|&\s+)?{_NAME}(?:\s{_NAME})?,\s+(?:[A-Z]\.\s?-?)+,?\s*)+(?:et\s+al\.?,?\s*)?"),
    re.compile(rf"^(?:(?:and\s+|&\s+)?(?:[A-Z]\.\s?-?)+\s*{_NAME},?\s*)+(?:et\s+al\.?,?\s*)?"),
]


def _guess_title(raw: str) -> str | None:
    quoted = QUOTED_TITLE_RE.search(raw)
    if quoted:
        return quoted.group(1).strip(" .,")
    body = NUMBERED_RE.sub("", BRACKET_LABEL_RE.sub("", raw)).strip()
    for author_re in AUTHOR_LIST_RES:
        m = author_re.match(body)
        if m and m.end() > 3:
            rest = re.sub(r"^\(?\d{4}[a-z]?\)?[.,]?\s*", "", body[m.end():].strip())
            title = re.split(r"(?<=[a-z0-9)])[.?!]\s+", rest, maxsplit=1)[0].strip(" .,")
            if len(title.split()) >= 3:
                return title
    # "Authors. Title. Venue, Year." -> the segment after the author list.
    body = BRACKET_LABEL_RE.sub("", raw)
    body = NUMBERED_RE.sub("", body)
    # Protect initials like "A. Smith" from being treated as sentence breaks.
    protected = re.sub(r"\b([A-Z])\.", r"\1§", body)
    segments = [s.strip().replace("§", ".") for s in re.split(r"\.\s+", protected) if s.strip()]
    if len(segments) >= 2:
        # Skip a year-only segment such as "(2017)" that some styles put after authors.
        candidates = [s for s in segments[1:4] if not re.fullmatch(r"\(?\d{4}[a-z]?\)?", s)]
        for seg in candidates:
            words = seg.split()
            if len(words) >= 3 and not re.match(r"^(In|Proceedings|Proc|arXiv|Advances)\b", seg):
                return seg.strip(" .,")
    return None


def _first_author(raw: str) -> str | None:
    body = NUMBERED_RE.sub("", BRACKET_LABEL_RE.sub("", raw)).strip()
    m = re.match(r"([A-Z][A-Za-z'\-À-ſ]+),", body)  # "Vaswani, A., ..."
    if m:
        return m.group(1)
    m = re.match(r"(?:[A-Z]\.\s*)+([A-Z][A-Za-z'\-À-ſ]+)", body)  # "A. Vaswani"
    if m:
        return m.group(1)
    m = re.match(r"[A-Z][a-z]+\s+([A-Z][A-Za-z'\-À-ſ]+)", body)  # "Ashish Vaswani"
    return m.group(1) if m else None


def make_reference(index: int, raw: str) -> Reference:
    raw = re.sub(r"\s+", " ", raw).strip()
    label = None
    m = BRACKET_LABEL_RE.match(raw)
    if m:
        label = m.group(1)
    without_ids = ARXIV_RE.sub(" ", DOI_RE.sub(" ", raw))
    years = YEAR_RE.findall(without_ids)
    return Reference(
        index=index,
        label=label,
        raw=raw,
        title=_guess_title(raw),
        year=int(years[-1]) if years else None,
        first_author=_first_author(raw),
        doi=find_doi(raw),
        arxiv_id=find_arxiv_id(raw),
    )


def split_references(text: str) -> list[Reference]:
    """Split the raw text of a References section into entries."""
    lines = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln.strip()]
    if not lines:
        return []

    entries: list[str] = []
    bracketed = sum(bool(BRACKET_LABEL_RE.match(ln)) for ln in lines)
    numbered = sum(bool(NUMBERED_RE.match(ln)) for ln in lines)

    if bracketed >= 2 or numbered >= 2:
        starter = BRACKET_LABEL_RE if bracketed >= numbered else NUMBERED_RE
        for ln in lines:
            if starter.match(ln) or not entries:
                entries.append(ln)
            else:
                entries[-1] += " " + ln.strip()
    else:
        # Author-year styles: a new entry starts with "Surname, X." or "X. Surname"
        # after the previous line ended a sentence.
        start_re = re.compile(r"^([A-Z][A-Za-z'\-À-ſ]+,\s+[A-Z]|(?:[A-Z]\.\s*)+[A-Z][a-z])")
        for ln in lines:
            prev_done = not entries or entries[-1].rstrip().endswith((".", ")"))
            if not entries or (prev_done and start_re.match(ln.strip())):
                entries.append(ln.strip())
            else:
                entries[-1] += " " + ln.strip()

    # Join words hyphenated across a line break ("trans- formers" -> "transformers").
    entries = [re.sub(r"(\w)- (\w)", r"\1\2", e) for e in entries]
    return [make_reference(i + 1, e) for i, e in enumerate(entries) if len(e) > 15]


# ---------------------------------------------------------------------------
# In-text citation markers
# ---------------------------------------------------------------------------
NUMERIC_CITE_RE = re.compile(r"\[(\d{1,3}(?:\s*[-–,]\s*\d{1,3})*)\]")
AUTHOR_YEAR_RE = re.compile(
    r"([A-Z][A-Za-z'\-À-ſ]+)(?:\s+et\s+al\.?|\s+(?:and|&)\s+[A-Z][A-Za-z\-]+)?,?\s*\(?((?:19|20)\d{2})[a-z]?\)?"
)


def _expand_numeric(group: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", group):
        if re.search(r"[-–]", part):
            a, b = re.split(r"\s*[-–]\s*", part)[:2]
            if a.isdigit() and b.isdigit() and 0 < int(b) - int(a) < 30:
                nums.extend(range(int(a), int(b) + 1))
        elif part.strip().isdigit():
            nums.append(int(part))
    return nums


def resolve_citations(selection: str, references: list[Reference]) -> list[Reference]:
    """Return the bibliography entries cited inside `selection`, in order."""
    if not selection or not references:
        return []
    by_label = {int(r.label): r for r in references if r.label and r.label.isdigit()}
    by_index = {r.index: r for r in references}
    found: list[Reference] = []

    def add(ref: Reference | None):
        if ref is not None and ref not in found:
            found.append(ref)

    for m in NUMERIC_CITE_RE.finditer(selection):
        for n in _expand_numeric(m.group(1)):
            add(by_label.get(n) or by_index.get(n))

    for m in AUTHOR_YEAR_RE.finditer(selection):
        surname, year = m.group(1), int(m.group(2))
        for ref in references:
            if ref.year == year and surname.lower() in ref.raw.lower()[:200]:
                add(ref)
                break
    return found
