"""Seul le courrier effectivement lu peut étayer le nom approchant d'un destinataire."""
from unittest.mock import AsyncMock

import pytest
from app.models.entities import Contact

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_a_verifier_sur_la_carte import recu

boite = pdf.boite
ADRESSE = "iris@atelier.test"
CONTACT = ("read_contact", {"query": "Iris Berson"})
LECTURE = ("search_emails", {"query": "retrait"})


async def _preparer(boite, adresse=ADRESSE, second=None):
    fiches = [Contact(first_name="Iris", last_name="Berçon", email=ADRESSE)]
    if second:
        fiches.append(Contact(first_name="Iris", last_name=second, email="autre@atelier.test"))
    await ranger(*fiches)
    message = recu(adresse, "Iris Berçon", "Retrait")
    message.body_plain = f"Merci pour le retrait. Mon adresse est {ADRESSE}"
    boite.list_messages = AsyncMock(return_value=([message], None))
    boite.get_message = AsyncMock(return_value=message)


def _lus(tour):
    return " ".join(str(m["content"]) for m in tour["messages"] if m["role"] == "tool")


@pytest.mark.parametrize(("demande", "lectures"), [
    ("Écris un mail à Iris Berson pour le livre relié.", [outils(CONTACT, LECTURE)]),
    ("Réponds à Iris Berson que la bague est prête.", [outils(("read_emails", {})), outils(CONTACT)]),
    ("Relance Iris Berson par mail pour le règlement du tirage.", [outils(CONTACT), outils(LECTURE)]),
])
async def test_la_carte_dit_l_hypothese_sans_envoyer(client, monkeypatch, boite, demande, lectures):
    await _preparer(boite)
    mail = {"to": ADRESSE, "subject": "Retrait", "body": "Bonjour Iris, tout est prêt."}
    tours, cartes, _ = await _jouer(client, monkeypatch, demande, [
        *lectures, outils(("send_email", mail)), flux_texte("Vérifie le destinataire.")])
    assert "prépare la carte du mail" in _lus(tours[len(lectures)])
    assert set(cartes) == {"send_email"}
    arguments = cartes["send_email"]["confirmation"]["arguments"]
    assert arguments["to"] == ADRESSE and "Je suppose" in arguments["a_savoir"]
    boite.send_message.assert_not_called()


@pytest.mark.parametrize(("demande", "attendu"), [
    ("Fais un mail de relance pour la facture du tirage.", ADRESSE),
    ("Écris un devis pour la bague et envoie-le par mail.", ""),
    ("Crée sa fiche avec le mail reçu.", ""),
    ("Lis le dernier mail d’Iris.", ""),
    ("Il faudrait relancer Iris pour le règlement du livre.", ADRESSE),
])
def test_la_preuve_est_limitee_au_mail_et_au_tour(demande, attendu):
    from app.services.contexte_execution import ContexteExecution
    from app.services.memory_tools import destinataire_suppose

    tour = ContexteExecution(adresse_proche=ADRESSE)
    tour.expediteurs_lus.add(ADRESSE)
    assert destinataire_suppose(tour, demande) == attendu
    assert not destinataire_suppose(ContexteExecution(adresse_proche=ADRESSE), demande)


@pytest.mark.parametrize(("adresse", "second", "demande"), [
    ("inconnu@atelier.test", None, "Écris à Iris Berson."),
    (None, None, "Prépare le mail pour Iris Berson."),
    (ADRESSE, "Bersin", "Réponds à Iris Berson."),
    (ADRESSE, "Berçon", "Relance Iris Berson."),
    (ADRESSE, None, "Fais un devis pour Iris Berson."),
    (ADRESSE, None, "Crée la fiche d’Iris Berson."),
])
async def test_la_question_reste(client, monkeypatch, boite, adresse, second, demande):
    await _preparer(boite, adresse or ADRESSE, second)
    lectures = [CONTACT, LECTURE] if adresse else [CONTACT]
    tours, cartes, _ = await _jouer(client, monkeypatch, demande, [outils(*lectures), flux_texte("Voulais-tu dire Iris Berçon ?")])
    assert "Voulais-tu dire" in _lus(tours[1]) and "prépare la carte du mail" not in _lus(tours[1])
    assert not cartes
    boite.send_message.assert_not_called()
