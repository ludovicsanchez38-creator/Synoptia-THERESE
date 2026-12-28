"""0.94, relecture croisée du 28/12. Le mail proposé après un oui dit aussi « elle t'a écrit depuis » et suit son échange.

« Mets 10 % de remise sur le devis de Zoé et envoie-le-lui » : Zoé avait écrit le matin « finalement je ne donne pas
suite ». Le mail qui attendait la remise ne le disait plus et ouvrait une conversation neuve. Personnes inventées."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO

from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_cartes_voisines import POSE, ZOE, client_de, demander, mail_de, piece_de
from tests.test_094_pdf_au_mail import MOI, accord, boite  # noqa: F401


def recu(objet, **options):
    return EmailMessageDTO(id="m1", thread_id="m1", subject=objet, from_name="Zoé Vidal", from_email=ZOE, to_emails=[MOI], is_read=True,
                           date=datetime.now(UTC) - timedelta(hours=5), body_plain="Finalement je ne donne pas suite.", snippet="",
                           message_id="<m1@exemple.test>", **options)


async def carte_apres_le_oui(client, monkeypatch, quoi, phrase_du_mail="envoie-le-lui", **options):
    zoe = await client_de()
    if quoi == "remise":
        piece = await piece_de(zoe, "devis")
        appels = [(OUTIL, {"quoi": "devis", "geste": "modifier", "cible": piece.invoice_number, "remise_pourcent": 10}), mail_de(piece, "Zoé", **options)]
        phrase = f"Mets 10 % de remise sur le devis de Zoé Vidal et {phrase_du_mail}"
    else:
        ecrit = quoi == "devis neuf"
        appels = [("create_invoice", {"document_type": "devis", "contact_id": zoe, "lines": [POSE], "preparer_envoi": not ecrit})]
        appels += [("send_email", {"to": "client", "piece_facturation": "ce_brouillon", "subject": "Votre devis", "body": "Bonjour Zoé,\n\nVoici.\n\nAda", **options})] * ecrit
        phrase = f"Fais un devis à Zoé Vidal, la pose, et {phrase_du_mail}"
    fil, (carte,), _, _ = await demander(client, monkeypatch, phrase, outils(*appels))
    (mail,) = (await accord(client, fil, carte)).json()["confirmations"]
    return fil, mail


@pytest.mark.parametrize("quoi", ["remise", "devis neuf", "mail automatique"])
async def test_elle_t_a_ecrit_depuis(client, monkeypatch, boite, quoi):  # noqa: F811
    boite.lire_en_tetes_suivi = AsyncMock(return_value=([recu("Devis terrasse")], [], None))
    fil, mail = await carte_apres_le_oui(client, monkeypatch, quoi)
    assert "Zoé Vidal t’a écrit" in mail["arguments"]["a_savoir"] and "Devis terrasse" in mail["arguments"]["a_savoir"]
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]


@pytest.mark.parametrize("quoi", ["remise", "devis neuf"])
async def test_la_reponse_reste_dans_son_echange(client, monkeypatch, boite, quoi):  # noqa: F811
    boite.lire_en_tetes_suivi = AsyncMock(return_value=([recu("Devis cuisine [chantier 12]")], [], None))
    fil, mail = await carte_apres_le_oui(client, monkeypatch, quoi, "réponds-lui en l'envoyant", subject="Votre devis")
    assert mail["arguments"]["subject"] == "Re: Devis cuisine [chantier 12]"
    assert "a_savoir" not in mail["arguments"], "le mail répond déjà à son message"
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]
    assert boite.send_message.await_args.args[0].subject == "Re: Devis cuisine [chantier 12]"


async def test_une_boite_muette_n_empeche_pas_la_carte(client, monkeypatch, boite):  # noqa: F811
    monkeypatch.setattr(wt, "message_laisse_sans_reponse", AsyncMock(side_effect=RuntimeError("panne d'essai")))
    _, mail = await carte_apres_le_oui(client, monkeypatch, "remise")
    assert "198,00" in mail["arguments"]["_piece_ecran"]["montant"]
