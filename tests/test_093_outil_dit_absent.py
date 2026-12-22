"""0.93, Plateau (passe 5) : « change le décapage à 5 € », Word à peine créé. « Je ne peux pas régénérer le fichier
Word dans cette session, l'outil de document n'étant pas disponible » : il l'était. Une relance, et la carte arrive."""
import pytest
from app.routers.chat import _OUTIL_DE_FICHIER_DIT_ABSENT
from app.services.providers.base import LLMProvider

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

VU = ("C’est noté : **décapage à 5,00 € HT le m²**.\n\nJe ne peux pas régénérer le fichier Word dans cette session, l’outil de document "
      "n’étant pas disponible. Dans le document existant, remplacez « 4,50 € HT » par « 5,00 € HT ».")
WORD = {"format": "docx", "title": "Tarifs", "content": "# Tarifs\n\n| Prestation | Tarif |\n| --- | --- |\n| Décapage | 5,00 € HT |"}


@pytest.mark.parametrize("texte,absent", [
    (VU, True),
    ("L’outil de création de documents n’est pas disponible ici.", True),
    ("Je ne peux pas créer de fichier Excel dans cette conversation.", True),
    # Une vraie limite, ou un autre sujet : pas de relance.
    ("Je ne peux pas ouvrir la pièce jointe de ce mail.", False),
    ("L’outil d’envoi n’est pas disponible : aucune boîte n’est branchée.", False),
    ("Je ne peux pas modifier le devis d’ici, ouvre Devis et factures.", False),
    ("Le document est prêt.", False)])
def test_ce_qui_se_reconnait(texte, absent):
    assert bool(_OUTIL_DE_FICHIER_DIT_ABSENT.search(texte.replace("’", "'"))) is absent


async def test_une_relance_et_la_carte_arrive(client, monkeypatch):
    appels, cartes, _ = await _jouer(client, monkeypatch, "Fais-moi un Word de mes tarifs, décapage à 5 €", [
        flux_texte(VU), flux_outils(LLMProvider.SYNTHETIC, [("generate_document", WORD)]), flux_texte("À valider.")])
    assert set(cartes) == {"generate_document"}
    consignes = [appel["messages"][0]["content"] for appel in appels[:2]]
    assert ["generate_document t'est proposé" in c for c in consignes] == [False, True]


async def test_une_seule_relance(client, monkeypatch):
    appels, cartes, _ = await _jouer(client, monkeypatch, "Fais-moi un Word de mes tarifs, décapage à 5 €", [flux_texte(VU)] * 6)
    assert not cartes and len(appels) == 2
