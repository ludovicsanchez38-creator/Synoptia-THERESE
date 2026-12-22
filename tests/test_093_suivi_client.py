"""0.93, décision du 17/12 (D-08) : « qu'a-t-on fait pour Delmas ? ».

La réponse était « rien n'a été produit » alors que le projet, la tâche, le
devis et la proposition Word existaient.
"""
import json
from datetime import UTC, datetime

import pytest
from app.models.entities import Contact, Conversation, Invoice, Message, Project, Task
from app.services.memory_tools import execute_read_contact


def _recu(conversation: str, fichier: str, contenu: str, documents: str | None = None) -> Message:
    message = Message(conversation_id=conversation, role="assistant", content="Document créé",
                      extra_data=json.dumps({"skill_files": [{"file_id": fichier, "file_name": fichier}], "contenu_de_l_appel": contenu}))
    if documents is not None:
        from app.services.provenance_documents import memoriser_provenance

        memoriser_provenance(message, documents == "documents")
    return message


@pytest.fixture
async def delmas(db_session):
    contact = Contact(first_name="Bastien", last_name="Delmas", company="Delmas Menuiserie")
    dossier = Project(name="Dossier confidentiel Vidal", scope="project", scope_id="ailleurs")
    db_session.add_all([contact, dossier])
    await db_session.commit()
    db_session.add_all([
        Conversation(id="fil", title="Préparer l'offre Delmas"),
        Conversation(id="fil-dossier", title="Vidal", project_id=dossier.id, memory_scope="project"),
        Project(name="Atelier Delmas", contact_id=contact.id), Project(name="Rénovation Delmas"),
        Task(title="Tâche du dossier Vidal", contact_id=contact.id, project_id=dossier.id),
        Task(title="Relancer Bastien Delmas", contact_id=contact.id, due_date=datetime(2026, 12, 24, tzinfo=UTC)),
        Invoice(invoice_number="DEV-2026-007", contact_id=contact.id, document_type="devis", total_ttc=5907.0,
                due_date=datetime(2027, 1, 15, tzinfo=UTC), status="sent"),
    ])
    await db_session.commit()
    db_session.add_all([
        _recu("fil", "Proposition Delmas_4c7dcd24.docx", "# Proposition", "sans"),
        _recu("fil", "Budget_aaaaaaaa.xlsx", "| Client | Total |\n| Delmas Menuiserie | 5 907 € |", "sans"),
        _recu("fil", "Menu de Noël_bbbbbbbb.docx", "# Menu", "sans"),
        _recu("fil", "Contrat Delmas signé_cccccccc.docx", "# Contrat", "documents"),
        _recu("fil-dossier", "Note Delmas interne_dddddddd.docx", "# Note", "sans"),
    ])
    await db_session.commit()
    return contact, dossier


async def _suivi(db_session, **perimetre) -> dict:
    rendu = json.loads(await execute_read_contact({"query": "Delmas"}, db_session, **perimetre))
    assert rendu["found"] and "Ne dis que rien n'a ete produit" in rendu["consigne"]
    return rendu["contacts"][0]["realisations"]


@pytest.mark.asyncio
async def test_le_suivi_dit_ce_qui_a_ete_produit(db_session, delmas):
    suivi = await _suivi(db_session, scope="global")
    assert {p["nom"]: p.get("rattachement") for p in suivi["projets"]} == {
        "Atelier Delmas": None, "Rénovation Delmas": "par le nom"}
    assert suivi["taches"][0] | {"creee_le": None} == {
        "titre": "Relancer Bastien Delmas", "statut": "à faire", "echeance": "2026-12-24", "creee_le": None}
    assert suivi["devis_et_factures"][0]["numero"] == "DEV-2026-007"
    assert {d["fichier"] for d in suivi["documents"]} == {"Proposition Delmas.docx", "Budget.xlsx"}


@pytest.mark.asyncio
async def test_les_cloisons_tiennent(db_session, delmas):
    texte = json.dumps(await _suivi(db_session, scope="global"), ensure_ascii=False)
    assert "Note Delmas interne" not in texte and "Vidal" not in texte, "un dossier ne se lit pas du dehors"
    assert "Contrat Delmas" not in texte and texte.count("documents_issus_de_pieces_jointes") == 1
    assert "Menu de Noël" not in texte


@pytest.mark.asyncio
async def test_un_contact_sans_rien_a_un_suivi_vide(db_session):
    db_session.add(Contact(first_name="Ana", last_name="Roy"))
    db_session.add(Conversation(id="f", title="x"))
    await db_session.commit()
    db_session.add(_recu("f", "Plan Royaume_eeeeeeee.docx", "le Roy", "sans"))
    await db_session.commit()
    rendu = json.loads(await execute_read_contact({"query": "Roy"}, db_session, scope="global"))
    assert rendu["contacts"][0]["realisations"] == {}, "un nom trop court ne prouve rien"


@pytest.mark.asyncio
async def test_un_suivi_en_panne_laisse_la_fiche(db_session, delmas, monkeypatch):
    from app.services import memory_tools

    async def panne(*_a, **_k):
        raise RuntimeError("base occupée")

    monkeypatch.setattr(memory_tools, "realisations", panne)
    fiche = json.loads(await execute_read_contact({"query": "Delmas"}, db_session, scope="global"))["contacts"][0]
    assert fiche["company"] == "Delmas Menuiserie" and "indisponible" in fiche["realisations"]


@pytest.mark.asyncio
async def test_un_projet_ne_dans_une_autre_conversation_se_nomme_sauf_depuis_un_autre_projet(db_session, delmas):
    """La fiche et le projet créés au même tour : la fiche est au carnet, le projet reste dans sa
    conversation. Décision de Ludo du 22/12 : il se nomme partout, sauf depuis un autre projet."""
    contact, _ = delmas
    db_session.add(Project(name="Verrière discrète", contact_id=contact.id, scope="conversation", scope_id="fil"))
    await db_session.commit()
    for fil in ("un-autre-fil", "fil"):
        lu = await _suivi(db_session, scope="global", conversation_id=fil)
        assert "Verrière discrète" in {p["nom"] for p in lu["projets"]}
        assert "projets_nes_dans_d_autres_conversations" not in lu
    dossier = await _suivi(db_session, scope="project", scope_id="un-autre-projet", conversation_id="un-autre-fil")
    assert dossier["projets_nes_dans_d_autres_conversations"].startswith("1 :")
    assert "Verrière" not in json.dumps(dossier, ensure_ascii=False)
