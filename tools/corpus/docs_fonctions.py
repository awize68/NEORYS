"""Chapitre « Fonctions linéaires et affines » (3e) : second chapitre, pour tester l'extensibilité.

| Fichier | Enseignant fictif | Style |
|---|---|---|
| fn01-cours-fonctions.docx | Mme Roux | cours structuré, encadrés, graphiques, équations Word |
| fn02-fiche-exercices-fonctions.pdf | M. Garnier | fiche d'exercices avec graphiques à lire |
| fn03-evaluation-fonctions.docx | Mme Benali | contrôle avec barème et repère vierge |
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

from _common import (BUILD, CORPUS, add_rich, encadre, header_footer, math_line, new_document, para, picture,
                     register_pdf_fonts, repere, simple_table)

OUT = CORPUS / "fonctions-lineaires-affines" / "documents"
FIG = BUILD / "fonctions"
m = "−"


# =============================================================== fn01 — cours
def fn01() -> Path:
    doc = new_document("Mme Roux", "Chapitre 8 - Fonctions linéaires et affines")
    header_footer(doc, "Mathématiques — 3e", "Chapitre 8", "Mme Roux — Année 2026-2027 — Cours à coller dans le cahier")
    para(doc, "Chapitre 8 : Fonctions linéaires et affines", style="Title").alignment = WD_ALIGN_PARAGRAPH.CENTER
    para(doc, "**Attendus de fin de 3e travaillés dans ce chapitre :**")
    for s in ("Je connais et j'utilise le vocabulaire : image, antécédent, f(x), f : x ↦ … .",
              "Je passe d'un mode de représentation d'une fonction à un autre (formule, tableau de valeurs, graphique).",
              "Je modélise une situation de proportionnalité par une fonction linéaire.",
              "Je reconnais une fonction affine et je détermine graphiquement ses coefficients."):
        para(doc, s, style="List Bullet")

    encadre(doc, "Rappels (cycle 3 et 5e-4e)", [
        "• Dans un tableau de proportionnalité, on passe d'une ligne à l'autre en multipliant par un même nombre : le coefficient de proportionnalité.",
        "• Un point du plan est repéré par ses coordonnées (abscisse ; ordonnée).",
        "• Calculer la valeur d'une expression : pour x = 2, 3x − 1 = 3 × 2 − 1 = 5.".replace("−", m),
    ], fill="FFF2CC", border="BF9000", title_color=RGBColor(0x7F, 0x60, 0x00))

    para(doc, "I. Notion de fonction", style="Heading 1")
    encadre(doc, "Définitions", [
        "Une **fonction** f est un processus qui, à un nombre x, associe **un unique** nombre noté f(x).",
        f"On note f : x ↦ f(x). Exemple : f : x ↦ x² {m} 1, c'est-à-dire f(x) = x² {m} 1.",
        "f(x) est l'**image** de x par la fonction f.",
        "Si f(x) = y, on dit que x est **un antécédent** de y par la fonction f.",
    ])
    para(doc, f"Exemple : f(3) = 3² {m} 1 = 8. L'image de 3 est 8 ; 3 est un antécédent de 8.")
    encadre(doc, "⚠ Attention", [
        f"Un nombre a **une seule** image, mais il peut avoir **plusieurs** antécédents (ou aucun). "
        f"Ici, f({m}3) = 8 aussi : 8 a deux antécédents, 3 et {m}3.",
        "f(3) se lit « f de 3 » : ce n'est pas « f multiplié par 3 » !",
    ], fill="FBE4E4", border="C00000", title_color=RGBColor(0xC0, 0x00, 0x00))

    para(doc, "Tableau de valeurs", style="Heading 2")
    para(doc, f"On a calculé quelques images par la fonction g : x ↦ 2x + 1.")
    simple_table(doc, [["x", f"{m}2", f"{m}1", "0", "1", "2", "3"],
                       ["g(x)", f"{m}3", f"{m}1", "1", "3", "5", "7"]])
    para(doc, "")
    para(doc, "Représentation graphique", style="Heading 2")
    encadre(doc, "Définition", [
        "Dans un repère, la **représentation graphique** de la fonction f est l'ensemble des points de coordonnées (x ; f(x)).",
    ])
    picture(doc, repere(FIG / "fn01-parabole.png", [(lambda x: x ** 2 - 1, "Cf", "#2E75B6")],
                        xlim=(-4, 4), ylim=(-2, 8), size=(3.6, 4.2)), 7,
            caption=f"Courbe de f : x ↦ x² {m} 1",
            alt="Parabole représentant f(x) = x² - 1 dans un repère quadrillé")
    para(doc, f"Lecture graphique : l'image de 2 est 3 ; les antécédents de 0 sont {m}1 et 1.")

    para(doc, "II. Fonctions linéaires", style="Heading 1")
    encadre(doc, "Définition", [
        "Une fonction **linéaire** est une fonction de la forme f : x ↦ ax, où a est un nombre fixé appelé **coefficient** de la fonction linéaire.",
    ])
    para(doc, "Exemple : des pommes à 2,40 € le kilo. Le prix payé pour x kg est p(x) = 2,4x : p est linéaire, de coefficient 2,4.")
    encadre(doc, "Propriétés", [
        "• Une fonction linéaire traduit une **situation de proportionnalité** : le coefficient a est le coefficient de proportionnalité.",
        "• Sa représentation graphique est une **droite qui passe par l'origine** du repère.",
    ])
    para(doc, "**Pourcentages.** Augmenter de 15 %, c'est multiplier par 1,15 : x ↦ 1,15x est linéaire. "
              "Diminuer de 20 %, c'est multiplier par 0,8 (et non par 0,2).")

    para(doc, "III. Fonctions affines", style="Heading 1")
    encadre(doc, "Définition", [
        "Une fonction **affine** est une fonction de la forme f : x ↦ ax + b, où a et b sont deux nombres fixés.",
        "a est le **coefficient directeur** ; b est l'**ordonnée à l'origine**.",
        "Cas particuliers : si b = 0, la fonction est linéaire ; si a = 0, la fonction est constante.",
    ])
    encadre(doc, "Propriété", [
        "La représentation graphique d'une fonction affine est une **droite**. Elle coupe l'axe des ordonnées au point de coordonnées (0 ; b).",
        "Quand on avance de 1 en abscisse, on monte de a (si a > 0) ou on descend (si a < 0).",
    ])
    picture(doc, repere(FIG / "fn01-droites.png", [
        (lambda x: 2 * x - 1, "d1", "#C00000"),
        (lambda x: -0.5 * x + 3, "d2", "#2E75B6"),
        (lambda x: 1.5 * x, "d3", "#548235")], xlim=(-4, 5), ylim=(-4, 6), size=(4.4, 4.2)), 8,
        caption=f"d1 : f(x) = 2x {m} 1 ; d2 : g(x) = {m}0,5x + 3 ; d3 : h(x) = 1,5x (linéaire)",
        alt="Trois droites dans un repère : d1, d2 et d3 qui passe par l'origine")
    encadre(doc, "Méthode : tracer la droite d'une fonction affine", [
        "① Calculer les images de deux nombres bien choisis (par exemple 0 et 2).",
        "② Placer les deux points obtenus, puis tracer la droite.",
        "③ Contrôler avec un troisième point.",
    ], fill="E2EFDA", border="548235", title_color=RGBColor(0x37, 0x56, 0x23))
    encadre(doc, "Propriété (accroissements proportionnels)", [
        lambda cell: math_line(cell, "Si f est affine, pour deux nombres x₁ ≠ x₂ :  ", "a = ",
                               ("frac", "f(x₂) − f(x₁)".replace("−", m), "x₂ − x₁".replace("−", m))),
    ])
    para(doc, "**Exemple.** f est une fonction affine telle que f(1) = 5 et f(4) = 11. Déterminer f.")
    p = math_line(doc, "", "a = ", ("frac", "11 − 5".replace("−", m), "4 − 1".replace("−", m)), " = ", ("frac", "6", "3"),
                  " = 2")
    p.paragraph_format.left_indent = Cm(1)
    para(doc, "f(1) = 2 × 1 + b = 5 donc b = 3. Conclusion : f(x) = 2x + 3.").paragraph_format.left_indent = Cm(1)
    encadre(doc, "⚠ Attention", [
        "Une fonction affine avec b ≠ 0 ne traduit **pas** une situation de proportionnalité : sa droite ne passe pas par l'origine.",
        f"Dans f(x) = {m}3x + 5, le coefficient directeur est {m}3 et l'ordonnée à l'origine est 5 (et pas l'inverse).",
    ], fill="FBE4E4", border="C00000", title_color=RGBColor(0xC0, 0x00, 0x00))

    path = OUT / "fn01-cours-fonctions.docx"
    doc.save(path)
    return path


# =============================================================== fn02 — exercices (PDF)
def fn02() -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    register_pdf_fonts()
    base = ParagraphStyle("b", fontName="DejaVu", fontSize=10, leading=13.5)
    h = ParagraphStyle("h", parent=base, fontName="DejaVu-Bold", fontSize=10.5, textColor=colors.HexColor("#7B2C83"),
                       spaceBefore=7, spaceAfter=2)
    title = ParagraphStyle("t", parent=base, fontName="DejaVu-Bold", fontSize=14, leading=18,
                           textColor=colors.HexColor("#7B2C83"))
    path = OUT / "fn02-fiche-exercices-fonctions.pdf"
    pdf = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm,
                            topMargin=1.3 * cm, bottomMargin=1.3 * cm, title="Exercices fonctions",
                            author="M. Garnier", creator="Microsoft Word")
    S = [Paragraph("3e — M. Garnier", base), Paragraph("Fonctions — Exercices", title), Spacer(1, 4)]

    def ex(n, t):
        S.append(Paragraph(f"Exercice {n}", h))
        S.append(Paragraph(t, base))

    ex(1, f"On considère la fonction f définie par f(x) = {m}2x + 5.<br/>"
          f"a) Calculer f(0), f(3) et f({m}1).<br/>b) Déterminer l'antécédent de 1 par f.")
    g_img = repere(FIG / "fn02-courbe-g.png", [(lambda x: 0.5 * x ** 2 - 2, "Cg", "#2E75B6")],
                   xlim=(-4, 4), ylim=(-3, 6), size=(3.4, 3.8))
    t = Table([[Paragraph("Exercice 2", h), ""],
               [Paragraph("On a tracé ci-contre la courbe représentative d'une fonction g.<br/>"
                          "a) Lire l'image de 2 par g.<br/>b) Lire les antécédents de 0 par g.<br/>"
                          f"c) Résoudre graphiquement l'équation g(x) = {m}2.<br/>"
                          "d) Le nombre 6 a-t-il des antécédents par g ? Combien ?", base),
                Image(str(g_img), width=5.2 * cm, height=5.8 * cm)]], colWidths=[11.5 * cm, 6.3 * cm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("SPAN", (0, 0), (1, 0))]))
    S.append(t)

    ex(3, "Pour chaque fonction, dire si elle est linéaire, affine, ou ni l'un ni l'autre. Justifier.")
    rows = [["f₁(x) = 4x", f"f₂(x) = 3x {m} 1", "f₃(x) = x²"],
            [f"f₄(x) = {m}x/2", "f₅(x) = 7", f"f₆(x) = 2(x + 1) {m} 2"]]
    tt = Table([[Paragraph(c, base) for c in r] for r in rows], colWidths=[5.9 * cm] * 3)
    tt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F0F8"))]))
    S += [Spacer(1, 3), tt]

    ex(4, "Pendant les soldes, un magasin baisse tous ses prix de 30 %. On note x le prix d'un article avant les soldes (en €).<br/>"
          "a) Exprimer en fonction de x le prix soldé p(x). Quelle est la nature de la fonction p ?<br/>"
          "b) Calculer p(80).<br/>c) Un article soldé coûte 35 €. Quel était son prix avant les soldes ?")
    ex(5, "Déterminer la fonction affine f telle que f(2) = 1 et f(5) = 10.")

    d_img = repere(FIG / "fn02-droites.png", [(lambda x: 2 * x + 1, "d1", "#C00000"),
                                              (lambda x: -x + 3, "d2", "#2E75B6")],
                   xlim=(-3, 4), ylim=(-3, 6), size=(3.4, 3.8))
    t = Table([[Paragraph("Exercice 6", h), ""],
               [Paragraph("Les droites d1 et d2 ci-contre représentent deux fonctions affines f et g.<br/>"
                          "a) Lire l'ordonnée à l'origine de chaque droite.<br/>"
                          "b) Déterminer graphiquement le coefficient directeur de chaque droite.<br/>"
                          "c) En déduire les expressions de f(x) et de g(x).", base),
                Image(str(d_img), width=5.2 * cm, height=5.8 * cm)]], colWidths=[11.5 * cm, 6.3 * cm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("SPAN", (0, 0), (1, 0))]))
    S.append(t)

    ex(7, "Un cinéma propose deux tarifs : <b>tarif plein</b> à 9 € la séance ; <b>carte d'abonnement</b> à 30 € pour l'année, puis 6 € la séance.<br/>"
          "On note x le nombre de séances dans l'année.<br/>"
          "a) Exprimer le prix p₁(x) payé au tarif plein et le prix p₂(x) payé avec la carte.<br/>"
          "b) Représenter graphiquement p₁ et p₂ pour x compris entre 0 et 15.<br/>"
          "c) Déterminer graphiquement, puis par le calcul, à partir de combien de séances la carte d'abonnement est plus avantageuse.")
    pdf.build(S)
    return path


# =============================================================== fn03 — évaluation
def fn03() -> Path:
    doc = new_document("Mme Benali", "Contrôle fonctions 3e", font="Calibri", size=11, margins_cm=1.7)
    header_footer(doc, "3e — Mathématiques", "Contrôle", "")
    para(doc, "Contrôle — Fonctions linéaires et affines", bold=True, size=15, align=WD_ALIGN_PARAGRAPH.CENTER,
         color=RGBColor(0x00, 0x7C, 0x89))
    para(doc, "Nom : ………………………   Prénom : ………………………   Classe : ……      Note : ……… / 20",
         align=WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "//Calculatrice autorisée. Durée : 55 minutes.//", size=9, align=WD_ALIGN_PARAGRAPH.CENTER)

    def ex(num, pts, text=""):
        p = doc.add_paragraph()
        add_rich(p, f"**Exercice {num} — {pts}**", color=RGBColor(0x00, 0x7C, 0x89))
        p.paragraph_format.space_before = Pt(10)
        if text:
            para(doc, text)

    def q(text):
        doc.add_paragraph(text).paragraph_format.left_indent = Cm(0.8)

    ex(1, "4 points", f"Soit f la fonction définie par f(x) = 3x {m} 4.")
    q("a) Calculer l'image de 2 par f.   (1 pt)")
    q(f"b) Calculer f({m}1).   (1 pt)")
    q("c) Déterminer l'antécédent de 11 par f.   (1 pt)")
    q("d) Compléter : f( …… ) = 8.   (1 pt)")

    ex(2, "4 points", "La courbe ci-dessous représente une fonction h. Répondre par lecture graphique.")
    picture(doc, repere(FIG / "fn03-courbe-h.png", [(lambda x: -x ** 2 + 4, "Ch", "#2E75B6")],
                        xlim=(-3, 3), ylim=(-5, 6), size=(3.2, 4.4)), 5.5,
            alt="Courbe en cloche inversée (parabole) de sommet (0 ; 4)")
    q("a) Quelle est l'image de 1 par h ?   (1 pt)")
    q("b) Quels sont les antécédents de 0 par h ?   (1 pt)")
    q("c) Que vaut h(0) ?   (1 pt)")
    q("d) Combien le nombre 5 a-t-il d'antécédents par h ? Justifier.   (1 pt)")

    ex(3, "5 points", f"La fonction k est linéaire et k(4) = {m}6.")
    q("a) Déterminer le coefficient de la fonction k.   (1,5 pt)")
    q("b) Calculer k(10).   (1 pt)")
    q("c) Tracer la représentation graphique de k dans le repère ci-dessous.   (1,5 pt)")
    picture(doc, repere(FIG / "fn03-vierge.png", [], xlim=(-5, 5), ylim=(-6, 6), size=(3.8, 4.4), blank=True), 6,
            alt="Repère quadrillé vierge")
    q(f"d) Le point A({m}2 ; 3) appartient-il à cette droite ? Justifier.   (1 pt)")

    ex(4, "4 points", f"f est une fonction affine telle que f({m}1) = 7 et f(3) = {m}1.")
    q("a) Déterminer l'expression de f(x).   (3 pts)")
    q(f"b) Vérifier le résultat en calculant f(3).   (1 pt)")

    ex(5, "3 points", "Le prix d'un jeu vidéo augmente de 12 %.")
    q("a) Montrer que le nouveau prix s'obtient avec la fonction n : x ↦ 1,12x, où x est l'ancien prix.   (1,5 pt)")
    q("b) Après l'augmentation, le jeu coûte 44,80 €. Quel était son prix avant l'augmentation ?   (1,5 pt)")

    path = OUT / "fn03-evaluation-fonctions.docx"
    doc.save(path)
    return path


def build() -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    return [fn01(), fn02(), fn03()]
