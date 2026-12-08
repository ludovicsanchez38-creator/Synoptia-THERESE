"""0.90.2, lot connecteur (campagne Bruno du 08/12/2026, B1).

1. Derrière un proxy d'entreprise, `uvx mcp-server-odoo` ne recevait pas les
   variables de proxy ni de certificats : l'environnement du connecteur est
   une liste fermée (SEC-005, gardée). Les noms réseau passent désormais, les
   clés des services d'IA toujours pas, et aucune valeur n'est journalisée.
2. L'échec de téléchargement du connecteur était dit « THÉRÈSE n'a pas pu
   ouvrir ton Odoo. ». Il a maintenant sa phrase, sans confondre avec une
   adresse d'Odoo qui ne se résout pas.
"""

import asyncio
import json
import logging
import os
import sys

import pytest
from app.services import mcp_odoo
from app.services.mcp_service import MCPService

# Valeurs de test, sans rien de réel.
PROXY_TEMOIN = "http://proxy-temoin.invalid:3128"
CERTS_TEMOIN = "/chemin/temoin/ca-entreprise.pem"
CLE_TEMOIN = "cle-temoin-qui-ne-doit-pas-passer"

NOMS_RESEAU = [
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
]
NOMS_CLES = ["MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"]

# Le témoin écrit l'environnement qu'il a reçu, puis s'arrête sans répondre.
_TEMOIN_ENV = (
    "import json, os, sys; "
    "json.dump(dict(os.environ), open(sys.argv[1], 'w')); "
    "sys.exit(1)"
)


async def _env_recu(tmp_path, monkeypatch, env_serveur=None):
    monkeypatch.setattr("app.services.mcp_service.validate_mcp_command", lambda *a, **k: None)
    sortie = tmp_path / "env.json"
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(
        name="Témoin", command=sys.executable, args=["-c", _TEMOIN_ENV, str(sortie)], env=env_serveur or {},
    )
    try:
        await asyncio.wait_for(service.start_server(serveur.id), timeout=30)
    finally:
        await service.shutdown()
    return json.loads(sortie.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_le_proxy_et_les_certificats_passent_au_connecteur(tmp_path, monkeypatch, caplog):
    for nom in NOMS_RESEAU:
        monkeypatch.setenv(nom, CERTS_TEMOIN if "CERT" in nom or "CA_" in nom else PROXY_TEMOIN)
    for nom in NOMS_CLES:
        monkeypatch.setenv(nom, CLE_TEMOIN)
    caplog.set_level(logging.DEBUG)

    recu = await _env_recu(tmp_path, monkeypatch)

    # Sous Windows, le nom d'une variable ne distingue pas la casse : le
    # connecteur reçoit une seule écriture, que Python lui rend en majuscules.
    sans_casse = os.name == "nt"
    recus = {nom.upper() for nom in recu} if sans_casse else set(recu)
    for nom in NOMS_RESEAU:
        assert (nom.upper() if sans_casse else nom) in recus, f"{nom} n'est pas transmis au connecteur"
    assert recu["HTTPS_PROXY"] == PROXY_TEMOIN
    assert recu["SSL_CERT_FILE"] == CERTS_TEMOIN
    # SEC-005 tient : aucune clé de service d'IA ne passe.
    for nom in NOMS_CLES:
        assert nom not in recu
    assert CLE_TEMOIN not in json.dumps(recu)
    # Aucune valeur de proxy, de certificat ni de clé dans le journal.
    journal = caplog.text
    assert PROXY_TEMOIN not in journal
    assert CERTS_TEMOIN not in journal
    assert CLE_TEMOIN not in journal


@pytest.mark.asyncio
async def test_sans_proxy_rien_n_est_ajoute(tmp_path, monkeypatch):
    for nom in NOMS_RESEAU:
        monkeypatch.delenv(nom, raising=False)
    recu = await _env_recu(tmp_path, monkeypatch)
    for nom in NOMS_RESEAU:
        assert nom not in recu


@pytest.mark.asyncio
async def test_le_reglage_propre_au_connecteur_garde_la_priorite(tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", PROXY_TEMOIN)
    recu = await _env_recu(tmp_path, monkeypatch, env_serveur={"HTTPS_PROXY": "http://propre.invalid:8080"})
    assert recu["HTTPS_PROXY"] == "http://propre.invalid:8080"


# Tests Windows du 08/12/2026 (run 48094210717) : `https_proxy` et `HTTPS_PROXY`
# y sont la même variable. Le connecteur recevait les deux écritures, et le
# réglage propre au connecteur perdait sa priorité.
class _EnvironDeWindows(dict):
    """`os.environ` de Windows : les noms ne distinguent pas la casse."""

    def __init__(self, valeurs):
        super().__init__({nom.upper(): valeur for nom, valeur in valeurs.items()})

    def __contains__(self, nom):
        return super().__contains__(str(nom).upper())

    def __getitem__(self, nom):
        return super().__getitem__(str(nom).upper())


def test_sous_windows_une_seule_ecriture_par_variable():
    from app.services.mcp_service import ajouter_variables_reseau

    env: dict[str, str] = {}
    environ = _EnvironDeWindows({"HTTPS_PROXY": PROXY_TEMOIN, "NO_PROXY": "localhost"})
    ajouter_variables_reseau(env, environ, insensible=True)
    assert env == {"HTTPS_PROXY": PROXY_TEMOIN, "NO_PROXY": "localhost"}


@pytest.mark.parametrize("nom_propre", ["HTTPS_PROXY", "https_proxy", "Https_Proxy"])
def test_sous_windows_le_reglage_propre_garde_la_priorite(nom_propre):
    from app.services.mcp_service import ajouter_variables_reseau, appliquer_env_propre

    env: dict[str, str] = {}
    ajouter_variables_reseau(env, _EnvironDeWindows({"HTTPS_PROXY": PROXY_TEMOIN}), insensible=True)
    appliquer_env_propre(env, {nom_propre: "http://propre.invalid:8080"}, insensible=True)
    assert [nom for nom in env if nom.upper() == "HTTPS_PROXY"] == [nom_propre]
    assert env[nom_propre] == "http://propre.invalid:8080"
    assert PROXY_TEMOIN not in env.values()


def test_hors_windows_les_deux_ecritures_restent_distinctes():
    from app.services.mcp_service import ajouter_variables_reseau, appliquer_env_propre

    env: dict[str, str] = {}
    ajouter_variables_reseau(env, {"HTTPS_PROXY": "a", "https_proxy": "b"}, insensible=False)
    assert env == {"HTTPS_PROXY": "a", "https_proxy": "b"}
    appliquer_env_propre(env, {"HTTPS_PROXY": "c"}, insensible=False)
    assert env == {"HTTPS_PROXY": "c", "https_proxy": "b"}


# ------------------------------------------------ 2. l'échec de téléchargement

# Ce que le moteur a réellement vu (journal de la campagne Bruno, 08/12/2026,
# 14h31) : les cinq lignes que uv écrit quand pypi ne répond pas.
SORTIE_UV_PYPI = [
    "error: Request failed after 3 retries in 8.1s",
    "Caused by: error sending request for url (https://pypi.org/simple/mcp-server-odoo/)",
    "Caused by: client error (Connect)",
    "Caused by: dns error",
    "Caused by: failed to lookup address information: Temporary failure in name resolution",
]
# Le « Détail technique » de l'écran (les trois dernières lignes seulement).
DETAIL_VU = (
    "Le serveur s'est arrêté avant de répondre (initialize, code 2) : Caused by: client error (Connect) "
    "| Caused by: dns error | Caused by: failed to lookup address information: Temporary failure in name resolution"
)


@pytest.mark.parametrize(
    "trace",
    [
        DETAIL_VU,
        "\n".join(SORTIE_UV_PYPI),
        "Caused by: error sending request for url (https://files.pythonhosted.org/packages/79/e3/x.whl.metadata)",
        "npm error code ENOTFOUND\nnpm error network request to https://registry.npmjs.org/paquet failed, "
        "reason: getaddrinfo ENOTFOUND registry.npmjs.org",
        "npm ERR! code ETIMEDOUT\nnpm ERR! network request to https://registry.npmjs.org/paquet failed",
    ],
)
def test_un_telechargement_impossible_est_dit_comme_tel(trace):
    assert mcp_odoo.est_echec_de_telechargement(trace)
    assert mcp_odoo.traduire_erreur_odoo(trace, sans_module=False) == mcp_odoo.AIDE_TELECHARGEMENT
    assert mcp_odoo.traduire_erreur_odoo(trace, sans_module=True) == mcp_odoo.AIDE_TELECHARGEMENT


@pytest.mark.parametrize(
    "trace",
    [
        "Cannot connect to Odoo server (next attempt in 1s)",
        "Cannot connect to Odoo: the host name does not resolve (next attempt in 1s)",
        "Contrôle de connexion à Odoo : [Errno -2] Name or service not known",
    ],
)
def test_une_adresse_odoo_qui_ne_se_resout_pas_garde_sa_phrase(trace):
    assert not mcp_odoo.est_echec_de_telechargement(trace)
    assert mcp_odoo.traduire_erreur_odoo(trace, sans_module=True) == mcp_odoo.AIDE_ADRESSE


def test_la_phrase_de_telechargement_est_simple():
    phrase = mcp_odoo.AIDE_TELECHARGEMENT
    assert "télécharger le connecteur Odoo" in phrase
    assert "proxy" in phrase
    assert "—" not in phrase


_MORT_SANS_TELECHARGEMENT = (
    "import sys; "
    + "; ".join(f"sys.stderr.write({ligne + chr(10)!r})" for ligne in SORTIE_UV_PYPI)
    + "; sys.exit(2)"
)


@pytest.mark.asyncio
async def test_au_demarrage_l_echec_de_telechargement_a_sa_phrase(tmp_path, monkeypatch):
    """Le classement lit toute la sortie, pas seulement les trois lignes du détail."""
    monkeypatch.setattr("app.services.mcp_service.validate_mcp_command", lambda *a, **k: None)
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(
        name="Odoo", command=sys.executable, args=["-c", _MORT_SANS_TELECHARGEMENT, "mcp-server-odoo==0.9.0"],
    )
    try:
        demarre = await asyncio.wait_for(service.start_server(serveur.id), timeout=30)
        etat = service.servers[serveur.id].to_dict()
    finally:
        await service.shutdown()
    assert demarre is False
    assert etat["aide"] == mcp_odoo.AIDE_TELECHARGEMENT
    assert "dns error" in etat["error"]


@pytest.mark.asyncio
async def test_un_autre_connecteur_qui_ne_se_telecharge_pas_le_dit_aussi(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.mcp_service.validate_mcp_command", lambda *a, **k: None)
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(
        name="Temps", command=sys.executable, args=["-c", _MORT_SANS_TELECHARGEMENT, "mcp-server-time"],
    )
    try:
        await asyncio.wait_for(service.start_server(serveur.id), timeout=30)
        etat = service.servers[serveur.id].to_dict()
    finally:
        await service.shutdown()
    assert etat["aide"] == mcp_odoo.AIDE_TELECHARGEMENT_GENERIQUE
