"""Contrat du pont Odoo avec le moteur THÉRÈSE et un serveur Odoo simulé."""

import asyncio
import json

import httpx
import pytest

PREFIXE = "/api/crm/odoo"
CONNEXION = {"serveur": "https://erp.example.test/", "base": "pompes"}
ENTETES = {"Authorization": "Bearer cle-fictive"}
CLIENT = {"id": 42, "name": "Pompes Exemple", "email": "atelier@example.test", "phone": False}


@pytest.fixture
def odoo(async_client, monkeypatch):
    requetes = []
    etat = {"statut": 200, "ecriture": 200}

    async def repondre(requete):
        requetes.append(requete)
        assert requete.url.host == "erp.example.test"
        assert requete.method == "POST"
        assert requete.headers["X-Odoo-Database"] == "pompes"
        assert requete.headers["Authorization"] == "Bearer cle-fictive"

        if requete.url.path.endswith("/search_read"):
            if etat["statut"] != 200:
                return httpx.Response(
                    etat["statut"],
                    headers={"Location": "https://ailleurs.example.test/"},
                    json={"debug": "cle-fictive"},
                )
            return httpx.Response(200, json=etat.get("fiches", [CLIENT]))

        if etat["ecriture"] == "coupure":
            raise httpx.ReadTimeout("cle-fictive")
        if etat["ecriture"] == "vide":
            return httpx.Response(200, json=[True])
        if etat["ecriture"] != 200:
            return httpx.Response(etat["ecriture"], json={"debug": "cle-fictive"})
        if "attente" in etat:
            await etat["attente"].wait()
        return httpx.Response(200, json=[57])

    vrai_client = httpx.AsyncClient

    def client_simule(**options):
        assert options["follow_redirects"] is False
        assert options["trust_env"] is False
        return vrai_client(**options, transport=httpx.MockTransport(repondre))

    monkeypatch.setattr(httpx, "AsyncClient", client_simule)
    return requetes, etat


async def preparer(client, nature="note", texte="Essai de pression à 6 bars"):
    return await client.post(
        f"{PREFIXE}/apercus", headers=ENTETES,
        json={**CONNEXION, "client_id": 42, "nature": nature, "texte": texte},
    )


@pytest.mark.asyncio
async def test_recherche_client(async_client, odoo):
    response = await async_client.post(
        f"{PREFIXE}/clients", headers=ENTETES, json={**CONNEXION, "recherche": "Pompes"},
    )

    assert response.status_code == 200
    assert response.json() == [dict(CLIENT, phone=None)]
    requete, = odoo[0]
    assert requete.url.path == "/json/2/res.partner/search_read"
    assert json.loads(requete.content) == {
        "domain": ["|", ["name", "ilike", "Pompes"], ["email", "ilike", "Pompes"]],
        "fields": ["name", "email", "phone"],
        "limit": 20,
        "order": "name, id",
    }


@pytest.mark.asyncio
async def test_consulte_une_fiche_odoo_sans_ecriture(async_client, odoo):
    odoo[1]["fiches"] = [{
        **CLIENT, "commercial_company_name": "Exemple Industrie", "function": False,
        "ref": "P-0042", "contact_address": "8 rue des Forges\n69000 Lyon",
        "comment": "Champ interne non demandé",
    }]
    response = await async_client.post(
        f"{PREFIXE}/fiche", headers=ENTETES, json={**CONNEXION, "client_id": 42},
    )

    assert response.status_code == 200
    assert response.json() == {
        **CLIENT, "phone": None, "commercial_company_name": "Exemple Industrie", "function": None,
        "ref": "P-0042", "contact_address": "8 rue des Forges\n69000 Lyon",
    }
    requete, = odoo[0]
    assert requete.url.path == "/json/2/res.partner/search_read"
    assert json.loads(requete.content) == {
        "domain": [["id", "=", 42]],
        "fields": ["name", "email", "phone", "commercial_company_name", "function", "ref", "contact_address"],
        "limit": 1,
        "order": "name, id",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("statut_odoo", "fiches", "statut_attendu"),
    [(200, [], 404), (200, [dict(CLIENT, id=43)], 404), (403, [], 403)],
)
async def test_consulte_une_fiche_indisponible(async_client, odoo, statut_odoo, fiches, statut_attendu):
    odoo[1].update(statut=statut_odoo, fiches=fiches)
    response = await async_client.post(
        f"{PREFIXE}/fiche", headers=ENTETES, json={**CONNEXION, "client_id": 42},
    )
    assert response.status_code == statut_attendu
    assert "Odoo" in response.json()["message"]
    assert "cle-fictive" not in response.text
    assert [requete.url.path for requete in odoo[0]] == ["/json/2/res.partner/search_read"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("nature", "chemin", "corps"),
    [
        ("note", "/json/2/res.partner/message_post", {
            "ids": [42], "body": "Pompe <haute pression>",
            "message_type": "comment", "subtype_xmlid": "mail.mt_note",
        }),
        ("opportunite", "/json/2/crm.lead/create", {
            "vals_list": [{"type": "opportunity", "partner_id": 42, "name": "Pompe <haute pression>"}],
        }),
    ],
)
async def test_apercu_puis_une_seule_ecriture(async_client, odoo, nature, chemin, corps):
    apercu = await preparer(async_client, nature, "  Pompe <haute pression>  ")
    assert apercu.status_code == 200
    donnees = apercu.json()
    jeton = donnees.pop("jeton")
    assert donnees == {
        "serveur": "https://erp.example.test", "base": "pompes", "client": dict(CLIENT, phone=None),
        "nature": nature, "texte": "Pompe <haute pression>",
    }
    assert len(odoo[0]) == 1
    assert json.loads(odoo[0][0].content)["domain"] == [["id", "=", 42]]

    # La seconde confirmation arrive alors que la première attend encore Odoo.
    attente = odoo[1]["attente"] = asyncio.Event()
    premiere = asyncio.create_task(async_client.post(
        f"{PREFIXE}/confirmations", headers=ENTETES, json={"jeton": jeton},
    ))
    try:
        async with asyncio.timeout(2):
            while len(odoo[0]) < 2:
                await asyncio.sleep(0)
        seconde = await async_client.post(
            f"{PREFIXE}/confirmations", headers=ENTETES, json={"jeton": jeton},
        )
        assert seconde.status_code == 409
    finally:
        attente.set()
        resultat = await premiere
    assert resultat.status_code == 200
    assert resultat.json() == {"id": 57}
    assert [r.url.path for r in odoo[0]] == ["/json/2/res.partner/search_read", chemin]
    assert json.loads(odoo[0][1].content) == corps


@pytest.mark.asyncio
async def test_annulation_et_cle_distincte_necrivent_pas(async_client, odoo):
    apercu = await preparer(async_client)
    assert apercu.status_code == 200
    identite = {"jeton": apercu.json()["jeton"]}
    refus = await async_client.post(
        f"{PREFIXE}/confirmations", json=identite, headers={"Authorization": "Bearer autre-cle"},
    )
    assert refus.status_code == 409
    annulation = await async_client.post(f"{PREFIXE}/annulations", json=identite, headers=ENTETES)
    assert annulation.status_code == 200
    tentative = await async_client.post(f"{PREFIXE}/confirmations", json=identite, headers=ENTETES)
    assert tentative.status_code == 409
    assert len(odoo[0]) == 1


@pytest.mark.asyncio
async def test_un_apercu_expire(async_client, odoo, monkeypatch):
    from app.routers import odoo as routes_odoo

    monkeypatch.setattr(routes_odoo, "_duree_apercu", 0)
    apercu = await preparer(async_client)
    assert apercu.status_code == 200
    response = await async_client.post(
        f"{PREFIXE}/confirmations", json={"jeton": apercu.json()["jeton"]}, headers=ENTETES,
    )
    assert response.status_code == 409
    assert len(odoo[0]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("route", "demande"), [("clients", {"recherche": "Pompes"}), ("fiche", {"client_id": 42})],
)
async def test_la_cle_odoo_ne_remplace_pas_le_jeton_local(async_client, odoo, monkeypatch, route, demande):
    from app.main import app

    monkeypatch.setattr(app.state, "session_token", "session-locale-fictive", raising=False)
    url = f"{PREFIXE}/{route}"
    corps = {**CONNEXION, **demande}
    refus = await async_client.post(url, json=corps, headers=ENTETES)
    assert refus.status_code == 401
    assert odoo[0] == []
    reponse = await async_client.post(
        url, json=corps, headers={**ENTETES, "X-Therese-Token": "session-locale-fictive"},
    )
    assert reponse.status_code == 200
    assert len(odoo[0]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("statut", [301, 401, 403, 404])
async def test_refus_de_lecture_lisible(async_client, odoo, statut):
    odoo[1]["statut"] = statut
    response = await async_client.post(
        f"{PREFIXE}/clients", headers=ENTETES, json={**CONNEXION, "recherche": "Pompes"},
    )
    assert response.status_code == {301: 502, 401: 403, 403: 403, 404: 502}[statut]
    assert "Odoo" in response.text
    assert "cle-fictive" not in response.text
    assert [requete.url.path for requete in odoo[0]] == ["/json/2/res.partner/search_read"]
    if statut == 404:
        assert response.json()["message"] == (
            "Impossible de lire les contacts dans Odoo. Vérifie l’adresse du serveur, le nom de la base "
            "et la version. Le connecteur requiert Odoo 19 avec accès à l’API externe."
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("serveur", [
    "http://erp.example.test", "https://identifiant@erp.example.test",
    "https://erp.example.test/ailleurs", "https://erp.example.test?base=pompes",
])
async def test_seule_une_origine_https_est_acceptee(async_client, odoo, serveur):
    response = await async_client.post(
        f"{PREFIXE}/clients", headers=ENTETES, json={**CONNEXION, "serveur": serveur, "recherche": "Pompes"},
    )
    assert response.status_code == 422
    assert odoo[0] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("incident", ["coupure", "vide", 503, 403])
async def test_ecriture_incertaine_ou_refusee_sans_rejeu(async_client, odoo, incident):
    odoo[1]["ecriture"] = incident
    apercu = await preparer(async_client)
    assert apercu.status_code == 200
    identite = {"jeton": apercu.json()["jeton"]}

    response = await async_client.post(f"{PREFIXE}/confirmations", json=identite, headers=ENTETES)
    if incident == 403:
        assert response.status_code == 403
        assert "droits" in response.text
    else:
        assert response.status_code == 502
        assert "Vérifie" in response.text
    assert "cle-fictive" not in response.text
    rejeu = await async_client.post(f"{PREFIXE}/confirmations", json=identite, headers=ENTETES)
    assert rejeu.status_code == 409
    assert len(odoo[0]) == 2
