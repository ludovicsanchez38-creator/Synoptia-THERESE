"""0.93 (Plateau, passe 7) : « Fais le même pour Hugues, plaquettes et disques avant » sur l'ordre de réparation d'un autre client.

La batterie du premier restait dans le tableau du second, et le nom du garage quittait l'en-tête, écrit en noir dans la page, parce que
le modèle avait recopié la ligne d'en-tête en deux. Données inventées."""
from pathlib import Path

import pytest
from app.services.retouche.geste import retoucher
from docx import Document
from docx.shared import RGBColor


@pytest.fixture
def ordre(tmp_path) -> Path:
    d = Document()
    entete = d.sections[0].header.paragraphs[0]
    nom = entete.add_run("GARAGE DU LAC")
    nom.bold, nom.font.color.rgb = True, RGBColor.from_string("C4560F")
    entete.add_run("   12 route de Mane, 04300 Forcalquier")
    d.add_paragraph("Ordre de réparation pour Pascal, entrée le 18 décembre 2026.")
    t = d.add_table(5, 3)
    for rang, textes in zip(t.rows, (("Travaux", "Quantité", "Total HT"), ("Kit de freins", "1", "142,00 €"), ("Batterie", "1", "118,00 €"),
                                     ("Main d’œuvre", "2,34 h", "145,00 €"), ("Total HT", "", "405,00 €")), strict=True):
        for case, texte in zip(rang.cells, textes, strict=True):
            case.text = texte
    d.save(tmp_path / "ordre.docx")
    return tmp_path / "ordre.docx"


AUTRE = """GARAGE DU LAC
12 route de Mane, 04300 Forcalquier

Ordre de réparation pour Hugues, entrée le 6 janvier 2027.

| Travaux | Quantité | Total HT |
| --- | --- | --- |
| Plaquettes et disques avant | 1 | 142,00 € |
| Main d’œuvre | 2 h | 124,00 € |
| Total HT |  | 266,00 € |"""


def test_les_travaux_du_premier_client_ne_restent_pas(ordre, tmp_path):
    bilan = retoucher("docx", ordre, AUTRE, tmp_path / "s.docx", message="fais le même pour Hugues : plaquettes et disques avant, 2 h, le 6 janvier")
    rangs = [[c.text for c in r.cells] for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert [r[0] for r in rangs] == ["Travaux", "Plaquettes et disques avant", "Main d’œuvre", "Total HT"]
    assert any("Batterie" in x for x in bilan.retires) and not any("Batterie" in x for x in bilan.gardes)


def test_un_travail_au_meme_prix_remplace_aussi_celui_du_premier(ordre, tmp_path):
    """142 € des deux côtés : « Kit de freins » devient « Plaquettes », et la batterie restait sous un total qui ne la comptait pas."""
    contenu = AUTRE.replace("Plaquettes et disques avant", "Plaquettes de freins")
    retoucher("docx", ordre, contenu, tmp_path / "s.docx", message="fais le même pour Hugues : plaquettes, 2 h, le 6 janvier")
    rangs = [r.cells[0].text for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert rangs == ["Travaux", "Plaquettes de freins", "Main d’œuvre", "Total HT"]


def test_la_ligne_d_en_tete_recopiee_en_deux_garde_sa_place(ordre, tmp_path):
    retoucher("docx", ordre, AUTRE, tmp_path / "s.docx", message="fais le même pour Hugues : plaquettes et disques avant, 2 h, le 6 janvier")
    d = Document(str(tmp_path / "s.docx"))
    entete = d.sections[0].header.paragraphs[0]
    assert entete.text == "GARAGE DU LAC   12 route de Mane, 04300 Forcalquier" and str(entete.runs[0].font.color.rgb) == "C4560F"
    assert not any("GARAGE" in p.text for p in d.paragraphs)


def test_sans_le_meme_pour_une_ligne_oubliee_reste(ordre, tmp_path):
    contenu = AUTRE.replace("Hugues, entrée le 6 janvier 2027", "Pascal, entrée le 18 décembre 2026").replace("| Plaquettes et disques avant |", "| Pneus |")
    bilan = retoucher("docx", ordre, contenu, tmp_path / "s.docx", message="ajoute les pneus, un forfait à 142,00 €")
    assert any("Batterie" in c.text for r in Document(str(tmp_path / "s.docx")).tables[0].rows for c in r.cells) and any("Batterie" in x for x in bilan.gardes)
