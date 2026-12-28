"""Relecture du 28/12/2026, A12. Relancer un client pour deux factures dont une est en partie payée."""
import pytest
from app.models.entities import Conversation
from app.services import relances_factures

from tests.argent_094.gestes import (
    changements,
    client_fictif,
    creer,
    emettre,
    get_session_context,
    payer,
    poste,
)
from tests.test_093_changer_depuis_la_conversation import ranger


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    poste(monkeypatch, tmp_path)
    return client


async def test_relancer_deux_factures_dont_une_en_partie_payee(atelier):
    """« Relance Zoé pour ses deux factures » : les deux numéros étaient dans le mail, et le moteur les réclamait encore."""
    fiche = await client_fictif()
    une, deux = [await emettre(atelier, await creer(atelier, fiche)) for _ in range(2)]
    assert (await payer(atelier, une, 200.0)).status_code == 200
    (fil,) = await ranger(Conversation(title="Relance"))
    base = {"to": "zoe@exemple.test", "subject": "Rappel de règlement"}
    juste = f"Il reste 1 000 € à régler sur la {une['invoice_number']} et 1 200 € sur la {deux['invoice_number']}, soit 2 200 €."
    for corps, accepte in ((juste, True), (juste.replace("1 000", "1 200"), False), ("Il reste 2 200 € à régler sur tes deux factures.", False)):
        mail = {**base, "body": corps}
        async with get_session_context() as session:
            if not accepte:
                with pytest.raises(changements.Refus):
                    await relances_factures.preparer(mail, session, fil, "Relance Zoé pour ses deux factures")
                continue
            await relances_factures.preparer(mail, session, fil, "Relance Zoé pour ses deux factures")
            garde = mail[relances_factures.GARDE]
            assert [g.reste for g in garde] in ([100000, 120000], [120000, 100000])
            await relances_factures.verifier(session, garde)
    assert (await payer(atelier, deux, 1200.0)).status_code == 200
    async with get_session_context() as session:
        with pytest.raises(changements.Refus, match="règlement a changé"):
            await relances_factures.verifier(session, garde)
