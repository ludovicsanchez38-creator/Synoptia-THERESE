"""0.92, choix 3 de Ludo du 16/12 : télécharger un CSV ou un JSON depuis une adresse publique.

Constat du 14/12 (point 6) : aucun outil ne savait récupérer une série de
cours en CSV ; THÉRÈSE a fini par demander à l'utilisateur de la télécharger
lui-même. Décision : « un nouvel outil couvert par l'accord de la tâche,
adresses publiques seulement et taille bornée ».

Un essai par refus. Aucun ne sort de la machine : `httpx.MockTransport` joue
le site, un faux réseau sous httpcore joue la connexion TCP, et les noms se
résolvent par une table écrite ici. Les données sont inventées (action
fictive EXMP, série fabriquée).
"""

from __future__ import annotations

import asyncio
import gzip
import ipaddress
import json
import time

import httpcore
import httpx
import pytest
from app.services import telechargement_web as tw

PUBLIQUE = "93.184.216.34"
SITE = "donnees.exemple"
URL = f"https://{SITE}/cours.csv"


def table_de_noms(table: dict[str, list[str]]):
    appels: list[str] = []

    async def resoudre(hote: str, port: int) -> list[str]:
        appels.append(hote)
        if hote not in table:
            raise tw.TelechargementRefuse(f"le nom {hote} ne se résout pas")
        return table[hote]

    resoudre.appels = appels  # type: ignore[attr-defined]
    return resoudre


def site(handler):
    recues: list[httpx.Request] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        recues.append(requete)
        return handler(requete)

    transport = httpx.MockTransport(repondre)
    transport.recues = recues  # type: ignore[attr-defined]
    return transport


CSV = "Date,Cloture\n2026-09-14,101.5\n2026-09-15,102.25\n"


async def flux(octets: bytes, taille: int = 16_384):
    """Corps servi en flux : un `content=bytes` serait lu d'avance par httpx."""
    for debut in range(0, len(octets), taille):
        yield octets[debut:debut + taille]


@pytest.fixture(autouse=True)
def _isoler(monkeypatch):
    from app.services import web_search

    monkeypatch.setattr(web_search, "_autorisation_recherche_cache", True)
    tw.vider_les_depots()
    yield
    tw.vider_les_depots()


# ---------------------------------------------------------------------------
# Adresses : seul le public passe, jugé sur l'adresse elle-même
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("adresse", [
    "127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.1", "0.0.0.0", "255.255.255.255",
    "169.254.169.254", "100.100.100.200", "100.64.0.1", "224.0.0.1", "198.18.0.1", "192.0.2.1",
    "::1", "::", "fe80::1", "fc00::1", "fd00:ec2::254",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1", "2002:7f00:1::1", "64:ff9b::a00:1",
    "2001:0:4136:e378:8000:63bf:3fff:fdd2",
])
def test_adresse_non_publique_refusee(adresse):
    assert tw.adresse_publique(ipaddress.ip_address(adresse)) is False


@pytest.mark.parametrize("adresse", [PUBLIQUE, "1.1.1.1", "2606:4700:4700::1111", "64:ff9b::5db8:d822"])
def test_adresse_publique_acceptee(adresse):
    assert tw.adresse_publique(ipaddress.ip_address(adresse)) is True


@pytest.mark.parametrize("hote", [
    "localhost", "LOCALHOST.", "api.localhost", "nas.local", "metadata.google.internal",
    "box.home.arpa", "2130706433", "0x7f000001", "0177.0.0.1", "127.1", "[::1]", "169.254.169.254",
])
async def test_nom_local_ou_numerique_refuse_sans_resolution(hote):
    resoudre = table_de_noms({})
    with pytest.raises(tw.TelechargementRefuse):
        await tw.adresses_publiques(hote, 443, resoudre)
    assert resoudre.appels == []


async def test_un_nom_qui_mene_aussi_au_prive_est_refuse():
    resoudre = table_de_noms({SITE: [PUBLIQUE, "10.0.0.7"]})
    with pytest.raises(tw.TelechargementRefuse, match="10.0.0.7"):
        await tw.adresses_publiques(SITE, 443, resoudre)


@pytest.mark.parametrize("url", [
    "ftp://donnees.exemple/cours.csv", "file:///etc/passwd", "gopher://donnees.exemple/",
    "https://lecteur:secret@donnees.exemple/cours.csv", "https://donnees.exemple:22/cours.csv",
    "http://donnees.exemple:6379/", "https://donnees.exemple/" + "a" * 3000,
])
async def test_adresse_refusee_avant_toute_requete(url):
    transport = site(lambda r: httpx.Response(200, text=CSV))
    with pytest.raises(tw.TelechargementRefuse):
        await tw.telecharger(url, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert transport.recues == []


# ---------------------------------------------------------------------------
# Requête : rien de THÉRÈSE ne part
# ---------------------------------------------------------------------------

async def test_succes_et_en_tetes_envoyes_sans_secret():
    transport = site(lambda r: httpx.Response(200, headers={"content-type": "text/csv"}, content=flux(CSV.encode())))
    fichier = await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert fichier.octets.decode() == CSV
    (requete,) = transport.recues
    noms = {nom.lower() for nom in requete.headers}
    assert noms == {"host", "user-agent", "accept", "accept-encoding"}
    assert requete.headers["user-agent"] == "THERESE-telechargement/1.0"


async def test_cookie_recu_en_redirection_jamais_renvoye():
    def handler(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/depart":
            return httpx.Response(302, headers={"location": "/cours.csv", "set-cookie": "session=abc; Path=/"})
        return httpx.Response(200, headers={"content-type": "text/csv"}, content=flux(CSV.encode()))

    transport = site(handler)
    await tw.telecharger(f"https://{SITE}/depart", transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert len(transport.recues) == 2
    assert all("cookie" not in {n.lower() for n in r.headers} for r in transport.recues)


# ---------------------------------------------------------------------------
# Redirections : chaque saut est un nouvel examen
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cible", [
    "http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data/",
    "http://[::ffff:127.0.0.1]/", "http://localhost:17293/api/auth/token",
    "https://interne.exemple/cours.csv", "file:///etc/passwd",
])
async def test_redirection_vers_une_cible_interdite_refusee(cible):
    transport = site(lambda r: httpx.Response(302, headers={"location": cible}))
    resoudre = table_de_noms({SITE: [PUBLIQUE], "interne.exemple": ["192.168.1.20"]})
    with pytest.raises(tw.TelechargementRefuse):
        await tw.telecharger(URL, transport=transport, resolveur=resoudre)
    assert [str(r.url) for r in transport.recues] == [URL]


async def test_redirection_https_vers_http_refusee():
    transport = site(lambda r: httpx.Response(301, headers={"location": f"http://{SITE}/cours.csv"}))
    with pytest.raises(tw.TelechargementRefuse, match="non chiffrée"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert len(transport.recues) == 1


async def test_trop_de_redirections_refusees():
    transport = site(lambda r: httpx.Response(302, headers={"location": r.url.path + "x"}))
    with pytest.raises(tw.TelechargementRefuse, match="plus de 5 fois"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert len(transport.recues) == 6


async def test_code_d_erreur_du_site_refuse():
    transport = site(lambda r: httpx.Response(404, text="introuvable"))
    with pytest.raises(tw.TelechargementRefuse, match="404"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))


# ---------------------------------------------------------------------------
# Taille et durée : coupées pendant la lecture
# ---------------------------------------------------------------------------

async def test_taille_annoncee_trop_grande_refusee_sans_lire_le_corps():
    lus: list[int] = []

    async def corps():
        lus.append(1)
        yield b"x"

    transport = site(lambda r: httpx.Response(
        200, headers={"content-type": "text/csv", "content-length": "999999999"}, content=corps(),
    ))
    with pytest.raises(tw.TelechargementRefuse, match="annonce"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert lus == []


async def test_taille_sans_en_tete_coupee_pendant_la_lecture():
    morceaux: list[int] = []

    async def sans_fin():
        while True:
            morceaux.append(1)
            yield b"1,2\n" * 4096  # 16 384 octets

    transport = site(lambda r: httpx.Response(200, headers={"content-type": "text/csv"}, content=sans_fin()))
    limites = tw.Limites(octets=100_000)
    with pytest.raises(tw.TelechargementRefuse, match="dépasse la limite"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}), limites=limites)
    assert len(morceaux) <= 100_000 // 16_384 + 1


async def test_bombe_de_decompression_coupee():
    bombe = gzip.compress(b"0" * 20_000_000)
    assert len(bombe) < 100_000
    transport = site(lambda r: httpx.Response(
        200, headers={"content-type": "text/csv", "content-encoding": "gzip"}, content=flux(bombe),
    ))
    limites = tw.Limites(octets=1_000_000)
    with pytest.raises(tw.TelechargementRefuse, match="dépasse la limite"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}), limites=limites)


async def test_gzip_raisonnable_accepte():
    transport = site(lambda r: httpx.Response(
        200, headers={"content-type": "text/csv", "content-encoding": "gzip"}, content=flux(gzip.compress(CSV.encode())),
    ))
    fichier = await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))
    assert fichier.octets.decode() == CSV


async def test_site_qui_goutte_a_goutte_coupe_a_la_duree_totale():
    morceaux: list[int] = []

    async def goutte_a_goutte():
        while True:
            morceaux.append(1)
            await asyncio.sleep(0.05)
            yield b"1,2\n"

    transport = site(lambda r: httpx.Response(200, headers={"content-type": "text/csv"}, content=goutte_a_goutte()))
    debut = time.monotonic()
    with pytest.raises(tw.TelechargementRefuse, match="dépassé"):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}),
                             limites=tw.Limites(duree=0.3))
    assert time.monotonic() - debut < 2
    assert len(morceaux) < 20


# ---------------------------------------------------------------------------
# Types : données texte ou JSON, jamais un programme ni une page
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("entetes", "corps", "motif"), [
    ({"content-type": "text/html; charset=utf-8"}, b"<html><body>Cours</body></html>", "page web"),
    ({"content-type": "application/x-msdownload"}, b"MZ\x90\x00", "n'est pas un CSV"),
    ({"content-type": "application/javascript"}, b"alert(1)", "n'est pas un CSV"),
    ({"content-type": "text/csv", "content-disposition": 'attachment; filename="cours.exe"'}, b"a,b\n1,2\n", "programme"),
    ({"content-type": "text/csv", "content-encoding": "br"}, b"a,b\n", "encodage"),
])
async def test_type_refuse_avant_lecture(entetes, corps, motif):
    transport = site(lambda r: httpx.Response(200, headers=entetes, content=corps))
    with pytest.raises(tw.TelechargementRefuse, match=motif):
        await tw.telecharger(URL, transport=transport, resolveur=table_de_noms({SITE: [PUBLIQUE]}))


@pytest.mark.parametrize("corps", [b"MZ\x90\x00\x03\x00", b"\x7fELF\x02\x01", b"PK\x03\x04archive", b"a,b\n1,\x002\n"])
def test_contenu_binaire_refuse_meme_sans_type(corps):
    fichier = tw.Telechargement(URL, URL, "application/octet-stream", corps)
    with pytest.raises(tw.TelechargementRefuse, match="binaire"):
        tw.lire_tableau(fichier)


def test_page_html_sans_type_refusee():
    fichier = tw.Telechargement(URL, URL, "", b"<!DOCTYPE html><html><body>x</body></html>")
    with pytest.raises(tw.TelechargementRefuse, match="page web"):
        tw.lire_tableau(fichier)


# ---------------------------------------------------------------------------
# Lecture CSV et JSON
# ---------------------------------------------------------------------------

def test_csv_point_virgule_avec_bom():
    corps = "﻿Date;Clôture\n14/09/2026;101,5\n15/09/2026;102,25\n".encode()
    tableau = tw.lire_tableau(tw.Telechargement(URL, URL, "text/csv", corps))
    assert tableau.colonnes == ["Date", "Clôture"]
    assert tableau.lignes == [["14/09/2026", "101,5"], ["15/09/2026", "102,25"]]


def test_json_enregistrements_imbriques_sous_une_cle():
    corps = json.dumps({"symbole": "EXMP", "series": [
        {"date": "2026-09-14", "cloture": 101.5}, {"date": "2026-09-15", "cloture": 102.25, "note": None},
    ]}).encode()
    tableau = tw.lire_tableau(tw.Telechargement(URL, URL, "application/json", corps))
    assert tableau.colonnes == ["date", "cloture", "note"]
    assert tableau.lignes == [["2026-09-14", "101.5", ""], ["2026-09-15", "102.25", ""]]
    assert tableau.genre == "json"


def test_json_trop_imbrique_refuse():
    corps = b"[" * 200_000 + b"]" * 200_000
    with pytest.raises(tw.TelechargementRefuse):
        tw.lire_tableau(tw.Telechargement(URL, URL, "application/json", corps))


def test_json_sans_tableau_refuse():
    with pytest.raises(tw.TelechargementRefuse, match="tableau"):
        tw.lire_tableau(tw.Telechargement(URL, URL, "application/json", b'"seulement un texte"'))


def test_trop_de_lignes_refuse_sans_tronquer():
    corps = ("a,b\n" + "1,2\n" * 30).encode()
    with pytest.raises(tw.TelechargementRefuse, match="30 lignes"):
        tw.lire_tableau(tw.Telechargement(URL, URL, "text/csv", corps), tw.Limites(lignes=20))


# ---------------------------------------------------------------------------
# Connexion : l'adresse jugée est celle où l'on se connecte (rebinding)
# ---------------------------------------------------------------------------

class FluxFactice(httpcore.AsyncNetworkStream):
    def __init__(self, reponse: bytes, journal: dict):
        self._reste = reponse
        self.journal = journal

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        morceau, self._reste = self._reste[:max_bytes], self._reste[max_bytes:]
        return morceau

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.journal.setdefault("ecrit", b"")
        self.journal["ecrit"] += buffer

    async def aclose(self) -> None:
        return None

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self.journal["sni"] = server_hostname
        return self

    def get_extra_info(self, info: str):
        return None


class ReseauFactice(httpcore.AsyncNetworkBackend):
    """Joue le TCP en mémoire : aucune connexion réelle n'est ouverte."""

    def __init__(self):
        self.journal: dict = {"connexions": []}

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.journal["connexions"].append((host, port))
        reponse = (
            b"HTTP/1.1 200 OK\r\nContent-Type: text/csv\r\nContent-Length: "
            + str(len(CSV)).encode() + b"\r\nConnection: close\r\n\r\n" + CSV.encode()
        )
        return FluxFactice(reponse, self.journal)

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise AssertionError("jamais appelé")

    async def sleep(self, seconds):
        await asyncio.sleep(seconds)


async def test_connexion_a_l_adresse_jugee_avec_le_nom_pour_le_tls():
    reseau = ReseauFactice()
    resoudre = table_de_noms({SITE: [PUBLIQUE]})
    fichier = await tw.telecharger(URL, transport=tw.TransportPublic(resoudre, interne=reseau), resolveur=resoudre)
    assert fichier.octets.decode() == CSV
    assert reseau.journal["connexions"] == [(PUBLIQUE, 443)]
    assert reseau.journal["sni"] == SITE
    ecrit = reseau.journal["ecrit"].decode().lower()
    assert f"host: {SITE}" in ecrit
    assert "authorization" not in ecrit and "cookie" not in ecrit and "proxy" not in ecrit


async def test_rebinding_refuse_a_la_connexion():
    """Le contrôle passe sur une adresse publique, la connexion verrait 127.0.0.1 : refus."""
    reponses = iter([[PUBLIQUE], ["127.0.0.1"]])

    async def rebinding(hote: str, port: int) -> list[str]:
        return next(reponses)

    reseau = ReseauFactice()
    with pytest.raises(tw.TelechargementRefuse, match="127.0.0.1"):
        await tw.telecharger(URL, transport=tw.TransportPublic(rebinding, interne=reseau), resolveur=rebinding)
    assert reseau.journal["connexions"] == []


async def test_le_transport_du_produit_ignore_mandataire_et_environnement(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://10.0.0.9:3128")
    monkeypatch.setenv("ALL_PROXY", "http://10.0.0.9:3128")
    reseau = ReseauFactice()
    resoudre = table_de_noms({SITE: [PUBLIQUE]})
    await tw.telecharger(URL, transport=tw.TransportPublic(resoudre, interne=reseau), resolveur=resoudre)
    assert reseau.journal["connexions"] == [(PUBLIQUE, 443)]


async def test_socket_local_refuse():
    with pytest.raises(tw.TelechargementRefuse):
        await tw._ReseauPublicSeulement(table_de_noms({})).connect_unix_socket("/run/therese.sock")
