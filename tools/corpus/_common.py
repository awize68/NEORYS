"""Outils communs à la génération du corpus : mise en page Word, équations Word (OMML),
figures (droites graduées, repères), PDF ReportLab.

Ces fonctions imitent ce que font réellement les enseignants : encadrés colorés faits avec
un tableau à une cellule, équations saisies avec l'éditeur d'équations de Word, figures
insérées comme images, en-têtes et pieds de page.
"""
from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml import parse_xml  # noqa: E402
from docx.oxml.ns import nsdecls, qn  # noqa: E402
from docx.shared import Cm, Pt, RGBColor  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "corpus"
BUILD = ROOT / "tools" / "corpus" / ".build"   # figures intermédiaires (non versionnées)
FIXED_DATE = dt.datetime(2026, 11, 2, 8, 0, 0)

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


# --------------------------------------------------------------------------- Word
def new_document(author: str, title: str, font: str = "Calibri", size: int = 11,
                 margins_cm: float = 1.8) -> Document:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = font
    style.font.size = Pt(size)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    for s in ("Heading 1", "Heading 2", "Heading 3", "Title"):
        doc.styles[s].font.name = font
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(margins_cm)
        section.top_margin = section.bottom_margin = Cm(1.5)
    cp = doc.core_properties
    cp.author = author
    cp.last_modified_by = author
    cp.title = title
    cp.created = FIXED_DATE
    cp.modified = FIXED_DATE
    cp.revision = 1
    return doc


def header_footer(doc: Document, left: str, right: str, footer: str) -> None:
    section = doc.sections[0]
    hp = section.header.paragraphs[0]
    hp.text = f"{left}\t\t{right}"
    for r in hp.runs:
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    fp = section.footer.paragraphs[0]
    fp.text = footer
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in fp.runs:
        r.font.size = Pt(8)
        r.font.color.rgb = RGBColor(0x77, 0x77, 0x77)


def shade(cell, hex_fill: str) -> None:
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{hex_fill}"/>'))


def borders(table, color: str = "4472C4", size: int = 12) -> None:
    tbl_pr = table._tbl.tblPr
    xml = (f'<w:tblBorders {nsdecls("w")}>'
           + "".join(f'<w:{side} w:val="single" w:sz="{size}" w:space="0" w:color="{color}"/>'
                     for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
           + "</w:tblBorders>")
    tbl_pr.append(parse_xml(xml))


def add_rich(paragraph, text: str, size: int | None = None, color: RGBColor | None = None):
    """Texte avec balises légères : **gras**, __souligné__, //italique//."""
    import re
    tokens = re.split(r"(\*\*.+?\*\*|__.+?__|//.+?//)", text)
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("**"):
            run = paragraph.add_run(tok[2:-2]); run.bold = True
        elif tok.startswith("__"):
            run = paragraph.add_run(tok[2:-2]); run.underline = True
        elif tok.startswith("//"):
            run = paragraph.add_run(tok[2:-2]); run.italic = True
        else:
            run = paragraph.add_run(tok)
        if size:
            run.font.size = Pt(size)
        if color is not None:
            run.font.color.rgb = color
    return paragraph


def para(doc_or_cell, text: str = "", style: str | None = None, bold: bool = False,
         align=None, size: int | None = None, space_after: int | None = None, color=None):
    p = doc_or_cell.add_paragraph(style=style) if style else doc_or_cell.add_paragraph()
    add_rich(p, f"**{text}**" if bold and text else text, size=size, color=color)
    if align is not None:
        p.alignment = align
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def encadre(doc: Document, title: str, lines: list, fill: str = "E8F0FB", border: str = "4472C4",
            title_color: RGBColor = RGBColor(0x1F, 0x3B, 0x73)):
    """Encadré « Définition », « Propriété »… : un tableau à une cellule, comme dans Word.

    lines : chaînes (texte riche) ou callables(cell) pour insérer une équation, une liste…
    """
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders(table, border)
    cell = table.rows[0].cells[0]
    shade(cell, fill)
    first = cell.paragraphs[0]
    if title:
        add_rich(first, f"**{title}**", color=title_color)
    for line in lines:
        if callable(line):
            line(cell)
        else:
            para(cell, line, space_after=2)
    doc.add_paragraph()
    return table


def simple_table(doc_or_cell, rows: list[list[str]], header_fill: str = "D9E2F3",
                 widths_cm: list[float] | None = None, border: str = "808080", font_size: int = 10):
    table = doc_or_cell.add_table(rows=len(rows), cols=len(rows[0]))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders(table, border, 6)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = table.rows[i].cells[j]
            cell.paragraphs[0].text = ""
            add_rich(cell.paragraphs[0], f"**{value}**" if i == 0 and value else value, size=font_size)
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            if i == 0 and header_fill:
                shade(cell, header_fill)
            if widths_cm:
                cell.width = Cm(widths_cm[j])
    return table


def picture(doc: Document, path: Path, width_cm: float, caption: str | None = None, alt: str | None = None):
    doc.add_picture(str(path), width=Cm(width_cm))
    pic_par = doc.paragraphs[-1]
    pic_par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if alt:
        # Texte alternatif, comme le remplit Word (« Modifier le texte de remplacement »).
        for docpr in pic_par._p.iter(qn("wp:docPr")):
            docpr.set("descr", alt)
    if caption:
        para(doc, f"//{caption}//", align=WD_ALIGN_PARAGRAPH.CENTER, size=9)


# ------------------------------------------------------------- équations Word (OMML)
def _m_run(text: str) -> str:
    from xml.sax.saxutils import escape
    return f'<m:r><m:rPr><m:sty m:val="p"/></m:rPr><m:t xml:space="preserve">{escape(text)}</m:t></m:r>'


def omml(*parts) -> str:
    """parts : str (texte) ou ("frac", num, den). Renvoie le XML d'un m:oMath."""
    body = ""
    for p in parts:
        if isinstance(p, tuple) and p[0] == "frac":
            body += f"<m:f><m:num>{_m_run(p[1])}</m:num><m:den>{_m_run(p[2])}</m:den></m:f>"
        else:
            body += _m_run(p)
    return f'<m:oMath xmlns:m="{M_NS}">{body}</m:oMath>'


def math_line(container, prefix: str, *parts, suffix: str = "", center: bool = False):
    """Paragraphe contenant du texte puis une équation Word native."""
    p = container.add_paragraph()
    if prefix:
        add_rich(p, prefix)
    p._p.append(parse_xml(omml(*parts)))
    if suffix:
        add_rich(p, suffix)
    if center:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


# ------------------------------------------------------------------------- figures
def number_line(path: Path, bound: float, op: str | None, lo: int, hi: int, label: str | None = None,
                width: float = 7, color: str = "#2E75B6") -> Path:
    """Droite graduée à la française : crochet tourné vers les solutions si la borne est incluse.

    op : '>', '>=', '<', '<=' ou None (droite vierge à compléter par l'élève).
    """
    fig, ax = plt.subplots(figsize=(width, 1.1), dpi=150)
    ax.set_xlim(lo - 0.6, hi + 0.6)
    ax.set_ylim(-1, 1)
    ax.axis("off")
    ax.annotate("", xy=(hi + 0.5, 0), xytext=(lo - 0.5, 0),
                arrowprops=dict(arrowstyle="-|>", lw=1.2, color="black"))
    for t in range(lo, hi + 1):
        ax.plot([t, t], [-0.12, 0.12], color="black", lw=1)
        ax.text(t, -0.45, f"{t}".replace("-", "−"), ha="center", va="center", fontsize=9)
    if op:
        right = op in (">", ">=")
        incl = op in (">=", "<=")
        x0, x1 = (bound, hi + 0.45) if right else (lo - 0.45, bound)
        ax.fill_between([x0, x1], -0.09, 0.09, color=color, alpha=0.55, lw=0)
        # crochet : « [ » ouvre vers la droite, « ] » ouvre vers la gauche
        bracket = ("[" if right else "]") if incl else ("]" if right else "[")
        ax.text(bound, 0.02, bracket, ha="center", va="center", fontsize=20, color="#C00000", fontweight="bold")
        if bound != int(bound):
            ax.text(bound, -0.45, f"{bound}".replace(".", ",").replace("-", "−"), ha="center",
                    va="center", fontsize=9, color="#C00000")
    if label:
        ax.text(lo - 0.5, 0.65, label, fontsize=10, ha="left")
    fig.tight_layout(pad=0.1)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path


def repere(path: Path, funcs: list[tuple], xlim=(-4, 4), ylim=(-4, 6), size=(4.2, 4.2),
           points: list[tuple] | None = None, blank: bool = False) -> Path:
    """Repère orthonormé quadrillé. funcs : (callable, étiquette, couleur)."""
    import numpy as np
    fig, ax = plt.subplots(figsize=size, dpi=150)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_xticks(range(xlim[0], xlim[1] + 1))
    ax.set_yticks(range(ylim[0], ylim[1] + 1))
    ax.grid(True, color="#BBBBBB", lw=0.6)
    ax.set_aspect("equal")
    ax.axhline(0, color="black", lw=1.1)
    ax.axvline(0, color="black", lw=1.1)
    ax.tick_params(labelsize=7)
    ax.set_xticklabels([str(t).replace("-", "−") if t else "" for t in range(xlim[0], xlim[1] + 1)])
    ax.set_yticklabels([str(t).replace("-", "−") if t else "" for t in range(ylim[0], ylim[1] + 1)])
    ax.text(0.1, -0.5, "0", fontsize=7)
    xs = np.linspace(xlim[0], xlim[1], 400)
    if not blank:
        for f, lab, col in funcs:
            ys = f(xs)
            ax.plot(xs, ys, color=col, lw=1.8)
            # étiquette placée près du bord droit, dans la fenêtre
            for xl in np.linspace(xlim[1] - 0.5, xlim[0] + 0.5, 60):
                yl = f(np.array([xl]))[0]
                if ylim[0] + 0.5 < yl < ylim[1] - 0.5:
                    ax.text(xl + 0.1, yl + 0.3, lab, color=col, fontsize=9, fontweight="bold")
                    break
    for (px, py, lab) in points or []:
        ax.plot(px, py, "x", color="black")
        ax.text(px + 0.15, py + 0.15, lab, fontsize=8)
    fig.tight_layout(pad=0.2)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path


# ----------------------------------------------------------------------- conversion
def docx_to_pdf(docx_path: Path, out_dir: Path) -> Path:
    """Export PDF par LibreOffice, comme un enseignant qui « enregistre sous PDF »."""
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)],
                   check=True, capture_output=True, timeout=180)
    return out_dir / (docx_path.stem + ".pdf")


def register_pdf_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    base = "/usr/share/fonts/truetype/dejavu/"
    for name, file in (("DejaVu", "DejaVuSans.ttf"), ("DejaVu-Bold", "DejaVuSans-Bold.ttf"),
                       ("DejaVu-Oblique", "DejaVuSans.ttf")):  # pas d’oblique installée : italique simulée par le romain
        try:
            pdfmetrics.registerFont(TTFont(name, base + file))
        except Exception:  # déjà enregistrée
            pass
    from reportlab.lib.fonts import addMapping
    addMapping("DejaVu", 0, 0, "DejaVu")
    addMapping("DejaVu", 1, 0, "DejaVu-Bold")
    addMapping("DejaVu", 0, 1, "DejaVu-Oblique")
    addMapping("DejaVu", 1, 1, "DejaVu-Bold")
