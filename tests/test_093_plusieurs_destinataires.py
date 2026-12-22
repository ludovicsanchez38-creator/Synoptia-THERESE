"""0.93 : « un mail à Mme Delorme et à Paolo Rossi » : carte juste, accord donné, puis « l'adresse
'martine@…, paolo@…' ne semble pas être un email valide ». Adresses inventées."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt

MARTINE, PAOLO = "martine@exemple.test", "paolo@exemple.test"


@pytest.fixture
def boite(monkeypatch):
    fournisseur = MagicMock(send_message=AsyncMock(return_value="Sent::1"), lire_en_tetes_suivi=AsyncMock(return_value=([], [], False)))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    monkeypatch.setattr(wt, "_constater_l_envoi", AsyncMock(return_value=""))
    return fournisseur


@pytest.mark.parametrize("a", [f"{MARTINE}, {PAOLO}", f"{MARTINE};{PAOLO}", [MARTINE, PAOLO]])
async def test_le_mail_part_aux_deux(boite, a):
    recu = await wt._send_email({"to": a, "subject": "Bonnes fêtes", "body": "Joyeuses fêtes."}, None)
    assert boite.send_message.await_args.args[0].to == [MARTINE, PAOLO]
    assert f"E-mail envoyé à {MARTINE}, {PAOLO}" in recu


async def test_une_adresse_fausse_arrete_tout_et_se_nomme(boite):
    recu = await wt._send_email({"to": f"{MARTINE}, paolo", "subject": "Bonnes fêtes", "body": "Joyeuses fêtes."}, None)
    boite.send_message.assert_not_awaited()
    assert "'paolo'" in recu and "Rien n'a été envoyé" in recu


async def test_un_seul_destinataire_ne_change_pas(boite):
    await wt._send_email({"to": f" {MARTINE} ", "subject": "Bonnes fêtes", "body": "Joyeuses fêtes."}, None)
    assert boite.send_message.await_args.args[0].to == [MARTINE]
