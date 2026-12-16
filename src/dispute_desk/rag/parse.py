"""Turn a rule book into clauses, each with an exact citation.

A profile says which lines start a clause (e.g. "5.1.1.46 ..."), which lines
are headings, which lines are page furniture to drop, and, for Visa, the
"ID#" marker that ends each rule. When a profile finds almost nothing (the
layout differs from what the regexes expect) the parser falls back to
paragraph chunks cited by page, and says so.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .sources import Source
from .text import is_arabic

MAX_CHARS = 1800


@dataclass
class Clause:
    source_id: str
    source_short: str
    clause_id: str
    heading: str
    text: str
    page_start: int | None = None
    page_end: int | None = None
    language: str = "en"
    url: str = ""
    parse_mode: str = "profile"   # profile | fallback

    @property
    def chunk_id(self) -> str:
        return f"{self.source_id}::{self.clause_id}"

    @property
    def citation(self) -> str:
        cite = f"{self.source_short} {self.clause_id}"
        if self.page_start:
            cite += f", p.{self.page_start}" + (f"-{self.page_end}" if self.page_end and self.page_end != self.page_start else "")
        return cite

    def to_dict(self) -> dict:
        d = asdict(self)
        d["chunk_id"], d["citation"] = self.chunk_id, self.citation
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Clause":
        keys = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in d.items() if k in keys})


@dataclass(frozen=True)
class Profile:
    clause_start: tuple[str, ...] = ()     # group 1 = clause id, group 2 = first text
    headings: tuple[str, ...] = ()         # group 1 = number/label, group 2 = title
    drop: tuple[str, ...] = ()
    end_marker: str | None = None          # group 1 = rule id; closes the open rule
    min_clauses: int = 3


PROFILES: dict[str, Profile] = {
    "markdown": Profile(
        headings=(r"^#{1,2}\s+((?:DB-[A-Z-]+)\s+\d+(?:\.\d+)*)\s+(.+)$",),
        clause_start=(r"^#{3,4}\s+((?:DB-[A-Z-]+)\s+\d+(?:\.\d+)*)\s+(.+)$",),
        min_clauses=1),
    "cbuae_cps": Profile(
        clause_start=(r"^(\d+\.\d+\.\d+\.\d+)\.?\s+(.*)$",),
        headings=(r"^(Article\s+\d+)\s*[:\-–]\s*(.+)$", r"^(\d+\.\d+(?:\.\d+)?)\s+([A-Z][^.]{2,150})$"),
        drop=(r"^Consumer Protection Standards$", r"^\d{1,3}$")),
    "cbuae_rulebook": Profile(
        clause_start=(r"^(\d+\.\d+\.\d+\.\d+)\.?\s*(.*)$",),
        headings=(r"^#*\s*(Article\s+\d+)\s*[:\-–]?\s*(.*)$", r"^#*\s*(\d+\.\d+(?:\.\d+)?)\.?\s+(.{3,150})$")),
    "faq_html": Profile(
        headings=(r"^#{1,2}\s+()(.+)$",),
        clause_start=(r"^#{3,4}\s+()(.+\?)\s*$", r"^#{3,4}\s+()(.+)$"),
        min_clauses=2),
    "visa_rules": Profile(
        headings=(r"^(\d{1,2}(?:\.\d{1,2}){1,4})\s+([A-Z].{2,150})$",),
        end_marker=r"ID#\s*:?\s*(\d{6,10})",
        drop=(r"^Visa Core Rules and Visa Product and Service Rules", r"^©\s*\d{4}", r"^Visa Public$", r"^\d{1,4}$")),
    "mastercard_cbg": Profile(
        headings=(r"^(Chapter\s+\d+)[:.\s]+(.+)$", r"^(Reason Code\s+\d{4})\s*[—\-–:]?\s*(.*)$",
                  r"^(\d{1,2}(?:\.\d{1,2}){0,3})\s+([A-Z].{2,150})$"),
        drop=(r"^Chargeback Guide", r"^©\s*\d{4}", r"^\d{1,4}$")),
    "headings_pdf": Profile(
        headings=(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\s+([A-Z].{2,150})$",),
        drop=(r"^\d{1,4}$",)),
}


# ---------- text extraction ----------

def pdf_lines(path: Path) -> list[tuple[str, int]]:
    from pypdf import PdfReader  # imported here so the rest works without it

    reader = PdfReader(str(path))
    pages = [(p.extract_text() or "") for p in reader.pages]
    # drop lines repeated on more than 40% of pages (running headers and footers)
    counts = Counter(l.strip() for pg in pages for l in set(pg.splitlines()) if l.strip())
    repeated = {l for l, c in counts.items() if len(pages) > 5 and c > 0.4 * len(pages)}
    out = []
    for i, pg in enumerate(pages, start=1):
        for line in pg.splitlines():
            s = line.strip()
            if s and s not in repeated:
                out.append((s, i))
    return out


def html_lines(path: Path) -> list[tuple[str, int]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript", "form"]):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    out = []
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "dt", "dd", "summary", "button"]):
        if el.find(["p", "li", "h1", "h2", "h3", "h4"]):
            continue  # take the innermost blocks only
        text = " ".join(el.get_text(" ", strip=True).split())
        if not text:
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            text = "#" * int(el.name[1]) + " " + text
        elif el.name in ("summary", "button", "dt") and text.endswith("?"):
            text = "### " + text
        out.append((text, 0))
    return out


def markdown_lines(path: Path) -> list[tuple[str, int]]:
    body = path.read_text(encoding="utf-8")
    if body.startswith("---"):
        body = body.split("---", 2)[2]
    return [(l.rstrip(), 0) for l in body.splitlines() if l.strip()]


# ---------- splitting ----------

def _split_long(clause: Clause) -> list[Clause]:
    if len(clause.text) <= MAX_CHARS:
        return [clause]
    sentences = re.split(r"(?<=[.;:!?؟])\s+", clause.text)
    parts, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) > MAX_CHARS:
            parts.append(cur)
            cur = ""
        cur = f"{cur} {s}".strip()
    if cur:
        parts.append(cur)
    out = []
    for i, p in enumerate(parts, start=1):
        c = Clause(**{**asdict(clause), "text": p, "clause_id": f"{clause.clause_id} (part {i})"})
        out.append(c)
    return out


def split_clauses(lines: list[tuple[str, int]], src: Source) -> list[Clause]:
    prof = PROFILES[src.profile]
    starts = [re.compile(p) for p in prof.clause_start]
    heads = [re.compile(p) for p in prof.headings]
    drops = [re.compile(p) for p in prof.drop]
    end_re = re.compile(prof.end_marker) if prof.end_marker else None
    url = src.urls[0] if src.urls else ""

    clauses: list[Clause] = []
    heading_path: list[tuple[str, str]] = []  # (number, title)
    cur: dict | None = None
    q_counter = 0

    def heading_str() -> str:
        return " > ".join(f"{n} {t}".strip() for n, t in heading_path)

    def close(clause_id: str | None = None, end_page: int | None = None):
        nonlocal cur
        if cur and cur["text"].strip():
            cid = clause_id or cur["id"]
            clauses.append(Clause(src.source_id, src.short, cid, cur["heading"], " ".join(cur["text"].split()),
                                  cur["page"] or None, (end_page or cur["last_page"]) or None,
                                  "ar" if is_arabic(cur["text"]) else src.language,
                                  url + (f"#page={cur['page']}" if cur["page"] and src.kind == "pdf" else "")))
        cur = None

    for text, page in lines:
        if any(d.search(text) for d in drops):
            continue
        m_start = next((m for r in starts if (m := r.match(text))), None)
        m_head = None if m_start else next((m for r in heads if (m := r.match(text))), None)
        if m_head:
            close()
            num, title = m_head.group(1).strip(), m_head.group(2).strip()
            if num[:1].isdigit():
                depth = num.count(".") + 1
                heading_path[:] = [h for h in heading_path if not h[0][:1].isdigit() or h[0].count(".") + 1 < depth]
            else:
                heading_path.clear()
            heading_path.append((num, title))
            if end_re or not starts:   # heading-delimited sources: the heading opens a section clause
                cur = {"id": num or title[:40], "heading": heading_str(), "text": "", "page": page, "last_page": page}
            continue
        if m_start:
            close()
            cid, first = m_start.group(1).strip(), m_start.group(2).strip()
            if not cid:
                q_counter += 1
                cid = f"Q{q_counter}"
            title = first if src.kind != "pdf" and len(first) < 160 else ""
            cur = {"id": cid, "heading": " > ".join(x for x in [heading_str(), title] if x),
                   "text": "" if title else first, "page": page, "last_page": page}
            if title and src.profile == "faq_html":
                cur["text"] = first + " "
            continue
        if cur is None:
            if not heading_path:
                continue
            num, title = heading_path[-1]
            cur = {"id": num or title[:40], "heading": heading_str(), "text": "", "page": page, "last_page": page}
        cur["text"] += " " + text
        cur["last_page"] = page
        if end_re and (m_end := end_re.search(text)):
            section = heading_path[-1][0] if heading_path else ""
            cur["text"] = end_re.sub("", cur["text"])
            close(f"{section} ID#{m_end.group(1)}".strip(), page)
    close()

    if src.keep_sections:
        clauses = [c for c in clauses if c.clause_id.split()[0].startswith(src.keep_sections)
                   or c.heading.startswith(src.keep_sections)]
    out = [p for c in clauses for p in _split_long(c)]
    if len(out) < prof.min_clauses:
        return fallback_chunks(lines, src)
    return out


def fallback_chunks(lines: list[tuple[str, int]], src: Source) -> list[Clause]:
    """Paragraph-ish chunks cited by page, used when a profile fails on a layout."""
    out, buf, page0, last = [], [], None, None
    n = 0

    def flush():
        nonlocal buf, page0, n
        if buf:
            n += 1
            text = " ".join(buf)
            out.append(Clause(src.source_id, src.short, f"chunk {n}", "", text, page0 or None, last or None,
                              "ar" if is_arabic(text) else src.language,
                              (src.urls[0] + (f"#page={page0}" if page0 else "")) if src.urls else "",
                              parse_mode="fallback"))
        buf, page0 = [], None

    for text, page in lines:
        if page0 is None:
            page0 = page
        buf.append(text)
        last = page
        if sum(len(b) for b in buf) > 1200:
            flush()
    flush()
    return out


def parse_source(src: Source, path: Path) -> list[Clause]:
    if src.kind == "pdf":
        lines = pdf_lines(path)
    elif src.kind == "html":
        lines = html_lines(path)
    else:
        lines = markdown_lines(path)
    return split_clauses(lines, src)
