"""D10. Le navigateur, le retour local et les échanges HTTP sans compte réel."""

import base64
import hashlib
import http.client
import json
import os
import secrets
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

# Les bancs parallèles ont chacun deux ports de boucle locale consécutifs.
PORT_DOUBLE = int(os.environ.get("THERESE_TEST_CHATGPT_PORT", "18031"))
PORT_RETOUR = PORT_DOUBLE + 1


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _get(url):
    cible = urlsplit(url)
    assert cible.hostname == "127.0.0.1" and cible.port in (PORT_DOUBLE, PORT_RETOUR)
    with closing(http.client.HTTPConnection(cible.hostname, cible.port, timeout=5)) as conn:
        conn.request("GET", cible.path + "?" + cible.query)
        reponse = conn.getresponse()
        return reponse.status, reponse.getheader("Location"), reponse.read()


class Autorisation:
    """Le journal du double ne conserve ni en-têtes ni formulaire d’échange."""

    def __init__(self):
        self.cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.acces = secrets.token_urlsafe(32)
        self.renouvellement = secrets.token_urlsafe(32)
        self.id_token = ""
        self.scenario = ""
        self.sujet = "compte-essai"
        self.inscription = "oaiapp_essai"
        self.appels = []
        self.autorisations = []
        self.validations = []
        self.corps = []
        self.modele = "gpt-6.2-sol"

    def identite(self):
        debut = _b64(json.dumps({"alg": "RS256", "kid": "essai"}).encode())
        debut_temps = int(time.time())
        valeurs = dict(iss=self.origine, sub=self.sujet, aud=self.inscription, exp=debut_temps + 300,
                       iat=debut_temps, nonce=self.autorisations[-1]["nonce"], email="essai@example.invalid")
        if self.scenario in ("nonce", "aud", "iss", "exp", "sub", "iat"):
            valeurs[self.scenario] = {"exp": 1, "iat": debut_temps + 600, "sub": ""}.get(self.scenario, "autre")
        charge = _b64(json.dumps(valeurs).encode())
        signe = f"{debut}.{charge}".encode()
        signature = self.cle.sign(signe, padding.PKCS1v15(), hashes.SHA256())
        if self.scenario == "signature":
            signature = bytes(len(signature))
        return f"{signe.decode()}.{_b64(signature)}"

    def repondre(self, h):
        chemin = urlsplit(h.path).path
        self.appels.append(chemin)

        def envoyer(objet, statut=200, **entetes):
            h.send_response(statut)
            for nom, valeur in entetes.items():
                h.send_header(nom, valeur)
            h.send_header("Content-Type", "application/json")
            h.end_headers()
            if objet is not None:
                h.wfile.write(json.dumps(objet).encode())

        if chemin == "/api/accounts/authorize":
            demande = {k: v[0] for k, v in parse_qs(urlsplit(h.path).query).items()}
            self.autorisations.append(demande)
            retour = {"state": demande["state"]}
            if self.scenario in ("access_denied", "subscription_sharing_user_not_eligible"):
                retour["error"] = self.scenario
            else:
                retour["code"] = "code-unique"
                if demande["client_id"] == "dynamic_agent_client":
                    retour["client_id"] = self.inscription
            return envoyer(None, 302, Location=demande["redirect_uri"] + "?" + urlencode(retour))
        if chemin == "/.well-known/openid-configuration":
            return envoyer(dict(issuer=self.origine, revocation_endpoint=self.origine + "/revoquer",
                                jwks_uri=self.origine + "/.well-known/jwks.json"))
        if chemin == "/.well-known/jwks.json":
            n = self.cle.public_key().public_numbers().n
            return envoyer({"keys": [dict(kid="essai", kty="RSA", alg="RS256", use="sig",
                                          e="AQAB", n=_b64(n.to_bytes(256, "big")))]})
        if chemin in ("/api/accounts/oauth/token", "/revoquer"):
            data = h.rfile.read(int(h.headers["Content-Length"]))
            form = {k: v[0] for k, v in parse_qs(data.decode()).items()}
            if chemin == "/revoquer":
                self.validations.append(form["token"] == self.renouvellement and
                                        form["client_id"] == self.inscription)
                return envoyer(None)
            demande = self.autorisations[-1]
            if form["grant_type"] == "authorization_code":
                self.validations.append(
                    "client_secret" not in form and not h.headers.get("Authorization")
                    and form["client_id"] == self.inscription and form["code"] == "code-unique"
                    and form["resource"] == demande["resource"] == "https://api.openai.com/v1"
                    and form["redirect_uri"] == demande["redirect_uri"]
                    and _b64(hashlib.sha256(form["code_verifier"].encode()).digest()) == demande["code_challenge"]
                )
                self.id_token = self.identite()
            else:
                self.validations.append(form["grant_type"] == "refresh_token" and
                                        form["refresh_token"] == self.renouvellement)
                if self.scenario == "revoque":
                    return envoyer({"error": "invalid_grant"}, 400)
                self.renouvellement = secrets.token_urlsafe(32)
                self.acces = secrets.token_urlsafe(32)
            return envoyer(dict(id_token=self.id_token, token_type="Bearer", access_token=self.acces,
                                expires_in=3600, refresh_token=self.renouvellement,
                                scope="openid" if self.scenario == "sans_accord" else demande["scope"]))
        if chemin == "/v1/models":
            self.validations.append(h.headers.get("Authorization") == "Bearer " + self.acces)
            return envoyer({"models": [dict(visibility="hide", slug="cache", display_name="Autre"),
                                       dict(visibility="list", slug=self.modele, display_name="Sol")]})
        if chemin == "/v1/responses":
            self.validations.append(h.headers.get("Authorization") == "Bearer " + self.acces)
            self.corps.append(json.loads(h.rfile.read(int(h.headers["Content-Length"]))))
            if self.scenario.startswith("subscription_"):
                return envoyer({"error": {"code": self.scenario, "message": self.acces}}, 403)
            h.send_response(200)
            h.send_header("Content-Type", "text/event-stream")
            h.end_headers()
            evenements = [{"type": "response.output_text.delta", "delta": "La lune est ronde."}]
            if self.scenario != "coupe":
                evenements.append({"type": "response.completed", "response": {
                    "status": "completed", "usage": {"input_tokens": 64, "output_tokens": 6},
                }})
            for evenement in evenements:
                h.wfile.write(("data: " + json.dumps(evenement) + "\n\n").encode())
            return
        return envoyer({}, 404)


@pytest.fixture
def autorisation(tmp_path, monkeypatch):
    from app.services import chatgpt

    double = Autorisation()

    class Serveur(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            double.repondre(self)

        do_POST = do_GET

    with ThreadingHTTPServer(("127.0.0.1", PORT_DOUBLE), Serveur) as serveur:
        double.origine = f"http://127.0.0.1:{PORT_DOUBLE}"
        monkeypatch.setattr(chatgpt, "AUTH", double.origine)
        monkeypatch.setattr(chatgpt, "API", double.origine + "/v1")
        monkeypatch.setattr(chatgpt, "PORT_RETOUR", PORT_RETOUR)
        monkeypatch.setattr(chatgpt, "coffre", lambda: tmp_path / "coffre")
        fil = threading.Thread(target=serveur.serve_forever, args=(0.02,))
        fil.start()
        try:
            yield double
        finally:
            serveur.shutdown()
            fil.join()


RACINE = "/api/config/chatgpt"


def _connexion(client, compte=None):
    debut = client.post(RACINE + "/connexion", json={"compte": compte})
    assert debut.status_code == 200
    infos = debut.json()
    statut, adresse, _ = _get(infos["url"])
    assert statut == 302
    assert _get(adresse)[0] == 200
    return client.get(RACINE + "/connexion/" + infos["id"]).json()


def test_service_par_defaut_inchange_avant_activation(client, tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    etat = client.get(RACINE)
    assert etat.status_code == 200
    assert etat.json()["comptes"] == []


def test_connexion_locale_pkce_chiffrement_et_retour(client, autorisation, tmp_path, caplog):
    reponse = _connexion(client)
    assert reponse["etat"] == "connecte"
    assert reponse["modeles"] == [{"id": autorisation.modele, "nom": "Sol"}]
    compte = reponse["compte"]
    premier = autorisation.autorisations[0]
    assert premier["redirect_uri"] == f"http://127.0.0.1:{PORT_RETOUR}/auth/callback"
    assert premier["code_challenge_method"] == "S256"
    assert premier["client_id"] == "dynamic_agent_client" and premier["agent_name_hint"] == "THÉRÈSE"
    assert premier["ext_agent_host_id"].startswith("urn:uuid:")
    assert "chatgpt.tokens.use.direct" in premier["scope"]
    assert autorisation.validations == [True, True]
    traces = caplog.text + json.dumps(reponse) + client.get(RACINE).text + (tmp_path / "coffre").read_text(encoding="utf-8")
    assert not any(val in traces for val in (autorisation.id_token, autorisation.acces, autorisation.renouvellement))
    assert _connexion(client, compte)["compte"] == compte
    suivant = autorisation.autorisations[1]
    assert suivant["client_id"] == autorisation.inscription and "agent_name_hint" not in suivant
    assert suivant["ext_agent_host_id"] == premier["ext_agent_host_id"]
    assert all(premier[k] != suivant[k] for k in ("nonce", "state", "code_challenge"))
    assert client.post(RACINE + "/deconnexion", json={"compte": compte}).json()["revoque"]
    assert autorisation.appels[-1] == "/revoquer" and all(autorisation.validations)


@pytest.mark.parametrize("motif", ["signature", "nonce", "aud", "iss", "exp", "iat", "sub"])
def test_identite_non_verifiee_aucun_modele(client, autorisation, motif):
    autorisation.scenario = motif
    assert _connexion(client)["etat"] == "erreur"
    assert client.get(RACINE).json()["comptes"] == []
    assert "/v1/models" not in autorisation.appels


@pytest.mark.parametrize(("motif", "etat", "message"), [
    ("access_denied", "annule", "annulée"),
    ("subscription_sharing_user_not_eligible", "refuse", "espace de travail"),
    ("sans_accord", "inactif", "désactivé"),
])
def test_sans_permission_aucun_envoi(client, autorisation, motif, etat, message):
    autorisation.scenario = motif
    resultat = _connexion(client)
    assert resultat["etat"] == etat and message in resultat["message"]
    assert "/v1/models" not in autorisation.appels
    if motif != "sans_accord":
        assert "/api/accounts/oauth/token" not in autorisation.appels


def test_etat_etranger_puis_annulation_sans_echange(client, autorisation):
    debut = client.post(RACINE + "/connexion", json={}).json()
    route = RACINE + "/connexion/" + debut["id"]
    _, adresse, _ = _get(debut["url"])
    assert _get(adresse.replace("state=", "state=autre"))[0] == 400
    assert _get(adresse + "&state=autre")[0] == 400
    assert client.get(route).json()["etat"] == "attente"
    assert client.delete(route).json()["etat"] == "annule"
    assert autorisation.appels == ["/api/accounts/authorize"]


def test_reconnexion_interdit_tout_changement_de_compte(client, autorisation):
    compte = _connexion(client)["compte"]
    autorisation.sujet = "autre-personne"
    assert _connexion(client, compte)["etat"] == "erreur"
    assert autorisation.appels.count("/v1/models") == 1
    assert client.get(RACINE).json()["comptes"][0]["id"] == compte


def test_session_renouvelee_puis_revoquee(client, autorisation):
    import asyncio

    from app.services import chatgpt

    compte = _connexion(client)["compte"]
    for scenario in ("rotation", "revoque"):
        donnees = chatgpt._lire()
        donnees["comptes"][compte]["expiration"] = 0
        chatgpt._ecrire(donnees)
        autorisation.scenario = scenario
        if scenario == "rotation":
            valable = asyncio.run(chatgpt.acces(compte, autorisation.modele)) == autorisation.acces
            assert valable
        else:
            with pytest.raises(chatgpt.ErreurChatGPT, match="Reconnecte"):
                asyncio.run(chatgpt.acces(compte, autorisation.modele))
    assert all(autorisation.validations) and len(autorisation.validations) == 4
    assert not client.get(RACINE).json()["comptes"][0]["connecte"]



@pytest.fixture
def choix(client, autorisation, monkeypatch):
    from app.services import llm, token_tracker

    monkeypatch.setattr(llm, "_llm_service", None)
    monkeypatch.setattr(token_tracker.TokenTracker, "_instance", None)
    monkeypatch.setattr(token_tracker.TokenTracker, "_charger_depuis_le_disque", lambda self: True)
    monkeypatch.setattr(token_tracker.TokenTracker, "_sauver_sur_le_disque", lambda self: None)
    monkeypatch.setattr(token_tracker, "_token_tracker", token_tracker.TokenTracker())
    return dict(provider="chatgpt", model=autorisation.modele, compte_chatgpt=_connexion(client)["compte"])


def _activer(client, choix):
    from app.services.consentements import TEXT_VERSION, enregistrer_accord

    reponse = client.post("/api/config/llm", json=choix)
    assert reponse.status_code == 200
    config = reponse.json()
    assert config["available"] and config["available_models"] == [choix["model"]]
    assert config["consent_provider"] == "chatgpt-" + choix["compte_chatgpt"]
    enregistrer_accord("llm", config["consent_provider"], True, TEXT_VERSION, [])
    return config


def _envoyer(client, flux):
    reponse = client.post("/api/chat/send", json={
        "message": "Quelle est la forme de la lune ?", "include_memory": False, "stream": flux,
    })
    assert reponse.status_code == 200
    if flux:
        return [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: {")]
    return [reponse.json()]


@pytest.mark.parametrize("flux", [True, False])
def test_conversation_responses_puis_deconnexion(client, autorisation, choix, flux, caplog):
    from app.models.database import get_sync_connection
    from app.services import llm

    config = _activer(client, choix)
    llm._llm_service = None
    assert client.get("/api/config/llm").json() == config
    assert llm.get_llm_service().config.api_key is None
    messages = _envoyer(client, flux)
    assert len(autorisation.corps) == 1
    demande, = autorisation.corps
    assert demande["model"] == autorisation.modele and demande["store"] is False and demande["stream"] is True
    assert set(demande) == {"model", "input", "instructions", "store", "stream"}
    assert demande["input"][-1]["role"] == "user" and "lune" in str(demande["input"])
    assert "La lune est ronde." in str(messages)
    assert all(autorisation.validations)
    if flux:
        assert messages[-1]["usage"] == {
            "input_tokens": 64, "output_tokens": 6, "provider": "chatgpt", "model": autorisation.modele,
        }
    with get_sync_connection() as connexion:
        tables = connexion.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").scalars().all()
        contenu = " ".join(str(tuple(ligne)) for table in tables
                           for ligne in connexion.exec_driver_sql('SELECT * FROM "' + table.replace('"', '""') + '"'))
    traces = contenu + caplog.text + str(messages) + str(demande) + str(config)
    assert not any(val in traces for val in (autorisation.id_token, autorisation.acces, autorisation.renouvellement))
    client.post(RACINE + "/deconnexion", json={"compte": choix["compte_chatgpt"]})
    assert not client.get("/api/config/llm").json()["available"]
    assert "Reconnecte" in str(_envoyer(client, flux))
    assert len(autorisation.corps) == 1


@pytest.mark.parametrize(("motif", "message"), [
    ("subscription_sharing_user_not_eligible", "espace de travail"),
    ("subscription_sharing_usage_limit_exceeded", "limite"),
    ("subscription_sharing_unsupported_capability", "indisponibles"),
    ("coupe", "interrompue"),
])
def test_erreur_sans_bascule_ni_reprise(client, choix, autorisation, caplog, motif, message):
    _activer(client, choix)
    autorisation.scenario = motif
    evenements = _envoyer(client, True)
    fuite = autorisation.acces in str(evenements) + caplog.text
    assert not fuite
    assert message in str(evenements) and len(autorisation.corps) == 1


def test_destinataire_explicite_et_modele_du_compte(client, choix, autorisation):
    from app.services.consentements import TEXT_VERSION, enregistrer_accord

    for modification in ({"base_url": "https://example.invalid"}, {"model": "cache"}, {"compte_chatgpt": "inconnu"}):
        assert client.post("/api/config/llm", json=choix | modification).status_code == 400
    assert client.post("/api/config/llm", json=choix).status_code == 200
    for destinataire in ("openai", "chatgpt", "chatgpt-autre", "board"):
        enregistrer_accord("llm", destinataire, True, TEXT_VERSION, [])
    _envoyer(client, False)
    assert not autorisation.corps


def test_aucune_execution_de_competence_par_abonnement(client, choix, autorisation):
    _activer(client, choix)
    reponse = client.post("/api/chat/send", json={
        "message": "Quels sont les mois de printemps ?", "include_memory": False,
        "stream": True, "skill_id": "competence-essai-inexistante",
    })
    assert reponse.status_code == 200 and not autorisation.corps
    assert "conversation" in reponse.text


def test_abonnement_reserve_au_chat_meme_avec_accord_board(client, choix, autorisation):
    import asyncio

    from app.services.consentements import TEXT_VERSION, enregistrer_accord
    from app.services.context import ContextWindow
    from app.services.error_handler import ErreurPourEcran
    from app.services.llm import get_llm_service
    from app.services.providers.base import Message

    _activer(client, choix)
    enregistrer_accord("llm", "board", True, TEXT_VERSION, [])
    service = get_llm_service()

    async def appel(contexte):
        return [ev async for ev in service.stream_response_with_tools(contexte, None)]

    for board in (False, True):
        contexte = ContextWindow(messages=[Message(role="user", content="Question de fond", contient_documents=False)])
        contexte.accord_board = board
        contexte.conversation_chatgpt = board
        with pytest.raises(ErreurPourEcran, match="réservé"):
            asyncio.run(appel(contexte))
    assert not autorisation.corps


@pytest.mark.parametrize("modele", ["gpt-4o", "gpt-6.2-sol", "modele-sans-prix"])
def test_forfait_compte_les_jetons_sans_tarif_api(modele, monkeypatch, caplog):
    import logging

    from app.services.token_tracker import TokenTracker

    monkeypatch.setattr(TokenTracker, "_instance", None)
    monkeypatch.setattr(TokenTracker, "_charger_depuis_le_disque", lambda self: True)
    compteur = TokenTracker()
    monkeypatch.setattr(compteur, "_sauver_sur_le_disque", lambda: None)
    monkeypatch.setattr(compteur, "_charger_limites_si_besoin", lambda: None)
    compteur._limites_chargees = True
    compteur._reset_daily_if_needed()
    compteur._reset_monthly_if_needed()
    compteur._limits.daily_budget_usd = compteur._limits.monthly_budget_eur = 5
    compteur._today_cost = compteur._month_cost = 5
    entree, sortie = compteur._today_input, compteur._today_output
    with caplog.at_level(logging.INFO):
        usage = compteur.record_usage(conversation_id="conversation", model=modele, provider="chatgpt",
                                      input_tokens=50, output_tokens=10)
    assert usage.cost_eur is None and usage.tarif_connu is None
    assert (compteur._today_input, compteur._today_output) == (entree + 50, sortie + 10)
    assert compteur._today_cost == compteur._month_cost == 5
    assert "Forfait ChatGPT" in caplog.text
    assert not compteur.check_limits(50, model=modele)["allowed"]
    verdict = compteur.check_limits(50, model=modele, provider="chatgpt")
    assert verdict["allowed"] and not verdict["warnings"]
    compteur._limits.daily_input_limit = 10
    assert not compteur.check_limits(50, model=modele, provider="chatgpt")["allowed"]


def test_desactivation_du_forfait_garde_la_deconnexion(client, autorisation):
    autorisation.scenario = "sans_accord"
    reponse = _connexion(client)
    assert reponse["etat"] == "inactif"
    fiche, = client.get(RACINE).json()["comptes"]
    assert fiche["connecte"] and not fiche["autorise"] and fiche["modeles"] == []
    assert client.post(RACINE + "/deconnexion", json={"compte": fiche["id"]}).json()["revoque"]
    assert autorisation.appels[-1] == "/revoquer"
    assert not client.get(RACINE).json()["comptes"][0]["connecte"]


def test_reconnexion_revoquee_pendant_le_choix(client, autorisation):
    compte = _connexion(client)["compte"]
    debut = client.post(RACINE + "/connexion", json={"compte": compte}).json()
    _, adresse, _ = _get(debut["url"])
    assert client.post(RACINE + "/deconnexion", json={"compte": compte}).json()["revoque"]
    try:
        statut = _get(adresse)[0]
    except ConnectionError:
        statut = 400
    assert statut == 400
    assert client.get(RACINE + "/connexion/" + debut["id"]).json()["etat"] == "annule"
    assert not client.get(RACINE).json()["comptes"][0]["connecte"]


@pytest.mark.parametrize("incident", ["coupe", "revoque"])
def test_retour_a_la_cle_apres_interruption(client, autorisation, choix, monkeypatch, incident):
    from app.services import chatgpt, llm
    from app.services.consentements import TEXT_VERSION, enregistrer_accord
    from app.services.providers.base import StreamEvent
    from app.services.providers.openai import OpenAIProvider

    _activer(client, choix)
    fil = _envoyer(client, False)[0]["conversation_id"]
    chemin = "/api/chat/conversations/" + fil + "/messages"
    avant = client.get(chemin).json()
    assert [m["role"] for m in avant] == ["user", "assistant"]
    appels_cle = []

    async def reponse_par_cle(self, system_prompt, messages, tools=None):
        appels_cle.append(messages)
        yield StreamEvent(type="text", content="Suite par clé.")
        yield StreamEvent(type="done", stop_reason="stop", input_tokens=65, output_tokens=4)

    monkeypatch.setattr(OpenAIProvider, "stream", reponse_par_cle)
    monkeypatch.setattr(llm, "_cle_depuis_environnement", lambda nom: "fictive" if nom == "openai" else None)
    if incident == "revoque":
        coffre = chatgpt._lire()
        coffre["comptes"][choix["compte_chatgpt"]]["expiration"] = 0
        chatgpt._ecrire(coffre)
    autorisation.scenario = incident
    texte = "Et si je regarde au télescope ?"
    reponse = client.post("/api/chat/send", json={
        "message": texte, "stream": True, "conversation_id": fil, "include_memory": False,
    })
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: {")]
    erreur = next(e["content"] for e in evenements if e["type"] == "error")
    assert ("interrompue" if incident == "coupe" else "Reconnecte") in erreur
    assert not appels_cle and len(autorisation.corps) == (2 if incident == "coupe" else 1)
    assert client.get("/api/config/llm").json()["provider"] == "chatgpt"
    apres = client.get(chemin).json()
    assert apres[:2] == avant and len(apres) == 4 and apres[2]["content"] == texte
    if incident == "coupe":
        assert "La lune est ronde." in apres[3]["content"]
    else:
        assert erreur in apres[3]["content"]

    choix_cle = client.post("/api/config/llm", json={"provider": "openai", "model": "gpt-6-sol"})
    assert choix_cle.status_code == 200 and choix_cle.json()["provider"] == "openai"
    assert not appels_cle
    enregistrer_accord("llm", "openai", True, TEXT_VERSION, [])
    suite = client.post("/api/chat/send", json={
        "message": "Poursuis avec une précision.", "stream": False,
        "conversation_id": fil, "include_memory": False,
    }).json()
    assert suite["conversation_id"] == fil and "Suite par clé." in suite["content"]
    assert len(appels_cle) == 1 and texte in str(appels_cle[0])
    assert len(autorisation.corps) == (2 if incident == "coupe" else 1)
    relu = client.get(chemin).json()
    assert relu[:4] == apres and len(relu) == 6 and relu[-1]["provider"] == "openai"
    assert erreur in relu[3]["content"]



def test_coupure_du_forfait_sans_flux_ecran(client, autorisation, choix):
    _activer(client, choix)
    autorisation.scenario = "coupe"
    resultat = _envoyer(client, False)[0]
    assert "interrompue" in resultat["content"]
    assert "La lune est ronde." in resultat["content"]
    messages = client.get("/api/chat/conversations/" + resultat["conversation_id"] + "/messages").json()
    assert messages[-1]["content"] == resultat["content"]
    assert len(autorisation.corps) == 1
