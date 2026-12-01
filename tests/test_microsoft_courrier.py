"""Parcours courrier réel de l’API locale, avec Graph et Entra simulés."""

import base64
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.models import database
from app.models.entities import AIGeneration, EmailAccount
from app.routers import memory_drafts
from app.services.email_cache import cle_cache_par_compte
from app.services.encryption import encrypt_value
from app.services.marquage_ia import provenance_ia
from app.services.provenance_store import ajouter_generation, provenance_mail

from tests.test_microsoft_connexion import JETON_SESSION
from tests.test_microsoft_connexion import api_locale as _fixture_api_locale  # noqa: F401

RACINE = "/api/email"
GRAPH = "https://graph.microsoft.com/v1.0"
JETONS = {"pro": "pro-fictif", "perso": "perso-fictif"}


@pytest.fixture
def graph(monkeypatch):
    async def repondre(_transport, requete):
        assert str(requete.url).startswith(f"{GRAPH}/")
        boite = requete.headers["Authorization"].removeprefix("Bearer ")
        assert boite in JETONS.values()
        assert 'IdType="ImmutableId"' in requete.headers["Prefer"]
        message = {
            "id": "meme-id",
            "conversationId": "meme-fil",
            "subject": f"Message {boite}",
            "receivedDateTime": "2026-11-30T18:00:00Z",
            "from": {"emailAddress": {"address": "exemple@entreprise.example", "name": "Expéditeur"}},
            "replyTo": [{"emailAddress": {"address": "reponse@entreprise.example"}}],
            "parentFolderId": "reception",
            "isRead": False,
            "body": {"contentType": "html", "content": f"<p>Corps {boite}</p>"},
            "hasAttachments": False,
        }
        chemin = requete.url.path.removeprefix("/v1.0")
        if chemin == "/me/mailFolders/inbox/messages":
            return httpx.Response(200, json={"value": [{k: v for k, v in message.items() if k != "body"}]})
        assert chemin == "/me/messages/meme-id", chemin
        return httpx.Response(200, json=message)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)


async def ajouter_compte(session, profil, *, portees='["User.Read","Mail.ReadWrite","Mail.Send"]'):
    compte = EmailAccount(
        email=f"{profil}@example.test",
        provider="microsoft",
        access_token=encrypt_value(JETONS[profil]),
        scopes=portees,
        token_expiry=(datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None),
    )
    session.add(compte)
    await session.commit()
    return compte.id


@pytest.mark.asyncio
async def test_deux_boites_microsoft_visibles_et_cache_isole(api_locale, graph):
    client, sessions = api_locale
    async with sessions() as session:
        pro = await ajouter_compte(session, "pro")
        perso = await ajouter_compte(session, "perso")
    statut = await client.get(f"{RACINE}/auth/status", headers=JETON_SESSION)
    assert {compte["id"] for compte in statut.json()["accounts"]} == {pro, perso}

    for compte, profil in [(pro, "pro"), (perso, "perso"), (pro, "pro")]:
        params = {"account_id": compte}
        liste = await client.get(f"{RACINE}/messages", headers=JETON_SESSION, params=params)
        assert liste.status_code == 200, liste.text
        resume, = liste.json()["messages"]
        assert resume["id"] == "meme-id"
        assert resume["subject"] == f"Message {JETONS[profil]}"
        assert "body_html" not in resume
        assert resume["from"] == "Expéditeur <exemple@entreprise.example>"
        assert resume["threadId"] == "meme-fil"
        detail = await client.get(f"{RACINE}/messages/meme-id", headers=JETON_SESSION, params=params)
        assert detail.status_code == 200, detail.text
        assert detail.json()["body_html"] == f"<p>Corps {JETONS[profil]}</p>"
        assert detail.json()["body_plain"] == f"Corps {JETONS[profil]}"
        assert detail.json()["reply_to_emails"] == ["reponse@entreprise.example"]


@pytest.mark.asyncio
async def test_connexion_de_passe_1_demande_de_reconnecter_avant_graph(api_locale):
    client, sessions = api_locale
    async with sessions() as session:
        compte = await ajouter_compte(session, "perso", portees='["User.Read"]')
    reponse = await client.get(f"{RACINE}/messages", headers=JETON_SESSION, params={"account_id": compte})
    assert reponse.status_code == 401
    assert "Reconnecte ton compte Microsoft" in reponse.json()["message"]


@pytest.mark.asyncio
async def test_dossiers_recherche_et_page_liee_a_la_boite(api_locale, monkeypatch):
    client, sessions = api_locale
    appels = []
    chemin_boite = "/v1.0/me/mailFolders/sentitems/messages"
    lien = f"https://graph.microsoft.com{chemin_boite}?%24skiptoken=page%2B2"

    async def repondre(_transport, requete):
        appels.append(str(requete.url))
        assert requete.url.host == "graph.microsoft.com"
        if requete.url.path == "/v1.0/me/mailFolders":
            return httpx.Response(200, json={"value": [
                {"id": "id-inbox", "displayName": "Boîte de réception", "unreadItemCount": 2},
                {"id": "id-sentitems", "displayName": "Éléments envoyés", "totalItemCount": 7},
                {"id": "id-clients", "displayName": "Clients", "childFolderCount": 1},
            ]})
        if requete.url.path.endswith("/id-clients/childFolders"):
            return httpx.Response(200, json={"value": [{"id": "id-2026", "displayName": "2026"}]})
        if requete.url.path.startswith("/v1.0/me/mailFolders/") and not requete.url.path.endswith("/messages"):
            return httpx.Response(200, json={"id": f"id-{requete.url.path.rsplit('/', 1)[-1]}"})
        assert requete.url.path == chemin_boite
        if requete.url.params.get("$skiptoken"):
            assert str(requete.url) == lien
            return httpx.Response(200, json={"value": [{"id": "deuxieme", "subject": "Deuxième"}]})
        assert requete.url.params["$search"] == '"pompe"'
        assert "body," not in requete.url.params["$select"]
        return httpx.Response(200, json={"value": [{"id": "premier", "subject": "Premier"}], "@odata.nextLink": lien})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    async with sessions() as session:
        pro = await ajouter_compte(session, "pro")
        perso = await ajouter_compte(session, "perso")

    dossiers = await client.get(f"{RACINE}/labels", headers=JETON_SESSION, params={"account_id": pro})
    assert dossiers.status_code == 200, dossiers.text
    par_id = {d["id"]: d for d in dossiers.json()}
    assert par_id["id-inbox"]["systemLabels"] == ["INBOX"]
    assert par_id["id-sentitems"]["messagesTotal"] == 7
    assert par_id["id-2026"]["name"] == "Clients / 2026"

    params = {"account_id": pro, "label_ids": "SENT", "query": "pompe"}
    premiere = await client.get(f"{RACINE}/messages", headers=JETON_SESSION, params=params)
    assert premiere.status_code == 200, premiere.text
    assert premiere.json()["messages"][0]["labelIds"] == ["SENT", "UNREAD"]
    page = premiere.json()["nextPageToken"]
    n = len(appels)
    for parametres in [
        {**params, "account_id": perso, "page_token": page},
        {**params, "query": "autre", "page_token": page},
        {**params, "page_token": "0:https://exemple.test"},
    ]:
        refus = await client.get(f"{RACINE}/messages", headers=JETON_SESSION, params=parametres)
        assert refus.status_code == 422, refus.text
    assert len(appels) == n
    deuxieme = await client.get(f"{RACINE}/messages", headers=JETON_SESSION, params={**params, "page_token": page})
    assert deuxieme.status_code == 200, deuxieme.text
    assert deuxieme.json()["messages"][0]["id"] == "deuxieme"


@pytest.mark.parametrize(
    "recherche,rubrique",
    [("facture is:unread", {}), ("facture", {"label_ids": "STARRED"})],
    ids=["non-lu", "favori"],
)
async def test_la_recherche_saute_une_page_sans_courrier_retenu(api_locale, monkeypatch, recherche, rubrique):
    client, sessions = api_locale
    liens = {page: f"{GRAPH}/me/messages?%24skiptoken={page}" for page in ("deux", "trois")}
    appels = []

    async def repondre(_transport, requete):
        assert requete.method == "GET"
        assert requete.url.host == "graph.microsoft.com"
        assert requete.url.path == "/v1.0/me/messages"
        assert requete.headers["Authorization"] == "Bearer pro-fictif"
        page = requete.url.params.get("$skiptoken")
        appels.append(page)
        if page is None:
            assert requete.url.params["$search"] == '"facture"'
            assert requete.url.params["$top"] == "1"
            return httpx.Response(200, json={
                "value": [{"id": "lu-sans-drapeau", "subject": "Facture", "isRead": True}],
                "@odata.nextLink": liens["deux"],
            })
        assert str(requete.url) == liens[page]
        corps = {"value": [{
            "id": page, "subject": "Facture", "isRead": False, "flag": {"flagStatus": "flagged"},
        }]}
        if page == "deux":
            corps["@odata.nextLink"] = liens["trois"]
        return httpx.Response(200, json=corps)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    async with sessions() as session:
        compte = await ajouter_compte(session, "pro")

    params = {"account_id": compte, "query": recherche, "max_results": 1, **rubrique}
    premiere = await client.get(f"{RACINE}/messages", headers=JETON_SESSION, params=params)
    assert premiere.status_code == 200, premiere.text
    assert [message["id"] for message in premiere.json()["messages"]] == ["deux"]

    suite = premiere.json()["nextPageToken"]
    assert suite
    derniere = await client.get(
        f"{RACINE}/messages", headers=JETON_SESSION, params={**params, "page_token": suite},
    )
    assert derniere.status_code == 200, derniere.text
    assert [message["id"] for message in derniere.json()["messages"]] == ["trois"]
    assert derniere.json()["nextPageToken"] is None
    assert appels == [None, "deux", "trois"]

@pytest.mark.asyncio
async def test_lire_modifier_telecharger_et_mettre_en_corbeille(api_locale, monkeypatch):
    client, sessions = api_locale
    base = "/v1.0/me/messages/message-fictif"
    message = {"id": "message-fictif", "isRead": False, "parentFolderId": "id-inbox", "hasAttachments": True}
    piece = {
        "@odata.type": "#microsoft.graph.fileAttachment", "id": "pdf", "name": "../devis.pdf",
        "contentType": "application/pdf", "size": 6,
    }

    async def repondre(_transport, requete):
        chemin = requete.url.path
        assert requete.headers["Authorization"] == "Bearer pro-fictif"
        if chemin == base and requete.method == "PATCH":
            assert json.loads(requete.content) == {"isRead": True, "flag": {"flagStatus": "flagged"}}
            message.update({"isRead": True, "flag": {"flagStatus": "flagged"}})
            return httpx.Response(200, json=message)
        if chemin == base:
            return httpx.Response(200, json=message)
        if chemin == f"{base}/attachments":
            assert "contentBytes" not in requete.url.params["$select"]
            return httpx.Response(200, json={"value": [piece]})
        if chemin == f"{base}/attachments/pdf":
            return httpx.Response(200, json=piece)
        if chemin == f"{base}/attachments/pdf/$value":
            return httpx.Response(200, content=b"%PDF-1")
        if chemin == f"{base}/move":
            assert requete.method == "POST"
            assert json.loads(requete.content) == {"destinationId": "deleteditems"}
            return httpx.Response(201, json=message)
        assert chemin == f"{base}/permanentDelete" and requete.method == "POST"
        return httpx.Response(204)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    async with sessions() as session:
        compte = await ajouter_compte(session, "pro")
    params = {"account_id": compte}
    uri = f"{RACINE}/messages/message-fictif"

    lu = await client.get(uri, headers=JETON_SESSION, params=params)
    assert lu.status_code == 200, lu.text
    maj = await client.put(uri, headers=JETON_SESSION, params=params, json={
        "add_label_ids": ["STARRED"], "remove_label_ids": ["UNREAD"],
    })
    assert maj.status_code == 200, maj.text
    assert maj.json()["labelIds"] == ["id-inbox", "STARRED"]
    params_pieces = {**params, "message_id": "message-fictif"}
    liste = await client.get(f"{RACINE}/attachments", headers=JETON_SESSION, params=params_pieces)
    assert liste.json() == [{"id": "pdf", "filename": "devis.pdf", "content_type": "application/pdf", "size": 6}]
    fichier = await client.get(f"{RACINE}/attachments/content", headers=JETON_SESSION,
                               params={**params_pieces, "attachment_id": "pdf"})
    assert fichier.status_code == 200, fichier.text
    assert fichier.content == b"%PDF-1"
    assert fichier.headers["X-Content-Type-Options"] == "nosniff"
    for permanent in [False, True]:
        retire = await client.delete(uri, headers=JETON_SESSION, params={**params, "permanent": permanent})
        assert retire.status_code == 200, retire.text


@pytest.mark.asyncio
@pytest.mark.parametrize("taille", [9, 3_000_000])
async def test_envoyer_piece_et_retourner_identifiant_immuable(api_locale, monkeypatch, taille):
    client, sessions = api_locale
    morceau = b"a" * taille
    plage = 0
    appels = []
    base = "/v1.0/me/messages"
    upload = "https://outlook.office.com/api/attachement?authtoken=preuve-synthetique"

    async def repondre(_transport, requete):
        nonlocal plage
        appels.append(requete.url.path)
        if str(requete.url) == upload:
            assert requete.method == "PUT"
            assert "Authorization" not in requete.headers
            contenu = await requete.aread()
            assert requete.headers["Content-Range"] == f"bytes {plage}-{plage + len(contenu) - 1}/{taille}"
            assert contenu == morceau[plage:plage + len(contenu)]
            plage += len(contenu)
            if plage == taille:
                return httpx.Response(201, headers={"Location": "https://outlook.office.com/api/Attachments('piece=')"})
            return httpx.Response(200)
        assert requete.headers["Authorization"] == "Bearer perso-fictif"
        if requete.url.path == base:
            corps = json.loads(requete.content)
            assert corps["toRecipients"] == [{"emailAddress": {"address": "destinataire@example.test"}}]
            return httpx.Response(201, json={"id": "id-envoi"})
        if requete.url.path == f"{base}/id-envoi/attachments":
            assert base64.b64decode(json.loads(requete.content)["contentBytes"]) == morceau
            return httpx.Response(201, json={"id": "piece"})
        if requete.url.path == f"{base}/id-envoi/attachments/createUploadSession":
            assert json.loads(requete.content)["AttachmentItem"]["size"] == taille
            return httpx.Response(201, json={"uploadUrl": upload})
        assert requete.url.path == f"{base}/id-envoi/send"
        assert requete.method == "POST" and not requete.content
        return httpx.Response(202)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    async with sessions() as session:
        compte = await ajouter_compte(session, "perso")
    envoi = await client.post(f"{RACINE}/messages", params={"account_id": compte}, headers=JETON_SESSION, json={
        "to": ["destinataire@example.test"], "subject": "Courrier", "body": "Courrier simulé",
        "attachments": [{"filename": "photo.bin", "content_type": "application/octet-stream",
                         "content_base64": base64.b64encode(morceau).decode("ascii")}],
    })
    assert envoi.status_code == 200, envoi.text
    assert envoi.json() == {"id": "id-envoi", "labelIds": ["SENT"]}
    assert appels[0] == base and appels[-1].endswith("/send")
    assert plage == (0 if taille < 3_000_000 else taille)


@pytest.mark.asyncio
async def test_brouillon_reouvert_et_remplace_sans_creer_de_doublon(api_locale, monkeypatch):
    client, sessions = api_locale
    base = "/v1.0/me/messages"
    brouillon = {
        "id": "id-brouillon", "conversationId": "id-fil", "isDraft": True, "hasAttachments": False,
        "body": {"contentType": "text", "content": "Premier texte"}, "subject": "Premier sujet",
    }
    gestes = []

    @asynccontextmanager
    async def session_cache():
        async with sessions() as session:
            yield session

    async def repondre(_transport, requete):
        chemin = requete.url.path
        gestes.append((requete.method, chemin))
        if requete.method == "POST":
            assert chemin == base
            return httpx.Response(201, json=brouillon)
        if chemin.endswith("/attachments"):
            return httpx.Response(200, json={"value": []})
        assert chemin == f"{base}/id-brouillon"
        if requete.method == "PATCH":
            assert json.loads(requete.content)["subject"] == "Objet corrigé"
            brouillon["subject"] = "Objet corrigé"
        return httpx.Response(200, json=brouillon)

    monkeypatch.setattr(database, "get_session_context", session_cache)
    monkeypatch.setattr(memory_drafts, "get_session_context", session_cache)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    async with sessions() as session:
        compte = await ajouter_compte(session, "pro")

    uri = f"{RACINE}/messages/draft"
    params = {"account_id": compte}
    demande = {"to": ["contact@example.test"], "subject": "Premier sujet", "body": "Premier texte"}
    cree = await client.post(uri, params=params, headers=JETON_SESSION, json=demande)
    assert cree.status_code == 200, cree.text
    identifiant = cree.json()["id"]
    detail = await client.get(f"{RACINE}/messages/{identifiant}", params=params, headers=JETON_SESSION)
    assert detail.status_code == 200 and detail.json()["is_draft"]
    edite = await client.post(uri, params={**params, "source_message_id": identifiant}, headers=JETON_SESSION,
                             json={**demande, "subject": "Objet corrigé"})
    assert edite.status_code == 200, edite.text
    assert edite.json()["id"] == identifiant
    assert gestes.count(("POST", base)) == 1
    assert gestes.count(("PATCH", f"{base}/{identifiant}")) == 1
    detail = await client.get(f"{RACINE}/messages/{identifiant}", params=params, headers=JETON_SESSION)
    assert detail.json()["subject"] == "Objet corrigé"

    uri_memoire = "/api/memory/drafts/email/"
    cle = cle_cache_par_compte(compte, identifiant)
    for cle_lue in (cle, identifiant):
        local = await client.get(f"{uri_memoire}{cle_lue}", headers=JETON_SESSION)
        assert local.status_code == 200 and local.json()["id"] == identifiant
        assert local.json()["account_id"] == compte

    async with sessions() as session:
        autre = await ajouter_compte(session, "perso")
    second = await client.post(uri, params={"account_id": autre}, headers=JETON_SESSION, json=demande)
    assert second.status_code == 200, second.text
    ambigu = await client.get(f"{uri_memoire}{identifiant}", headers=JETON_SESSION)
    assert ambigu.status_code == 409, ambigu.text
    local = await client.get(f"{uri_memoire}{cle}", headers=JETON_SESSION)
    assert local.status_code == 200 and local.json()["account_id"] == compte


@pytest.mark.asyncio
async def test_provenance_reponse_depuis_une_autre_boite_et_reprise_du_brouillon(api_locale, monkeypatch):
    client, sessions = api_locale
    operations = []

    @asynccontextmanager
    async def session_cache():
        async with sessions() as session:
            yield session

    async def repondre(_transport, requete):
        assert requete.url.host == "graph.microsoft.com"
        assert requete.headers["Authorization"] == "Bearer perso-fictif"
        assert requete.method == "POST"
        operations.append(requete.url.path)
        if requete.url.path == "/v1.0/me/messages":
            corps = json.loads(requete.content)
            assert corps["body"]["content"] == "Réponse révisée"
            assert any("modele-fictif" in entete["value"] for entete in corps["internetMessageHeaders"])
            return httpx.Response(201, json={"id": "reponse-fictive"})
        assert requete.url.path == "/v1.0/me/messages/reponse-fictive/send"
        return httpx.Response(202)

    monkeypatch.setattr(database, "get_session_context", session_cache)
    monkeypatch.setattr(memory_drafts, "get_session_context", session_cache)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    champs = provenance_ia("ollama", "modele-fictif")
    async with sessions() as session:
        connexion = await session.connection()
        await connexion.run_sync(AIGeneration.__table__.create)
        reception = await ajouter_compte(session, "pro")
        envoi = await ajouter_compte(session, "perso")
        generation = ajouter_generation(session, "email", reception, champs)
        await session.commit()

    params = {"account_id": envoi}
    demande = {"to": ["client@example.test"], "subject": "Re: Devis", "body": "Réponse révisée",
               "ai_generation_id": generation}
    for origine in ({}, {"ai_generation_source_account_id": envoi}):
        refus = await client.post(f"{RACINE}/messages", params=params, headers=JETON_SESSION, json={**demande, **origine})
        assert refus.status_code == 422 and not operations
    source = {**demande, "ai_generation_source_account_id": reception}
    envoi_direct = await client.post(f"{RACINE}/messages", params=params, headers=JETON_SESSION, json=source)
    assert envoi_direct.status_code == 200, envoi_direct.text
    brouillon = await client.post(f"{RACINE}/messages/draft", params=params, headers=JETON_SESSION, json=source)
    assert brouillon.status_code == 200, brouillon.text
    cle = cle_cache_par_compte(envoi, brouillon.json()["id"])
    local = await client.get(f"/api/memory/drafts/email/{cle}", headers=JETON_SESSION)
    assert local.status_code == 200, local.text
    rattachee = local.json()["ai_generation_id"]
    assert rattachee and rattachee != generation
    async with sessions() as session:
        assert await provenance_mail(session, rattachee, envoi) == champs
        assert await provenance_mail(session, generation, reception) == champs
    reprise = await client.post(f"{RACINE}/messages", params=params, headers=JETON_SESSION,
                               json={**demande, "ai_generation_id": rattachee})
    assert reprise.status_code == 200, reprise.text
    assert operations == ["/v1.0/me/messages", "/v1.0/me/messages/reponse-fictive/send",
                          "/v1.0/me/messages", "/v1.0/me/messages", "/v1.0/me/messages/reponse-fictive/send"]


@pytest.mark.asyncio
async def test_reponse_envoi_indeterminee_sans_nouvelle_tentative(api_locale, monkeypatch):
    client, sessions = api_locale
    gestes = []

    async def repondre(_transport, requete):
        gestes.append(requete.url.path)
        if requete.url.path == "/v1.0/me/messages":
            return httpx.Response(201, json={"id": "envoi-incertain"})
        assert requete.url.path == "/v1.0/me/messages/envoi-incertain/send"
        raise httpx.ReadTimeout("adresse distante fictive", request=requete)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    async with sessions() as session:
        compte = await ajouter_compte(session, "pro")
    reponse = await client.post(
        f"{RACINE}/messages", params={"account_id": compte}, headers=JETON_SESSION,
        json={"to": ["contact@example.test"], "subject": "Essai", "body": "Texte simulé."},
    )
    assert reponse.status_code == 502
    assert "Vérifie les éléments envoyés" in reponse.json()["message"]
    assert gestes == ["/v1.0/me/messages", "/v1.0/me/messages/envoi-incertain/send"]


@pytest.mark.asyncio
async def test_recherche_des_outils_sur_la_boite_explicitement_choisie(api_locale, graph):
    from app.services.workspace_tools import _get_email_provider, get_email_confirmation_destination

    _, sessions = api_locale
    async with sessions() as session:
        pro = await ajouter_compte(session, "pro")
        await ajouter_compte(session, "perso")
        provider, erreur = await _get_email_provider(session)
        assert provider is None and "Plusieurs comptes" in erreur
        confirmation = await get_email_confirmation_destination(session, pro)
        assert confirmation["account_id"] == pro and confirmation["provider"] == "microsoft"
        provider, erreur = await _get_email_provider(session, pro)
        assert erreur is None
        messages, _ = await provider.list_messages()
        assert [message.subject for message in messages] == ["Message pro-fictif"]
