"""Connexion locale officielle à ChatGPT. Aucun jeton dans le navigateur ou la configuration IA."""

import asyncio
import base64
import contextlib
import json
import os
import secrets
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from app.config import settings
from app.services.encryption import decrypt_value, encrypt_value
from app.services.oauth import generate_code_challenge, generate_code_verifier
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .error_handler import ErreurPourEcran

AUTH = "https://auth.openai.com"
API = "https://api.openai.com/v1"
RESSOURCE = "https://api.openai.com/v1"
PORT_RETOUR = 0  # Le système attribue un port libre sur la boucle locale.
DYNAMIQUE = "dynamic_agent_client"
DIRECT = "chatgpt.tokens.use.direct"
PERMISSIONS = f"openid profile email offline_access resource.invoke {DIRECT}"
RECONNECTER = "Reconnecte-toi à ChatGPT dans Paramètres, Service d’IA, puis réessaie."
INACTIF = "Tu es connecté à ChatGPT. L’usage du forfait reste désactivé."
ANNULE = "Connexion annulée. Ton choix de service reste inchangé."
IDENTITE = "L’identité du compte ChatGPT n’a pas pu être vérifiée. Recommence la connexion."
TEMPORAIRE = "OpenAI ne peut pas vérifier l’accès pour le moment. Réessaie plus tard."
REFUS = "OpenAI ne permet pas d’utiliser le forfait avec ce compte ou cet espace de travail. Vérifie le compte choisi."
LIMITE = "La limite de THÉRÈSE ou de ton forfait est atteinte. Vérifie ton utilisation dans ChatGPT."
OUTILS = ("Ce service est réservé à la conversation. La création d’images, la recherche de fichiers, "
          "l’exécution de code, le pilotage de l’ordinateur et les connecteurs hébergés sont indisponibles.")
_VERROU = asyncio.Lock()


class ErreurChatGPT(ErreurPourEcran):
    """Seuls des messages locaux peuvent quitter le client HTTP."""


def erreur(code: str, statut: int = 0) -> ErreurChatGPT:
    messages = {
        "access_denied": ANNULE,
        "subscription_sharing_user_not_eligible": REFUS,
        "subscription_sharing_usage_limit_exceeded": LIMITE,
        "subscription_sharing_usage_unavailable": TEMPORAIRE,
        "subscription_sharing_unsupported_capability": OUTILS,
        "invalid_grant": RECONNECTER,
    }
    if code in messages:
        return ErreurChatGPT(messages[code])
    if statut == 401:
        return ErreurChatGPT(RECONNECTER)
    if statut == 403:
        return ErreurChatGPT("OpenAI a refusé la demande. Vérifie les autorisations du compte ChatGPT.")
    if statut == 429:
        return ErreurChatGPT("Trop de demandes à ChatGPT. Attends avant de réessayer.")
    return ErreurChatGPT(TEMPORAIRE)


def coffre() -> Path:
    # Hors des préférences, des exports et de la sauvegarde restaurable sur un autre poste.
    if settings.data_dir is None:
        raise ErreurChatGPT("Le coffre ChatGPT est indisponible.")
    return Path(settings.data_dir) / ".chatgpt"


def _lire() -> dict[str, Any]:
    chemin = coffre()
    if not chemin.exists():
        return {"hote": uuid.uuid4().urn, "comptes": {}}
    try:
        return dict(json.loads(decrypt_value(chemin.read_text(encoding="ascii"))))
    except Exception:
        raise ErreurChatGPT("Le coffre ChatGPT est illisible. Vérifie le trousseau du poste.") from None


def _ecrire(donnees: dict[str, Any]) -> None:
    try:
        chiffre = encrypt_value(json.dumps(donnees))
        chemin = coffre()
        chemin.parent.mkdir(parents=True, exist_ok=True)
        provisoire = chemin.with_name(f".chatgpt-{uuid.uuid4().hex}")
        with os.fdopen(os.open(provisoire, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as flux:
            flux.write(chiffre)
            flux.flush()
            os.fsync(flux.fileno())
        os.replace(provisoire, chemin)
    except Exception:
        raise ErreurChatGPT("Échec de l’enregistrement de la connexion ChatGPT dans le coffre.") from None


def comptes() -> list[dict[str, Any]]:
    return [
        {"id": identifiant, "nom": fiche["nom"], "connecte": bool(fiche.get("id_token")),
         "autorise": bool(fiche.get("access_token")) and DIRECT in fiche.get("permissions", []), "modeles": fiche.get("modeles", [])}
        for identifiant, fiche in _lire()["comptes"].items()
    ]


def _decoder(valeur: str) -> bytes:
    return base64.b64decode(valeur + "=" * (-len(valeur) % 4), altchars=b"-_", validate=True)


async def _identite(http: httpx.AsyncClient, jeton: str, client_id: str, nonce: str) -> dict[str, Any]:
    """Contrôle RS256 du jeton d’identité avec la clé publiée par l’émetteur, jamais une URL du jeton."""
    try:
        entete, charge, signature = jeton.split(".")
        meta = json.loads(_decoder(entete))
        if meta["alg"] != "RS256" or not meta["kid"] or meta.get("crit"):
            raise ValueError
        cles = (await http.get(AUTH + "/.well-known/jwks.json")).raise_for_status().json()["keys"]
        cle, = (c for c in cles if c["kid"] == meta["kid"] and c["kty"] == "RSA"
                and c.get("use", "sig") == "sig" and c.get("alg", "RS256") == "RS256")
        publique = rsa.RSAPublicNumbers(
            int.from_bytes(_decoder(cle["e"]), "big"), int.from_bytes(_decoder(cle["n"]), "big"),
        ).public_key()
        publique.verify(_decoder(signature), f"{entete}.{charge}".encode("ascii"),
                        padding.PKCS1v15(), hashes.SHA256())
        contenu = json.loads(_decoder(charge))
        maintenant = time.time()
        if not (
            contenu["iss"] == AUTH and contenu["aud"] in (client_id, [client_id])
            and contenu.get("azp", client_id) == client_id
            and isinstance(contenu["sub"], str) and contenu["sub"].strip()
            and secrets.compare_digest(contenu["nonce"], nonce)
            and 0 < contenu["iat"] <= maintenant + 5
            and contenu.get("nbf", 0) <= maintenant + 5 and contenu["exp"] > maintenant
        ):
            raise ValueError
        return dict(contenu)
    except Exception:
        raise ErreurChatGPT(IDENTITE) from None


def code_erreur(reponse: httpx.Response) -> str:
    try:
        motif = reponse.json().get("error")
        return str(motif.get("code")) if isinstance(motif, dict) else str(motif)
    except (ValueError, AttributeError):
        return ""


def _session(reponse: dict[str, Any], precedent: dict[str, Any]) -> dict[str, Any]:
    if str(reponse.get("token_type")).lower() != "bearer" or not reponse.get("access_token"):
        raise ErreurChatGPT(RECONNECTER)
    return {
        "access_token": reponse["access_token"],
        "id_token": reponse.get("id_token", precedent.get("id_token")),
        "refresh_token": reponse.get("refresh_token"),
        "expiration": time.time() + int(reponse["expires_in"]),
        "permissions": (str(reponse["scope"]).split() if "scope" in reponse else precedent.get("permissions", [])),
    }


def _deconnecter(fiche: dict[str, Any]) -> None:
    for nom in ("access_token", "id_token", "refresh_token", "permissions", "expiration", "modeles"):
        fiche.pop(nom, None)


async def deconnexion(compte: str) -> bool:
    """Révoquer la session renouvelable, garder seulement l’inscription pour le retour."""
    async with _VERROU:
        donnees = _lire()
        fiche = donnees["comptes"].get(compte)
        if not fiche:
            raise ErreurChatGPT(RECONNECTER)
        # Une page déjà ouverte ne doit pas réactiver le compte après la déconnexion.
        for tentative in _tentatives.values():
            if tentative.compte == compte:
                tentative.fermer()
        revoque = not fiche.get("refresh_token")
        if not revoque:
            async with httpx.AsyncClient(timeout=5, trust_env=False) as http:
                for delai in (0, 0.5):
                    await asyncio.sleep(delai)
                    try:
                        doc = (await http.get(AUTH + "/.well-known/openid-configuration")).json()
                        url = doc["revocation_endpoint"]
                        if doc["issuer"] != AUTH or not url.startswith(AUTH + "/"):
                            break
                        resultat = await http.post(url, data={
                            "client_id": fiche["client_id"], "token": fiche["refresh_token"],
                            "token_type_hint": "refresh_token",
                        })
                        revoque = resultat.status_code == 200
                        if resultat.status_code < 500:
                            break
                    except (httpx.HTTPError, KeyError, ValueError, TypeError):
                        continue
        _deconnecter(fiche)
        _ecrire(donnees)
        return revoque


async def acces(compte: str, modele: str) -> str:
    """Ne pas conserver le jeton dans le service de modèle partagé entre les appels."""
    async with _VERROU:
        donnees = _lire()
        fiche = donnees["comptes"].get(compte)
        if not fiche or not fiche.get("access_token"):
            raise ErreurChatGPT(RECONNECTER)
        if DIRECT not in fiche["permissions"]:
            raise ErreurChatGPT(INACTIF)
        if modele not in {m["id"] for m in fiche["modeles"]}:
            raise ErreurChatGPT("Choisis un modèle disponible pour ce compte ChatGPT.")
        if fiche["expiration"] < time.time() + 60:
            if not fiche.get("refresh_token"):
                raise ErreurChatGPT(RECONNECTER)
            try:
                async with httpx.AsyncClient(timeout=15, trust_env=False) as http:
                    reponse = await http.post(AUTH + "/api/accounts/oauth/token", data={
                        "grant_type": "refresh_token", "client_id": fiche["client_id"],
                        "resource": RESSOURCE, "refresh_token": fiche["refresh_token"],
                    })
                if reponse.status_code != 200:
                    code = code_erreur(reponse)
                    if code in {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                                "refresh_token_invalidated", "refresh_token_reused"}:
                        _deconnecter(fiche)
                        _ecrire(donnees)
                        raise ErreurChatGPT(RECONNECTER)
                    raise erreur(code, reponse.status_code)
                fiche.update(_session(reponse.json(), fiche))
                _ecrire(donnees)
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                raise ErreurChatGPT(TEMPORAIRE) from None
        if DIRECT not in fiche["permissions"]:
            raise ErreurChatGPT(INACTIF)
        return str(fiche["access_token"])


@dataclass
class Tentative:
    compte: str | None
    client_id: str
    etat: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    nonce: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    verifier: str = field(default_factory=generate_code_verifier)
    retour: str = ""
    serveur: asyncio.Server | None = None
    resultat: dict[str, Any] = field(default_factory=lambda: {"etat": "attente"})
    recue: bool = False
    annulee: bool = False

    def fermer(self) -> None:
        if self.serveur:
            self.serveur.close()
        if self.resultat["etat"] == "attente":
            self.annulee = True
            self.resultat = {"etat": "annule", "message": ANNULE}

    async def recevoir(self, lecteur: asyncio.StreamReader, sortie: asyncio.StreamWriter) -> None:
        """Une page locale fixe. Ne jamais journaliser la ligne HTTP ni renvoyer le code."""
        statut = "400 Bad Request"
        try:
            entetes = await asyncio.wait_for(lecteur.readuntil(b"\r\n\r\n"), timeout=5)
            methode, cible, _ = entetes.split(b"\r\n", 1)[0].decode("ascii").split(" ")
            url = urlsplit(cible)
            params = parse_qs(url.query, keep_blank_values=True, max_num_fields=20)
            if (methode == "GET" and url.path == "/auth/callback" and not self.recue
                    and not self.annulee and all(len(v) == 1 for v in params.values())
                    and secrets.compare_digest(params.get("state", [""])[0], self.etat)):
                self.recue = True
                if self.serveur:
                    self.serveur.close()
                statut = "200 OK"
                try:
                    resultat = await self.echanger({k: v[0] for k, v in params.items()})
                except ErreurChatGPT as exc:
                    resultat = {"etat": "refuse" if str(exc) == REFUS else "erreur", "message": str(exc)}
                except Exception:
                    resultat = {"etat": "erreur", "message": TEMPORAIRE}
                if not self.annulee:
                    self.resultat = resultat
        except (TimeoutError, ValueError, TypeError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            page = ("Tu peux revenir dans THÉRÈSE pour voir le résultat de la connexion."
                    if statut == "200 OK" else "Retour de connexion invalide.")
            sortie.write((
                f"HTTP/1.1 {statut}\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n"
                f"Referrer-Policy: no-referrer\r\nConnection: close\r\n\r\n{page}"
            ).encode())
            sortie.close()
            with contextlib.suppress(OSError):
                await sortie.wait_closed()

    async def echanger(self, retour: dict[str, str]) -> dict[str, Any]:
        if "error" in retour:
            if retour["error"] == "access_denied":
                return {"etat": "annule", "message": ANNULE}
            raise erreur(retour["error"])
        identifiant = retour.get("client_id", self.client_id)
        if (not identifiant or identifiant == DYNAMIQUE or not retour.get("code")
                or (self.compte and identifiant != self.client_id)):
            raise ErreurChatGPT(IDENTITE)

        async with httpx.AsyncClient(timeout=15, trust_env=False) as http:
            reponse = await http.post(AUTH + "/api/accounts/oauth/token", data={
                "grant_type": "authorization_code", "code": retour["code"], "code_verifier": self.verifier,
                "client_id": identifiant, "redirect_uri": self.retour, "resource": RESSOURCE,
            })
            if reponse.status_code != 200:
                raise erreur(code_erreur(reponse), reponse.status_code)
            jetons = reponse.json()
            identite = await _identite(http, jetons["id_token"], identifiant, self.nonce)
            async with _VERROU:
                donnees = _lire()
                liste = donnees["comptes"]
                compte = self.compte or uuid.uuid4().hex
                fiche = liste.get(compte)
                if self.compte:
                    if not fiche or fiche["sub"] != identite["sub"] or fiche["client_id"] != identifiant:
                        raise ErreurChatGPT(IDENTITE)
                elif any(c["client_id"] == identifiant for c in liste.values()):
                    raise ErreurChatGPT("Ce compte est déjà enregistré. Sélectionne-le pour le reconnecter.")
                else:
                    fiche = {"nom": f"Compte {len(liste) + 1} · {identite.get('email') or 'ChatGPT'}",
                             "client_id": identifiant, "sub": identite["sub"]}
                if self.annulee:
                    raise ErreurChatGPT(ANNULE)
                droits = jetons.get("scope", "").split()
                modeles: list[dict[str, str]] = []
                if DIRECT in droits:
                    session = _session(jetons, {})
                    catalogue = await http.get(API + "/models", headers={
                        "Authorization": "Bearer " + session["access_token"],
                    })
                    if catalogue.status_code != 200:
                        raise erreur(code_erreur(catalogue), catalogue.status_code)
                    modeles = [{"id": m["slug"], "nom": m["display_name"]}
                               for m in catalogue.json()["models"] if m.get("visibility") == "list"]
                    if not modeles:
                        raise ErreurChatGPT("OpenAI ne propose aucun modèle pour ce compte ChatGPT.")
                    fiche.update(session, modeles=modeles)
                else:
                    _deconnecter(fiche)
                    fiche.update(id_token=jetons["id_token"], permissions=droits, refresh_token=jetons.get("refresh_token"))
                if self.annulee:
                    raise ErreurChatGPT(ANNULE)
                liste[compte] = fiche
                _ecrire(donnees)
                return {"etat": "connecte" if modeles else "inactif", "compte": compte, "modeles": modeles,
                        "message": "Connexion ChatGPT prête." if modeles else INACTIF}


_tentatives: dict[str, Tentative] = {}


async def demarrer(compte: str | None) -> dict[str, str]:
    async with _VERROU:
        donnees = _lire()
        inscription = donnees["comptes"].get(compte)
        if compte is not None and not inscription:
            raise ErreurChatGPT(RECONNECTER)
        if not compte:
            _ecrire(donnees)
        for precedente in _tentatives.values():
            precedente.fermer()
        _tentatives.clear()
        tentative = Tentative(compte, inscription["client_id"] if inscription else DYNAMIQUE)
        tentative.serveur = await asyncio.start_server(tentative.recevoir, "127.0.0.1", PORT_RETOUR, limit=16384)
        port = tentative.serveur.sockets[0].getsockname()[1]
        tentative.retour = f"http://127.0.0.1:{port}/auth/callback"
        identifiant = secrets.token_urlsafe(24)
        _tentatives[identifiant] = tentative
        asyncio.get_running_loop().call_later(180, tentative.fermer)
        params = dict(
            client_id=tentative.client_id, ext_agent_host_id=donnees["hote"], response_type="code",
            redirect_uri=tentative.retour, scope=PERMISSIONS, resource=RESSOURCE, state=tentative.etat,
            nonce=tentative.nonce, code_challenge_method="S256", code_challenge=generate_code_challenge(tentative.verifier),
        )
        if not inscription:
            params["agent_name_hint"] = "THÉRÈSE"
        elif DIRECT not in inscription.get("permissions", []):
            params["prompt"] = "consent"
        return {"id": identifiant, "url": AUTH + "/api/accounts/authorize?" + urlencode(params)}


def resultat(identifiant: str, annuler: bool = False) -> dict[str, Any]:
    tentative = _tentatives.get(identifiant)
    if not tentative:
        return {"etat": "annule", "message": ANNULE}
    if annuler:
        tentative.fermer()
    if tentative.resultat["etat"] != "attente":
        _tentatives.pop(identifiant, None)
    return tentative.resultat


def modeles_disponibles(compte: str | None) -> list[str]:
    for fiche in comptes():
        if fiche["id"] == compte and fiche["connecte"] and fiche["autorise"]:
            return [modele["id"] for modele in fiche["modeles"]]
    return []
