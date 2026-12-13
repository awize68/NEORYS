"""Lecture des documents importés : texte et structure, SANS IA (F2.2).

Chaque document devient une liste ordonnée de blocs (`ParsedChunk`) : titres, paragraphes,
listes, tableaux, exercices. Un bloc a un identifiant stable dans sa version de document
(`b001`, `b002`...) et un `locator` (page, paragraphe source) : c'est la cible des provenances
`document` et des citations vérifiées (F2.4).
"""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from statistics import median
from typing import Any

SUPPORTED = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pdf": "application/pdf",
    ".md": "text/markdown",
}

EXERCISE_SECTION = re.compile(r"\bexercices?\b", re.IGNORECASE)
BULLET = re.compile(r"^\s*([•◦▪\-–*]|\d+[.)])\s+")


class DocumentUnreadable(Exception):
    pass


@dataclass
class ParsedChunk:
    kind: str  # heading | paragraph | list | table | exercise
    text: str
    locator: dict[str, Any] = field(default_factory=dict)
    anchor: str = ""


def parse_document(data: bytes, extension: str) -> list[ParsedChunk]:
    ext = extension.lower()
    try:
        if ext == ".docx":
            chunks = _parse_docx(data)
        elif ext == ".pdf":
            chunks = _parse_pdf(data)
        elif ext == ".md":
            chunks = _parse_markdown(data.decode("utf-8"))
        else:
            raise DocumentUnreadable(f"Format non pris en charge : {extension} (attendus : PDF, DOCX, MD)")
    except DocumentUnreadable:
        raise
    except Exception as exc:  # noqa: BLE001  fichier corrompu ou format inattendu
        raise DocumentUnreadable(f"Lecture du document impossible : {exc}") from exc
    chunks = [c for c in chunks if c.text.strip()]
    if not chunks:
        raise DocumentUnreadable("Le document ne contient aucun texte exploitable (document scanné ?).")
    for i, c in enumerate(chunks, start=1):
        c.anchor = f"b{i:03d}"
    _mark_exercises(chunks)
    return chunks


def _mark_exercises(chunks: list[ParsedChunk]) -> None:
    """Les éléments de liste d'une section « Exercices » sont des exercices, un par bloc."""
    in_exercises = False
    for c in chunks:
        if c.kind == "heading":
            in_exercises = bool(EXERCISE_SECTION.search(c.text))
        elif in_exercises and c.kind in ("list", "paragraph"):
            c.kind = "exercise"


# --------------------------------------------------------------------------- DOCX
def _parse_docx(data: bytes) -> list[ParsedChunk]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(io.BytesIO(data))
    out: list[ParsedChunk] = []
    section = None
    list_buf: list[str] = []
    list_start = 0
    p_index = -1

    def in_exercise_section() -> bool:
        return bool(section and EXERCISE_SECTION.search(section))

    def flush_list():
        nonlocal list_buf
        if list_buf:
            out.append(ParsedChunk("list", "\n".join(list_buf),
                                   {"paragraphs": [list_start, list_start + len(list_buf) - 1], "section": section}))
        list_buf = []

    for el in doc.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "tbl":
            flush_list()
            t = Table(el, doc)
            rows = [" | ".join(_clean(c.text) for c in r.cells) for r in t.rows]
            out.append(ParsedChunk("table", "\n".join(rows), {"table": True, "section": section}))
            continue
        if tag != "p":
            continue
        p_index += 1
        p = Paragraph(el, doc)
        text = _clean(p.text)
        if not text:
            continue
        style = (p.style.name if p.style is not None else "") or ""
        is_heading = style.startswith(("Heading", "Titre", "Title"))
        is_list = (not is_heading) and (
            "List" in style or "Liste" in style or style == "Compact" or el.find(".//{*}numPr") is not None)
        if is_heading:
            flush_list()
            section = text
            out.append(ParsedChunk("heading", text, {"paragraph": p_index, "style": style}))
        elif is_list and in_exercise_section():
            flush_list()  # un exercice = un bloc, pour un lien source précis
            out.append(ParsedChunk("exercise", text, {"paragraph": p_index, "section": section}))
        elif is_list:
            if not list_buf:
                list_start = p_index
            list_buf.append(text)
        else:
            flush_list()
            out.append(ParsedChunk("paragraph", text, {"paragraph": p_index, "section": section}))
    flush_list()
    return out


# --------------------------------------------------------------------------- PDF
def _parse_pdf(data: bytes) -> list[ParsedChunk]:
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    blocks: list[tuple[int, list[tuple[str, float, bool]], tuple]] = []
    sizes: list[float] = []
    for pno, page in enumerate(doc, start=1):
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            lines = []
            for ln in b["lines"]:
                spans = [s for s in ln["spans"] if s["text"].strip()]
                if not spans:
                    continue
                txt = "".join(s["text"] for s in ln["spans"])
                size = max(s["size"] for s in spans)
                bold = all((s["flags"] & 16) or "Bold" in s["font"] for s in spans)
                lines.append((txt, size, bold))
                sizes.extend(s["size"] for s in spans)
            if lines:
                blocks.append((pno, lines, tuple(round(v, 1) for v in b["bbox"])))
    body = median(sizes) if sizes else 10.0

    out: list[ParsedChunk] = []
    section = None
    for pno, lines, bbox in blocks:
        text = _clean(" ".join(t for t, _, _ in lines))
        loc = {"page": pno, "bbox": list(bbox), "section": section}
        big = max(s for _, s, _ in lines) >= body * 1.2
        all_bold = all(b for _, _, b in lines)
        if (big or all_bold) and len(text) <= 120 and len(lines) <= 2:
            section = text
            out.append(ParsedChunk("heading", text, {**loc, "section": None}))
            continue
        if any(BULLET.match(t) for t, _, _ in lines):
            # une liste : un élément par puce (les lignes de continuation sont rattachées)
            items: list[str] = []
            for t, _, _ in lines:
                if BULLET.match(t) or not items:
                    items.append(_clean(BULLET.sub("", t)))
                else:
                    items[-1] = _clean(items[-1] + " " + t)
            if section and EXERCISE_SECTION.search(section):
                out.extend(ParsedChunk("exercise", it, loc) for it in items)
            else:
                out.append(ParsedChunk("list", "\n".join(items), loc))
            continue
        out.append(ParsedChunk("paragraph", text, loc))
    return out


# --------------------------------------------------------------------------- Markdown
def _parse_markdown(text: str) -> list[ParsedChunk]:
    from app.packs.loader import split_markdown

    out = []
    section = None
    for kind, _anchor, body in split_markdown(text):
        if kind == "heading":
            section = body
        if kind == "list":
            body = "\n".join(BULLET.sub("", ln) for ln in body.splitlines())
        out.append(ParsedChunk(kind, body, {"section": section if kind != "heading" else None}))
    return out


def _clean(text: str) -> str:
    return re.sub(r"[ \t  ]+", " ", text).strip()


# --------------------------------------------------------------------------- citations
_EQUIV = str.maketrans({"’": "'", "‘": "'", "«": '"', "»": '"', "“": '"', "”": '"', "−": "-", "–": "-",
                        "—": "-", "×": "x", " ": " ", " ": " ", "…": "."})


def _normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Texte normalisé (casse, apostrophes, tirets, espaces) et, pour chaque caractère, sa position d'origine."""
    out, pos = [], []
    prev_space = True
    for i, ch in enumerate(text):
        c = unicodedata.normalize("NFKC", ch).translate(_EQUIV).casefold()
        for cc in c:
            if cc.isspace():
                if prev_space:
                    continue
                cc, prev_space = " ", True
            else:
                prev_space = False
            out.append(cc)
            pos.append(i)
    while out and out[-1] == " ":
        out.pop()
        pos.pop()
    return "".join(out), pos


def locate_quote(quote: str, text: str) -> tuple[int, int] | None:
    """Position [début, fin[ de `quote` dans `text`, tolérante à la typographie. None si absente."""
    q, _ = _normalize_with_map(quote.strip().strip('"«» '))
    if len(q) < 3:
        return None
    t, pos = _normalize_with_map(text)
    k = t.find(q)
    if k < 0:
        return None
    return pos[k], pos[k + len(q) - 1] + 1
