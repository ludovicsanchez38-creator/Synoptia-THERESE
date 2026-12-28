"""Un bon d'intervention, une feuille de présence, une liste à cocher : ce qui se remplit à la main est dans le fichier. Données inventées."""
import io

import pytest
from app.services.skills import pdf_generator
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pdf_generator import PdfSkill
from pypdf import PdfReader

BON = ("# Bon d'intervention\n\n| Client | |\n|---|---|\n| Adresse | |\n\n## Matériel posé\n\n| Désignation | Quantité |\n|---|---|\n" + "| | |\n" * 8
       + "\n## Prix\n\n| Article | Prix |\n|---|---|\n| Tuile | 12 € |\n| - | - |\n\n| Le client | Le couvreur |\n|---|---|\n| | |")


def _word(tmp_path, contenu):
    return DocxSkill(tmp_path).composer(SkillParams(title="Bon d'intervention", content=contenu))[0]


def test_les_huit_lignes_vides_sont_la(tmp_path):
    """Elles disparaissaient : « | | | » se lisait comme la séparation « |---|---| »."""
    fiche, materiel, prix, signatures = _word(tmp_path, BON).tables
    assert len(materiel.rows) == 9 and all(r.height and r.height.cm >= 0.8 for r in materiel.rows[1:])
    assert [[c.text for c in r.cells] for r in prix.rows][1:] == [["Tuile", "12 €"], ["-", "-"]]
    assert signatures.rows[0].height.cm >= 1.9
    # « Client » s'écrit à la main : pas de bandeau plein dessous.
    assert len(fiche.rows) == 2 and not fiche.rows[0].cells[0]._tc.xpath(".//w:shd")


def test_un_en_tete_vide_ne_prend_pas_la_premiere_ligne(tmp_path):
    table, = _word(tmp_path, "# Poste\n\n| | |\n|---|---|\n| Contrat | CDI |\n| Salaire | 2 100 € |").tables
    assert [r.cells[0].text for r in table.rows] == ["Contrat", "Salaire"] and not table.rows[0].cells[0]._tc.xpath(".//w:shd")


def test_des_cases_a_cocher_et_des_sous_puces(tmp_path):
    lus = [(p.text, p.style.name) for p in _word(tmp_path, "# Avant le cours\n\n- [ ] Tapis sortis\n- [x] Sono testée\n\n## Pose\n- Appareillage\n  - prises\n  - interrupteurs\n- Mise en service").paragraphs if p.text]
    assert ("☐ Tapis sortis", "Normal") in lus and ("☑ Sono testée", "Normal") in lus
    assert [s for t, s in lus if t in ("Appareillage", "prises", "interrupteurs", "Mise en service")] == ["List Bullet", "List Bullet 2", "List Bullet 2", "List Bullet"]


def test_un_titre_souligne_en_markdown(tmp_path):
    textes = [p.text for p in _word(tmp_path, "Bon d'intervention\n==========\n\nLe chantier est fini.").paragraphs if p.text]
    assert textes == ["Bon d'intervention", "Le chantier est fini."]


@pytest.fixture
def pdf(tmp_path, monkeypatch):
    """Le texte de la première page, et chaque tableau tel qu'il est posé."""
    tableaux = []

    class Espion(pdf_generator.Table):
        def __init__(self, donnees, **reglages):
            tableaux.append((len(donnees), reglages["rowHeights"], reglages["repeatRows"]))
            super().__init__(donnees, **reglages)

    monkeypatch.setattr(pdf_generator, "Table", Espion)

    def rendre(contenu):
        octets = PdfSkill(tmp_path)._construire(SkillParams(title="Bon d'intervention", content=contenu))
        return PdfReader(io.BytesIO(octets)).pages[0].extract_text(), tableaux
    return rendre


def test_le_pdf_laisse_la_place_d_ecrire_et_de_signer(pdf):
    _, (fiche, materiel, prix, signatures) = pdf(BON)
    assert materiel[0] == 9 and materiel[1][0] is None and all(h >= 24 for h in materiel[1][1:])
    assert signatures[1][1] >= 50 and prix[0] == 3
    assert fiche[0] == 2 and fiche[2] == 0, "« Client » n'est pas un titre de colonne"


def test_le_pdf_coche_au_lieu_d_ecrire_des_crochets(pdf):
    texte, _ = pdf("# Avant le cours\n\n- [ ] Tapis sortis\n- [ ] Sono testée")
    assert "Tapis sortis" in texte and "[ ]" not in texte
