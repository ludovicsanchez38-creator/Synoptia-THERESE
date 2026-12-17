"""0.92, seconde vague de personas (défaut N-04) : « Le document Word est
prêt : Télécharger… » sans aucun fichier.

Constat (Kimi) : la personne demande le Word ; le modèle répond que le
document est prêt, sans appeler generate_document. Ni carte, ni fichier, et
« Télécharger » n'est que du texte. Le filet de l'annonce sans outil
(0.91, lot mistral-outil) ne reconnaissait qu'une carte annoncée, pas un
fichier dit prêt.

Ce qui ne bouge pas : « La présentation est prête : tu la trouveras dans tes
fichiers » reste une réponse normale quand un fichier a déjà été créé dans
la conversation (tests/test_091_annonce_sans_outil.py).

Données inventées.
"""
import pytest
from app.routers import chat

from tests.test_091_annonce_sans_outil import _jouer, _Mistral

FANTOME = ("Le document Word est prêt : Télécharger le déroulé minuté et le quiz avec corrigé.\n\n"
           "Le corrigé est placé sur une page à part.")
DEMANDE = "Oui, en Word, avec le corrigé sur une page à part."


@pytest.mark.asyncio
async def test_un_word_dit_pret_sans_appel_d_outil_relance_le_modele(db_session):
    modele = _Mistral(FANTOME, "outil")
    texte, cartes, _ = await _jouer(db_session, "conv-word-fantome", modele, demande=DEMANDE)
    assert len(modele.consignes) == 2
    assert [c["tool_name"] for c in cartes] == ["generate_document"]


@pytest.mark.asyncio
async def test_sans_outil_apres_la_relance_la_phrase_vraie(db_session):
    modele = _Mistral(FANTOME, FANTOME)
    texte, cartes, _ = await _jouer(db_session, "conv-word-fantome-2", modele, demande=DEMANDE)
    assert cartes == [] and len(modele.consignes) == 2
    assert texte.rstrip().endswith(chat._PHRASE_ANNONCE_SANS_OUTIL)


@pytest.mark.asyncio
async def test_un_fichier_deja_cree_dans_le_fil_peut_etre_dit_pret(db_session, monkeypatch):
    async def deja(session, conversation_id):
        return [{"nom": "Déroulé.docx"}]

    monkeypatch.setattr(chat, "_documents_crees_dans_la_conversation", deja)
    modele = _Mistral(FANTOME, "outil")
    texte, cartes, _ = await _jouer(db_session, "conv-word-deja", modele, demande="Où est le Word ?")
    assert len(modele.consignes) == 1 and cartes == []
    assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte


def test_la_tournure_est_reconnue_et_pas_les_explications():
    assert chat._FICHIER_DIT_PRET.search(FANTOME)
    assert chat._FICHIER_DIT_PRET.search("Ton classeur Excel est disponible sous ce message.")
    for normale in ("Le fichier sera prêt dès que tu valides la carte.",
                    "Dis-moi si le document est prêt à partir chez ton client.",
                    "Je peux préparer le document dès que tu me donnes les dates."):
        assert not chat._FICHIER_DIT_PRET.search(normale), normale

