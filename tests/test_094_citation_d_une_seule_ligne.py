"""« Enlève la pose du parquet de la chambre 1 » : la « chambre 2 », que le modèle avait oubliée en recopiant, partait avec elle.

Une citation qui désigne exactement une ligne n'en retire qu'une ; l'autre reste, et la carte le dit. Données inventées."""
from dataclasses import replace
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.commun import permis
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml.ns import qn
from openpyxl import Workbook, load_workbook

LIGNES = [("Pose du parquet, chambre 1", "1", "240,00 €"), ("Pose du parquet, chambre 2", "1", "260,00 €"), ("Peinture chambre parents, mur nord", "2", "180,00 €"),
          ("Peinture chambre parents, mur sud", "2", "190,00 €"), ("Lot A - Dépose", "1", "90,00 €"), ("Lot B - Dépose", "1", "95,00 €"), ("Nettoyage", "1", "60,00 €")]
JUMELLES = [(0, 1), (1, 0), (2, 3), (4, 5)]


def _devis(chemin):
    if chemin.suffix == ".docx":
        d = Document()
        d.add_paragraph("Devis de Zoé Ortega, menuisière")
        t = d.add_table(rows=1, cols=3)
        for r in (("Travaux", "Jours", "Prix"), *LIGNES):
            cases = t.rows[0].cells if r[0] == "Travaux" else t.add_row().cells
            for c, x in zip(cases, r, strict=True):
                c.text = x
        d.save(chemin)
    else:
        w = Workbook()
        for r in (("Travaux", "Jours", "Prix"), *((a, int(b), float(c[:-5])) for a, b, c in LIGNES)):
            w.active.append(r)
        w.save(chemin)
    return chemin


def _noms(chemin):
    if chemin.suffix == ".docx":
        return [r.cells[0].text for r in Document(chemin).tables[0].rows][1:]
    return [r[0].value for r in load_workbook(chemin).active.iter_rows(min_row=2) if r[0].value]


def _sans(source, *noms):
    return "\n".join(x for x in extract_text(source).split("\n") if not x.startswith(noms))


@pytest.mark.parametrize("fmt", ["docx", "xlsx"])
@pytest.mark.parametrize("entiere", [False, True], ids=["le nom", "la ligne"])
@pytest.mark.parametrize(("ote", "oubliee"), JUMELLES, ids=["chambre-1", "chambre-2", "mur-nord", "lot-A"])
def test_la_jumelle_oubliee_reste(tmp_path, fmt, entiere, ote, oubliee):
    source, (nom, *reste), autre = _devis(tmp_path / f"devis.{fmt}"), LIGNES[ote], LIGNES[oubliee][0]
    bilan = retoucher(fmt, source, _sans(source, nom, autre), tmp_path / f"c.{fmt}", message=f"Enlève {nom.lower()}.",
                      comprise={"reprise": "corriger", "a_retirer": [" | ".join([nom, *reste]) if entiere else nom]})
    assert _noms(tmp_path / f"c.{fmt}") == [x[0] for x in LIGNES if x[0] != nom]
    assert len(bilan.retires) == 1 and any(autre in x for x in bilan.gardes)


@pytest.mark.parametrize("fmt", ["docx", "xlsx"])
def test_deux_lignes_citees_partent_toutes_les_deux(tmp_path, fmt):
    source = _devis(tmp_path / f"devis.{fmt}")
    retoucher(fmt, source, _sans(source, "Pose du parquet"), tmp_path / f"c.{fmt}", message="Enlève les parquets.",
              comprise={"reprise": "corriger", "a_retirer": ["Pose du parquet, chambre 1", "Pose du parquet, chambre 2"]})
    assert _noms(tmp_path / f"c.{fmt}") == [x[0] for x in LIGNES[2:]]


@pytest.mark.parametrize("cite", ["2. Le compteur de la chambre 1 reste dehors.", "Le compteur de la chambre 1 reste dehors."])
def test_le_numero_que_word_calcule_ne_garde_pas_la_ligne(tmp_path, cite):
    """Le modèle lit « 2. Le compteur… » et le cite ; le paragraphe, numéroté par Word, ne contient pas ce « 2. »."""
    phrases = ["Le tableau électrique est changé.", "Le compteur de la chambre 1 reste dehors.", "Le compteur de la chambre 2 reste dehors.", "La porte du garage arrive en mars.",
               "Le crépi attend le retour du soleil.", "Les clés sont chez la voisine du premier.", "Le carrelage de l'entrée est posé.", "La prochaine visite est fixée au 18 janvier."]
    d = Document()
    d.add_paragraph("Compte rendu du 4 janvier 2027")
    for x in phrases:
        d.add_paragraph(x, style="List Number")
    d.save(tmp_path / "a.docx")
    lu = extract_text(tmp_path / "a.docx")
    assert "2. Le compteur de la chambre 1" in lu, lu
    retoucher("docx", tmp_path / "a.docx", "\n".join(x for x in lu.split("\n") if "compteur" not in x), tmp_path / "c.docx",
              message="Enlève la phrase sur le compteur de la chambre 1.", comprise={"reprise": "corriger", "a_retirer": [cite]})
    assert [p.text for p in Document(tmp_path / "c.docx").paragraphs][1:] == [phrases[0], *phrases[2:]]


@pytest.mark.parametrize("format_", ["Article %1 - ", "%1.", "%1)", "Annexe %1 :"])
def test_un_titre_numerote_par_word_part_avec_son_article(tmp_path, format_):
    """« Enlève l'article sur la caution » : son texte partait, son titre restait."""
    d = Document()
    niveaux = d.part.numbering_part.element
    for n in niveaux.iter("{*}lvlText"):
        n.set(qn("w:val"), format_)
    d.add_paragraph("Location de la salle des Tilleuls")
    for titre, texte in (("La salle", "La salle est louée du samedi au dimanche soir."), ("Le prix", "Le prix est de 420 €, ménage compris."), ("La caution", "Un chèque de 800 € est remis avec les clés."),
                         ("Le bruit", "La musique s'arrête à une heure du matin.")):
        d.add_paragraph(titre, style="List Number")
        d.add_paragraph(texte)
    d.save(tmp_path / "a.docx")
    lignes = [x for x in extract_text(tmp_path / "a.docx").split("\n") if x]
    citees = [x for x in lignes if "caution" in x or "chèque" in x]
    assert len(citees) == 2 and citees[0] != "La caution", lignes
    retoucher("docx", tmp_path / "a.docx", "\n\n".join(x for x in lignes if x not in citees), tmp_path / "c.docx", message="Enlève l'article sur la caution.", comprise={"reprise": "corriger", "a_retirer": citees})
    assert not [p.text for p in Document(tmp_path / "c.docx").paragraphs if "caution" in p.text or "chèque" in p.text] and len(Document(tmp_path / "c.docx").paragraphs) == 7


def test_le_chiffre_de_la_demande_tranche_quand_la_citation_l_oublie():
    lignes = tuple(" | ".join(x) for x in LIGNES)

    def dit(message, *cites):
        droits = replace(permis(message, comprise={"reprise": "corriger", "a_retirer": list(cites)}), lignes=lignes)
        return [x[0] for x, y in zip(LIGNES, lignes, strict=True) if droits.retire(y)]

    assert dit("Enlève le parquet de la chambre 1.", "Pose du parquet chambre") == ["Pose du parquet, chambre 1"]
    assert dit("Enlève le parquet des chambres.", "Pose du parquet chambre") == ["Pose du parquet, chambre 1", "Pose du parquet, chambre 2"]
    assert dit("Enlève-la.", "Pose parquet chambre 2 à 260 €") == ["Pose du parquet, chambre 2"]


async def test_la_carte_dit_ce_qui_reste(tmp_path, db_session, monkeypatch):
    from app.services.skills.demande_de_document import poser_la_demande

    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    source, message = _devis(tmp_path / "devis.docx"), "Enlève la pose du parquet de la chambre 1."
    await _joint(db_session, source, message)
    arguments = {"format": "docx", "content": _sans(source, "Pose du parquet"), "reprise": "corriger", "a_retirer": ["Pose du parquet, chambre 1"]}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    ecran = arguments["_retouche_ecran"]
    assert CLE_RETOUCHE in arguments and CLE_A_REVOIR not in arguments and "chambre 1" in str(ecran["retires"]) and "chambre 2" not in str(ecran["retires"])
    assert "chambre 2" in str({k: v for k, v in ecran.items() if k != "retires"}), ecran
