"""Scholarly metadata providers used by the Citation Scout.

* Semantic Scholar - citation graph (references, cited-by, recommendations,
  citation contexts). Works without a key on a shared, throttled pool; set
  SEMANTIC_SCHOLAR_API_KEY for a dedicated rate limit.
* Crossref - no key. Best at matching a raw bibliography string to its real DOI.
* arXiv - no key. Preprint search and lookup.

`ScholarService` chains them: Semantic Scholar first, and on throttling or
failure it falls back to Crossref/arXiv, reporting what happened in `notes`.
Every `Work` returned here came from one of these APIs - never from an LLM.
"""

from __future__ import annotations

import asyncio
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import httpx
from pydantic import BaseModel, Field

from ..config import Settings, get_settings
from ..ingest.models import Paper, Reference

log = logging.getLogger(__name__)

S2_FIELDS = "paperId,title,year,venue,authors,abstract,tldr,url,externalIds,citationCount,influentialCitationCount,openAccessPdf"
S2_EDGE_FIELDS = "contexts,intents,isInfluential," + ",".join(
    f for f in S2_FIELDS.split(",") if f not in {"tldr"}
)


class ScholarUnavailable(RuntimeError):
    pass


class Work(BaseModel):
    source: str
    id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    tldr: str | None = None
    url: str | None = None
    pdf_url: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    citation_count: int | None = None
    influential: bool | None = None
    contexts: list[str] = Field(default_factory=list)
    intents: list[str] = Field(default_factory=list)

    @property
    def key(self) -> str:
        return (self.doi or self.arxiv_id or _norm(self.title)).lower()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).strip()


def title_overlap(title: str, raw: str) -> float:
    t = set(_norm(title).split())
    r = set(_norm(raw).split())
    return len(t & r) / max(1, len(t))


# ---------------------------------------------------------------------------
class _Http:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._client = client

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            ua = "PaperPilot/2.0" + (f" (mailto:{self.settings.contact_email})" if self.settings.contact_email else "")
            self._client = httpx.AsyncClient(timeout=self.settings.http_timeout_s, headers={"User-Agent": ua}, follow_redirects=True)
        return self._client

    async def get(self, url: str, *, params=None, headers=None, retries: int = 2) -> httpx.Response:
        delay = 1.0
        for attempt in range(retries + 1):
            try:
                resp = await self.client.get(url, params=params, headers=headers)
            except httpx.HTTPError as exc:
                if attempt == retries:
                    raise ScholarUnavailable(f"{url}: {exc}") from exc
            else:
                if resp.status_code == 404:
                    return resp
                if resp.status_code < 400:
                    return resp
                if resp.status_code not in (429, 500, 502, 503, 504) or attempt == retries:
                    raise ScholarUnavailable(f"{url}: HTTP {resp.status_code}")
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    delay = min(float(retry_after), 8.0)
            await asyncio.sleep(delay)
            delay *= 2
        raise ScholarUnavailable(url)


class SemanticScholar(_Http):
    @property
    def base(self) -> str:
        return self.settings.semantic_scholar_base_url.rstrip("/")

    @property
    def headers(self) -> dict:
        key = self.settings.semantic_scholar_api_key
        return {"x-api-key": key} if key else {}

    @staticmethod
    def to_work(d: dict, edge: dict | None = None) -> Work | None:
        if not d or not d.get("title"):
            return None
        ext = d.get("externalIds") or {}
        pid = d.get("paperId") or ext.get("DOI") or d["title"]
        return Work(
            source="semantic_scholar",
            id=pid,
            title=d["title"],
            authors=[a.get("name", "") for a in (d.get("authors") or [])][:8],
            year=d.get("year"),
            venue=d.get("venue") or None,
            abstract=d.get("abstract"),
            tldr=(d.get("tldr") or {}).get("text") if isinstance(d.get("tldr"), dict) else None,
            url=d.get("url") or (f"https://www.semanticscholar.org/paper/{d['paperId']}" if d.get("paperId") else None),
            pdf_url=(d.get("openAccessPdf") or {}).get("url") if isinstance(d.get("openAccessPdf"), dict) else None,
            doi=ext.get("DOI"),
            arxiv_id=ext.get("ArXiv"),
            citation_count=d.get("citationCount"),
            influential=(edge or {}).get("isInfluential"),
            contexts=[c for c in (edge or {}).get("contexts") or [] if c][:3],
            intents=list((edge or {}).get("intents") or []),
        )

    async def paper(self, ident: str) -> Work | None:
        r = await self.get(f"{self.base}/graph/v1/paper/{ident}", params={"fields": S2_FIELDS}, headers=self.headers)
        return None if r.status_code == 404 else self.to_work(r.json())

    async def match_title(self, title: str) -> Work | None:
        r = await self.get(f"{self.base}/graph/v1/paper/search/match", params={"query": title, "fields": S2_FIELDS}, headers=self.headers)
        if r.status_code == 404:
            return None
        data = r.json().get("data") or []
        work = self.to_work(data[0]) if data else None
        return work if work and title_overlap(work.title, title) >= 0.6 else None

    async def search(self, query: str, limit: int = 10) -> list[Work]:
        r = await self.get(f"{self.base}/graph/v1/paper/search", params={"query": query, "limit": limit, "fields": S2_FIELDS}, headers=self.headers)
        return [w for d in (r.json().get("data") or []) if (w := self.to_work(d))]

    async def _edges(self, pid: str, kind: str, key: str, limit: int) -> list[Work]:
        r = await self.get(f"{self.base}/graph/v1/paper/{pid}/{kind}", params={"fields": S2_EDGE_FIELDS, "limit": limit}, headers=self.headers)
        if r.status_code == 404:
            return []
        return [w for e in (r.json().get("data") or []) if (w := self.to_work(e.get(key) or {}, e))]

    async def references(self, pid: str, limit: int = 100) -> list[Work]:
        return await self._edges(pid, "references", "citedPaper", limit)

    async def citations(self, pid: str, limit: int = 100) -> list[Work]:
        return await self._edges(pid, "citations", "citingPaper", limit)

    async def recommendations(self, pid: str, limit: int = 12) -> list[Work]:
        r = await self.get(f"{self.base}/recommendations/v1/papers/forpaper/{pid}", params={"fields": S2_FIELDS, "limit": limit}, headers=self.headers)
        if r.status_code == 404:
            return []
        return [w for d in (r.json().get("recommendedPapers") or []) if (w := self.to_work(d))]


class Crossref(_Http):
    @property
    def params(self) -> dict:
        return {"mailto": self.settings.contact_email} if self.settings.contact_email else {}

    @staticmethod
    def to_work(d: dict) -> Work | None:
        title = (d.get("title") or [None])[0]
        if not title:
            return None
        year = None
        for k in ("issued", "published-print", "published-online", "created"):
            parts = ((d.get(k) or {}).get("date-parts") or [[None]])[0]
            if parts and parts[0]:
                year = int(parts[0])
                break
        authors = [" ".join(filter(None, [a.get("given"), a.get("family")])) for a in d.get("author") or []]
        abstract = re.sub(r"<[^>]+>", "", d.get("abstract") or "") or None
        doi = d.get("DOI")
        return Work(
            source="crossref",
            id=doi or title,
            title=re.sub(r"<[^>]+>", "", title),
            authors=[a for a in authors if a][:8],
            year=year,
            venue=(d.get("container-title") or [None])[0],
            abstract=abstract,
            url=d.get("URL") or (f"https://doi.org/{doi}" if doi else None),
            doi=doi,
            citation_count=d.get("is-referenced-by-count"),
        )

    async def by_doi(self, doi: str) -> Work | None:
        r = await self.get(f"{self.settings.crossref_base_url}/works/{doi}", params=self.params)
        return None if r.status_code == 404 else self.to_work(r.json().get("message") or {})

    async def resolve_reference(self, raw: str, title_hint: str | None = None) -> Work | None:
        r = await self.get(
            f"{self.settings.crossref_base_url}/works",
            params={**self.params, "query.bibliographic": raw[:500], "rows": 3},
        )
        for item in (r.json().get("message") or {}).get("items") or []:
            work = self.to_work(item)
            if work and title_overlap(work.title, title_hint or raw) >= 0.75:
                return work
        return None

    async def search(self, query: str, rows: int = 8) -> list[Work]:
        r = await self.get(f"{self.settings.crossref_base_url}/works", params={**self.params, "query": query, "rows": rows})
        return [w for d in (r.json().get("message") or {}).get("items") or [] if (w := self.to_work(d))]


class Arxiv(_Http):
    NS = {"a": "http://www.w3.org/2005/Atom"}

    def _parse(self, xml: str) -> list[Work]:
        works = []
        root = ET.fromstring(xml)
        for e in root.findall("a:entry", self.NS):
            title = re.sub(r"\s+", " ", e.findtext("a:title", "", self.NS)).strip()
            ident = e.findtext("a:id", "", self.NS)
            if not title or "api/errors" in ident:
                continue
            arxiv_id = re.sub(r"v\d+$", "", ident.rsplit("/abs/", 1)[-1])
            pdf = next((ln.get("href") for ln in e.findall("a:link", self.NS) if ln.get("title") == "pdf"), None)
            published = e.findtext("a:published", "", self.NS)
            works.append(
                Work(
                    source="arxiv",
                    id=arxiv_id,
                    title=title,
                    authors=[a.findtext("a:name", "", self.NS) for a in e.findall("a:author", self.NS)][:8],
                    year=int(published[:4]) if published[:4].isdigit() else None,
                    venue="arXiv",
                    abstract=re.sub(r"\s+", " ", e.findtext("a:summary", "", self.NS)).strip(),
                    url=f"https://arxiv.org/abs/{arxiv_id}",
                    pdf_url=pdf,
                    arxiv_id=arxiv_id,
                )
            )
        return works

    async def search(self, query: str, limit: int = 8) -> list[Work]:
        terms = " AND ".join(f"all:{t}" for t in re.findall(r"[A-Za-z0-9\-]{3,}", query)[:8]) or "all:*"
        r = await self.get(f"{self.settings.arxiv_base_url}/api/query", params={"search_query": terms, "max_results": limit, "sortBy": "relevance"})
        return self._parse(r.text)

    async def by_id(self, arxiv_id: str) -> Work | None:
        r = await self.get(f"{self.settings.arxiv_base_url}/api/query", params={"id_list": arxiv_id})
        works = self._parse(r.text)
        return works[0] if works else None


# ---------------------------------------------------------------------------
@dataclass
class ScholarResult:
    works: list[Work]
    notes: list[str] = field(default_factory=list)
    resolved: Work | None = None  # the uploaded paper itself, when identified


def dedupe(works: list[Work]) -> list[Work]:
    seen, out = set(), []
    for w in works:
        if w.key not in seen:
            seen.add(w.key)
            out.append(w)
    return out


class ScholarService:
    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None):
        settings = settings or get_settings()
        self.s2 = SemanticScholar(settings, client)
        self.crossref = Crossref(settings, client)
        self.arxiv = Arxiv(settings, client)
        self._sem = asyncio.Semaphore(4)

    async def identify(self, paper: Paper, notes: list[str]) -> Work | None:
        """Find the uploaded paper in Semantic Scholar (or Crossref/arXiv as a fallback)."""
        try:
            if paper.s2_paper_id:
                return await self.s2.paper(paper.s2_paper_id)
            for ident in ([f"ARXIV:{paper.arxiv_id}"] if paper.arxiv_id else []) + ([f"DOI:{paper.doi}"] if paper.doi else []):
                if work := await self.s2.paper(ident):
                    return work
            return await self.s2.match_title(paper.title)
        except ScholarUnavailable as exc:
            notes.append(f"Semantic Scholar unavailable ({exc}); trying Crossref/arXiv.")
        try:
            if paper.doi and (w := await self.crossref.by_doi(paper.doi)):
                return w
            if paper.arxiv_id and (w := await self.arxiv.by_id(paper.arxiv_id)):
                return w
        except ScholarUnavailable as exc:
            notes.append(f"Fallback lookup failed ({exc}).")
        return None

    async def resolve_reference(self, ref: Reference) -> Work | None:
        async with self._sem:
            try:
                if ref.arxiv_id and (w := await self.arxiv.by_id(ref.arxiv_id)):
                    return w
                if ref.doi and (w := await self.crossref.by_doi(ref.doi)):
                    return w
                return await self.crossref.resolve_reference(ref.raw, ref.title)
            except ScholarUnavailable:
                try:
                    return await self.s2.match_title(ref.title) if ref.title else None
                except ScholarUnavailable:
                    return None

    async def resolve_references(self, refs: list[Reference]) -> list[tuple[Reference, Work | None]]:
        works = await asyncio.gather(*(self.resolve_reference(r) for r in refs))
        return list(zip(refs, works))

    async def references(self, paper: Paper, limit: int = 60) -> ScholarResult:
        notes: list[str] = []
        me = await self.identify(paper, notes)
        if me and me.source == "semantic_scholar":
            try:
                refs = await self.s2.references(me.id, limit=limit)
                if refs:
                    return ScholarResult(refs, notes, me)
            except ScholarUnavailable as exc:
                notes.append(f"Semantic Scholar references unavailable ({exc}).")
        notes.append("Resolved the paper's own bibliography through Crossref/arXiv.")
        pairs = await self.resolve_references(paper.references[:25])
        return ScholarResult([w for _, w in pairs if w], notes, me)

    async def cited_by(self, paper: Paper, limit: int = 60) -> ScholarResult:
        notes: list[str] = []
        me = await self.identify(paper, notes)
        if me and me.source == "semantic_scholar":
            try:
                return ScholarResult(await self.s2.citations(me.id, limit=limit), notes, me)
            except ScholarUnavailable as exc:
                notes.append(f"Semantic Scholar citations unavailable ({exc}).")
        notes.append("Only Semantic Scholar provides 'cited by' lists, and it could not be reached.")
        return ScholarResult([], notes, me)

    async def related(self, paper: Paper, queries: list[str]) -> ScholarResult:
        notes: list[str] = []
        me = await self.identify(paper, notes)
        works: list[Work] = []
        if me and me.source == "semantic_scholar":
            try:
                works = await self.s2.recommendations(me.id)
            except ScholarUnavailable as exc:
                notes.append(f"Semantic Scholar recommendations unavailable ({exc}).")
        if len(works) < 5:
            more = await self.search(queries)
            works += more.works
            notes += more.notes
        own = _norm(paper.title)
        return ScholarResult(dedupe([w for w in works if _norm(w.title) != own]), notes, me)

    async def search(self, queries: list[str], per_query: int = 8) -> ScholarResult:
        notes: list[str] = []
        works: list[Work] = []
        for q in queries[:3]:
            try:
                works += await self.s2.search(q, per_query)
                continue
            except ScholarUnavailable as exc:
                if not any("Semantic Scholar search" in n for n in notes):
                    notes.append(f"Semantic Scholar search unavailable ({exc}); used arXiv + Crossref.")
            for provider in (self.arxiv.search, self.crossref.search):
                try:
                    works += await provider(q, per_query // 2 or 4)
                except ScholarUnavailable as exc:
                    notes.append(str(exc))
        return ScholarResult(dedupe(works), notes)
