"""j-courrier-018. Le mail attendu se voit sur la carte avant l'accord."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, EmailAccount
from app.routers import email
from app.services.demandes_programmees import carte_locale
from app.services.email.base_provider import EmailMessageDTO

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_chat_tool_confirmation import _parse_chunks

COMPTE = "atelier@example.test"
CLIENTE = "berengere.dumont@example.test"
DEMANDE = "Préviens-moi si Bérengère ne m'a pas répondu mardi"
DEMANDES = [
    DEMANDE,
    "Si Bérengère garde le silence jusqu’à mardi, fais-moi signe.",
    "Mardi, tu me diras où en est mon mail pour Bérengère si je n’ai rien reçu ?",
    "g pas de retour de berangère tu me fé pensé mardi si tjr rien",
    "Alerte-moi si je n’ai pas de réponse de Bérengère d’ici mardi.",
]
OBJET = "Choix du tissu"
AUJOURDHUI = datetime.now().date()
MARDI = (AUJOURDHUI + timedelta(days=(1 - AUJOURDHUI.weekday()) % 7 or 7)).isoformat()
ALERTE = {"type": "alerte_sans_reponse", "date": MARDI, "destinataire": "Bérengère"}


def envoi(numero="1", adresse=CLIENTE, objet=OBJET):
    return EmailMessageDTO(id=f"Sent::{numero}", subject=objet, from_email=COMPTE, to_emails=[adresse],
                           date=datetime.now(UTC), message_id=f"<{numero}@example.test>")


@pytest.fixture
async def boite(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email=COMPTE, provider="imap", imap_host="i.test", smtp_host="s.test"))
        session.add(Contact(first_name="Bérengère", last_name="Dumont", email=CLIENTE))
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [envoi(), envoi("2", "autre@example.test", "Autre")], False))
    fournisseur.send_message = AsyncMock()
    monkeypatch.setattr(email, "_provider_pieces_recues", AsyncMock(return_value=fournisseur))
    return fournisseur


async def demander(client, monkeypatch, demande, arguments=ALERTE):
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("programmer", arguments)), flux_texte("Vérifie le suivi.")])
    assert appels and any(outil["function"]["name"] == "programmer" for outil in appels[0]["tools"])
    assert (await client.get("/api/email/suivis")).json() == []
    return cartes


async def confirmer(client, carte, accord=True):
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": accord,
        "conversation_id": carte["conversation_id"],
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_v15_la_phrase_seule_ne_decide_plus_du_suivi():
    assert carte_locale(DEMANDE, datetime(2026, 12, 27, 16)) is None


@pytest.mark.parametrize("demande", DEMANDES)
async def test_carte_du_mail_retrouve_puis_accord(client, boite, monkeypatch, demande):
    cartes = await demander(client, monkeypatch, demande)
    assert set(cartes) == {"programmer"}
    carte = cartes["programmer"]
    vue = carte["confirmation"]["arguments"]
    assert vue["date"] == MARDI and vue["type"] == "alerte_sans_reponse"
    assert OBJET in str(vue) and CLIENTE in str(vue) and COMPTE in str(vue)
    assert "Sent::" not in str(vue) and "Autre" not in str(vue)
    assert OBJET in (await confirmer(client, carte))["result"]
    suivi, = (await client.get("/api/email/suivis")).json()
    assert suivi["echeance"] == MARDI and suivi["message_id"] == "Sent::1"
    assert suivi["destinataires"] == [CLIENTE] and suivi["objet"] == OBJET
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("options", [{"locale_seulement": True}, {"disable_tools": True}, {"stream": False}])
async def test_sans_outils_ou_sur_le_poste_aucun_appel(client, boite, options):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        reponse = await client.post("/api/chat/send", json={"message": DEMANDE, **options})
    assert reponse.status_code == 200
    if options.get("stream", True):
        fin = _parse_chunks(reponse.text.splitlines())[-1]
        assert fin["carte_locale"] == {"type": "suivi", "destinataire": "Bérengère", "echeance": MARDI}
    boite.lire_en_tetes_suivi.assert_not_called()
    assert (await client.get("/api/email/suivis")).json() == []


async def test_sans_boite_la_carte_locale_reste_proposee(client):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        reponse = await client.post("/api/chat/send", json={"message": DEMANDE})
    assert _parse_chunks(reponse.text.splitlines())[-1]["carte_locale"]["destinataire"] == "Bérengère"


async def test_un_nouvel_envoi_ne_deplace_pas_le_suivi(client, boite, monkeypatch):
    cartes = await demander(client, monkeypatch, "Si rien de Bérengère mardi, dis-le-moi.")
    boite.lire_en_tetes_suivi.return_value = ([], [envoi("3", objet="Nouvel envoi")], False)
    await confirmer(client, cartes["programmer"])
    assert (await client.get("/api/email/suivis")).json() == []


async def test_pas_de_carte_pour_un_mail_introuvable(client, boite, monkeypatch):
    boite.lire_en_tetes_suivi.return_value = ([], [], False)
    assert not await demander(client, monkeypatch, "Si rien de Bérengère mardi, dis-le-moi.")


async def test_un_refus_ne_surveille_rien(client, boite, monkeypatch):
    cartes = await demander(client, monkeypatch, DEMANDE)
    await confirmer(client, cartes["programmer"], accord=False)
    assert (await client.get("/api/email/suivis")).json() == []
    boite.send_message.assert_not_called()


async def test_la_carte_ne_reprend_aucune_reference_du_modele(client, boite, monkeypatch):
    from app.services.tool_confirmations import cartes_du_fil

    args = {**ALERTE, "mail_suivi": "Faux sujet", "_mail_suivi": {"account_id": "autre"},
            "_compte_ecran": "autre", "_confirmation_destination": {"account_id": "autre"}}
    cartes = await demander(client, monkeypatch, DEMANDE, args)
    carte = cartes["programmer"]
    relue, = cartes_du_fil(carte["conversation_id"])
    assert relue == carte["confirmation"]
    assert OBJET in str(relue) and "Faux sujet" not in str(relue) and "autre" not in str(relue)
    assert OBJET in (await confirmer(client, carte))["result"]


@pytest.mark.parametrize("ecart", ["sujet", "personne", "référence", "compte"])
async def test_un_meme_identifiant_ne_suffit_pas(client, boite, monkeypatch, ecart):
    cartes = await demander(client, monkeypatch, DEMANDE)
    message = boite.lire_en_tetes_suivi.return_value[1][0]
    if ecart == "sujet":
        message.subject = "Un autre sujet"
    elif ecart == "personne":
        message.to_emails.append("autre@example.test")
    elif ecart == "référence":
        message.message_id = "<autre@example.test>"
    else:
        async with get_session_context() as session:
            compte = await session.get(EmailAccount, "atelier")
            compte.email = "autre@example.test"
    await confirmer(client, cartes["programmer"])
    assert (await client.get("/api/email/suivis")).json() == []


async def test_deux_personnes_de_meme_prenom_appellent_une_precision(client, boite, monkeypatch):
    async with get_session_context() as session:
        session.add(Contact(first_name="Bérengère", last_name="Michel", email="autre@example.test"))
    assert not await demander(client, monkeypatch, DEMANDE)


@pytest.mark.parametrize("date", [None, "inconnue", "1999-02-01"])
async def test_pas_de_carte_impossible(client, boite, monkeypatch, date):
    assert not await demander(client, monkeypatch, DEMANDE, {**ALERTE, "date": date})


async def test_la_boite_en_panne_ne_vaut_pas_absence_de_mail(client, boite, monkeypatch):
    boite.lire_en_tetes_suivi.side_effect = TimeoutError
    assert not await demander(client, monkeypatch, DEMANDE)
    boite.send_message.assert_not_called()


async def test_la_garde_du_courrier_branche_ne_lit_pas_la_phrase(client, boite, monkeypatch):
    with patch("app.services.demandes_programmees.lire_un_suivi", side_effect=AssertionError("analyse locale")):
        cartes = await demander(client, monkeypatch, DEMANDE)
    assert OBJET in str(cartes["programmer"]["confirmation"]["arguments"])


async def test_boite_choisie_et_cache_avant_le_clic(client, boite, monkeypatch):
    from app.models.entities import EmailMessage
    from sqlmodel import select

    async with get_session_context() as session:
        session.add(EmailAccount(id="bis", email="bis@example.test", provider="imap", imap_host="i.test"))
    post = client.post

    async def avec_compte(route, **options):
        if route == "/api/chat/send":
            options["json"]["email_account_id"] = "atelier"
        return await post(route, **options)

    monkeypatch.setattr(client, "post", avec_compte)
    cartes = await demander(client, monkeypatch, DEMANDE)
    assert boite.lire_en_tetes_suivi.await_count == 1
    async with get_session_context() as session:
        assert (await session.execute(select(EmailMessage))).scalars().all() == []
    carte = cartes["programmer"]
    assert OBJET in (await confirmer(client, carte))["result"]
    assert boite.lire_en_tetes_suivi.await_count == 2
    suivi, = (await client.get("/api/email/suivis")).json()
    assert suivi["account_id"] == "atelier"


@pytest.mark.parametrize("defaut", ["adresse", "référence"])
async def test_pas_de_carte_si_le_mail_ne_peut_pas_etre_suivi(client, boite, monkeypatch, defaut):
    message = boite.lire_en_tetes_suivi.return_value[1][0]
    if defaut == "adresse":
        message.to_emails.append("adresse invalide")
    else:
        message.message_id = "référence invalide"
    assert not await demander(client, monkeypatch, DEMANDE)


async def test_un_cache_ancien_ne_detourne_pas_la_confirmation(client, boite, monkeypatch):
    from app.routers.suivi_reponses import _garder_en_cache

    async with get_session_context() as session:
        await _garder_en_cache(session, envoi(adresse="ancien@example.test"), "atelier")
    cartes = await demander(client, monkeypatch, DEMANDE)
    resultat = await confirmer(client, cartes["programmer"])
    assert "Rien n’est surveillé" in resultat["result"]
    assert (await client.get("/api/email/suivis")).json() == []
