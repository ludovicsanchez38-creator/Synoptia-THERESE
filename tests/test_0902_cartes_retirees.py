"""0.90.2 (décision de Ludo du 08/12/2026) : une nouvelle demande retire les
cartes plus anciennes.

Avant : chaque demande gardait sa carte, et une carte ancienne confirmée
s'exécutait quand même (après avoir corrigé un destinataire, un clic sur
l'ancienne carte envoyait encore à la mauvaise personne). Seules les cartes
de dossier se remplaçaient entre elles.

Règle : une carte née à un tour plus récent d'un fil retire les cartes encore
en attente des tours précédents du même fil. Les cartes d'un même tour restent
toutes confirmables (Odoo, « contact puis tâche ») ; un message sans carte ne
retire rien ; les autres fils ne sont jamais touchés.
"""
from pathlib import Path
from unittest.mock import AsyncMock, patch

import app.routers.chat as chat_mod
import pytest
from app.services import tool_confirmations as tc

MAIL_ANCIEN = {"to": ["mauvais@exemple.fr"], "subject": "Devis", "body": "Bonjour"}
MAIL_CORRIGE = {"to": ["bon@exemple.fr"], "subject": "Devis", "body": "Bonjour"}


@pytest.fixture(autouse=True)
def _registre_vide():
    tc._pending.clear()
    yield
    tc._pending.clear()


def _fil(nom: str) -> str:
    # Un fil neuf par test : le compteur de tours est propre au fil.
    import uuid
    return f"{nom}-{uuid.uuid4().hex[:8]}"


# ------------------------------------------------------------------ moteur


def test_nouvelle_demande_retire_l_ancienne_carte_du_fil():
    fil = _fil("fil")
    tc.nouveau_tour(fil)
    ancienne = tc.register_pending("send_email", MAIL_ANCIEN, fil)
    tc.nouveau_tour(fil)
    nouvelle = tc.register_pending("send_email", MAIL_CORRIGE, fil)

    assert [c["confirmation_id"] for c in tc.cartes_du_fil(fil)] == [nouvelle]
    assert tc.pop_pending(ancienne, fil=fil) is None
    assert tc.carte_retiree(ancienne, fil=fil)
    assert not tc.carte_retiree(ancienne, fil="autre")
    assert tc.pop_pending(nouvelle, fil=fil) is not None


def test_cartes_du_meme_tour_restent_toutes_confirmables():
    fil = _fil("fil")
    tc.nouveau_tour(fil)
    contact = tc.register_pending("create_contact", {"first_name": "Léa"}, fil)
    tache = tc.register_pending("create_task", {"title": "Rappeler Léa"}, fil)
    assert {c["confirmation_id"] for c in tc.cartes_du_fil(fil)} == {contact, tache}
    assert tc.pop_pending(contact, fil=fil) is not None
    assert tc.pop_pending(tache, fil=fil) is not None


def test_message_sans_carte_ne_retire_rien():
    fil = _fil("fil")
    tc.nouveau_tour(fil)
    carte = tc.register_pending("send_email", MAIL_ANCIEN, fil)
    tc.nouveau_tour(fil)  # une question posée pendant que la carte attend
    assert [c["confirmation_id"] for c in tc.cartes_du_fil(fil)] == [carte]
    assert tc.pop_pending(carte, fil=fil) is not None


def test_les_cartes_d_un_autre_fil_ne_sont_jamais_touchees():
    fil_a, fil_b = _fil("a"), _fil("b")
    tc.nouveau_tour(fil_a)
    dans_a = tc.register_pending("send_email", MAIL_ANCIEN, fil_a)
    tc.nouveau_tour(fil_b)
    tc.nouveau_tour(fil_b)
    tc.register_pending("send_email", MAIL_CORRIGE, fil_b)
    assert [c["confirmation_id"] for c in tc.cartes_du_fil(fil_a)] == [dans_a]


# ------------------------------------------------------------------- route


@pytest.mark.asyncio
async def test_accord_tardif_de_l_ancienne_carte_refuse_sans_rien_executer(client, monkeypatch):
    executer = AsyncMock(return_value={"status": "executed"})
    monkeypatch.setattr(chat_mod, "_executer_action_confirmee", executer)
    fil = _fil("fil")
    tc.nouveau_tour(fil)
    ancienne = tc.register_pending("send_email", MAIL_ANCIEN, fil)
    tc.nouveau_tour(fil)
    nouvelle = tc.register_pending("send_email", MAIL_CORRIGE, fil)

    for _ in range(2):  # ancien onglet, double clic
        refus = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": ancienne, "approved": True, "conversation_id": fil,
        })
        assert refus.status_code == 409
        assert refus.json()["message"] == tc.CARTE_REMPLACEE
    executer.assert_not_awaited()

    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": nouvelle, "approved": True, "conversation_id": fil,
    })
    assert accord.status_code == 200
    executer.assert_awaited_once()
    assert executer.await_args.args[1]["to"] == ["bon@exemple.fr"]


@pytest.mark.asyncio
async def test_la_tache_apres_le_contact_herite_du_tour_du_contact(client, monkeypatch):
    """Odoo : la seconde carte arrive après le premier accord. Si la personne a
    posé une question entre-temps (tour sans carte), la carte née de l'accord
    continue le tour du contact et ne retire pas les cartes nées avec lui."""
    fil = _fil("fil")
    tc.nouveau_tour(fil)
    contact = tc.register_pending(
        "create_contact", {"first_name": "Léa"}, fil, tache_apres_contact={"title": "Rappeler Léa"},
    )
    soeur = tc.register_pending("send_email", MAIL_ANCIEN, fil)
    tc.nouveau_tour(fil)  # une question sans carte pendant que les cartes attendent

    async def executer(tool_name, arguments, conversation_id, session, trace_id):
        suite = chat_mod._confirmation_tache_apres_contact(
            arguments["_tache_apres_contact"],
            '{"success": true, "contact_id": "c1", "display_name": "Léa"}', conversation_id,
        )
        return {"status": "executed", "tool_name": tool_name, "result": "Contact créé.", "confirmation": suite}

    monkeypatch.setattr(chat_mod, "_executer_action_confirmee", executer)
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": contact, "approved": True, "conversation_id": fil,
    })
    assert reponse.status_code == 200, reponse.text
    tache = reponse.json()["confirmation"]["confirmation_id"]
    assert {c["confirmation_id"] for c in tc.cartes_du_fil(fil)} == {soeur, tache}
    assert tc.tour_de_la_carte(tache) == tc.tour_de_la_carte(soeur)
    # La demande suivante qui fait naître une carte retire les deux.
    tc.nouveau_tour(fil)
    tc.register_pending("send_email", MAIL_CORRIGE, fil)
    assert tc.carte_retiree(soeur, fil=fil) and tc.carte_retiree(tache, fil=fil)


@pytest.mark.asyncio
async def test_carte_retiree_absente_au_rechargement(client):
    fil = _fil("fil")
    tc.nouveau_tour(fil)
    tc.register_pending("send_email", MAIL_ANCIEN, fil)
    tc.nouveau_tour(fil)
    nouvelle = tc.register_pending("send_email", MAIL_CORRIGE, fil)
    reponse = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert reponse.status_code == 200
    assert [c["confirmation_id"] for c in reponse.json()["confirmations"]] == [nouvelle]


@pytest.fixture
def profil_fictif(tmp_path, monkeypatch):
    from app.services import dossiers_du_chat

    domicile = tmp_path / "profil"
    domicile.mkdir()
    monkeypatch.setattr(Path, "home", lambda: domicile)
    monkeypatch.setattr(
        dossiers_du_chat, "dossier_du_systeme",
        lambda lieu: domicile / dossiers_du_chat.LIEUX[lieu][1],
    )
    return domicile


async def _envoyer(client, message, fil=None):
    reponse = await client.post("/api/chat/send", json={
        "message": message, "conversation_id": fil, "stream": False, "locale_seulement": True,
    })
    assert reponse.status_code == 200
    return reponse.json()


@pytest.mark.asyncio
async def test_par_la_route_d_envoi_la_demande_suivante_retire_la_carte(client, profil_fictif):
    """Bout en bout : chaque envoi ouvre un tour (route /send). Une carte de
    dossier, puis une autre demande dans le même fil qui fait naître une carte
    d'un autre genre : la carte de dossier est retirée et son accord refusé."""
    bureau = profil_fictif / "Desktop"
    bureau.mkdir()
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        premier = await _envoyer(client, "Crée un dossier Chantier Blanc sur le bureau")
    fil = premier["conversation_id"]
    ancienne = premier["confirmations"][0]["confirmation_id"]
    # La demande suivante arrive par /send : elle ouvre un tour. On fait naître
    # la carte de ce tour directement, sans service d'IA.
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        second = await client.post("/api/chat/send", json={
            "message": "/rdv Point Martin date=2026-12-20T10:00", "conversation_id": fil, "stream": False,
        })
    assert second.status_code == 200, second.text
    assert second.json().get("confirmations"), second.text

    perimee = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": ancienne, "approved": True, "conversation_id": fil, "dossier_choisi": str(bureau),
    })
    assert perimee.status_code == 409
    assert list(bureau.iterdir()) == []


def test_le_texte_de_retrait_est_le_meme_a_l_ecran():
    """L'écran reconnaît le refus d'une carte retirée à ce texte exact."""
    import re

    racine = Path(__file__).resolve().parents[1]
    source = (racine / "src/frontend/src/stores/toolConfirmationStore.ts").read_text(encoding="utf-8")
    bloc = source.split("export const CARTE_REMPLACEE =", 1)[1].split(";\n", 1)[0]
    assert "".join(re.findall(r"'([^']*)'", bloc)) == tc.CARTE_REMPLACEE
