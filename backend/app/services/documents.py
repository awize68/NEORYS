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
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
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
        elif ext == ".pptx":
            chunks = _parse_pptx(data)
        elif ext == ".md":
            chunks = _parse_markdown(data.decode("utf-8"))
        else:
            raise DocumentUnreadable(f"Format non pris en charge : {extension} (attendus : PDF, DOCX, PPTX, MD)")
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
            rows = []
            for r in t.rows:
                cells = []
                for c in r.cells:
                    txt = "\n".join(_clean(_docx_paragraph_text(cp)) for cp in c._tc.iter(f"{{{W_NS}}}p"))
                    cells.append(txt.strip())
                rows.append(" | ".join(dict.fromkeys(cells)))  # cellules fusionnées : une seule fois
            out.append(ParsedChunk("table", "\n".join(rows), {"table": True, "section": section}))
            continue
        if tag != "p":
            continue
        p_index += 1
        p = Paragraph(el, doc)
        text = _clean(_docx_paragraph_text(el))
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


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _docx_paragraph_text(p_el) -> str:
    """Texte d'un paragraphe Word dans l'ordre, y compris les équations (OMML) rendues en ligne
    (fraction 12/4 -> « 12/4 », et non « 124 ») ; le texte de remplacement des images entre crochets."""
    parts: list[str] = []

    def walk(el):
        tag = el.tag
        if tag == f"{{{M_NS}}}oMath":
            parts.append(_omml_text(el))
            return
        if tag == f"{{{W_NS}}}t":
            parts.append(el.text or "")
        elif tag == f"{{{W_NS}}}tab":
            parts.append(" ")
        elif tag.endswith("}docPr") and (el.get("descr") or "").strip():
            parts.append(f" [image : {el.get('descr').strip()}] ")
        for child in el:
            walk(child)

    walk(p_el)
    return "".join(parts)


def _omml_text(el) -> str:
    """Rendu linéaire d'une formule OMML : fractions, puissances, racines, indices."""
    def m(name):
        return f"{{{M_NS}}}{name}"

    def group(e) -> str:
        t = _omml_text(e) if e is not None else ""
        return t if len(t) <= 1 or re.fullmatch(r"[\w,.−-]+", t) and not t[1:].count("−") else f"({t})"

    tag = el.tag
    if tag == m("t"):
        return el.text or ""
    if tag == m("f"):
        return f"{group(el.find(m('num')))}/{group(el.find(m('den')))}"
    if tag == m("sSup"):
        return f"{_omml_text(el.find(m('e')))}^{group(el.find(m('sup')))}"
    if tag == m("sSub"):
        return f"{_omml_text(el.find(m('e')))}_{group(el.find(m('sub')))}"
    if tag == m("rad"):
        return f"√{group(el.find(m('e')))}"
    if tag == m("d"):  # délimiteurs (parenthèses)
        inner = "".join(_omml_text(c) for c in el if c.tag == m("e"))
        return f"({inner})"
    return "".join(_omml_text(c) for c in el if not c.tag.endswith("Pr"))


# --------------------------------------------------------------------------- PPTX
def _parse_pptx(data: bytes) -> list[ParsedChunk]:
    """Une diapositive = un titre, ses zones de texte, ses tableaux, puis ses notes du présentateur."""
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    out: list[ParsedChunk] = []
    for n, slide in enumerate(prs.slides, start=1):
        title_shape = slide.shapes.title
        title = _clean(title_shape.text_frame.text) if title_shape is not None and title_shape.has_text_frame else ""
        section = title or f"Diapositive {n}"
        out.append(ParsedChunk("heading", title or f"Diapositive {n}", {"slide": n}))
        shapes = sorted(slide.shapes, key=lambda sh: ((sh.top or 0), (sh.left or 0)))
        for sh in _flatten_shapes(shapes):
            if title_shape is not None and sh.shape_id == title_shape.shape_id:
                continue
            loc = {"slide": n, "shape": sh.name, "section": section}
            if getattr(sh, "has_table", False) and sh.has_table:
                rows = [" | ".join(_clean(c.text) for c in r.cells) for r in sh.table.rows]
                out.append(ParsedChunk("table", "\n".join(rows), loc))
            elif sh.has_text_frame:
                paras = [_clean(p.text) for p in sh.text_frame.paragraphs]
                paras = [p for p in paras if p]
                if not paras:
                    continue
                bulleted = len(paras) > 1 and any(p.level > 0 or _pptx_bullet(p) for p in sh.text_frame.paragraphs)
                out.append(ParsedChunk("list" if bulleted else "paragraph", "\n".join(paras), loc))
        if slide.has_notes_slide:
            notes = _clean(slide.notes_slide.notes_text_frame.text.replace("\n", " "))
            if notes:
                out.append(ParsedChunk("paragraph", f"[Notes du présentateur] {notes}",
                                       {"slide": n, "notes": True, "section": section}))
    return out


def _flatten_shapes(shapes):
    for sh in shapes:
        if sh.shape_type == 6:  # groupe
            yield from _flatten_shapes(sh.shapes)
        else:
            yield sh


def _pptx_bullet(p) -> bool:
    ppr = p._p.pPr
    return ppr is not None and any(c.tag.endswith(("buChar", "buAutoNum")) for c in ppr)


# --------------------------------------------------------------------------- PDF
def _parse_pdf(data: bytes) -> list[ParsedChunk]:
    import pymupdf

    if hasattr(pymupdf, "no_recommend_layout"):
        pymupdf.no_recommend_layout()
    doc = pymupdf.open(stream=data, filetype="pdf")
    # éléments dans l'ordre de lecture : ("text", page, lignes, bbox) ou ("table", page, lignes, bbox)
    items: list[tuple[str, int, Any, tuple]] = []
    sizes: list[float] = []
    for pno, page in enumerate(doc, start=1):
        tables = []
        try:
            tables = [(tuple(t.bbox), t.extract()) for t in page.find_tables().tables]
        except Exception:  # noqa: BLE001  détection de tableaux indisponible : on garde le texte brut
            tables = []
        placed: set[int] = set()
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            bbox = tuple(round(v, 1) for v in b["bbox"])
            ti = next((i for i, (tb, _) in enumerate(tables) if _inside(bbox, tb)), None)
            if ti is not None:
                if ti not in placed:
                    placed.add(ti)
                    items.append(("table", pno, tables[ti][1], tuple(round(v, 1) for v in tables[ti][0])))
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
                items.append(("text", pno, lines, bbox))
        for i, (tb, rows) in enumerate(tables):
            if i not in placed:
                items.append(("table", pno, rows, tuple(round(v, 1) for v in tb)))
    body = median(sizes) if sizes else 10.0

    out: list[ParsedChunk] = []
    section = None
    for kind, pno, payload, bbox in items:
        loc = {"page": pno, "bbox": list(bbox), "section": section}
        if kind == "table":
            rows = [" | ".join(dict.fromkeys(_clean((c or "").replace("\n", " ")) for c in r if c)) for r in payload]
            rows = [r for r in rows if r]
            if rows:
                out.append(ParsedChunk("table", "\n".join(rows), loc))
            continue
        lines = payload
        text = _clean(" ".join(t for t, _, _ in lines))
        big = max(s for _, s, _ in lines) >= body * 1.2
        all_bold = all(b for _, _, b in lines)
        if (big or all_bold) and len(text) <= 120 and len(lines) <= 2:
            section = text
            out.append(ParsedChunk("heading", text, {**loc, "section": None}))
            continue
        if any(BULLET.match(t) for t, _, _ in lines):
            # une liste : un élément par puce (les lignes de continuation sont rattachées)
            items_: list[str] = []
            for t, _, _ in lines:
                if BULLET.match(t) or not items_:
                    items_.append(_clean(BULLET.sub("", t)))
                else:
                    items_[-1] = _clean(items_[-1] + " " + t)
            if section and EXERCISE_SECTION.search(section):
                out.extend(ParsedChunk("exercise", it, loc) for it in items_)
            else:
                out.append(ParsedChunk("list", "\n".join(items_), loc))
            continue
        out.append(ParsedChunk("paragraph", text, loc))
    return out


def _inside(inner: tuple, outer: tuple, tol: float = 2.0) -> bool:
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol and inner[2] <= outer[2] + tol
            and inner[3] <= outer[3] + tol)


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
