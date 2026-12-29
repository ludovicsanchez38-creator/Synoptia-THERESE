"""Une promesse et la dictée d'un même tarif ne font qu'un doute sur la carte."""
import json

import pytest
from app.services.skills import init_skills

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils


@pytest.mark.parametrize(("nom", "demande", "annonce"), [
    ("Montage", "Montage par heure à 57 euros dans un Word", "Je précise « par heure »."),
    ("Nettoyage", "L’heure de nettoyage à 57 € sur un Word", "J’ajoute la précision de l’heure."),
    ("Mixage", "Tarif horaire de mixage à 57 € dans un Word", "J’indique « à l’heure »."),
])
async def test_un_avis_sur_la_carte_et_sur_le_recu(client, monkeypatch, nom, demande, annonce):
    await init_skills()
    doc = {"format": "docx", "title": nom, "content": f"# Tarifs\n\n{nom} : 57 €\n\nSur réservation uniquement."}
    texte = "data: " + json.dumps({"choices": [{"delta": {"content": annonce}}]}) + "\n\n"
    appel = texte + outils(("generate_document", doc))
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [appel, appel, flux_texte("Vérifiez.")])
    carte = cartes["generate_document"]
    arguments = carte["confirmation"]["arguments"]
    assert arguments["a_savoir"].count("tarif à l’heure") == 1
    oui = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "conversation_id": carte["conversation_id"], "approved": True,
    })
    assert oui.json()["result"].count("tarif à l’heure") == 1

