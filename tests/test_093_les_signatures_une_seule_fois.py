"""0.93 (Plateau, passe 10) : « Pour l'atelier — Pour la boutique » s'ajoutait au-dessus des deux cases à signer du contrat. Vu avec Mistral Large. Données inventées."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from docx import Document


@pytest.mark.parametrize("ecrit", ["Pour l’atelier — Pour la boutique", "**Pour l'atelier** / **Pour la boutique**", "| Pour l’atelier | Pour la boutique |\n| --- | --- |"])
def test_le_rang_recopie_en_une_ligne_ne_s_ajoute_pas(tmp_path, ecrit):
    d = Document()
    for ligne in ("Convention de dépôt-vente", "La caisse de bols est cédée 51,00 € HT, port compris.", "Une pièce cassée en boutique est due au prix de cession.", "Fait à Riez, le 12 décembre 2026."):
        d.add_paragraph(ligne)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Pour l’atelier\n\n", "Pour la boutique\n\n"
    d.save(tmp_path / "c.docx")
    texte = "Convention de dépôt-vente\n\nLa caisse de bols est cédée 54,00 € HT, port compris.\n\nUne pièce cassée en boutique est due au prix de cession.\n\nFait à Riez, le 12 décembre 2026.\n\n" + ecrit
    bilan = retoucher("docx", tmp_path / "c.docx", texte, tmp_path / "s.docx", message="la caisse passe à 54 €")
    lu = extract_text(tmp_path / "s.docx")
    assert not bilan.ajoutes and lu.count("Pour la boutique") == 1 and "54,00 €" in lu
