"""j-courrier-029. Un doute se dit dans la conversation, pas sur la diapositive."""

import pytest
from app.services.skills.guides_de_format import GUIDE_EXCEL, GUIDE_POWERPOINT, GUIDE_WORD
from app.services.skills.prompts_de_code import PROMPTS

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_093_pptx_gabarit import _pptx, _texte

PRESSEE = (
    "cinq diapos, plateaux-repas pour les entreprises : cuisinés le matin même, livrés avant 11 h 45, "
    "commande la veille avant 15 h, vaisselle en verre qu'on reprend le lendemain, 17,50 € ht dès 8"
)
DICTEE = (
    "cinq diapos pour vendre nos plateaux-repas aux entreprises on cuisine le matin même on livre avant onze heures "
    "quarante-cinq on commande la veille avant quinze heures la vaisselle est en verre et on la reprend le lendemain "
    "et euh c'est dix-sept euros cinquante hors taxes à partir de huit"
)


def document(ligne):
    contenu = (
        "## Les repas\nPour les entreprises\n---\n## Commandes\nLa veille avant 15 h\n---\n"
        "## Livraison\nAvant 11 h 45\n---\n## Reprise\nLe lendemain\n---\n## Tarifs\n" + ligne
    )
    return outils(("generate_document", {"format": "pptx", "title": "Les repas", "content": contenu}))


@pytest.mark.parametrize("demande, ligne, attendu", [
    (PRESSEE, "- **17,50 € HT** : tarif dès 8 [unité à préciser]", "tarif dès 8"),
    (DICTEE, "- **17,50 € HT** : tarif de départ\n- **À partir de 8** : [personnes ou plateaux, à préciser]", "À partir de 8"),
])
async def test_suffisant_tel_quel(client, monkeypatch, tmp_path, demande, ligne, attendu):
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [document(ligne), flux_texte("Vérifie la carte.")])
    args = cartes["generate_document"]["confirmation"]["arguments"]
    assert attendu in args["content"] and "[" not in args["content"]
    assert "17,50 € HT" in args["content"]
    assert len(appels) == 2
    presentation = await _pptx(tmp_path, args["title"], args["content"], demande)
    lu = " ".join(_texte(presentation).split())
    assert len(presentation.slides) == 5 and attendu.casefold() in lu.casefold()
    assert "17,50" in lu and "[" not in lu


def test_guides_et_voie_code():
    for texte in [GUIDE_POWERPOINT, GUIDE_WORD, GUIDE_EXCEL, *PROMPTS.values()]:
        assert "s'écrit entre crochets" not in texte
        assert "sans inventer" in texte.lower()


@pytest.mark.parametrize("demande, ligne, attendu", [
    ("Présente les nouvelles remises en cinq diapos, à partir de trente-deux.", "- À partir de 32 [unité à préciser]", "32"),
    ("Fais cinq diapos pour la sortie, groupe de 16.", "- Groupe de 16 [personnes à confirmer]", "16"),
    ("Cinq diapos, trajet pour douze.", "- **Pour 12** : [unité à indiquer]", "12"),
])
async def test_quantite_reprise_sans_inventer(client, monkeypatch, demande, ligne, attendu):
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [document(ligne), flux_texte("Vérifie.")])
    contenu = cartes["generate_document"]["confirmation"]["arguments"]["content"]
    assert attendu in contenu and "[" not in contenu and "personnes" not in contenu


@pytest.mark.parametrize("ligne", ["- Contact [téléphone]", "- Prix [à préciser]", "- Dès 4 [unité à préciser]"])
async def test_une_information_absente_se_demande_dans_la_reponse(client, monkeypatch, ligne):
    question = "Quelle information souhaites-tu ajouter ?"
    appels, cartes, texte = await _jouer(client, monkeypatch, PRESSEE, [document(ligne), flux_texte(question)])
    assert not cartes and question in texte
    assert "champ à compléter" in str(appels[1]["messages"])


async def test_modele_a_remplir_et_saut_de_page(client, monkeypatch):
    demande = "Prépare le formulaire de réservation à remplir en Word."
    contenu = "# Réservation\nNom : ...................\n[saut de page]\nSignature : ..................."
    outil = outils(("generate_document", {"format": "docx", "title": "Bon", "content": contenu}))
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [outil, flux_texte("Vérifie.")])
    assert contenu == cartes["generate_document"]["confirmation"]["arguments"]["content"]
