"""Le nouveau point donne sa provenance. Une carte reprise ne montre que son réglage."""
import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_des_points import point
from tests.test_094_plusieurs_points import lister


@pytest.mark.parametrize(("demande", "champs", "heure", "jours"), [
    ("Chaque mardi, j’aimerais recevoir un résumé à mon arrivée.", {"jours": "2"}, "08:00", "2"),
    ("Un récapitulatif à la pause de midi, s’il te plaît.", {"heure": "12:00"}, "12:00", "1234567"),
    ("Le samedi et le lundi à sept heures, donne-moi les nouvelles.", {"heure": "07:00", "jours": "61"}, "07:00", "16"),
])
async def test_provenance_du_point_et_reglage_au_retour(client, monkeypatch, demande, champs, heure, jours):
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(point(**champs)), flux_texte("À confirmer.")])
    carte = cartes["programmer"]
    fil = carte["conversation_id"]
    public = point(heure=heure, jours=jours)[1]
    direct = carte["confirmation"]
    assert direct["arguments"] == public | {"_provenance_documents": "sans_document"}
    reprise, = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert reprise["arguments"] == public
    assert reprise["confirmation_id"] == direct["confirmation_id"]
    assert await lister(client) == []
    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": reprise["confirmation_id"], "approved": True, "conversation_id": fil})
    assert accord.status_code == 200
    actif, = await lister(client)
    assert (actif["heure"], actif["jours"]) == (heure, jours)
