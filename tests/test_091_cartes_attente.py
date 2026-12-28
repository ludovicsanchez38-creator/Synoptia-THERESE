"""0.91, lot cartes (07/12/2026) : une carte en attente se retrouve au retour
dans sa conversation (Camille) ; pas de carte pour un contact déjà créé (Hélène)."""
import json

import pytest

# ---------------------------------------------------------------- 3. cartes


def test_carte_en_attente_retrouvee_par_sa_conversation():
    from app.services.tool_confirmations import _pending, cartes_du_fil, register_pending

    _pending.clear()
    ident = register_pending("generate_document", {
        "format": "pptx", "title": "Aides", "content": "# Aides",
        "_ai_provenance": {"x": 1}, "_provenance_documents": "sans_document",
        "_web_messages": [{"role": "user", "content": "secret du fil"}],
    }, "fil-a")
    register_pending("send_email", {"to": ["a@b.fr"], "subject": "s", "body": "b"}, "fil-b")
    cartes = cartes_du_fil("fil-a")
    assert [c["confirmation_id"] for c in cartes] == [ident]
    assert cartes[0]["tool_name"] == "generate_document"
    assert cartes[0]["arguments"] == {"format": "pptx", "title": "Aides", "content": "# Aides"}
    assert cartes_du_fil(None) == []


def test_carte_de_dossier_retrouvee_sous_sa_forme_d_ecran(tmp_path):
    from app.services.tool_confirmations import (
        AUTORISER_DOSSIER,
        CREER_DOSSIER,
        _pending,
        cartes_du_fil,
        register_pending,
    )

    _pending.clear()
    register_pending(AUTORISER_DOSSIER, {"lieu": "bureau", "nom": "Chantier Martin"}, "fil-a")
    assert cartes_du_fil("fil-a")[0]["arguments"] == {"libelle": "Bureau", "nom": "Chantier Martin"}
    register_pending(CREER_DOSSIER, {"racine": str(tmp_path), "nom": "Martin", "identite": (1, 2), "lieu": "bureau"}, "fil-a")
    cartes = cartes_du_fil("fil-a")
    assert len(cartes) == 1
    assert cartes[0]["arguments"] == {"chemin": str(tmp_path / "Martin"), "nom": "Martin"}


def test_carte_consommee_n_est_plus_rendue():
    from app.services.tool_confirmations import (
        _pending,
        cartes_du_fil,
        pop_pending,
        register_pending,
    )

    _pending.clear()
    ident = register_pending("create_task", {"title": "Rappeler"}, "fil-a")
    assert pop_pending(ident, fil="fil-a") is not None
    assert cartes_du_fil("fil-a") == []


def test_carte_reprise_garde_le_nom_du_client():
    """Intégration 0.91 (lots cartes et phrases) : la carte d'une tâche liée à un
    client montre son nom (`_contact_ecran`, lot phrases) ; reprise après un
    rechargement (lot cartes), elle le montre encore. Les autres clés internes
    restent dans le moteur."""
    from app.services.tool_confirmations import _pending, cartes_du_fil, register_pending

    _pending.clear()
    register_pending("create_task", {
        "title": "Rappeler", "contact_id": "c-42", "_contact_ecran": "Hélène Martin",
        "_provenance_documents": "sans_document", "_web_messages": [{"role": "user", "content": "x"}],
    }, "fil-a")
    assert cartes_du_fil("fil-a")[0]["arguments"] == {
        "title": "Rappeler", "contact_id": "c-42", "_contact_ecran": "Hélène Martin",
    }


@pytest.mark.asyncio
async def test_route_des_cartes_en_attente(client):
    from app.services.tool_confirmations import _pending, register_pending

    _pending.clear()
    ident = register_pending("create_task", {"title": "Rappeler Martin", "_provenance_documents": "x"}, "fil-z")
    reponse = await client.get("/api/chat/conversations/fil-z/confirmations")
    assert reponse.status_code == 200
    assert reponse.json() == {"confirmations": [
        {"confirmation_id": ident, "tool_name": "create_task", "arguments": {"title": "Rappeler Martin"}},
    ]}
    vide = await client.get("/api/chat/conversations/autre/confirmations")
    assert vide.json() == {"confirmations": []}


@pytest.mark.asyncio
async def test_recharger_une_carte_retrouve_le_message_de_son_avis(client):
    from app.models.database import get_session_context
    from app.models.entities import Conversation, Message
    from app.services.cartes_au_retour import noter
    from app.services.tool_confirmations import register_pending

    fil = "fil-lecture"
    ids = [register_pending("create_contact", {"first_name": nom}, fil) for nom in ("Zoé", "Karim", "Léa")]
    avis = "La page 2 est une image."
    async with get_session_context() as session:
        session.add_all([Conversation(id=fil), Conversation(id="autre")])
        await session.flush()
        for nom, discussion, texte, cartes in [
            ("m1", fil, [avis], ids[:2]),
            ("m2", fil, [], ids[2:]),
            ("m3", "autre", ["Autre pièce"], ids),
        ]:
            message = Message(id=nom, conversation_id=discussion, role="assistant", content="Voici les fiches.",
                              extra_data=json.dumps({"avis": texte}))
            noter(message, cartes)
            session.add(message)

    messages = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    assert json.loads(next(m for m in messages if m["id"] == "m1")["extra_data"]) == {"avis": [avis]}
    reprises = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert [c["confirmation_id"] for c in reprises] == ids
    assert [c.get("message_id") for c in reprises] == ["m1", "m1", None]
    assert all(set(c["arguments"]) == {"first_name"} for c in reprises)
    assert avis not in str(reprises)


# ---------------------------------------------------------------- 4. contact


class _ContactConnu:
    id = "baecb114"
    display_name = "M. et Mme Martin"
    first_name = "M. et Mme"
    last_name = "Martin"
    email = None
    phone = None
    company = None
    address = "12 chemin des Oliviers, 04100 Manosque"
    notes = None


@pytest.mark.asyncio
@pytest.mark.parametrize("existe", [True, False])
async def test_pas_de_carte_pour_un_contact_deja_cree(monkeypatch, existe):
    from unittest.mock import MagicMock

    import app.routers.chat as chat_mod
    from app.routers.chat import _execute_tools_and_continue
    from app.services import memory_tools
    from app.services.llm import ContextWindow, ToolCall

    from tests.test_chat_tool_confirmation import _FakeLLM, _offerts, _parse_chunks

    async def _perimetre(conversation_id, session):
        return None, None

    async def _trouve(session, first_name, last_name, email, **cloison):
        return _ContactConnu() if existe and last_name == "Martin" else None

    async def _jamais(*args, **kwargs):  # pragma: no cover
        raise AssertionError("create_contact exécuté sans carte")

    monkeypatch.setattr(chat_mod, "_perimetre_de_conversation", _perimetre)
    monkeypatch.setattr(memory_tools, "_find_existing_contact", _trouve)
    monkeypatch.setattr(chat_mod, "execute_memory_tool", _jamais)
    llm = _FakeLLM()
    appel = ToolCall(id="c2", name="create_contact", arguments={
        "first_name": "M. et Mme", "last_name": "Martin",
        "address": "12 chemin des Oliviers, 04100 Manosque",
    })
    brut = [morceau async for morceau in _execute_tools_and_continue(
        llm, None, ContextWindow(messages=[]), "", [appel], _offerts([appel]), "conv-devis", 3,
        session=MagicMock(),
    )]
    cartes = [c for c in _parse_chunks(brut) if c.get("type") == "confirmation_required"]
    if existe:
        assert cartes == []
        recu = json.loads(llm.received_tool_results[0].result)
        assert recu["already_existed"] is True and recu["contact_id"] == "baecb114"
        assert "sans annoncer de carte" in recu["message"]
    else:
        assert len(cartes) == 1 and cartes[0]["confirmation"]["tool_name"] == "create_contact"
