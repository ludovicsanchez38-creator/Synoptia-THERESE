"""0.93 : « 5 diapositives, en vert et blanc » sort en vert et blanc.

Constat à la réunion des deux couloirs, dans l'application lancée : huit
présentations sur huit sortaient en bleu nuit et cyan. Le moteur ne lisait la
couleur que collée au nom du document ; le modèle, lui, la transmettait bien.
Propositions relevées chez Mistral 5 Flash et Large 4.0."""

import pytest
from app.services import style_document as style
from app.services.skills.demande_de_document import poser_la_demande

DEMANDE = ("Prépare une présentation PowerPoint de 5 diapositives pour présenter notre offre de buffets aux entreprises, "
           "en vert et blanc : 18 € par personne, 30 personnes au moins, livraison comprise à Forcalquier.")
PROPOSITIONS = [
    "Fond blanc, titres et accents vert foncé, touches de vert clair, mise en page épurée et professionnelle.",
    "Vert et blanc : fond blanc, titres et accents vert foncé, détails vert clair, présentation sobre et professionnelle.",
    "fond blanc, vert profond pour les titres et les accents, mise en page épurée et professionnelle",
    "vert et blanc : fond blanc, titres et accents en vert",
    "fond blanc, accents vert profond (titres, filets, puces), texte gris foncé, police sobre et lisible",
    "fond blanc, titres et accents en vert foncé, textes en vert et blanc, sobre et professionnel",
]


def _est_vert(couleur: str) -> bool:
    rouge, vert, bleu = (int(couleur[i:i + 2], 16) for i in (0, 2, 4))
    return vert > rouge and vert > bleu


@pytest.mark.parametrize("proposition", PROPOSITIONS)
def test_la_presentation_prend_les_couleurs_dites_en_passant(proposition):
    carte = {"format": "pptx", "style": proposition}
    poser_la_demande(carte, [DEMANDE])
    palette = style.palette_des_diapositives(carte["_style_demande"])
    assert (palette.origine, palette.fond) == ("demande", "FFFFFF")
    assert _est_vert(palette.accent) and carte["_nb_diapositives"] == 5


@pytest.mark.parametrize(("message", "proposition"), [
    ("Un PowerPoint de 5 diapositives pour ma banque", "fond blanc, accent terracotta"),
    ("Un PowerPoint de 5 diapositives, en vert et blanc", "fond blanc, accent terracotta"),
    ("Un PowerPoint sur le vin blanc de Provence", "fond blanc, accents gris"),
    ("Un devis Word pour repeindre des volets en bleu", None),
])
def test_le_modele_ne_choisit_toujours_pas_une_couleur_a_sa_place(message, proposition):
    assert style.style_demande([message], proposition) is None


def test_noir_et_blanc_se_comprend_aussi():
    assert style.style_demande(["Un Word d'une page, en noir et blanc"], "fond blanc, titres noirs")["fond"] == "FFFFFF"


def test_la_charte_reprise_efface_aussi_les_couleurs_dites_en_passant():
    assert style.style_demande(["Reprends ma charte", DEMANDE], PROPOSITIONS[0]) is None


def test_quelque_chose_de_colore_laisse_le_modele_traduire():
    lu = style.style_demande(["5 slides sur notre atelier pour enfants, je veux quelque chose de coloré"],
                             "fond crème, accents framboise et orange")
    assert lu["accents"] == [style.COULEURS["framboise"], style.COULEURS["orange"]]


@pytest.mark.parametrize(("message", "accents"), [
    ("PowerPoint, 5 diapositives, fond noir et texte jaune", [style.COULEURS["jaune"]]),
    ("Un PowerPoint fond blanc, texte noir", None),
    ("Un PowerPoint fond blanc, texte noir, accent rouge", [style.COULEURS["rouge"]]),
])
def test_un_texte_de_couleur_vive_donne_l_accent(message, accents):
    assert style.style_dans(message).get("accents") == accents
