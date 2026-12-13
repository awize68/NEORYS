#!/usr/bin/env python3
"""Vérifie la cohérence du corpus de test (data/corpus) et de sa vérité terrain.

Pour chaque fichier verite-terrain/*.yaml :
  1. le document existe et son texte est extractible (ou pas, comme annoncé : scan) ;
  2. chaque « passage » cité est bien présent dans le texte extrait du document
     (c'est ce qui permet d'évaluer la provenance des éléments extraits, RG-M2-02) ;
  3. chaque référence (K.., C.., P.., M.. ou FK.., FC.., FP.., FM..) existe dans le référentiel ;
  4. chaque réponse mathématique (exemples, exercices, questions) est vérifiée avec SymPy ;
  5. pour une évaluation, la somme des points des questions est égale au total annoncé.

L'extraction de texte utilisée ici est volontairement simple (python-docx, python-pptx, pypdf) :
c'est une référence pour le corpus, pas l'extracteur du backend.

Usage : python tools/corpus/check_corpus.py [--show-text FICHIER]
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

import yaml
from sympy import Eq, FiniteSet, Rational, S, Symbol, nsimplify, solveset, sympify
from sympy.core.relational import Ge, Gt, Le, Lt
from sympy.solvers.inequalities import solve_univariate_inequality

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "corpus"
X = Symbol("x", real=True)
REL = {"<=": Le, ">=": Ge, "<": Lt, ">": Gt}
errors: list[str] = []
checked = {"documents": 0, "passages": 0, "references": 0, "reponses": 0}


def fail(where: str, msg: str) -> None:
    errors.append(f"{where}: {msg}")


# ------------------------------------------------------------------ extraction de texte
def text_docx(path: Path) -> str:
    from docx import Document
    from docx.oxml.ns import qn
    doc = Document(path)
    w_t, m_t = qn("w:t"), "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"
    parts = []
    for part in [doc.element.body] + [s.header._element for s in doc.sections] + [s.footer._element for s in doc.sections]:
        for p in part.iter(qn("w:p")):
            parts.append("".join(el.text or "" for el in p.iter() if el.tag in (w_t, m_t)))
    for el in doc.element.body.iter(qn("wp:docPr")):  # texte de remplacement des images
        parts.append(el.get("descr") or "")
    return "\n".join(parts)


def text_pptx(path: Path) -> str:
    from pptx import Presentation
    prs = Presentation(path)
    parts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
        if slide.has_notes_slide:
            parts.append(slide.notes_slide.notes_text_frame.text)
    return "\n".join(parts)


def text_pdf(path: Path) -> str:
    from pypdf import PdfReader
    return "\n".join((page.extract_text() or "") for page in PdfReader(path).pages)


def extract(path: Path) -> str:
    return {".docx": text_docx, ".pptx": text_pptx, ".pdf": text_pdf}[path.suffix](path)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"[−–‐‑]", "-", s)
    s = s.replace("’", "'").replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


# ------------------------------------------------------------------ référentiels
def load_referential(ref_path: str) -> set[str]:
    p = ROOT / ref_path
    ids: set[str] = set()
    files = [p] if p.is_file() else sorted(p.glob("*.yaml"))
    for f in files:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for key in ("concepts", "competencies", "prerequisites", "misconceptions"):
            for obj in data.get(key) or []:
                ids.add(obj["id"])
    return ids


# ------------------------------------------------------------------ vérification SymPy
def parse_relation(rel: str):
    for op in ("<=", ">=", "<", ">", "="):
        if op in rel:
            lhs, rhs = rel.split(op, 1)
            L, R = sympify(lhs, locals={"x": X}), sympify(rhs, locals={"x": X})
            return op, L, R
    raise ValueError(rel)


def check_answer(where: str, item: dict) -> None:
    kind = item.get("type")
    math = item.get("math")
    rep = str(item.get("reponse", ""))
    if kind not in ("equation", "inequation", "verification", "calcul", "antecedents", "affine_deux_points"):
        return  # ouvert, representation, identification : pas de vérification automatique
    try:
        if kind == "equation":
            op, L, R = parse_relation(math)
            sol = solveset(Eq(L, R), X, S.Reals)
            if sol != {nsimplify(sympify(rep))}:
                fail(where, f"{math} : solution attendue {rep}, SymPy trouve {sol}")
        elif kind == "inequation":
            op, L, R = parse_relation(math)
            got = solve_univariate_inequality(REL[op](L, R), X, relational=False)
            rop, rL, rR = parse_relation(rep)
            want = solve_univariate_inequality(REL[rop](rL, rR), X, relational=False)
            if got != want:
                fail(where, f"{math} : réponse attendue {rep}, SymPy trouve {got}")
            ctx = item.get("contexte") or {}
            if "entier_min" in ctx or "entier_max" in ctx:
                ints = [k for k in range(-1000, 1001) if Rational(k) in got]
                if "entier_min" in ctx and min(ints) != ctx["entier_min"]:
                    fail(where, f"{math} : plus petit entier solution {min(ints)} ≠ {ctx['entier_min']}")
                if "entier_max" in ctx and max(ints) != ctx["entier_max"]:
                    fail(where, f"{math} : plus grand entier solution {max(ints)} ≠ {ctx['entier_max']}")
        elif kind == "verification":
            op, L, R = parse_relation(math)
            c = sympify(str(item["candidat"]))
            ok = bool(Eq(L.subs(X, c), R.subs(X, c))) if op == "=" else bool(REL[op](L.subs(X, c), R.subs(X, c)))
            if ("oui" if ok else "non") != rep:
                fail(where, f"{math} pour x = {c} : attendu {rep}, calcul {ok}")
        elif kind == "calcul":
            val = sympify(math, locals={"x": X})
            if nsimplify(val - sympify(rep)) != 0:
                fail(where, f"{math} = {val}, attendu {rep}")
        elif kind == "antecedents":
            op, L, R = parse_relation(math)
            sol = solveset(Eq(L, R), X, S.Reals)
            want = {nsimplify(sympify(v)) for v in (item.get("solutions") or [])}
            if sol != FiniteSet(*want):
                fail(where, f"{math} : antécédents attendus {want}, SymPy trouve {sol}")
        elif kind == "affine_deux_points":
            (x1, y1), (x2, y2) = item["couples"]
            a = Rational(sympify(y2) - sympify(y1), sympify(x2) - sympify(x1))
            b = sympify(y1) - a * sympify(x1)
            got = sympify(rep, locals={"x": X})
            if (got - (a * X + b)).simplify() != 0:
                fail(where, f"fonction affine par {item['couples']} : attendu {rep}, calcul {a}x + {b}")
        checked["reponses"] += 1
    except Exception as exc:  # noqa: BLE001
        fail(where, f"{math} : vérification impossible ({exc})")


# ------------------------------------------------------------------ parcours
def walk_passages(node, path=""):
    """Toutes les valeurs de clé « passage » de la section attendu."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "passage" and isinstance(v, str):
                yield path, v
            else:
                yield from walk_passages(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk_passages(v, f"{path}[{i}]")


REF_KEYS = ("notions", "competences", "prerequis", "erreurs_types")


def check_file(gt_path: Path) -> None:
    gt = yaml.safe_load(gt_path.read_text(encoding="utf-8"))
    where = str(gt_path.relative_to(ROOT))
    meta = gt["document"]
    files = meta["fichier"] if isinstance(meta["fichier"], list) else [meta["fichier"]]
    ref_ids = load_referential(meta["referentiel"])
    att = gt.get("attendu") or {}

    for fname in files:
        doc_path = gt_path.parent.parent / "documents" / fname
        if not doc_path.exists():
            fail(where, f"document absent : {fname}")
            continue
        checked["documents"] += 1
        text = norm(extract(doc_path))
        if not meta.get("texte_extractible", True):
            if len(text) > 20:
                fail(where, f"{fname} : annoncé sans couche texte, mais {len(text)} caractères extraits")
            continue
        for p, passage in walk_passages(att, "attendu"):
            checked["passages"] += 1
            if norm(passage) not in text:
                fail(where, f"{fname} : passage introuvable ({p}) « {passage} »")
        for item in gt.get("ne_doit_pas_etre_extrait") or []:
            if norm(item["texte"]) not in text:
                fail(where, f"{fname} : texte piège introuvable « {item['texte']} »")

    # références
    for key in REF_KEYS:
        for obj in att.get(key) or []:
            checked["references"] += 1
            if obj["ref"] not in ref_ids:
                fail(where, f"{key} : référence inconnue {obj['ref']}")
    for key in ("prerequis_optionnels", "notions_optionnelles", "erreurs_types_optionnelles"):
        for ref in att.get(key) or []:
            if ref not in ref_ids:
                fail(where, f"{key} : référence inconnue {ref}")
    for obj in att.get("objectifs") or []:
        for ref in obj.get("competences") or []:
            if ref not in ref_ids:
                fail(where, f"objectif : compétence inconnue {ref}")

    # items
    items = list(att.get("exemples_resolus") or [])
    total = 0.0
    for it in att.get("items") or []:
        for c in it.get("competences") or []:
            if c["ref"] not in ref_ids:
                fail(where, f"item {it.get('id')} : compétence inconnue {c['ref']}")
        for mref in it.get("erreurs_discriminees") or []:
            if mref not in ref_ids:
                fail(where, f"item {it.get('id')} : erreur type inconnue {mref}")
        if not it.get("bonus"):
            total += float(it.get("points") or 0)
        subs = [float(si["points"]) for si in it.get("sous_items") or [] if "points" in si]
        if subs and it.get("points") is not None and abs(sum(subs) - float(it["points"])) > 1e-9:
            fail(where, f"item {it.get('id')} : somme des sous-questions {sum(subs)} ≠ {it['points']} points")
        items.append(it)
        items.extend(it.get("sous_items") or [])
    for i, it in enumerate(items):
        check_answer(f"{where} [{it.get('id', i)}]", it)
    if "total_points" in meta and abs(total - float(meta["total_points"])) > 1e-9:
        fail(where, f"somme des points {total} ≠ total annoncé {meta['total_points']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show-text", help="affiche le texte extrait d'un document du corpus (chemin)")
    args = ap.parse_args()
    if args.show_text:
        print(extract(Path(args.show_text)))
        return 0
    gts = sorted(CORPUS.glob("*/verite-terrain/*.yaml"))
    for gt in gts:
        check_file(gt)
    print(f"{len(gts)} fichiers de vérité terrain, {checked['documents']} documents, "
          f"{checked['passages']} passages, {checked['references']} références, "
          f"{checked['reponses']} réponses vérifiées avec SymPy.")
    if errors:
        print(f"\n{len(errors)} erreur(s) :")
        for e in errors:
            print("  -", e)
        return 1
    print("Corpus cohérent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
