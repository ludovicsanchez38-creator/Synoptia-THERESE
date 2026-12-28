"""Une correction au carnet ne doit pas réécrire les autres adresses de la fiche."""

from app.models.database import get_session_context
from app.models.entities import Contact
from app.services import memory_cards


async def test_le_courriel_du_magasin_reste_tel_quel(client):
    personne = Contact(first_name="Anne", last_name="Martin", email="anne@atelier.test")
    async with get_session_context() as session:
        session.add(personne)
        await session.commit()
        await session.refresh(personne)
    boutique = "boutique.anne@atelier.test"
    note = await memory_cards.ecrire({
        "kind": "fait", "subject": "Anne Martin", "title": "Livraisons", "contact_id": personne.id,
        "content": f"Pour les livraisons écrire à {boutique}, pour les devis à anne@atelier.test.",
    })
    reponse = await client.patch(f"/api/memory/contacts/{personne.id}", json={"email": "direction@atelier.test"})
    assert reponse.status_code == 200
    fiches = (await client.get("/api/memory/cards")).json()["items"]
    lue = next(f for f in fiches if f["id"] == note["id"])
    assert boutique in lue["content"]
    assert lue["content"].endswith("pour les devis à direction@atelier.test.")
