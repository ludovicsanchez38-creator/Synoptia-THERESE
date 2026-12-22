"""0.93, Plateau (passe 4) : un refus de saisie se lit sans « Value error » ni double point."""


async def test_le_refus_du_pont_odoo_se_lit(client):
    reponse = await client.post("/api/crm/odoo/clients", json={"serveur": "http://exemple.test", "cle_api": "x", "recherche": "Garcia", "base": ""})
    assert reponse.status_code == 422
    messages = [d["message"] for d in reponse.json()["details"]]
    assert "Indique l’adresse HTTPS du serveur, sans chemin ni identifiants" in messages
