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
