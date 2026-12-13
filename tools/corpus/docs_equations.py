"""Chapitre « Équations et inéquations du premier degré » (3e) : sept documents, quatre enseignants fictifs.

| Fichier | Enseignant fictif | Style |
|---|---|---|
| eq01-cours-structure.docx | Mme Roux | cours structuré, encadrés, équations Word |
| eq02-fiche-methode-inequations.pdf | M. Garnier | fiche méthode d'une page |
| eq03-diaporama-inequations.pptx | Mme Benali | diaporama de séance avec notes |
| eq04-cours-activite-balance.docx | M. Lefèvre | cours informel, activités, cours à trous |
| eq05-fiche-exercices.pdf | Mme Roux | fiche d'exercices graduée (Word exporté en PDF) |
| eq06-evaluation-sujet-A.docx / .pdf | M. Garnier | contrôle avec barème et grille du socle |
| eq07-interro-scannee.pdf | M. Garnier | interrogation scannée (image seule) |
"""
from __future__ import annotations

import shutil
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

from _common import (BUILD, CORPUS, FIXED_DATE, add_rich, docx_to_pdf, encadre, header_footer, math_line,
                     new_document, number_line, para, picture, register_pdf_fonts, simple_table)

OUT = CORPUS / "equations-inequations" / "documents"
FIG = BUILD / "equations"
MINUS = "−"  # signe moins typographique


# =============================================================== eq01 — cours structuré
def eq01() -> Path:
    doc = new_document("Mme Roux", "Chapitre 5 - Équations et inéquations")
    header_footer(doc, "Mathématiques — 3e", "Chapitre 5", "Mme Roux — Année 2026-2027 — Cours à coller dans le cahier")
    BLUE = RGBColor(0x1F, 0x3B, 0x73)

    t = para(doc, "Chapitre 5 : Équations et inéquations du premier degré", style="Title")
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER

    para(doc, "**Attendus de fin de 3e travaillés dans ce chapitre :**")
    for s in ("Je sais mettre un problème en équation ou en inéquation.",
              "Je sais résoudre une équation du premier degré et vérifier ma solution.",
              "Je sais résoudre une inéquation du premier degré du type ax ≥ b.",
              "Je sais représenter les solutions d'une inéquation sur une droite graduée."):
        para(doc, s, style="List Bullet")
    para(doc, "//Compétences du socle : Calculer — Modéliser — Représenter — Raisonner.//", size=9)

    encadre(doc, "Rappels de 4e (à savoir par cœur)", [
        f"• Règle des signes : le produit (ou le quotient) de deux nombres de même signe est positif, "
        f"de signes contraires est négatif. Exemples : ({MINUS}4) × ({MINUS}5) = 20 et 18 ÷ ({MINUS}3) = {MINUS}6.",
        "• Distributivité : k(a + b) = ka + kb. Exemple : 3(x + 2) = 3x + 6.",
        "• Réduire : 7x − 2x + 1 = 5x + 1.".replace("−", MINUS),
    ], fill="FFF2CC", border="BF9000", title_color=RGBColor(0x7F, 0x60, 0x00))

    # ---------------------------------------------------------------- I. Équations
    para(doc, "I. Équations", style="Heading 1")
    para(doc, "1) Vocabulaire", style="Heading 2")
    encadre(doc, "Définitions", [
        "Une **équation** d'inconnue x est une égalité dans laquelle intervient un nombre inconnu, désigné par la lettre x.",
        "Une **solution** de l'équation est une valeur de x pour laquelle l'égalité est vraie.",
        "**Résoudre** une équation, c'est trouver toutes ses solutions.",
    ])
    para(doc, f"Exemple : dans l'équation 2x + 3 = 11,")
    simple_table(doc, [["Inconnue", "Premier membre", "Second membre", "Coefficient de x"],
                       ["x", "2x + 3", "11", "2"]])
    para(doc, "")
    para(doc, "4 est une solution de cette équation car 2 × 4 + 3 = 11.")

    para(doc, "2) Règles de calcul sur les égalités", style="Heading 2")
    encadre(doc, "Propriétés", [
        "**P1.** On peut ajouter ou soustraire un même nombre aux deux membres d'une égalité.",
        "**P2.** On peut multiplier ou diviser les deux membres d'une égalité par un même nombre **non nul**.",
        "On obtient alors une équation qui a **les mêmes solutions** : on dit que les deux équations sont **équivalentes**.",
    ])

    para(doc, "3) Résoudre une équation du premier degré", style="Heading 2")
    para(doc, "Une équation du premier degré est une équation qui peut s'écrire ax + b = 0 avec a ≠ 0. Elle a une seule solution.")
    encadre(doc, "Méthode", [
        "① On développe et on réduit chaque membre si besoin.",
        "② On regroupe les termes en x dans un membre et les nombres dans l'autre (propriété P1).",
        "③ On divise par le coefficient de x (propriété P2).",
        "④ On vérifie en remplaçant x par la valeur trouvée dans chaque membre.",
    ], fill="E2EFDA", border="548235", title_color=RGBColor(0x37, 0x56, 0x23))

    para(doc, "**Exemple 1 : résoudre 7x − 4 = 3x + 8.**".replace("−", MINUS))
    for line in ("7x − 4 − 3x = 3x + 8 − 3x", "4x − 4 = 8", "4x − 4 + 4 = 8 + 4", "4x = 12"):
        para(doc, line.replace("−", MINUS)).paragraph_format.left_indent = Cm(1)
    p = math_line(doc, "", "x = ", ("frac", "12", "4"))
    p.paragraph_format.left_indent = Cm(1)
    para(doc, "x = 3").paragraph_format.left_indent = Cm(1)
    para(doc, f"Vérification : 7 × 3 {MINUS} 4 = 17 et 3 × 3 + 8 = 17. La solution est 3.")

    para(doc, f"**Exemple 2 : résoudre 3(x {MINUS} 2) = x + 4.**")
    for line in ("3x − 6 = x + 4", "3x − x = 4 + 6", "2x = 10", "x = 5"):
        para(doc, line.replace("−", MINUS)).paragraph_format.left_indent = Cm(1)
    para(doc, "La solution est 5.")

    para(doc, f"**Exemple 3 : résoudre 5 {MINUS} 2x = 11.**")
    for line in ("−2x = 11 − 5", "−2x = 6"):
        para(doc, line.replace("−", MINUS)).paragraph_format.left_indent = Cm(1)
    p = math_line(doc, "", "x = ", ("frac", "6", f"{MINUS}2"), suffix="   donc x = " + MINUS + "3.")
    p.paragraph_format.left_indent = Cm(1)

    encadre(doc, "⚠ Attention", [
        "Pour passer de 3x = 12 à x = 4, on **divise** par 3 : on ne soustrait pas 3 !",
        "Et on divise 12 par 3 (x = 12/3), pas 3 par 12.",
    ], fill="FBE4E4", border="C00000", title_color=RGBColor(0xC0, 0x00, 0x00))

    # ---------------------------------------------------------------- II. Inéquations
    para(doc, "II. Inéquations", style="Heading 1")
    para(doc, "1) Définition", style="Heading 2")
    simple_table(doc, [["Symbole", "<", "≤", ">", "≥"],
                       ["Se lit", "strictement inférieur à", "inférieur ou égal à",
                        "strictement supérieur à", "supérieur ou égal à"]])
    para(doc, "")
    encadre(doc, "Définition", [
        "Une **inéquation** d'inconnue x est une inégalité dans laquelle intervient un nombre inconnu x.",
        "Une **solution** de l'inéquation est une valeur de x qui vérifie l'inégalité. "
        "En général, une inéquation a une infinité de solutions.",
    ])
    para(doc, "Exemple : les nombres 4 et −1 sont-ils solutions de l'inéquation 2x + 1 > 5 ?".replace("−", MINUS))
    simple_table(doc, [["Valeur de x", "Calcul de 2x + 1", "Est-ce > 5 ?", "Conclusion"],
                       ["4", "2 × 4 + 1 = 9", "oui", "4 est solution"],
                       [f"{MINUS}1", f"2 × ({MINUS}1) + 1 = {MINUS}1", "non", f"{MINUS}1 n'est pas solution"]])
    para(doc, "")

    para(doc, "2) Règles de calcul sur les inégalités", style="Heading 2")
    encadre(doc, "Propriétés", [
        "**P3.** Si on ajoute ou on soustrait un même nombre aux deux membres d'une inégalité, on obtient une inégalité **de même sens**.",
        "**P4.** Si on multiplie ou on divise les deux membres d'une inégalité par un même nombre **strictement positif**, on obtient une inégalité **de même sens**.",
        "**P5.** Si on multiplie ou on divise les deux membres d'une inégalité par un même nombre **strictement négatif**, on obtient une inégalité **de sens contraire**.",
        f"Exemple : 2 < 5. En multipliant par {MINUS}3 : {MINUS}6 > {MINUS}15.",
    ])

    para(doc, "3) Résoudre une inéquation du type ax ≥ b", style="Heading 2")
    para(doc, "**Exemple 1 : résoudre 4x ≥ 10.**")
    para(doc, "On divise par 4, qui est positif : le sens ne change pas.").paragraph_format.left_indent = Cm(1)
    p = math_line(doc, "", "x ≥ ", ("frac", "10", "4"), suffix="   donc x ≥ 2,5.")
    p.paragraph_format.left_indent = Cm(1)
    para(doc, "Les solutions sont tous les nombres supérieurs ou égaux à 2,5.")
    picture(doc, number_line(FIG / "eq01-x-ge-2_5.png", 2.5, ">=", -2, 6), 12,
            caption="Représentation des solutions de x ≥ 2,5 : la borne 2,5 est incluse.",
            alt="Droite graduée de -2 à 6, partie à droite de 2,5 coloriée, crochet [ en 2,5")

    para(doc, f"**Exemple 2 : résoudre {MINUS}5x > 15.**")
    para(doc, f"On divise par {MINUS}5, qui est **négatif** : on **change le sens** de l'inégalité.").paragraph_format.left_indent = Cm(1)
    p = math_line(doc, "", "x < ", ("frac", "15", f"{MINUS}5"), suffix=f"   donc x < {MINUS}3.")
    p.paragraph_format.left_indent = Cm(1)
    picture(doc, number_line(FIG / "eq01-x-lt-m3.png", -3, "<", -7, 2), 12,
            caption=f"Représentation des solutions de x < {MINUS}3 : la borne {MINUS}3 est exclue.",
            alt="Droite graduée de -7 à 2, partie à gauche de -3 coloriée, crochet [ en -3 tourné vers l'extérieur")

    para(doc, "4) Représenter les solutions", style="Heading 2")
    simple_table(doc, [["Inégalité", "La borne est…", "Crochet", "On colorie…"],
                       ["x > a", "exclue", "] tourné vers l'extérieur", "à droite de a"],
                       ["x ≥ a", "incluse", "[ tourné vers les solutions", "à droite de a"],
                       ["x < a", "exclue", "[ tourné vers l'extérieur", "à gauche de a"],
                       ["x ≤ a", "incluse", "] tourné vers les solutions", "à gauche de a"]])
    para(doc, "")

    # ---------------------------------------------------------------- III. Problèmes
    para(doc, "III. Mettre un problème en équation ou en inéquation", style="Heading 1")
    encadre(doc, "Méthode", [
        "① Choisir l'inconnue et écrire ce qu'elle représente.",
        "② Traduire l'énoncé par une équation ou une inéquation.",
        "③ Résoudre.",
        "④ Revenir au problème : la solution a-t-elle un sens ? (nombre entier, unité…) Conclure par une phrase.",
    ], fill="E2EFDA", border="548235", title_color=RGBColor(0x37, 0x56, 0x23))
    para(doc, "**Exemple.** Un club de théâtre propose deux tarifs. Tarif A : 12 € par séance. "
              "Tarif B : un abonnement de 60 € pour l'année, puis 7 € par séance. "
              "À partir de combien de séances le tarif B est-il plus avantageux ?")
    para(doc, "Soit x le nombre de séances. Le tarif B est plus avantageux lorsque 60 + 7x < 12x.")
    for line in ("60 < 12x − 7x", "60 < 5x", "5x > 60", "x > 12"):
        para(doc, line.replace("−", MINUS)).paragraph_format.left_indent = Cm(1)
    para(doc, "x est un nombre entier : le tarif B est plus avantageux **à partir de 13 séances**.")

    path = OUT / "eq01-cours-structure.docx"
    doc.save(path)
    return path


# =============================================================== eq02 — fiche méthode (PDF)
def eq02() -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    register_pdf_fonts()
    base = ParagraphStyle("b", fontName="DejaVu", fontSize=9.5, leading=12.5)
    small = ParagraphStyle("s", parent=base, fontSize=8.5, leading=11)
    h = ParagraphStyle("h", parent=base, fontName="DejaVu-Bold", fontSize=11, textColor=colors.HexColor("#7B2C83"), spaceBefore=4)
    title = ParagraphStyle("t", parent=base, fontName="DejaVu-Bold", fontSize=15, alignment=TA_CENTER,
                           textColor=colors.white, leading=19)
    m = MINUS

    path = OUT / "eq02-fiche-methode-inequations.pdf"
    pdf = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.2 * cm, bottomMargin=1.2 * cm,
                            title="Fiche méthode 7 - Inéquations", author="M. Garnier", creator="Microsoft Word")
    story = []
    band = Table([[Paragraph("FICHE MÉTHODE n°7<br/>Résoudre une inéquation et représenter ses solutions", title)]],
                 colWidths=[18 * cm])
    band.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#7B2C83")),
                              ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story += [Paragraph("3e — M. Garnier", small), Spacer(1, 3), band, Spacer(1, 6)]

    obj = Table([[Paragraph("<b>Ce que je dois savoir faire</b><br/>"
                            "• Résoudre une inéquation du type ax ≥ b (ou ax > b, ax ≤ b, ax < b).<br/>"
                            "• Représenter ses solutions sur une droite graduée.<br/>"
                            "• Vérifier mon résultat avec une valeur test.", base)]], colWidths=[18 * cm])
    obj.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#7B2C83")),
                             ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3E8F5"))]))
    story += [obj, Spacer(1, 6)]

    steps = [
        ("1", "Je repère le coefficient a de x et <b>son signe</b>."),
        ("2", f"Je divise les deux membres par a.<br/>• Si a &gt; 0 : je <b>garde</b> le sens.<br/>"
              f"• Si a &lt; 0 : je <b>CHANGE</b> le sens (&lt; devient &gt;, ≤ devient ≥, et inversement)."),
        ("3", "J'écris la solution sous forme simplifiée (fraction irréductible ou nombre décimal)."),
        ("4", "Je représente : je place la borne, je choisis le crochet (borne incluse si ≤ ou ≥, exclue si &lt; ou &gt;), "
              "je colorie la zone des solutions."),
        ("5", "Je vérifie avec une valeur test prise dans la zone coloriée."),
    ]
    st = Table([[Paragraph(f"<b>Étape {n}</b>", base), Paragraph(txt, base)] for n, txt in steps],
               colWidths=[2.2 * cm, 15.8 * cm])
    st.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B48BBA")),
                            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E6D3EA")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [Paragraph("La méthode en 5 étapes", h), st, Spacer(1, 6)]

    img_a = number_line(FIG / "eq02-x-le-m3.png", -3, "<=", -7, 2, width=6)
    img_b = number_line(FIG / "eq02-x-gt-2_5.png", 2.5, ">", -2, 6, width=6)
    ex_a = [Paragraph(f"<b>Exemple A : 6x ≤ {m}18</b>", base),
            Paragraph(f"a = 6 &gt; 0 : je garde le sens.<br/>x ≤ {m}18 ÷ 6<br/>x ≤ {m}3", base),
            Image(str(img_a), width=8 * cm, height=1.25 * cm),
            Paragraph(f"Test : x = {m}4. 6 × ({m}4) = {m}24 et {m}24 ≤ {m}18 ✓", small)]
    ex_b = [Paragraph(f"<b>Exemple B : {m}4x &lt; {m}10</b>", base),
            Paragraph(f"a = {m}4 &lt; 0 : je CHANGE le sens.<br/>x &gt; ({m}10) ÷ ({m}4)<br/>x &gt; 2,5", base),
            Image(str(img_b), width=8 * cm, height=1.25 * cm),
            Paragraph(f"Test : x = 3. {m}4 × 3 = {m}12 et {m}12 &lt; {m}10 ✓", small)]
    ex = Table([[ex_a, ex_b]], colWidths=[9 * cm, 9 * cm])
    ex.setStyle(TableStyle([("BOX", (0, 0), (0, 0), 0.8, colors.grey), ("BOX", (1, 0), (1, 0), 0.8, colors.grey),
                            ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [Paragraph("Deux exemples corrigés", h), ex, Spacer(1, 6)]

    errs = [["Erreur", "Ce qui est faux", "Ce qu'il faut écrire"],
            ["J'oublie de changer le sens", f"{m}2x &lt; 8 donc x &lt; {m}4", f"{m}2x &lt; 8 donc x &gt; {m}4"],
            ["Je change le sens parce que le nombre de droite est négatif",
             f"3x &gt; {m}6 donc x &lt; {m}2", f"3x &gt; {m}6 donc x &gt; {m}2 (on divise par 3, positif)"],
            ["Je me trompe de signe en divisant", f"{m}3x ≥ 12 donc x ≤ 4", f"{m}3x ≥ 12 donc x ≤ {m}4"],
            ["Je me trompe de crochet", "x &gt; 1 : crochet [ en 1", "x &gt; 1 : crochet ] en 1 (1 n'est pas solution)"]]
    et = Table([[Paragraph(c, small) for c in row] for row in errs], colWidths=[5.2 * cm, 5.8 * cm, 7 * cm])
    et.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C00000")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F8D7DA")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [Paragraph("Les erreurs que je ne fais plus", h), et, Spacer(1, 6)]

    story += [Paragraph("Je m'entraîne", h),
              Paragraph(f"a) 5x &gt; 20 &nbsp;&nbsp;&nbsp; b) {m}x ≥ 7 &nbsp;&nbsp;&nbsp; c) 2x &lt; {m}9 &nbsp;&nbsp;&nbsp; d) {m}3x ≤ 0", base),
              Spacer(1, 4),
              Paragraph(f"<i>Réponses : a) x &gt; 4 ; b) x ≤ {m}7 ; c) x &lt; {m}4,5 ; d) x ≥ 0.</i>", small)]
    pdf.build(story)
    return path


# =============================================================== eq03 — diaporama (PPTX)
def eq03() -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor as PRGB
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Cm as PCm
    from pptx.util import Pt as PPt

    m = MINUS
    prs = Presentation()
    prs.slide_width, prs.slide_height = PCm(33.867), PCm(19.05)
    prs.core_properties.author = "Mme Benali"
    prs.core_properties.title = "Inéquations - séance 1"
    prs.core_properties.created = FIXED_DATE
    prs.core_properties.modified = FIXED_DATE
    TEAL = PRGB(0x00, 0x7C, 0x89)

    def slide(title: str, bullets: list[str] | None = None, notes: str = "", size: int = 26):
        s = prs.slides.add_slide(prs.slide_layouts[1] if bullets is not None else prs.slide_layouts[5])
        s.shapes.title.text = title
        s.shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb = TEAL
        s.shapes.title.text_frame.paragraphs[0].runs[0].font.bold = True
        if bullets is not None:
            body = s.placeholders[1].text_frame
            body.clear()
            for i, b in enumerate(bullets):
                p = body.paragraphs[0] if i == 0 else body.add_paragraph()
                level = 1 if b.startswith("  ") else 0
                p.text = b.strip()
                p.level = level
                for r in p.runs:
                    r.font.size = PPt(size - 4 * level)
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def box(s, text, left, top, width, height, fill="E0F4F6", color=TEAL, size=22, bold=False):
        sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, PCm(left), PCm(top), PCm(width), PCm(height))
        sh.fill.solid(); sh.fill.fore_color.rgb = PRGB.from_string(fill)
        sh.line.color.rgb = color
        tf = sh.text_frame; tf.word_wrap = True
        for i, line in enumerate(text.split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = line
            p.alignment = PP_ALIGN.LEFT
            for r in p.runs:
                r.font.size = PPt(size); r.font.color.rgb = PRGB(0x20, 0x20, 0x20); r.font.bold = bold
        return sh

    # 1. titre
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Chapitre 6 — Les inéquations"
    s.placeholders[1].text = "3e — Séance 1"

    # 2. questions flash
    slide("Questions flash ⚡ (5 min)", [
        f"1) ({m}3) × ({m}5) = ?",
        f"2) {m}12 ÷ 4 = ?",
        f"3) Range dans l'ordre croissant : {m}2 ; 0,5 ; {m}2,5 ; 1",
        f"4) Vrai ou faux : {m}7 > {m}3",
    ], notes=f"Automatismes sur les relatifs et la comparaison, indispensables pour la séance. "
             f"Réponses : 15 ; {m}3 ; {m}2,5 < {m}2 < 0,5 < 1 ; faux. "
             f"Repérer les élèves qui se trompent sur la 4 : ce sont souvent les mêmes qui auront du mal au moment de diviser par un négatif.")

    # 3. activité d'introduction
    slide("Activité : la fête foraine 🎡", [
        "Un tour de manège coûte 4 €. Lina a 30 € en poche.",
        "1) Peut-elle faire 5 tours ? 8 tours ?",
        "2) On appelle x le nombre de tours. Écris une inégalité que x doit vérifier.",
        "3) Combien de tours Lina peut-elle faire au maximum ?",
    ], notes="Laisser chercher 10 minutes en binôme. Attendu à la question 2 : 4x ≤ 30. "
             "Beaucoup d'élèves répondent 7,5 tours à la question 3 : faire revenir au contexte (on ne fait pas un demi-tour de manège). "
             "Réponse : 7 tours au maximum.")

    # 4. définition
    s = slide("Une inéquation, c'est quoi ?")
    box(s, "Une inéquation est une inégalité dans laquelle il y a un nombre inconnu x.\n"
           "Exemple : 4x ≤ 30\n"
           "Une solution est une valeur de x qui rend l'inégalité vraie.", 2, 4.5, 29.8, 5.2, size=24)
    box(s, "<  strictement inférieur      ≤  inférieur ou égal\n>  strictement supérieur      ≥  supérieur ou égal",
        2, 11, 29.8, 3.6, fill="F2F2F2", size=20)

    # 5. tester des valeurs (tableau)
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Tester des valeurs"
    s.shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb = TEAL
    rows = [["x", "4x", "4x ≤ 30 ?"], ["5", "20", "oui"], ["7", "28", "oui"], ["7,5", "30", "oui"], ["8", "32", "non"]]
    tbl = s.shapes.add_table(len(rows), 3, PCm(7), PCm(4.5), PCm(20), PCm(9)).table
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            tbl.cell(i, j).text = v
            tbl.cell(i, j).text_frame.paragraphs[0].runs[0].font.size = PPt(22)
    s.notes_slide.notes_text_frame.text = ("Insister : 7,5 est solution de l'inéquation, mais pas une réponse au problème. "
                                           "Une inéquation a une infinité de solutions.")

    # 6. et avec un négatif ?
    s = slide("Et si on multiplie par un nombre négatif ?", [
        "2 < 3",
        f"On multiplie les deux membres par {m}1 :",
        f"{m}2 ? {m}3",
        f"Sur la droite graduée, {m}2 est à droite de {m}3 donc {m}2 > {m}3",
        "👉 Multiplier par un nombre négatif inverse l'ordre !",
    ], notes="Faire placer 2, 3, −2, −3 sur une droite graduée au tableau. Faire tester avec d'autres exemples (×(−2), ÷(−5)).".replace("−", m))

    # 7. à retenir
    s = slide("À retenir 📌")
    box(s, "• Ajouter ou soustraire un même nombre : le sens ne change pas.\n"
           "• Multiplier ou diviser par un même nombre positif : le sens ne change pas.\n"
           "• Multiplier ou diviser par un même nombre NÉGATIF : on CHANGE le sens.",
        2, 4.5, 29.8, 7, fill="FFF2CC", color=PRGB(0xBF, 0x90, 0x00), size=24, bold=False)

    # 8. exemple corrigé
    s = slide("Exemple corrigé", [
        f"Résoudre {m}3x ≥ 12",
        f"On divise par {m}3, qui est négatif : on change le sens.",
        f"x ≤ 12 ÷ ({m}3)",
        f"x ≤ {m}4",
    ], notes="Erreur fréquente : diviser par −3 sans changer le sens (x ≥ −4), ou se tromper de signe (x ≤ 4). "
             "Faire vérifier avec x = −5 : −3 × (−5) = 15 ≥ 12, c'est bien une solution.".replace("−", m))
    img = number_line(FIG / "eq03-x-le-m4.png", -4, "<=", -8, 2, width=7)
    s.shapes.add_picture(str(img), PCm(5), PCm(14), width=PCm(24))

    # 9. à vous
    slide("À vous de jouer ! ✏️", [
        "Résoudre et représenter les solutions sur une droite graduée :",
        "  1) 7x < 21",
        f"  2) {m}2x ≥ 9",
        f"  3) {m}x > {m}4",
        "  4) Retour à Lina : combien de tours au maximum ?",
    ], notes=f"Corrigé : 1) x < 3 ; 2) x ≤ {m}4,5 ; 3) x < 4 ; 4) 4x ≤ 30 donc x ≤ 7,5 : Lina peut faire 7 tours au maximum.")

    # 10. bilan
    slide("Pour la prochaine fois 📚", [
        "Apprendre la leçon (les 3 règles).",
        "Exercices 12 et 13 page 87 du manuel.",
        "Vidéo de la classe inversée sur l'ENT.",
    ])

    path = OUT / "eq03-diaporama-inequations.pptx"
    prs.save(path)
    return path


# =============================================================== eq04 — cours informel
def eq04() -> Path:
    doc = new_document("M. Lefèvre", "Equations - on reprend tout", font="Comic Sans MS", size=11)
    header_footer(doc, "3e4 — Maths", "Chap. 3", "")
    D = "–"  # tiret demi-cadratin : la correction automatique de Word transforme souvent « - » en « – »

    para(doc, "ÉQUATIONS : ON REPREND TOUT ! 💪", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER,
         color=RGBColor(0xC5, 0x5A, 0x11))
    para(doc, "//On a vu les équations en 4e… mais je sais que c'est loin pour certains 😉. On reprend tranquillement.//")

    para(doc, "Activité 1 : le programme de calcul", bold=True, size=13, color=RGBColor(0x2E, 0x75, 0xB6))
    para(doc, "Voici un programme de calcul :")
    for s in ("Choisis un nombre.", "Multiplie-le par 4.", "Soustrais 7 au résultat."):
        para(doc, s, style="List Bullet")
    para(doc, "a) Si on choisit 3, que trouve-t-on ?")
    para(doc, "b) Quel nombre faut-il choisir pour obtenir 25 ?")
    para(doc, "//Indice : appelle x le nombre de départ et écris ce que donne le programme…//", size=10)

    para(doc, "Activité 2 : la balance ⚖️", bold=True, size=13, color=RGBColor(0x2E, 0x75, 0xB6))
    para(doc, "Sur le plateau de gauche, il y a 2 sacs de billes et 7 billes. Sur le plateau de droite, il y a "
              "5 sacs et 1 bille. La balance est en équilibre. Tous les sacs contiennent le même nombre de billes.")
    para(doc, "(voir le dessin au tableau)", size=9)
    para(doc, "a) Que se passe-t-il si on enlève 2 sacs de chaque côté ? Et si on enlève ensuite 1 bille de chaque côté ?")
    para(doc, "b) Combien y a-t-il de billes dans un sac ?")
    para(doc, "c) Écris une équation qui traduit la situation (x = nombre de billes dans un sac).")

    para(doc, "Ce que je retiens (à compléter en classe)", bold=True, size=13, color=RGBColor(0xC0, 0x00, 0x00))
    tbl = doc.add_table(rows=1, cols=1)
    tbl.style = "Table Grid"
    cell = tbl.rows[0].cells[0]
    cell.paragraphs[0].text = "Une équation, c'est une ____________________ avec un nombre inconnu (souvent x)."
    for s in ("Résoudre l'équation, c'est trouver la ou les valeurs de x qui ____________________________.",
              "RÈGLE D'OR : ce que je fais d'un côté du « = », je le fais ______________________ !",
              "On a le droit d'ajouter, de soustraire, de multiplier ou de diviser par un même nombre "
              "(sauf diviser par ____ !)."):
        para(cell, s, space_after=4)
    para(doc, "")

    para(doc, "Mes 3 coups de pouce 🤝", bold=True, size=13, color=RGBColor(0x2E, 0x75, 0xB6))
    para(doc, f"Si j'ai « + 7 » d'un côté, j'enlève 7 DES DEUX CÔTÉS. On ne « fait pas passer » n'importe comment : "
              f"3x + 7 = 19 donne 3x = 12, et pas 3x = 26 !", style="List Number")
    para(doc, "Un nombre collé à x (comme 3x), c'est une multiplication cachée : pour m'en débarrasser, je DIVISE. "
              "3x = 12 donne x = 4, et pas x = 9.", style="List Number")
    para(doc, "Je vérifie TOUJOURS en remplaçant x par ma réponse. Si ça ne tombe pas juste, il y a une erreur quelque part.",
         style="List Number")

    para(doc, "Exemples faits ensemble", bold=True, size=13, color=RGBColor(0x2E, 0x75, 0xB6))
    para(doc, "Ex 1 : 5x + 2 = 3x + 14")
    for line in (f"5x {D} 3x + 2 = 14", f"2x + 2 = 14", f"2x = 14 {D} 2", "2x = 12", "x = 6"):
        para(doc, "→ " + line).paragraph_format.left_indent = Cm(1.2)
    para(doc, "Je vérifie : 5×6 + 2 = 32 et 3×6 + 14 = 32. ✔️").paragraph_format.left_indent = Cm(1.2)
    para(doc, "Ex 2 : 4(x + 1) = 2x + 10")
    para(doc, "//Attention, le 4 multiplie TOUT ce qu'il y a dans la parenthèse !//").paragraph_format.left_indent = Cm(1.2)
    for line in ("4x + 4 = 2x + 10", f"4x {D} 2x = 10 {D} 4", "2x = 6", "x = 3"):
        para(doc, "→ " + line).paragraph_format.left_indent = Cm(1.2)

    para(doc, "Défi 🧠", bold=True, size=13, color=RGBColor(0x70, 0x30, 0xA0))
    para(doc, "Trouve un nombre tel que son triple augmenté de 8 soit égal à son double diminué de 3.")

    para(doc, "Pour aller plus loin (pour les curieux)", bold=True, size=11, color=RGBColor(0x70, 0x70, 0x70))
    para(doc, "Essaie de résoudre 2x + 1 = 2x + 5. Que remarques-tu ? Est-ce qu'une équation a toujours une solution ?",
         size=10)

    path = OUT / "eq04-cours-activite-balance.docx"
    doc.save(path)
    return path


# =============================================================== eq05 — fiche d'exercices
def eq05() -> Path:
    doc = new_document("Mme Roux", "Fiche d'exercices - Équations et inéquations", font="Arial", size=10.5, margins_cm=1.5)
    header_footer(doc, "Mathématiques — 3e", "Chapitre 5", "Mme Roux — Fiche d'exercices n°5")
    m = MINUS
    para(doc, "Fiche d'exercices — Équations et inéquations", style="Title").alignment = WD_ALIGN_PARAGRAPH.CENTER
    para(doc, "//★ : je m'échauffe — ★★ : je m'entraîne — ★★★ : je me perfectionne//", size=9,
         align=WD_ALIGN_PARAGRAPH.CENTER)

    def ex(num, stars, title):
        p = doc.add_paragraph()
        add_rich(p, f"**Exercice {num}** {stars}  ", color=RGBColor(0x1F, 0x3B, 0x73))
        add_rich(p, title)
        p.paragraph_format.space_before = Pt(6)

    def sub(text):
        doc.add_paragraph(text).paragraph_format.left_indent = Cm(0.8)

    para(doc, "Je m'échauffe", style="Heading 2")
    ex(1, "★", "Résoudre les équations suivantes.")
    sub(f"a) x + 9 = 4        b) 6x = 42        c) x/3 = 5        d) {m}2x = 14")
    ex(2, "★", f"Le nombre 4 est-il solution de l'équation 3x {m} 5 = x + 3 ? Justifier.")
    ex(3, "★", f"On considère l'équation 5x {m} 1 = 2x + 8. Recopier et compléter : le premier membre est … ; "
               "le second membre est … ; le coefficient de x dans le second membre est … .")

    para(doc, "Je m'entraîne", style="Heading 2")
    ex(4, "★★", "Résoudre les équations suivantes en détaillant les étapes.")
    sub(f"a) 3x + 4 = 19        b) 7 {m} 2x = 15        c) 9x {m} 5 = 4x + 10        d) 2(3x {m} 1) = 4x + 6")
    ex(5, "★★", "Résoudre les inéquations suivantes, puis représenter leurs solutions sur une droite graduée.")
    sub(f"a) 2x > 8        b) {m}3x ≤ 15        c) 5x ≥ {m}2        d) {m}x < 3")
    ex(6, "★★", "Vrai ou faux ? Justifier.")
    sub(f"a) {m}1 est solution de l'inéquation 4x ≤ {m}4.")
    sub(f"b) Les solutions de l'inéquation {m}6x > 12 sont les nombres x tels que x > {m}2.")
    ex(7, "★★", "Corrige l'erreur de Noah. Noah a écrit :")
    for line in ("5x + 3 = 18", "5x = 21", "x = 21/5"):
        sub(line)
    sub("Explique son erreur, puis résous correctement l'équation.")

    para(doc, "Je me perfectionne", style="Heading 2")
    ex(8, "★★★", f"Résoudre l'équation (2x + 1)/3 = x {m} 2.")
    ex(9, "★★★", "Trouver tous les nombres entiers naturels x tels que 7x ≤ 50.")

    para(doc, "Vers le brevet", style="Heading 2")
    ex(10, "", "Un loueur de vélos propose deux formules :")
    simple_table(doc, [["Formule Liberté", "Formule Abonné"],
                       ["3 € par heure de location", "abonnement de 15 €, puis 1,50 € par heure"]], header_fill="E2EFDA")
    sub("1) Calculer le prix de 4 heures de location avec chaque formule.")
    sub("2) On note x le nombre d'heures de location. Exprimer en fonction de x le prix payé avec chaque formule.")
    sub("3) Résoudre l'inéquation 3x > 15 + 1,5x.")
    sub("4) À partir de combien d'heures entières la formule Abonné est-elle plus avantageuse ? Justifier.")

    para(doc, "")
    para(doc, "Je fais le point", style="Heading 2")
    simple_table(doc, [["Je sais…", "Oui", "En partie", "Pas encore"],
                       ["résoudre une équation du premier degré", "", "", ""],
                       ["vérifier si un nombre est solution", "", "", ""],
                       ["résoudre une inéquation en faisant attention au sens", "", "", ""],
                       ["représenter des solutions sur une droite graduée", "", "", ""],
                       ["mettre un problème en équation ou en inéquation", "", "", ""]],
                 widths_cm=[9, 2, 2.5, 2.5])

    docx_path = BUILD / "eq05-fiche-exercices.docx"
    BUILD.mkdir(parents=True, exist_ok=True)
    doc.save(docx_path)
    pdf = docx_to_pdf(docx_path, BUILD)
    target = OUT / "eq05-fiche-exercices.pdf"
    shutil.copy(pdf, target)
    return target


# =============================================================== eq06 — évaluation avec barème
def eq06() -> list[Path]:
    doc = new_document("M. Garnier", "Evaluation 3 - Sujet A", font="Calibri", size=11, margins_cm=1.6)
    header_footer(doc, "Collège — 3e", "Évaluation n°3", "")
    m = MINUS
    simple_table(doc, [["Nom :", "Prénom :", "Classe : 3e …", "Note :        / 20"]], header_fill=None,
                 widths_cm=[4.5, 4.5, 4, 4.5])
    para(doc, "")
    para(doc, "Évaluation n°3 — Équations et inéquations — Sujet A", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "//Durée : 50 min. Calculatrice autorisée. Toute réponse doit être justifiée, sauf à l'exercice 1. "
              "La qualité de la rédaction est prise en compte.//", size=9, align=WD_ALIGN_PARAGRAPH.CENTER)

    para(doc, "Compétences évaluées", bold=True, size=10)
    simple_table(doc, [["Compétence", "Exercices", "MI", "MF", "MS", "TBM"],
                       ["Calculer", "1, 2, 3a, 3b", "", "", "", ""],
                       ["Représenter", "3c", "", "", "", ""],
                       ["Raisonner", "3d, 5", "", "", "", ""],
                       ["Modéliser", "4", "", "", "", ""],
                       ["Communiquer", "4, 5", "", "", "", ""]],
                 widths_cm=[3.5, 3.5, 1.4, 1.4, 1.4, 1.4], font_size=9)
    para(doc, "//MI : maîtrise insuffisante — MF : maîtrise fragile — MS : maîtrise satisfaisante — TBM : très bonne maîtrise//", size=8)

    def ex(num, pts, title):
        p = doc.add_paragraph()
        add_rich(p, f"**Exercice {num}** ", color=RGBColor(0x1F, 0x3B, 0x73))
        add_rich(p, f"//({pts})// ")
        add_rich(p, title)
        p.paragraph_format.space_before = Pt(8)

    def sub(text):
        doc.add_paragraph(text).paragraph_format.left_indent = Cm(0.8)

    ex(1, "3 points", "QCM. Pour chaque question, entourer la bonne réponse. Aucune justification n'est demandée.")
    simple_table(doc, [["", "Réponse A", "Réponse B", "Réponse C", "Réponse D"],
                       [f"a) La solution de 5x = {m}35 est :", f"{m}7", "7", f"{m}40", f"{m}30"],
                       ["b) −3 est solution de l'équation :".replace("−", m), "2x + 6 = 0", f"2x {m} 6 = 0", "x + 3 = 6", "3x = 1"],
                       [f"c) Les solutions de {m}2x ≥ 8 sont les nombres tels que :",
                        f"x ≥ {m}4", f"x ≤ {m}4", "x ≥ 4", "x ≤ 4"]],
                 widths_cm=[6.5, 2.6, 2.6, 2.6, 2.6], font_size=9.5)

    ex(2, "6 points", "Résoudre les équations suivantes en détaillant les étapes.")
    sub(f"a) 8x {m} 3 = 5x + 12          b) 4(x {m} 3) = 2x + 2          c) {m}6x + 5 = 23")

    ex(3, "5 points", "")
    sub("a) Résoudre l'inéquation 7x < −21.".replace("−", m) + "   (1,5 pt)")
    sub(f"b) Résoudre l'inéquation {m}5x ≤ 30.   (1,5 pt)")
    sub("c) Représenter les solutions de l'inéquation b) sur la droite graduée ci-dessous.   (1 pt)")
    picture(doc, number_line(FIG / "eq06-vierge.png", 0, None, -8, 3), 13,
            alt="Droite graduée vierge de -8 à 3")
    sub(f"d) Le nombre {m}6 est-il solution de l'inéquation b) ? Justifier.   (1 pt)")

    ex(4, "4 points", "Pour la fête du collège, les élèves de 3e vendent des crêpes 1,50 € pièce. "
                      "Les ingrédients ont coûté 42 €. Combien de crêpes doivent-ils vendre, au minimum, pour faire "
                      "un bénéfice d'au moins 100 € ? //On attend une inéquation, sa résolution et une phrase de conclusion.//")

    ex(5, "2 points", f"Léa a résolu l'inéquation {m}4x > 20 de la façon suivante :")
    sub(f"{m}4x > 20")
    sub(f"x > 20 / ({m}4)")
    sub(f"x > {m}5")
    sub("Expliquer son erreur, puis donner la bonne réponse.")

    ex("bonus", "+1 point", "Écrire une inéquation dont les solutions sont les nombres x tels que x < 2, "
                            "et dans laquelle on doit changer le sens de l'inégalité pour la résoudre.")

    path = OUT / "eq06-evaluation-sujet-A.docx"
    doc.save(path)
    pdf = docx_to_pdf(path, OUT)
    return [path, pdf]


# =============================================================== eq07 — interrogation scannée
def eq07() -> Path:
    """Feuille imprimée puis scannée : PDF sans couche texte, légèrement penché et bruité."""
    import random

    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    random.seed(7)
    W, H = 1240, 1754  # A4 à 150 ppp
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    f = lambda s: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", s)  # noqa: E731
    fb = lambda s: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", s)  # noqa: E731
    m = MINUS
    y = 110
    d.text((110, y), "Nom : ......................   Prénom : ......................   3e ......", font=f(26), fill=30)
    y += 80
    d.text((300, y), "Interro flash — Inéquations", font=fb(40), fill=20)
    y += 70
    d.text((110, y), "Sans calculatrice — 15 minutes — sur 10 points", font=f(24), fill=60)
    y += 90
    qs = [("1) (2 pts)", "Résoudre l'inéquation 3x ≥ 12."),
          ("2) (3 pts)", f"Résoudre l'inéquation {m}7x > 14."),
          ("3) (2 pts)", "Représenter sur la droite graduée les solutions de x ≤ 1."),
          ("4) (3 pts)", f"Yanis affirme : « si {m}x < 5, alors x < {m}5 ». A-t-il raison ? Justifier.")]
    for i, (lab, q) in enumerate(qs):
        d.text((110, y), lab, font=fb(28), fill=20)
        d.text((290, y), q, font=f(28), fill=20)
        y += 60
        if i == 2:
            yl = y + 60
            d.line((160, yl, 1080, yl), fill=20, width=3)
            d.polygon([(1080, yl - 10), (1100, yl), (1080, yl + 10)], fill=20)
            for k, t in enumerate(range(-4, 5)):
                xt = 200 + k * 105
                d.line((xt, yl - 12, xt, yl + 12), fill=20, width=2)
                d.text((xt - 10, yl + 20), f"{t}".replace("-", m), font=f(22), fill=20)
            y += 150
        for _ in range(4):
            d.line((110, y + 40, 1130, y + 40), fill=200, width=1)
            y += 48
        y += 40
    img = img.rotate(-1.1, expand=False, fillcolor=255, resample=Image.BICUBIC)
    px = img.load()
    for _ in range(9000):  # poussière du scanner
        px[random.randrange(W), random.randrange(H)] = random.randrange(120, 220)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    path = OUT / "eq07-interro-scannee.pdf"
    img.convert("RGB").save(path, "PDF", resolution=150.0)
    return path


def build() -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    out = [eq01(), eq02(), eq03(), eq04(), eq05()]
    out += eq06()
    out.append(eq07())
    return out
