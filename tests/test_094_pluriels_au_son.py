"""Le déterminant de la dictée peut changer la portée de la retouche."""
import pytest
from app.services.oreille import lecture_a_revoir, note_de_lecture

from tests import test_094_oreille

carte_de_document = test_094_oreille.carte


@pytest.mark.parametrize(("demande", "faux", "juste"), [
    ("colori lé tissus", "Colorie le tissu", "Colorie les tissus"),
    ("é dé ruban ossi", "Et du ruban aussi", "Et des rubans aussi"),
    ("voila mé foto", "Voilà ma photo", "Voilà mes photos"),
    ("sé billet son ici", "Son billet est ici", "Ses billets sont ici"),
    ("é lé code an bleu", "Et le code en bleu", "Et les codes en bleu"),
])
def test_un_singulier_perdu_se_relit(demande, faux, juste):
    avis = lecture_a_revoir(demande, faux)
    assert avis and "pluriel" in avis
    assert not lecture_a_revoir(demande, juste)


@pytest.mark.parametrize(("demande", "juste"), [
    ("sé fé", "C’est fait"),
    ("mé du rouge", "Mets du rouge"),
    ("é le dé a coudre", "Et le dé à coudre"),
    ("lé tissus é le fil", "Les tissus et le fil"),
])
def test_un_autre_role_grammatical_ne_declenche_pas_de_doute(demande, juste):
    assert not lecture_a_revoir(demande, juste)


def test_la_note_distingue_les_determinants_des_verbes():
    note = note_de_lecture(["sé billet son ici"], document=True)
    assert "ses" in note and "ces" in note and "toutes les lignes" in note


async def test_la_carte_propose_la_couleur_sur_les_trois_lignes(carte_de_document):
    contenu = "# Tissus\n\nLin : 5 €\n\nCoton : 7 €\n\nSoie : 12 €"
    base = {"format": "docx", "title": "Tissus", "content": contenu}
    tissus = ["Lin", "Coton", "Soie"]

    def lecture(phrase, lignes):
        return base | {"lecture": phrase, "a_colorer": [{"texte": t, "couleur": "bleu"} for t in lignes]}

    _, carte, _ = await carte_de_document("colori lé tissus an bleu", [
        lecture("Colorie le tissu en bleu", tissus[-1:]), lecture("Colorie les tissus en bleu", tissus)])
    assert [m["texte"] for m in carte["arguments"]["_style_demande"]["mots"]] == tissus
