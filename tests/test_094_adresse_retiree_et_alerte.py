"""La note qui suivait le carnet ne vaut plus confirmation d'une adresse retirée."""

import pytest
from app.models.entities import Contact
from app.services import memory_cards

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_pdf_au_mail import boite  # noqa: F401

ANCIENNE = "anne@atelier.test"
BOUTIQUE = "boutique.anne@atelier.test"


@pytest.mark.parametrize("liee", [False, True])
async def test_une_adresse_retiree_dans_une_note_libre_ou_pleine(client, liee):
    ancienne = "a@b.fr"
    personne, = await ranger(Contact(first_name="Anne", last_name="Martin", email=ancienne))
    titre = "Livraisons" if not liee else "A" * 113 + " " + ancienne
    note = await memory_cards.ecrire({
        "kind": "fait", "subject": "Livraisons", "title": titre, "contact_id": personne if liee else None,
        "content": f"Pour les devis d’Anne Martin écrire à {ancienne}. Livraison au magasin.",
    })
    rep = await client.patch(f"/api/memory/contacts/{personne}", json={"email": None})
    assert rep.status_code == 200 and not rep.json()["email"]
    fiches = (await client.get("/api/memory/cards")).json()["items"]
    lue = next(f for f in fiches if f["id"] == note["id"])
    assert ancienne not in lue["title"] + lue["content"]
    assert len(lue["title"]) <= 120 and lue["content"].endswith("Livraison au magasin.")


@pytest.mark.parametrize("nouvelle", [None, "accueil@atelier.test"])
async def test_le_courriel_perime_ne_rassure_plus_la_carte(client, monkeypatch, boite, nouvelle):  # noqa: F811
    personne, = await ranger(Contact(first_name="Anne", last_name="Martin", email=ANCIENNE))
    note = await memory_cards.ecrire({
        "kind": "fait", "subject": "Anne Martin", "title": "Livraisons", "contact_id": personne,
        "content": f"Pour les livraisons écrire à {BOUTIQUE}, pour les devis à {ANCIENNE}.",
    })
    rep = await client.patch(f"/api/memory/contacts/{personne}", json={"email": nouvelle})
    assert rep.status_code == 200 and rep.json()["email"] == nouvelle
    mail = {"to": ANCIENNE, "subject": "Fournitures", "body": "Bonjour Anne, votre commande est prête."}
    _, cartes, _ = await _jouer(client, monkeypatch, "Préviens Anne Martin par mail que sa commande est prête.", [
        outils(("send_email", mail)), flux_texte("Vérifie la carte.")])
    arguments = cartes["send_email"]["confirmation"]["arguments"]
    assert ANCIENNE in str(arguments.get("_a_verifier"))
    fiches = (await client.get("/api/memory/cards")).json()["items"]
    lue = next(f for f in fiches if f["id"] == note["id"])
    assert BOUTIQUE in lue["content"] and f"devis à {ANCIENNE}" not in lue["content"]
    assert (nouvelle or "adresse retirée") in lue["content"]
    boite.send_message.assert_not_called()
