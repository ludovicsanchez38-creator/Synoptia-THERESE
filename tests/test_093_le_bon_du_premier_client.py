"""0.93 (Plateau, passe 8) : « Refais ce bon pour l'hôtel » gardait « M. Bertin rend les caisses », que le modèle avait pourtant ôté."""
from app.services.retouche.geste import retoucher
from docx import Document


def _bon(tmp_path):
    d = Document()
    d.add_heading("Bon de livraison", 1)
    t = d.add_table(rows=2, cols=2)
    for r, (a, b) in enumerate((("Client", "Cave des Tilleuls, M. Paul Bertin"), ("Adresse", "12 rue Haute, 04100 Manosque"))):
        t.rows[r].cells[0].text, t.rows[r].cells[1].text = a, b
    d.add_paragraph("À noter : M. Bertin rend les 20 caisses en bois du mois dernier.")
    d.add_paragraph("Les bouteilles cassées se signalent sous 48 heures.")
    d.add_paragraph("Reçu en bon état, date et signature :")
    signatures = d.add_table(rows=1, cols=2)
    signatures.rows[0].cells[0].text, signatures.rows[0].cells[1].text = "Pour le domaine\n\n", "Pour le client\n\n"
    d.save(tmp_path / "bon.docx")
    return tmp_path / "bon.docx"


PROPOSE = """# Bon de livraison

| Client | Hôtel du Lac, Mme Claire Roman |
| --- | --- |
| Adresse | 8 avenue de la Gare, 04700 Oraison |

{suite}Reçu en bon état, date et signature :

| Pour le domaine | Pour le client |
| --- | --- |
|  |  |
"""


def _textes(chemin):
    return [p.text for p in Document(str(chemin)).paragraphs]


def test_la_note_du_premier_client_ne_part_pas_chez_le_second(tmp_path):
    bilan = retoucher("docx", _bon(tmp_path), PROPOSE.format(suite=""), tmp_path / "s.docx", message="Refais ce bon pour l'Hôtel du Lac")
    textes = _textes(tmp_path / "s.docx")
    assert not any("Bertin" in t for t in textes) and any("Bertin" in t for t in bilan.retires)
    assert "Les bouteilles cassées se signalent sous 48 heures." in textes, "une clause oubliée qui ne nomme personne reste, et se dit"
    assert any("48 heures" in t for t in bilan.gardes)


def test_sans_changer_de_client_la_note_reste(tmp_path):
    propose = PROPOSE.format(suite="Les bouteilles cassées se signalent sous 72 heures.\n\n").replace("Hôtel du Lac, Mme Claire Roman", "Cave des Tilleuls, M. Paul Bertin")
    retoucher("docx", _bon(tmp_path), propose, tmp_path / "s.docx", message="Passe le délai de casse à 72 heures")
    assert any("Bertin rend" in t for t in _textes(tmp_path / "s.docx"))


def test_la_ligne_vide_du_modele_ne_s_ajoute_pas_aux_signatures(tmp_path):
    propose = PROPOSE.format(suite="À noter : M. Bertin rend les 20 caisses en bois du mois dernier.\n\nLes bouteilles cassées se signalent sous 72 heures.\n\n")
    bilan = retoucher("docx", _bon(tmp_path), propose, tmp_path / "s.docx", message="Passe le délai de casse à 72 heures")
    assert len(Document(str(tmp_path / "s.docx")).tables[1].rows) == 1 and not bilan.ajoutes
