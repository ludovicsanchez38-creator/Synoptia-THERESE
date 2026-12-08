"""0.91, lot écran5 : cinquième vague de personas.

Point 2 (Karim, les deux fournisseurs) : l'export Markdown titrait chaque reçu
« ## THÉRÈSE (recu-confirme) - … », la marque interne du moteur. Les marques
internes posées dans `Message.model` ne sortent plus vers une personne.

Point 4 (Hélène, Synthetic) : « pas d'adresse enregistrée sur la fiche »
alors que l'adresse y était : la fiche lue par le modèle ne la portait pas.
"""
import json
from datetime import datetime
from types import SimpleNamespace

from app.models.entities import Contact
from app.routers.chat import MODELE_RECU_CONFIRME, _conversation_to_markdown
from app.services.memory_tools import execute_memory_tool

# Point 2


def _msg(role, content, model=None, provider=None):
    return SimpleNamespace(role=role, content=content, model=model, provider=provider,
                           created_at=datetime(2026, 12, 8, 1, 27))


def test_l_export_ne_montre_aucune_marque_interne_de_modele():
    conversation = SimpleNamespace(title="Facturation", created_at=datetime(2026, 12, 8, 1, 20))
    messages = [
        _msg("user", "Fais-moi un classeur Excel de suivi de facturation."),
        _msg("assistant", "Voici le classeur proposé.", "mistral-large-4-0", "mistral"),
        _msg("assistant", "Document XLSX créé : Suivi.xlsx.", MODELE_RECU_CONFIRME),
        _msg("assistant", "Dossier créé sur le Bureau.", "action-deterministe"),
        _msg("assistant", "Commande exécutée.", "commande-deterministe"),
        _msg("assistant", "Réponse sans service.", "unknown"),
    ]
    markdown = _conversation_to_markdown(conversation, messages)
    for marque in (MODELE_RECU_CONFIRME, "action-deterministe", "commande-deterministe", "unknown"):
        assert marque not in markdown, markdown
    # Le vrai modèle reste nommé ; le reçu garde son texte, sous « THÉRÈSE ».
    assert "## THÉRÈSE (mistral-large-4-0) - " in markdown
    assert "Document XLSX créé : Suivi.xlsx." in markdown
    assert markdown.count("## THÉRÈSE - ") == 4


async def test_la_route_d_export_ne_titre_plus_un_recu_recu_confirme(client, db_session):
    from app.models.entities import Conversation, Message

    conversation = Conversation(title="Facturation")
    db_session.add(conversation)
    await db_session.commit()
    db_session.add(Message(conversation_id=conversation.id, role="user", content="Fais-moi un Excel."))
    db_session.add(Message(conversation_id=conversation.id, role="assistant",
                           content="Document XLSX créé : Suivi.xlsx.", model=MODELE_RECU_CONFIRME))
    await db_session.commit()
    rep = await client.get(f"/api/chat/conversations/{conversation.id}/export?format=md")
    assert rep.status_code == 200, rep.text
    from app.services.skills import get_skills_registry

    chemin = get_skills_registry().output_dir / rep.json()["file_name"]
    texte = chemin.read_text(encoding="utf-8")
    assert "recu-confirme" not in texte
    assert "## THÉRÈSE - " in texte and "Document XLSX créé : Suivi.xlsx." in texte


# Point 4


async def test_la_fiche_lue_par_le_modele_porte_l_adresse_saisie(db_session):
    db_session.add(Contact(first_name="M. et Mme", last_name="Martin", phone="06 12 34 56 78",
                           email="martin@example.fr", address="12 rue des Lilas, 04100 Manosque"))
    await db_session.commit()
    rendu = json.loads(await execute_memory_tool("read_contact", {"query": "Martin"}, db_session))
    fiche = rendu["contacts"][0]
    assert fiche["adresse_postale"] == "12 rue des Lilas, 04100 Manosque"
    assert fiche["email"] == "martin@example.fr"
    assert fiche["phone"] == "06 12 34 56 78"


async def test_une_fiche_sans_adresse_le_dit_sans_rien_inventer(db_session):
    db_session.add(Contact(first_name="Paul", last_name="Durand"))
    await db_session.commit()
    rendu = json.loads(await execute_memory_tool("read_contact", {"query": "Durand"}, db_session))
    assert rendu["contacts"][0]["adresse_postale"] is None


# Point 3 (Karim, Hélène, Camille) : annonces dites deux fois. Le texte écrit
# avant l'appel d'outil ne repartait pas avec le message à tool_calls (BUG-108,
# contenu forcé à None) : la suite, second appel au modèle, ne savait pas qu'il
# était déjà affiché et le redisait. Il lui est rendu après les résultats.

import httpx  # noqa: E402
from app.services.consentements import enregistrer_accord  # noqa: E402
from app.services.providers.base import BaseProvider, ToolCall, ToolResult  # noqa: E402

from tests.test_091_ecran3 import CONTACT, PHRASE, _transport  # noqa: E402
from tests.test_t4_5_chemins_differes import texte_sse  # noqa: E402
from tests.test_t4_7_rfc import evenements, preparer  # noqa: E402

PREAMBULE = "Je te prépare la fiche de Claire Rossi. Voici le contenu envoyé à l'outil :"


def _texte_puis_outil(texte, nom, arguments):
    morceaux = [
        {"choices": [{"index": 0, "delta": {"content": texte}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "id": "appel-0", "type": "function",
             "function": {"name": nom, "arguments": json.dumps(arguments)}}]}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    return "".join("data: " + json.dumps(m) + "\n\n" for m in morceaux) + "data: [DONE]\n\n"


async def test_la_suite_d_un_appel_d_outil_sait_ce_qui_est_deja_affiche(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [_texte_puis_outil(PREAMBULE, "create_contact", CONTACT),
                texte_sse("Confirme la carte pour créer la fiche.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": PHRASE, "include_memory": False, "stream": True}))
    assert [e for e in ev if e.get("type") == "confirmation_required"], ev
    assert len(envois) == 2, envois
    suite = json.loads(envois[1])["messages"]
    appel = next(m for m in suite if m["role"] == "assistant" and m.get("tool_calls"))
    # BUG-108 tient : le message à tool_calls ne porte toujours pas de texte.
    assert appel["content"] is None
    resultat = next(m for m in suite if m["role"] == "tool")
    assert PREAMBULE in resultat["content"]
    assert "Ne le redis pas" in resultat["content"]
    # Ce qui est affiché ne change pas : le préambule une fois, puis la suite.
    texte = "".join(e.get("content", "") for e in ev if e.get("type") == "text")
    assert texte.count(PREAMBULE) == 1


def test_sans_texte_avant_l_appel_aucune_note():
    messages: list[dict] = []
    BaseProvider._append_openai_tool_turn(
        messages, "", [ToolCall(id="a", name="web_search", arguments={"query": "x"})],
        [ToolResult(tool_call_id="a", result="ok")])
    assert messages[-1]["content"] == "ok"


def test_texte_rejoue_par_le_fournisseur_aucune_note_en_double():
    """Mode reasoning de Mistral : le contenu brut est rejoué, le modèle le voit déjà."""
    messages: list[dict] = []
    BaseProvider._append_openai_tool_turn(
        messages, PREAMBULE, [ToolCall(id="a", name="web_search", arguments={})],
        [ToolResult(tool_call_id="a", result="ok")],
        assistant_content_brut=[{"type": "text", "text": PREAMBULE}])
    assert messages[0]["content"] == [{"type": "text", "text": PREAMBULE}]
    assert messages[-1]["content"] == "ok"


def test_plusieurs_resultats_une_seule_note_apres_le_dernier():
    messages: list[dict] = []
    BaseProvider._append_openai_tool_turn(
        messages, PREAMBULE,
        [ToolCall(id="a", name="web_search", arguments={}), ToolCall(id="b", name="web_search", arguments={})],
        [ToolResult(tool_call_id="a", result="un"), ToolResult(tool_call_id="b", result="deux")])
    assert messages[1]["content"] == "un"
    assert messages[2]["content"].startswith("deux\n\n[Note du logiciel")


# Point 5 (Nadia, Karim) : « Annuler » sur la carte d'accord des fiches laissait
# une conversation vide dans « Récents ». À la demande de l'écran, le moteur la
# retire, et seulement s'il n'y trouve plus aucun message.


async def _conversation_avec(db_session, *contenus):
    from app.models.entities import Conversation, Message

    conversation = Conversation(title="Souviens-toi que l'agence ferme le samedi")
    db_session.add(conversation)
    await db_session.commit()
    ids = []
    for role, contenu in contenus:
        message = Message(conversation_id=conversation.id, role=role, content=contenu)
        db_session.add(message)
        await db_session.commit()
        ids.append(message.id)
    return conversation.id, ids


async def test_annuler_retire_la_conversation_restee_vide(client, db_session):
    conv, (source,) = await _conversation_avec(db_session, ("user", "Souviens-toi que l'agence ferme le samedi."))
    rep = await client.delete(f"/api/chat/conversations/{conv}/messages/{source}/sans-reponse"
                              "?retirer_conversation_vide=true")
    assert rep.status_code == 200 and rep.json()["conversation_retiree"] is True
    assert conv not in [c["id"] for c in (await client.get("/api/chat/conversations")).json()]


async def test_une_conversation_qui_garde_des_messages_n_est_jamais_retiree(client, db_session):
    conv, (_, _, source) = await _conversation_avec(
        db_session, ("user", "Bonjour."), ("assistant", "Bonjour Nadia."), ("user", "Souviens-toi…"))
    rep = await client.delete(f"/api/chat/conversations/{conv}/messages/{source}/sans-reponse"
                              "?retirer_conversation_vide=true")
    assert rep.status_code == 200 and rep.json()["conversation_retiree"] is False
    messages = (await client.get(f"/api/chat/conversations/{conv}/messages")).json()
    assert [m["content"] for m in messages] == ["Bonjour.", "Bonjour Nadia."]


async def test_sans_la_demande_de_l_ecran_la_conversation_vide_reste(client, db_session):
    """Contrat du lot écran4 inchangé : la route seule ne retire que le message."""
    conv, (source,) = await _conversation_avec(db_session, ("user", "Souviens-toi…"))
    rep = await client.delete(f"/api/chat/conversations/{conv}/messages/{source}/sans-reponse")
    assert rep.status_code == 200 and rep.json()["conversation_retiree"] is False
    assert conv in [c["id"] for c in (await client.get("/api/chat/conversations")).json()]
