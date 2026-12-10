"""Moteur THÉRÈSE isolé et réponses Microsoft réservées au parcours clavier."""

import base64
import hashlib
import os
import sys
from html import escape
from pathlib import Path
from tempfile import gettempdir
from urllib.parse import parse_qs

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

PORT = int(sys.argv[1])
if not 1024 <= PORT <= 65535 or PORT == 17293:
    raise SystemExit("Port interdit pour le moteur jetable.")
DONNEES = Path(gettempdir()) / f"therese-e2e-{PORT}"
DONNEES.mkdir()
os.environ["THERESE_DATA_DIR"] = str(DONNEES)
sys.path.insert(0, str(Path.cwd() / "src/backend"))

from app.main import app as therese  # noqa: E402
from app.services import microsoft_auth  # noqa: E402

ORGANISATION = "19253739-f98e-42d7-82dc-c5c9d37dce3a"
APPLICATION_COMMUNE = "38a72d92-ea63-4c62-9e83-0422ea1d5932"
RETOUR = f"http://127.0.0.1:{PORT}{microsoft_auth.MICROSOFT_CALLBACK_PATH}"
MICROSOFT = FastAPI()
microsoft_auth.MICROSOFT_REDIRECT_URI = RETOUR
autorisations: dict[str, str] = {}


def _formulaire(etat: str, libelle: str, **champs: str) -> str:
    donnees = "".join(
        f'<input type="hidden" name="{nom}" value="{escape(valeur)}">'
        for nom, valeur in {"state": etat, **champs}.items()
    )
    return f'<form method="post" action="{RETOUR}">{donnees}<button>{libelle}</button></form>'


@MICROSOFT.get("/{organisation}/oauth2/v2.0/authorize")
async def autoriser(
    organisation: str, client_id: str, state: str, code_challenge: str, code_challenge_method: str,
    redirect_uri: str, response_mode: str,
) -> HTMLResponse:
    assert redirect_uri == RETOUR and response_mode == "form_post" and code_challenge_method == "S256"
    if organisation == ORGANISATION or (organisation == "common" and client_id == APPLICATION_COMMUNE):
        autorisations[state] = code_challenge
        contenu = _formulaire(state, "Accepter", code=state) + _formulaire(
            state, "Refuser", error="access_denied",
            error_description=f"AADSTS65004: User declined to consent. redirect_uri={RETOUR}",
        )
    else:
        contenu = "<p>AADSTS50194</p>" + _formulaire(
            state, "Revenir dans THÉRÈSE", error="invalid_request",
            error_description=f"AADSTS50194: This app only supports its own organization. redirect_uri={RETOUR}",
        )
    return HTMLResponse(
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'></head><body>"
        f"<h1>Autorisation Microsoft de test</h1>{contenu}</body></html>"
    )


@MICROSOFT.get("/{organisation}/v2.0/.well-known/openid-configuration")
async def decouvrir(organisation: str) -> JSONResponse:
    if organisation != ORGANISATION:
        return JSONResponse({
            "error": "invalid_tenant", "error_codes": [90002],
            "error_description": "AADSTS90002: Tenant not found.",
        }, status_code=400)
    return JSONResponse({"issuer": f"https://login.microsoftonline.com/{ORGANISATION}/v2.0"})


@MICROSOFT.post("/{organisation}/oauth2/v2.0/token")
async def echanger(organisation: str, requete: Request) -> dict[str, str | int]:
    formulaire = parse_qs((await requete.body()).decode())
    etat, = formulaire["code"]
    verificateur, = formulaire["code_verifier"]
    empreinte = base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode()).digest()).decode().rstrip("=")
    assert organisation == ORGANISATION or formulaire["client_id"] == [APPLICATION_COMMUNE]
    assert formulaire["redirect_uri"] == [RETOUR]
    assert autorisations.pop(etat) == empreinte
    return {
        "access_token": "acces-microsoft-fictif",
        "refresh_token": "renouvellement-microsoft-fictif",
        "expires_in": 3600,
        "scope": formulaire["scope"][0],
    }


@MICROSOFT.get("/v1.0/me")
async def lire_profil() -> dict[str, str]:
    return {"id": "microsoft-fictif", "mail": "camille@entreprise.example"}


@MICROSOFT.get("/v1.0/me/calendars")
async def agendas() -> dict:
    return {"value": [{"id": "agenda-fictif", "name": "Agenda de Camille", "isDefaultCalendar": True}]}


@MICROSOFT.get("/v1.0/me/mailFolders/{dossier}")
async def dossier_mail(dossier: str) -> dict[str, str]:
    return {"id": dossier, "displayName": dossier}


@MICROSOFT.get("/v1.0/me/mailFolders")
@MICROSOFT.get("/v1.0/me/calendars/{calendrier}/calendarView")
async def liste_vide() -> dict[str, list]:
    return {"value": []}


@MICROSOFT.get("/v1.0/me/messages")
@MICROSOFT.get("/v1.0/me/mailFolders/{dossier}/messages")
async def courriels(dossier: str = "inbox") -> dict[str, list]:
    if dossier != "inbox":
        return {"value": []}
    return {"value": [{
        "id": "message-fictif",
        "conversationId": "fil-fictif",
        "subject": "Courriel de bienvenue Microsoft",
        "receivedDateTime": "2026-12-10T09:00:00Z",
        "from": {"emailAddress": {"address": "accueil@entreprise.example", "name": "Accueil"}},
    }]}


async def joindre_le_double(_transport: httpx.AsyncHTTPTransport, requete: httpx.Request) -> httpx.Response:
    if requete.url.host not in ("login.microsoftonline.com", "graph.microsoft.com"):
        return httpx.Response(503)
    if requete.url.host == "graph.microsoft.com" and requete.headers.get("Authorization") != "Bearer acces-microsoft-fictif":
        return httpx.Response(401)
    async with httpx.ASGITransport(app=MICROSOFT) as transport:
        return await transport.handle_async_request(requete)


httpx.AsyncHTTPTransport.handle_async_request = joindre_le_double
app = FastAPI(lifespan=lambda _: therese.router.lifespan_context(therese))
app.mount("/double-microsoft", MICROSOFT)
app.mount("/", therese)
uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
