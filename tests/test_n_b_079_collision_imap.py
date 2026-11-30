"""Les caches de deux comptes IMAP restent distincts pour un même UID."""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import quote

import pytest
from app.models import database
from app.models.entities import EmailMessage
from app.services.email.base_provider import EmailMessageDTO
from app.services.email_cache import cle_cache_par_compte
from sqlmodel import select


async def _compte(client, adresse):
    reponse = await client.post("/api/email/auth/imap-setup", json={
        "email": adresse, "password": "fictif",
        "imap_host": "127.0.0.1", "imap_port": 9,
        "smtp_host": "127.0.0.1", "smtp_port": 9,
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["id"]


def _fournisseur(uid, sujet, corps):
    fournisseur = MagicMock()
    dto = EmailMessageDTO(
        id=uid, thread_id=uid, subject=sujet, snippet=corps, body_plain=corps,
        from_email="client@example.invalid", from_name="Camille", date=datetime(2020, 1, 1),
        labels=["INBOX"], has_attachments=True,
    )
    fournisseur.get_message = AsyncMock(return_value=dto)
    fournisseur.modify_message = AsyncMock(return_value=dto)
    fournisseur.delete_message = AsyncMock()
    return fournisseur


@pytest.mark.asyncio
@pytest.mark.parametrize(("uid", "inverser", "ancien"), [
    ("8042", False, False),
    ("8042", True, False),
    ("12", True, True),
    ("4294967295", False, True),
    ("INBOX.Sent::48", False, False),
    ("Archives 2025::943", True, False),
    ("Équipe::19", True, True),
    ("Clients::Chantiers::112", False, True),
    ("Drafts::7", False, False),
    ("Junk::2093", True, False),
])
async def test_le_meme_uid_dans_deux_boites_garde_son_classement(client, uid, inverser, ancien):
    atlas = "atlas@example.invalid"
    balise = "balise@example.invalid"
    comptes = {nom: await _compte(client, nom) for nom in (atlas, balise)}
    sujets = {atlas: "Pièces reçues", balise: "Urgent : intervention demandée"}
    corps = {atlas: "Texte propre à Atlas", balise: "Texte propre à Balise"}
    fournisseurs = {nom: _fournisseur(uid, sujets[nom], corps[nom]) for nom in comptes}
    ordre = (balise, atlas) if inverser else (atlas, balise)
    if ancien:
        async with database.AsyncSessionLocal() as session:
            session.add(EmailMessage(
                id=uid, thread_id=uid, account_id=comptes[ordre[0]], subject=sujets[ordre[0]],
                from_email="client@example.invalid", to_emails="[]", labels='["INBOX"]',
                snippet=corps[ordre[0]], date=datetime(2020, 1, 1), internal_date=datetime(2020, 1, 1),
            ))
            await session.commit()

    route = f"/api/email/messages/{uid}"
    with (
        patch("app.routers.email.get_email_provider", side_effect=lambda **data: fournisseurs[data["email_address"]]),
        patch("app.routers.email.decrypt_value", return_value="fictif"),
    ):
        for nom in ordre:
            params = {"account_id": comptes[nom]}
            detail = await client.get(route, params=params)
            assert detail.status_code == 200, detail.text
            assert detail.json()["body_plain"] == corps[nom]
            assert detail.json()["id"] == uid
            classement = await client.post(f"{route}/classify", params=params, json={})
            assert classement.status_code == 200, classement.text
            assert classement.json()["priority"] == ("medium" if nom == atlas else "high")

        for nom in reversed(ordre):
            params = {"account_id": comptes[nom]}
            detail = await client.get(route, params=params)
            assert (detail.json()["id"], detail.json()["body_plain"]) == (uid, corps[nom])
            classement = await client.post(f"{route}/classify", params=params, json={})
            assert classement.json()["cached"] is True
            assert classement.json()["priority"] == ("medium" if nom == atlas else "high")
            fournisseurs[nom].get_message.assert_awaited_once_with(uid)

        params_atlas = {"account_id": comptes[atlas]}
        modifie = await client.put(route, params=params_atlas, json={"add_label_ids": ["STARRED"]})
        assert modifie.status_code == 200
        for nom in ordre:
            detail = await client.get(route, params={"account_id": comptes[nom]})
            assert detail.json()["is_starred"] == (nom == atlas)

        supprime = await client.delete(route, params=params_atlas)
        assert supprime.status_code == 200
        fournisseurs[atlas].delete_message.assert_awaited_once_with(uid, permanent=False)
        fournisseurs[balise].delete_message.assert_not_awaited()

    async with database.AsyncSessionLocal() as session:
        lignes = (await session.execute(select(EmailMessage))).scalars().all()
        assert [(ligne.account_id, ligne.subject) for ligne in lignes] == [(comptes[balise], sujets[balise])]
        if ancien and ordre[0] == balise:
            assert lignes[0].id == uid


@pytest.mark.asyncio
async def test_la_lecture_et_le_classement_simultanes_partagent_la_meme_ligne(client):
    adresse = "en-parallele@example.invalid"
    compte = await _compte(client, adresse)
    uid = "704"
    fournisseur = _fournisseur(uid, "Pièces reçues", "Voici les documents.")
    dto = fournisseur.get_message.return_value
    deux_lectures = asyncio.Event()
    lecteurs = 0

    async def lire(_uid):
        nonlocal lecteurs
        lecteurs += 1
        if lecteurs == 2:
            deux_lectures.set()
        await asyncio.wait_for(deux_lectures.wait(), timeout=5)
        return dto

    fournisseur.get_message.side_effect = lire
    route = f"/api/email/messages/{uid}"
    params = {"account_id": compte}
    # Le client de test s'appuie sur un portail pour exécuter les deux appels
    # dans la même boucle du serveur, même lancés depuis deux threads.
    with (
        patch("app.routers.email.get_email_provider", return_value=fournisseur),
        patch("app.routers.email.decrypt_value", return_value="fictif"),
    ):
        lecture, classement = await asyncio.gather(
            asyncio.to_thread(client.get, route, params=params),
            asyncio.to_thread(client.post, f"{route}/classify", params=params, json={}),
        )
    assert (lecture.status_code, classement.status_code) == (200, 200), (lecture.text, classement.text)
    async with database.AsyncSessionLocal() as session:
        lignes = (await session.execute(select(EmailMessage))).scalars().all()
        assert [(ligne.account_id, ligne.priority) for ligne in lignes] == [(compte, "medium")]


@pytest.mark.asyncio
async def test_la_relance_garde_le_message_de_la_boite_choisie(client):
    uid = "6108"
    relances = []
    for nom in ("première", "seconde"):
        compte = await _compte(client, f"boite-{len(relances)}@example.invalid")
        sujet = f"Relance de la {nom} boîte"
        fournisseur = _fournisseur(uid, sujet, "Voici les documents.")
        with (
            patch("app.routers.email.get_email_provider", return_value=fournisseur),
            patch("app.routers.email.decrypt_value", return_value="fictif"),
        ):
            detail = await client.get(f"/api/email/messages/{uid}", params={"account_id": compte})
            assert detail.status_code == 200, detail.text
        relance = await client.post("/api/follow-ups", json={
            "account_id": compte, "email_message_id": uid, "due_date": "2027-02-01",
        })
        assert relance.status_code == 200, relance.text
        assert relance.json()["email_message_id"] == uid
        assert relance.json()["email_subject"] == sujet
        relances.append(sujet)
    liste = await client.get("/api/follow-ups")
    assert liste.status_code == 200
    assert sorted(ligne["email_subject"] for ligne in liste.json()) == sorted(relances)


@pytest.mark.asyncio
async def test_ouvrir_et_remplacer_les_brouillons_de_deux_comptes(client):
    uid = "Drafts::915"
    adresses = ("atelier@example.invalid", "contact@example.invalid")
    comptes = {adresse: await _compte(client, adresse) for adresse in adresses}
    fournisseurs = {}
    for adresse in adresses:
        fournisseur = _fournisseur(uid, adresse, adresse)
        fournisseur.create_draft = AsyncMock(return_value=uid)
        fournisseur.update_draft = AsyncMock(return_value="Drafts::916")
        fournisseurs[adresse] = fournisseur

    route = "/api/email/messages/draft"
    with (
        patch("app.routers.email.get_email_provider", side_effect=lambda **data: fournisseurs[data["email_address"]]),
        patch("app.routers.email.decrypt_value", return_value="fictif"),
    ):
        for adresse in adresses:
            enregistre = await client.post(route, params={"account_id": comptes[adresse]}, json={
                "to": ["client@example.invalid"], "subject": adresse, "body": adresse,
            })
            assert enregistre.status_code == 200, enregistre.text
            assert enregistre.json()["id"] == uid

        liste = (await client.get("/api/memory/drafts")).json()
        items = {i["title"]: i for i in liste["items"]}
        assert set(items) == set(adresses)
        assert items[adresses[0]]["id"] != items[adresses[1]]["id"]
        ambigu = await client.get(f"/api/memory/drafts/email/{uid}")
        assert ambigu.status_code == 409
        for adresse in adresses:
            message = await client.get(f"/api/memory/drafts/email/{items[adresse]['id']}")
            assert (message.json()["id"], message.json()["account_id"]) == (uid, comptes[adresse])
            assert message.json()["body_plain"] == adresse

        ambigu = await client.get(f"/api/memory/drafts/email/{uid}")
        assert ambigu.status_code == 409, ambigu.text

        atelier = adresses[0]
        remplacement = await client.post(route, params={
            "account_id": comptes[atelier], "source_message_id": uid,
        }, json={"to": ["client@example.invalid"], "subject": atelier, "body": "nouveau texte"})
        assert remplacement.status_code == 200, remplacement.text
        assert remplacement.json()["id"] == "Drafts::916"
        assert fournisseurs[atelier].update_draft.await_args.args[0] == uid
        autres = await client.get(f"/api/memory/drafts/email/{items[adresses[1]]['id']}")
        assert autres.json()["body_plain"] == adresses[1]
        ancien = await client.get(f"/api/memory/drafts/email/{items[atelier]['id']}")
        assert ancien.status_code == 404


@pytest.mark.asyncio
async def test_un_brouillon_historique_ambigu_reste_accessible_depuis_la_liste(client):
    uid = "[Mail]/Brouillons_100%::42"
    ancien = await _compte(client, "ancien@example.invalid")
    recent = await _compte(client, "recent@example.invalid")
    date = datetime(2026, 11, 30)
    async with database.get_session_context() as session:
        for compte, identifiant in ((ancien, uid), (recent, cle_cache_par_compte(recent, uid))):
            session.add(EmailMessage(
                id=identifiant, thread_id=uid, account_id=compte, subject=compte,
                from_email="fictif@example.invalid", to_emails="[]", date=date,
                internal_date=date, labels='["DRAFT"]', is_draft=True,
            ))
        await session.commit()

    route = "/api/memory/drafts/email/"
    ambigu = await client.get(route + quote(uid, safe=""))
    assert ambigu.status_code == 409, ambigu.text

    liste = (await client.get("/api/memory/drafts")).json()["items"]
    assert {item["account_id"] for item in liste} == {ancien, recent}
    for item in liste:
        reponse = await client.get(route + quote(item["id"], safe=""), params={"account_id": item["account_id"]})
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["account_id"] == item["account_id"]

    autre_compte = await client.get(route + quote(cle_cache_par_compte(recent, uid), safe=""), params={"account_id": ancien})
    assert autre_compte.status_code == 404, autre_compte.text
