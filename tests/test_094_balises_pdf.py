"""Relire le PDF produit, y compris les exemples de code qui doivent rester littéraux."""
from tests.test_p104_pdf_depuis_chat import generer, registre_pdf  # noqa: F401


async def test_emphase_simple_du_modele(registre_pdf):  # noqa: F811
    lecteur = await generer(registre_pdf, "<b>Prix</b> et <i>délai</i> de pose.\n\nExemple : `<b>texte</b>`")
    texte = lecteur.pages[0].extract_text()
    assert "Prix et délai de pose." in texte
    assert "<b>texte</b>" in texte
    assert "<b>Prix" not in texte and "<i>délai" not in texte
