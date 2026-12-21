"""0.91, point 17 duodecies : les Word des testeurs du 06/12.

Les cinq Word relus dans la campagne (Karim, Camille, Hélène, Bernard,
Syn) sortent du repli Markdown de `DocxSkill` : le tableau des prix est
une suite de paragraphes tabulés (« 4 jours750,00 € »), le gras des
cellules garde ses astérisques (« **Total** »), les « --- » sont
imprimés en clair et le titre apparaît deux fois (Title + Heading 1).

Chaque test ouvre le fichier .docx réellement écrit sur le disque.
"""

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.markdown_docx import render_markdown_docx
from docx import Document

# Reconstitué d'après la proposition de Karim (04-proposition-forges.docx).
PROPOSITION_KARIM = """# PROPOSITION D'INTERVENTION

## Accompagnement à la conduite du changement - Déploiement du MES

---

## 1. Contexte

Les Forges Rhodaniennes déploient un MES dans l'atelier d'usinage.

---

## 5. Prix

### 5.1 Détail de la prestation

| Prestation | Volume | Prix unitaire HT | Total HT |
|---|---|---|---|
| Phase 1 - Cadrage et diagnostic | 4 jours | 750,00 € | 3 000,00 € |
| Phase 2 - Mobilisation des chefs d'équipe | 8 jours | 750,00 € | 6 000,00 € |
| Phase 3 - Ancrage et transfert | 6 jours | 750,00 € | 4 500,00 € |
| **Total** | **18 jours** | | **13 500,00 €** |

### 5.2 Ce que le prix comprend

- La préparation et l'animation des ateliers
- **Les supports** remis aux chefs d'équipe

---

## 6. Prochaines étapes

Un bon pour accord à retourner signé.
"""


def _params(titre: str, contenu: str) -> SkillParams:
    return SkillParams(title=titre, content=contenu)


async def _produire(tmp_path: Path, titre: str, contenu: str) -> Document:
    skill = DocxSkill(output_dir=tmp_path)
    resultat = await skill.execute(_params(titre, contenu))
    assert resultat.file_path.exists()
    return Document(str(resultat.file_path))


def _textes_des_cellules(doc: Document) -> list[str]:
    return [
        cellule.text
        for table in doc.tables
        for ligne in table.rows
        for cellule in ligne.cells
    ]


@pytest.mark.asyncio
async def test_le_tableau_des_prix_est_un_vrai_tableau_word(tmp_path: Path):
    doc = await _produire(tmp_path, "Proposition Forges", PROPOSITION_KARIM)

    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert len(table.rows) == 5
    assert len(table.columns) == 4
    assert table.cell(0, 0).text == "Prestation"
    assert table.cell(1, 2).text == "750,00 €"
    assert table.cell(4, 3).text == "13 500,00 €"
    # Plus aucune ligne de tableau collée en paragraphe tabulé.
    for paragraphe in doc.paragraphs:
        assert "\t" not in paragraphe.text
        assert not paragraphe.text.lstrip().startswith("|")


@pytest.mark.asyncio
async def test_le_gras_des_cellules_est_du_gras_sans_asterisques(tmp_path: Path):
    doc = await _produire(tmp_path, "Proposition Forges", PROPOSITION_KARIM)

    for texte in _textes_des_cellules(doc):
        assert "**" not in texte
    total = doc.tables[0].cell(4, 0).paragraphs[0]
    assert total.text == "Total"
    assert all(run.bold for run in total.runs if run.text.strip())
    # L'en-tête reste en gras.
    entete = doc.tables[0].cell(0, 1).paragraphs[0]
    assert all(run.bold for run in entete.runs if run.text.strip())


@pytest.mark.asyncio
async def test_aucun_separateur_horizontal_imprime(tmp_path: Path):
    doc = await _produire(tmp_path, "Proposition Forges", PROPOSITION_KARIM)

    textes = [p.text.strip() for p in doc.paragraphs]
    assert "---" not in textes
    assert "Un bon pour accord à retourner signé." in textes


@pytest.mark.asyncio
async def test_aucun_asterisque_dans_le_corps(tmp_path: Path):
    doc = await _produire(tmp_path, "Proposition Forges", PROPOSITION_KARIM)

    for paragraphe in doc.paragraphs:
        assert "**" not in paragraphe.text
    puce = next(p for p in doc.paragraphs if "supports" in p.text)
    assert puce.text == "Les supports remis aux chefs d'équipe"
    assert any(run.bold and run.text == "Les supports" for run in puce.runs)


@pytest.mark.asyncio
async def test_le_titre_n_apparait_qu_une_fois(tmp_path: Path):
    doc = await _produire(
        tmp_path,
        "Proposition d'intervention - Accompagnement à la conduite du changement",
        PROPOSITION_KARIM,
    )

    titres = [p for p in doc.paragraphs if p.style.name == "Title"]
    assert [p.text for p in titres] == ["PROPOSITION D'INTERVENTION"]
    assert not any(
        p.style.name == "Heading 1" and p.text == "PROPOSITION D'INTERVENTION"
        for p in doc.paragraphs
    )


@pytest.mark.asyncio
async def test_sans_titre_markdown_le_titre_demande_reste_le_titre(tmp_path: Path):
    doc = await _produire(
        tmp_path,
        "Compte rendu Martin",
        "## Contexte\n\nLe client Martin valide le planning.\n\n# Annexe\n\nTexte.",
    )

    titres = [p.text for p in doc.paragraphs if p.style.name == "Title"]
    assert titres == ["Compte rendu Martin"]
    # Un # plus loin reste un titre de niveau 1, pas un second titre héros.
    assert any(
        p.style.name == "Heading 1" and p.text == "Annexe" for p in doc.paragraphs
    )


@pytest.mark.asyncio
async def test_titre_de_section_en_gras_sans_asterisques(tmp_path: Path):
    doc = await _produire(
        tmp_path,
        "Devis",
        "## **Prix**\n\nLe prix est ferme.\n\n### __Délais__\n\nTrois semaines.",
    )

    titres = {p.text for p in doc.paragraphs if p.style.name.startswith("Heading")}
    assert "Prix" in titres
    assert "Délais" in titres


@pytest.mark.asyncio
async def test_un_tableau_sans_ligne_de_separation_reste_un_tableau(tmp_path: Path):
    contenu = (
        "## Prestations\n\n"
        "| N° | Désignation | Montant HT |\n"
        "| 1 | Dépose et mise en caisse | 680,00 € |\n"
        "| 2 | Démontage et nettoyage | 630,00 € |\n\n"
        "Validité : trois mois."
    )
    doc = await _produire(tmp_path, "Devis Saint-Pancrace", contenu)

    assert len(doc.tables) == 1
    assert doc.tables[0].cell(2, 1).text == "Démontage et nettoyage"
    for paragraphe in doc.paragraphs:
        assert "\t" not in paragraphe.text


@pytest.mark.asyncio
async def test_le_pied_du_chat_porte_la_seule_mention_de_l_ia(tmp_path: Path):
    """0.93 : la charte enregistrée habille aussi les pièces du chat (couleurs, police,
    marges) ; leur pied de page garde la seule mention de l'IA."""
    doc = await _produire(tmp_path, "Proposition Forges", PROPOSITION_KARIM)

    pied = doc.sections[-1].footer.paragraphs[0].text
    assert pied == "Rédigé avec l’IA de THÉRÈSE"


def test_export_atelier_en_tete_de_tableau_sans_asterisques(tmp_path: Path):
    """Même défaut sur l'export déterministe (Atelier, conversations)."""
    sortie = tmp_path / "export.docx"
    render_markdown_docx(
        "| **Poste** | Prix |\n|---|---|\n| Atelier | 1 500 € |\n", sortie
    )
    doc = Document(str(sortie))

    entete = doc.tables[0].cell(0, 0).paragraphs[0]
    assert entete.text == "Poste"
    assert all(run.bold for run in entete.runs if run.text.strip())


@pytest.mark.asyncio
async def test_un_titre_et_une_phrase_restent_un_document(tmp_path: Path):
    """Le titre n'est plus posé deux fois : le seuil « quasi vide » ne doit
    pas pour autant refuser ce qu'il acceptait (contrat de
    `_contenu_repli_exploitable` : `# Doc` + un paragraphe est un livrable)."""
    doc = await _produire(
        tmp_path, "Mot d'excuse", "# Mot d'excuse\n\nJe serai absent demain matin."
    )

    assert [p.text for p in doc.paragraphs if p.style.name == "Title"] == ["Mot d'excuse"]
    assert "Je serai absent demain matin." in [p.text for p in doc.paragraphs]


@pytest.mark.asyncio
async def test_une_phrase_seule_sans_titre_reste_refusee(tmp_path: Path):
    """Le seuil n'est pas abaissé pour un contenu qui n'a pas de titre."""
    from app.services.skills.code_executor import LivrableInexploitable

    with pytest.raises(LivrableInexploitable):
        await DocxSkill(output_dir=tmp_path).execute(
            _params("Mot", "Je serai absent demain matin, merci de prévenir l'équipe "
                    "et de décaler la réunion de chantier à jeudi.")
        )


# --- Relance du 07/12 : chemin code python-docx (macOS et Windows) -------------


def test_le_word_du_code_perd_ses_asterisques_et_ses_separateurs(tmp_path):
    from app.services.skills.docx_generator import DocxSkill
    from docx import Document
    from docx.shared import Pt

    chemin = tmp_path / "code.docx"
    doc = Document()
    p = doc.add_paragraph()
    run = p.add_run("Le prix est **1 500 €** HT, payable **à 30 jours**.")
    run.font.size = Pt(11)
    doc.add_paragraph("---")
    doc.add_paragraph("Suite du texte")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "**Total**"
    table.cell(0, 1).text = "1 500 €"
    doc.save(str(chemin))

    assert DocxSkill(tmp_path).controler_livrable(chemin, du_code=True) == []

    relu = Document(str(chemin))
    textes = [p.text for p in relu.paragraphs]
    assert textes == ["Le prix est 1 500 € HT, payable à 30 jours.", "Suite du texte"]
    gras = [r.text for r in relu.paragraphs[0].runs if r.bold]
    assert gras == ["1 500 €", "à 30 jours"]
    assert all(r.font.size == Pt(11) for r in relu.paragraphs[0].runs)
    cellule = relu.tables[0].cell(0, 0).paragraphs[0]
    assert cellule.text == "Total" and all(r.bold for r in cellule.runs)


def test_le_word_du_repli_n_est_pas_retouche(tmp_path):
    from app.services.skills.docx_generator import DocxSkill

    assert DocxSkill(tmp_path).controler_livrable(tmp_path / "absent.docx", du_code=False) == []
