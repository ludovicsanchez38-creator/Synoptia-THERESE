"""Contrat de connexion Microsoft pour les comptes professionnels et personnels."""

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from app.config import settings
from app.main import app
from app.models.database import get_session
from app.models.entities import EmailAccount, EmailMessage
from app.services.encryption import decrypt_value, encrypt_value
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import select

BASE = "/api/email/microsoft"
CLIENT_ID = "3a8dea93-645a-47cd-a3f0-4a28f620bd42"
TENANT_ID = "19253739-f98e-42d7-82dc-c5c9d37dce3a"
REDIRECT = "http://127.0.0.1:17293/api/email/microsoft/callback"
JETON_SESSION = {"X-Therese-Token": "session-synthetique"}
AUTORITE = "https://login.microsoftonline.com/common/oauth2/v2.0"
AUTORITE_ORGANISATION = AUTORITE.replace("/common/", f"/{TENANT_ID}/")
GRAPH = "https://graph.microsoft.com/v1.0/me"
DECOUVERTE = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0/.well-known/openid-configuration"


@pytest_asyncio.fixture(name="api_locale")
async def api_locale(monkeypatch):
    moteur = create_async_engine("sqlite+aiosqlite://")
    async with moteur.begin() as connexion:
        await connexion.run_sync(EmailAccount.__table__.create)
        await connexion.run_sync(EmailMessage.__table__.create)
    sessions = async_sessionmaker(moteur, expire_on_commit=False)

    async def session_api():
        async with sessions() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_api)
    monkeypatch.setattr(app.state, "session_token", JETON_SESSION["X-Therese-Token"], raising=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client, sessions
    await moteur.dispose()


@pytest.fixture
def microsoft(monkeypatch):
    profil = {"id": "pro-fictif", "mail": "commercial@entreprise.example"}
    appels = []
    resultats = {}

    async def repondre(_transport, requete):
        url = str(requete.url.copy_with(query=None))
        if url == DECOUVERTE:
            assert requete.method == "GET"
            code, corps = resultats.get("decouverte", (200, {}))
            return httpx.Response(code, json=corps)
        if url in {f"{AUTORITE}/token", f"{AUTORITE_ORGANISATION}/token"}:
            formulaire = parse_qs((await requete.aread()).decode())
            appels.append(formulaire)
            grant = formulaire["grant_type"][0]
            resultat = resultats.get((url, grant)) or resultats.get(grant)
            if resultat:
                code, corps = resultat
                return httpx.Response(code, json=corps)
            if grant == "refresh_token":
                return httpx.Response(200, json={
                    "access_token": "acces-renouvele", "refresh_token": "renouvellement-tourne",
                    "expires_in": 3600, "scope": "User.Read",
                })
            return httpx.Response(200, json={
                "access_token": "acces-initial", "refresh_token": "renouvellement-initial",
                "expires_in": 3600, "scope": "User.Read Mail.ReadWrite Mail.Send",
            })
        assert url == GRAPH, f"Appel sortant inattendu : {requete.method} {url}"
        assert requete.headers["Authorization"] in ("Bearer acces-initial", "Bearer acces-renouvele")
        assert requete.url.params["$select"] == "id,mail,userPrincipalName"
        return httpx.Response(200, json=profil)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    return profil, appels, resultats


async def ouvrir(client):
    reponse = await client.post(f"{BASE}/connect", json={"client_id": CLIENT_ID}, headers=JETON_SESSION)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


async def suivre(client, etat):
    return await client.post(f"{BASE}/flow-status", json={"state": etat}, headers=JETON_SESSION)


@pytest.mark.asyncio
async def test_application_reservee_a_une_organisation(api_locale, microsoft):
    client, sessions = api_locale
    _, appels, resultats = microsoft
    resultats[(f"{AUTORITE}/token", "authorization_code")] = (400, {
        "error": "invalid_request",
        "error_description": "AADSTS50194: This application only supports a specific tenant.",
    })
    resultats[(f"{AUTORITE}/token", "refresh_token")] = resultats[(f"{AUTORITE}/token", "authorization_code")]
    jetons = {
        "access_token": "acces-initial", "refresh_token": "renouvellement-initial",
        "expires_in": 3600, "scope": "User.Read Mail.ReadWrite Mail.Send Calendars.ReadWrite",
    }
    resultats[(f"{AUTORITE_ORGANISATION}/token", "authorization_code")] = (200, jetons)
    resultats[(f"{AUTORITE_ORGANISATION}/token", "refresh_token")] = (200, {
        **jetons, "access_token": "acces-renouvele",
    })

    reponse = await client.post(
        f"{BASE}/connect", json={"client_id": CLIENT_ID, "tenant_id": TENANT_ID.upper()},
        headers=JETON_SESSION,
    )
    assert reponse.status_code == 200
    flux = reponse.json()
    retour = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "code-synthetique"})
    assert retour.status_code == 200, retour.text
    assert flux["auth_url"].partition("?")[0] == f"{AUTORITE_ORGANISATION}/authorize"
    assert (await suivre(client, flux["state"])).json()["status"] == "connected"

    async with sessions() as session:
        compte = (await session.execute(select(EmailAccount))).scalar_one()
        compte_id = compte.id
        compte.token_expiry = (datetime.now(UTC) - timedelta(seconds=1)).replace(tzinfo=None)
        await session.commit()

    verification = await client.post(f"{BASE}/accounts/{compte_id}/check", headers=JETON_SESSION)
    assert verification.status_code == 200, verification.text
    reconnexion = await client.post(f"{BASE}/accounts/{compte_id}/reconnect", headers=JETON_SESSION)
    assert reconnexion.status_code == 200
    assert reconnexion.json()["auth_url"].partition("?")[0] == f"{AUTORITE_ORGANISATION}/authorize"
    assert [formulaire["grant_type"][0] for formulaire in appels] == ["authorization_code", "refresh_token"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profil",
    [
        {"id": "pro-fictif", "mail": "commercial@entreprise.example"},
        {"id": "perso-fictif", "mail": None, "userPrincipalName": "perso@outlook.com"},
    ],
    ids=["outlook-pro", "outlook-com-perso"],
)
async def test_connexion_pkce_stockage_chiffre_et_retour_unique(api_locale, microsoft, profil):
    client, sessions = api_locale
    profil_graph, appels, _ = microsoft
    profil_graph.clear()
    profil_graph.update(profil)
    email = profil.get("mail") or profil["userPrincipalName"]

    flux = await ouvrir(client)
    assert flux["redirect_uri"] == REDIRECT
    url = urlsplit(flux["auth_url"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{AUTORITE}/authorize"
    query = parse_qs(url.query)
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [REDIRECT]
    assert query["state"] == [flux["state"]]
    assert query["response_type"] == ["code"]
    assert query["response_mode"] == ["form_post"]
    assert query["code_challenge_method"] == ["S256"]
    assert set(query["scope"][0].split()) == {
        "User.Read", "offline_access", "Mail.ReadWrite", "Mail.Send", "Calendars.ReadWrite",
    }
    assert (await suivre(client, flux["state"])).json() == {"status": "pending"}
    assert (await client.post(f"{BASE}/flow-status", json={"state": flux["state"]})).status_code == 401

    retour = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "code-synthetique"})
    assert retour.status_code == 200, retour.text
    assert "Connexion Microsoft réussie" in retour.text
    assert retour.headers["cache-control"] == "no-store"
    assert "code-synthetique" not in retour.text
    formulaire, = appels
    assert "client_secret" not in formulaire
    assert formulaire["redirect_uri"] == [REDIRECT]
    verifier = formulaire["code_verifier"][0]
    condensat = hashlib.sha256(verifier.encode()).digest()
    assert query["code_challenge"] == [base64.urlsafe_b64encode(condensat).decode().rstrip("=")]

    assert (await suivre(client, flux["state"])).json() == {"status": "connected", "email": email}
    doublon = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "autre-code"})
    assert doublon.status_code == 400
    assert len(appels) == 1

    async with sessions() as session:
        compte = (await session.execute(select(EmailAccount))).scalar_one()
        assert compte.provider == "microsoft"
        assert compte.email == email
        for champ, clair in {
            "access_token": "acces-initial",
            "refresh_token": "renouvellement-initial",
            "client_id": CLIENT_ID,
        }.items():
            chiffre = getattr(compte, champ)
            assert chiffre != clair
            assert decrypt_value(chiffre) == clair
        assert compte.client_secret is None

    existants = await client.get(f"{BASE}/accounts", headers=JETON_SESSION)
    assert existants.json() == [{"id": compte.id, "email": email}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "description, fragment, statut_http",
    [
        ("AADSTS65004: texte distant", "consentement", 400),
        ("AADSTS53003: texte distant", "administrateur", 403),
    ],
    ids=["consentement-refuse", "politique-entreprise"],
)
async def test_refus_remonte_au_bon_parcours(api_locale, microsoft, description, fragment, statut_http):
    client, _ = api_locale
    premier = await ouvrir(client)
    second = await ouvrir(client)
    retour = await client.post(f"{BASE}/callback", data={
        "state": premier["state"], "error": "access_denied", "error_description": description,
    })
    assert retour.status_code == statut_http
    assert "texte distant" not in retour.text
    statut = (await suivre(client, premier["state"])).json()
    assert statut["status"] == "failed"
    assert fragment in statut["message"]
    assert (await suivre(client, second["state"])).json() == {"status": "pending"}
    assert microsoft[1] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "raison", "action"), [
    (50194, "réservée à une seule organisation", "Renseigne l’identifiant d’organisation"),
    (65004, "consentement Microsoft a été refusé", "Relance la connexion"),
    (90002, "Microsoft ne trouve pas cette organisation", "Vérifie l’identifiant d’organisation"),
])
async def test_diagnostic_microsoft_sans_donnees_de_connexion(api_locale, microsoft, caplog, code, raison, action):
    client, _ = api_locale
    flux = await ouvrir(client)
    donnees_privees = ("jeton-diagnostic-fictif", "secret-diagnostic-fictif", REDIRECT)
    retour = await client.post(f"{BASE}/callback", data={
        "state": flux["state"],
        "code": donnees_privees[0],
        "error": "access_denied",
        "error_description": f"AADSTS{code}: Motif technique. " + " ".join(donnees_privees),
    })
    statut = await suivre(client, flux["state"])
    assert statut.json()["status"] == "failed"
    for sortie in (retour.text, statut.json()["message"]):
        assert f"AADSTS{code}" in sortie
        assert raison in sortie
        assert action in sortie
    for valeur in (*donnees_privees, flux["state"]):
        assert all(valeur not in sortie for sortie in (retour.text, statut.text, caplog.text))
    assert microsoft[1] == []


@pytest.mark.asyncio
async def test_diagnostic_microsoft_apres_refus_d_echange(api_locale, microsoft, caplog):
    client, _ = api_locale
    _, _, resultats = microsoft
    resultats["authorization_code"] = (400, {
        "error": "invalid_request",
        "error_codes": [50194],
        "error_description": f"Raison distante, client_secret=faux-secret-echange redirect_uri={REDIRECT}",
    })
    flux = await ouvrir(client)
    retour = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "faux-code-echange"})
    assert retour.status_code == 400
    statut = await suivre(client, flux["state"])
    assert "AADSTS50194" in statut.json()["message"]
    for sortie in (retour.text, statut.text, caplog.text):
        assert all(valeur not in sortie for valeur in (REDIRECT, "faux-secret-echange", "faux-code-echange"))


@pytest.mark.asyncio
async def test_retour_microsoft_invalide_garde_les_donnees_privees_en_mode_debug(api_locale, monkeypatch, caplog):
    client, _ = api_locale
    monkeypatch.setattr(settings, "debug", True)
    retour = await client.post(f"{BASE}/callback", data={
        "state": "x" * 129,
        "code": "code-invalide-fictif",
        "error_description": f"secret-invalide-fictif {REDIRECT}" + " " * 8192,
    })
    assert retour.status_code == 422
    for sortie in (retour.text, caplog.text):
        assert all(valeur not in sortie for valeur in (REDIRECT, "code-invalide-fictif", "secret-invalide-fictif"))


@pytest.mark.asyncio
async def test_organisation_introuvable_avant_ouverture_du_navigateur(api_locale, microsoft):
    client, _ = api_locale
    microsoft[2]["decouverte"] = (400, {"error": "invalid_tenant", "error_codes": [90002]})
    reponse = await client.post(
        f"{BASE}/connect", json={"client_id": CLIENT_ID, "tenant_id": TENANT_ID}, headers=JETON_SESSION,
    )
    assert reponse.status_code == 400
    assert "AADSTS90002" in reponse.json()["message"]
    assert "auth_url" not in reponse.json()
    assert microsoft[1] == []


@pytest.mark.asyncio
async def test_etat_inconnu_ne_declenche_aucun_echange(api_locale, microsoft):
    client, _ = api_locale
    etat = "inconnu-" + "x" * 35
    retour = await client.post(f"{BASE}/callback", data={"state": etat, "code": "inconnu"})
    assert retour.status_code == 400
    assert (await suivre(client, etat)).status_code == 404
    assert microsoft[1] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("issue", ["rotation", "expiration", "panne"])
async def test_renouvellement_microsoft(api_locale, microsoft, issue):
    client, sessions = api_locale
    _, appels, resultats = microsoft
    if issue == "expiration":
        resultats["refresh_token"] = (400, {"error": "invalid_grant", "error_description": "texte distant"})
    if issue == "panne":
        resultats["refresh_token"] = (503, {"error": "temporarily_unavailable", "error_description": "texte distant"})
    async with sessions() as session:
        compte = EmailAccount(
            email="perso@outlook.com", provider="microsoft",
            access_token=encrypt_value("acces-ancien"),
            refresh_token=encrypt_value("renouvellement-initial"),
            client_id=encrypt_value(CLIENT_ID),
            token_expiry=(datetime.now(UTC) - timedelta(seconds=1)).replace(tzinfo=None),
        )
        session.add(compte)
        await session.commit()
        await session.refresh(compte)
        compte_id = compte.id

    reponse = await client.post(f"{BASE}/accounts/{compte_id}/check", headers=JETON_SESSION)
    assert "texte distant" not in reponse.text
    assert reponse.status_code == {"rotation": 200, "expiration": 401, "panne": 503}[issue], reponse.text
    if issue == "expiration":
        assert "Reconnecte" in reponse.json()["message"]
    if issue == "panne":
        assert "Réessaie" in reponse.json()["message"]
    formulaire, = appels
    assert formulaire["refresh_token"] == ["renouvellement-initial"]
    assert "client_secret" not in formulaire

    async with sessions() as session:
        compte = await session.get(EmailAccount, compte_id)
        assert compte is not None
        attendus = ("acces-renouvele", "renouvellement-tourne") if issue == "rotation" else (
            "acces-ancien", "renouvellement-initial",
        )
        assert (decrypt_value(compte.access_token), decrypt_value(compte.refresh_token)) == attendus


@pytest.mark.asyncio
async def test_seul_le_post_de_retour_echappe_au_jeton_local(api_locale):
    client, _ = api_locale
    for chemin, methode in (
        ("/connect", "POST"),
        ("/callback", "GET"),
        ("/callback/inconnu", "POST"),
        ("/accounts", "GET"),
    ):
        reponse = await client.request(methode, BASE + chemin)
        assert reponse.status_code == 401, chemin


@pytest.mark.asyncio
async def test_collision_protege_le_compte_imap_existant(api_locale, microsoft):
    client, sessions = api_locale
    async with sessions() as session:
        session.add(EmailAccount(
            id="imap-existant", email="Commercial@Entreprise.Example", provider="imap",
            imap_password=encrypt_value("mot-de-passe-synthetique"),
        ))
        await session.commit()

    flux = await ouvrir(client)
    retour = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "code-synthetique"})
    assert retour.status_code == 409, retour.text
    assert "déjà enregistrée" in (await suivre(client, flux["state"])).json()["message"]
    async with sessions() as session:
        compte = (await session.execute(select(EmailAccount))).scalar_one()
        assert compte.id == "imap-existant"
        assert compte.provider == "imap"
        assert compte.access_token is None
        assert decrypt_value(compte.imap_password) == "mot-de-passe-synthetique"


@pytest.mark.asyncio
async def test_reconnexion_ne_change_pas_d_identite(api_locale, microsoft):
    client, sessions = api_locale
    profil, appels, _ = microsoft
    flux = await ouvrir(client)
    retour = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "premier-code"})
    assert retour.status_code == 200, retour.text
    async with sessions() as session:
        compte = (await session.execute(select(EmailAccount))).scalar_one()
        compte_id, jeton_initial = compte.id, compte.access_token

    reponse = await client.post(f"{BASE}/accounts/{compte_id}/reconnect", headers=JETON_SESSION)
    assert reponse.status_code == 200, reponse.text
    reconnexion = reponse.json()
    assert reconnexion["redirect_uri"] == REDIRECT
    assert parse_qs(urlsplit(reconnexion["auth_url"]).query)["redirect_uri"] == [REDIRECT]
    etat = reconnexion["state"]
    profil.update({"id": "perso-fictif", "mail": "perso@outlook.com"})
    retour = await client.post(f"{BASE}/callback", data={"state": etat, "code": "second-code"})
    assert retour.status_code == 409
    assert "même compte" in (await suivre(client, etat)).json()["message"]
    _, formulaire_reconnexion = appels
    assert formulaire_reconnexion["redirect_uri"] == [REDIRECT]

    async with sessions() as session:
        compte = (await session.execute(select(EmailAccount))).scalar_one()
        assert compte.id == compte_id
        assert compte.access_token == jeton_initial


@pytest.mark.asyncio
async def test_consentement_partiel_ne_cree_pas_de_boite_inutilisable(api_locale, microsoft):
    client, sessions = api_locale
    _, appels, resultats = microsoft
    resultats["authorization_code"] = (200, {
        "access_token": "acces-initial", "refresh_token": "renouvellement-initial",
        "expires_in": 3600, "scope": "User.Read https://graph.microsoft.com/Mail.ReadWrite",
    })
    flux = await ouvrir(client)
    retour = await client.post(f"{BASE}/callback", data={"state": flux["state"], "code": "code-synthetique"})
    assert retour.status_code == 403
    assert "autorisations du courrier" in retour.text
    assert len(appels) == 1
    async with sessions() as session:
        assert (await session.execute(select(EmailAccount))).first() is None
