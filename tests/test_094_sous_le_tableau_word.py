"""« Ajoute sous le tableau : remise fidélité, -20 € » : la ligne entrait dans le tableau, sous son Total HT.

Un devis fait à la main ferme son tableau par un total, puis aligne la TVA et le TTC dessous, avec deux espaces ou une tabulation. Ce qui s'ajoute là est
avec eux. Un poste ajouté sous le dernier poste entre dans le tableau, même quand le total est écrit dessous. Données inventées."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from docx import Document


def _devis(chemin, entre, rangs, dessous):
    d = Document()
    d.add_paragraph("Devis pour Mme Ortega, à Oraison")
    t = d.add_table(rows=1, cols=len(rangs[0]))
    t.style = "Table Grid"
    for r, x in enumerate(rangs):
        for c, y in zip(t.rows[0].cells if not r else t.add_row().cells, x, strict=True):
            c.text = y
    for x in dessous:
        d.add_paragraph(x.replace("  ", entre))
    d.save(chemin)
    return chemin


def _ajouter(source, copie, ligne, avant, message):
    texte = "\n\n".join(x for x in extract_text(source).split("\n") if x)
    assert avant in texte
    bilan = retoucher("docx", source, texte.replace(avant, f"{ligne}\n\n{avant}", 1), copie, message=message, comprise={"reprise": "corriger"})
    d = Document(copie)
    return [[c.text for c in r.cells] for r in d.tables[0].rows], [p.text for p in d.paragraphs], bilan


POSTES = [("Travaux", "Montant HT"), ("Dépose du poêle", "180,00 €"), ("Pose du poêle", "640,00 €")]


@pytest.mark.parametrize("entre", ["  ", "\t"], ids=["espaces", "tabulation"])
@pytest.mark.parametrize("ligne", ["Remise fidélité  -20,00 €", "Délai  trois semaines", "Avance reçue  100,00 €"])
def test_sous_un_total_la_ligne_reste_avec_celles_d_apres(tmp_path, entre, ligne):
    source = _devis(tmp_path / "a.docx", entre, [*POSTES, ("Total HT", "820,00 €")], ["TVA 10 %  82,00 €", "Total TTC  902,00 €", "Fait à Oraison, le 4 janvier 2027"])
    ligne = ligne.replace("  ", entre)
    rangs, paragraphes, bilan = _ajouter(source, tmp_path / "c.docx", ligne, "TVA 10 %", f"Ajoute : {ligne}")
    assert len(rangs) == 4 and rangs[-1] == ["Total HT", "820,00 €"]
    assert paragraphes[1:4] == [ligne, f"TVA 10 %{entre}82,00 €", f"Total TTC{entre}902,00 €"] and len(bilan.ajoutes) == 1 and not bilan.perdus


@pytest.mark.parametrize("entre", ["  ", "\t"], ids=["espaces", "tabulation"])
def test_un_poste_sous_le_dernier_poste_entre_dans_le_tableau(tmp_path, entre):
    """Les totaux de ce devis-là sont tous écrits sous le tableau : ils ont l'allure du poste ajouté, et le poste est tout de même un poste."""
    source = _devis(tmp_path / "a.docx", entre, POSTES, ["Total HT  820,00 €", "TVA 10 %  82,00 €", "Total TTC  902,00 €"])
    rangs, paragraphes, _ = _ajouter(source, tmp_path / "c.docx", f"Évacuation des gravats{entre}60,00 €", "Total HT", "Ajoute l'évacuation des gravats, 60 €.")
    assert [r[0] for r in rangs] == ["Travaux", "Dépose du poêle", "Pose du poêle", "Évacuation des gravats"] and len(paragraphes) == 4


def test_la_demande_qui_dit_sous_le_tableau_est_suivie(tmp_path):
    source = _devis(tmp_path / "a.docx", "  ", POSTES, ["Fait à Oraison, le 4 janvier 2027"])
    rangs, paragraphes, _ = _ajouter(source, tmp_path / "c.docx", "Garantie  deux ans", "Fait à Oraison", "Ajoute sous le tableau : garantie, deux ans.")
    assert len(rangs) == 3 and paragraphes[1] == "Garantie  deux ans"


def test_un_net_a_payer_ajoute_au_bas_du_tableau_y_entre(tmp_path):
    """Rien n'est aligné dessous : après le total, une ligne de plus est au tableau, comme avant."""
    source = _devis(tmp_path / "a.docx", "  ", [*POSTES, ("Total HT", "820,00 €")], ["Fait à Oraison, le 4 janvier 2027"])
    rangs, _, _ = _ajouter(source, tmp_path / "c.docx", "TVA 10 %  82,00 €", "Fait à Oraison", "Ajoute la TVA à 10 %.")
    assert rangs[-1] == ["TVA 10 %", "82,00 €"]


def test_quatre_colonnes_au_dessus_et_deux_morceaux_dessous(tmp_path):
    source = _devis(tmp_path / "a.docx", "  ", [("Poste", "Qté", "PU", "Total"), ("Dépose", "1", "180,00 €", "180,00 €"), ("Pose", "2", "320,00 €", "640,00 €")], ["Main-d'œuvre  comprise", "Déplacement  offert"])
    rangs, paragraphes, _ = _ajouter(source, tmp_path / "c.docx", "Garantie  deux ans", "Main-d'œuvre", "Ajoute la garantie, deux ans.")
    assert len(rangs) == 3 and paragraphes[1:3] == ["Garantie  deux ans", "Main-d'œuvre  comprise"]
