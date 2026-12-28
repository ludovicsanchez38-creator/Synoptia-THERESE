"""0.93, décisions du 17/12 (D-03 et D-07) : écrire après un document.

« Fais-moi le devis à partir de mes notes » était refusé, faute de pouvoir
garder l'origine. L'écriture s'ouvre par une carte validée champ par champ ;
la fiche garde son origine, et ne repart vers un fournisseur en ligne que sous
l'accord « documents ». Données inventées.
"""
import json
from datetime import UTC, datetime

import app.routers.chat as chat
import pytest
from app.models.entities import (
    Calendar,
    Contact,
    Conversation,
    Invoice,
    Message,
    OrigineDocumentaire,
    Task,
)
from app.services import origines_documentaires as od
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, ToolCall
from app.services.memory_tools import execute_read_contact
from app.services.provenance_documents import provenance
from app.services.tool_confirmations import cartes_du_fil, register_pending
from sqlmodel import select

from tests.test_092_accord_de_tache import FIL, _boucle, _contexte, _files_isolees  # noqa: F401

MISTRAL = LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-large-4-0")
DEVIS = {"contact_id": "c-fictif", "document_type": "devis", "notes": None, "lines": [
    {"description": "Pose de cloison", "quantity": 2, "unit_price_ht": 1800, "tva_rate": 10},
    {"description": "Peinture", "quantity": 30, "unit_price_ht": 21, "tva_rate": 10}]}
CONTACT = {"first_name": "Paul", "last_name": "Ferrier", "company": "Ferrier Bois"}


def accord(donne: bool = True) -> None:
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "mistral", donne or finalite == "llm", "3", [])


@pytest.fixture(autouse=True)
def _sans_masque():
    jeton = od._masquees.set(False), od._lues.set(None), od._documents.set(None)
    yield
    od._masquees.reset(jeton[0])
    od._lues.reset(jeton[1])
    od._documents.reset(jeton[2])


def _cartes(evenements):
    return [e["confirmation"] for e in evenements if e.get("type") == "confirmation_required"]


async def _joindre(session, fil=FIL, nom="notes-visite.md", **donnees):
    session.add(Conversation(id=fil, title="Visite"))
    await session.commit()
    session.add(Message(conversation_id=fil, role="user", content="Mes notes", extra_data=json.dumps(
        donnees or {"attachments": [{"path": f"/tmp/{nom}", "name": nom}]})))
    await session.commit()


async def _carte(session, outil, arguments, joindre=True):
    if joindre:
        await _joindre(session)
    evenements, modele = await _boucle([ToolCall(id="t1", name=outil, arguments=arguments)], [outil],
                                       contexte=_contexte(contient_documents=True), session=session)
    return _cartes(evenements), "".join(e.get("content") or "" for e in evenements if e.get("type") == "text"), modele


# --- La carte ---------------------------------------------------------------------------


@pytest.mark.parametrize("outil,arguments,champs", [
    ("create_invoice", DEVIS, ["contact_id", "document_type", "lines.0", "lines.1"]),
    ("create_contact", CONTACT, ["first_name", "last_name", "company"]),
    ("create_task", {"title": "Relancer Paul Ferrier", "due_date": "2027-01-05"}, ["title", "due_date"]),
    ("create_calendar_event", {"summary": "Visite", "start": "2027-01-05T10:00:00"}, None),
])
async def test_apres_un_document_la_carte_se_valide_champ_par_champ(db_session, outil, arguments, champs):
    accord()
    cartes, _, _ = await _carte(db_session, outil, arguments)
    assert [c["tool_name"] for c in cartes] == [outil]
    poses = cartes[0]["arguments"]["_champs_a_valider"]
    assert cartes[0]["arguments"]["_documents_d_origine"] == ["notes-visite.md"]
    assert poses == champs if champs else {"summary", "start"} <= set(poses)
    assert cartes_du_fil(FIL)[0]["arguments"]["_champs_a_valider"] == poses, "la carte reprise garde ses cases"


async def test_sans_document_la_carte_reste_celle_d_avant(db_session):
    accord()
    evenements, _ = await _boucle([ToolCall(id="t1", name="create_contact", arguments=CONTACT)], ["create_contact"],
                                  contexte=_contexte(), session=db_session)
    assert "_champs_a_valider" not in _cartes(evenements)[0]["arguments"]


async def test_un_document_que_rien_ne_nomme_ferme_l_ecriture(db_session):
    """Pas d'origine à garder : la règle d'avant reste (voir aussi tests/test_t4_7_provenance.py)."""
    accord()
    cartes, texte, _ = await _carte(db_session, "create_contact", CONTACT, joindre=False)
    assert cartes == [] and chat.REFUS_ECRITURE_APRES_DOCUMENT in texte


async def test_sans_l_accord_documents_l_ecriture_reste_fermee(db_session):
    accord(False)
    cartes, texte, _ = await _carte(db_session, "create_invoice", DEVIS)
    assert cartes == [] and chat.REFUS_ECRITURE_APRES_DOCUMENT in texte


async def test_un_agenda_connecte_reste_ferme_et_le_dit(db_session, monkeypatch):
    accord()
    db_session.add(Calendar(id="distant", account_id=None, summary="Agenda partagé", provider="caldav", primary=True))
    await db_session.commit()
    cartes, texte, modele = await _carte(db_session, "create_calendar_event",
                                         {"summary": "Visite", "start": "2027-01-05T10:00:00"})
    assert cartes == [] and chat.REFUS_AGENDA_DISTANT in texte
    assert "les autres outils restent" in modele.resultats[0][0].result


# --- La validation -----------------------------------------------------------------------


async def _valider(client, outil, arguments, champs, fil="fil-document"):
    portes = {**arguments, "_provenance_documents": "documents"}
    od.poser_les_champs(outil, portes, ["notes-visite.md"])
    identifiant = register_pending(outil, portes, fil)
    return identifiant, await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": identifiant, "approved": True, "conversation_id": fil, "champs_valides": champs})


async def test_un_champ_non_coche_n_enregistre_rien_et_garde_la_carte(client, db_session):
    identifiant, reponse = await _valider(client, "create_contact", CONTACT, ["first_name", "last_name"])
    assert reponse.status_code == 422 and "coche chaque champ" in reponse.text
    assert [c["confirmation_id"] for c in cartes_du_fil("fil-document")] == [identifiant]
    assert (await db_session.execute(select(Contact))).scalars().all() == []


async def test_la_fiche_validee_garde_son_origine(client, db_session):
    db_session.add(Conversation(id="fil-document", title="Notes de visite"))
    await db_session.commit()
    _, reponse = await _valider(client, "create_contact", CONTACT, ["first_name", "last_name", "company"])
    assert reponse.status_code == 200 and reponse.json()["status"] == "executed", reponse.text
    contact = (await db_session.execute(select(Contact))).scalars().one()
    origine = (await db_session.execute(select(OrigineDocumentaire))).scalars().one()
    assert (origine.entity_type, origine.entity_id, origine.conversation_id) == ("contact", contact.id, "fil-document")
    assert json.loads(origine.documents) == ["notes-visite.md"]
    recu = (await db_session.execute(select(Message).where(Message.role == "assistant"))).scalars().one()
    assert provenance(recu) == "documents", "le reçu cite la fiche : il suit la même règle"


async def test_le_devis_tire_des_notes_s_enregistre_avec_son_origine(client, db_session):
    db_session.add(Contact(id="c-fictif", first_name="Paul", last_name="Ferrier"))
    await db_session.commit()
    _, reponse = await _valider(client, "create_invoice", DEVIS,
                                ["contact_id", "document_type", "lines.0", "lines.1"])
    assert reponse.json()["status"] == "executed", reponse.text
    piece = (await db_session.execute(select(Invoice))).scalars().one()
    assert piece.total_ttc == pytest.approx(4653.0)
    assert await od.ids_documentaires(db_session, "invoice") == {piece.id}
    assert await od.ids_documentaires(db_session, "contact") == set(), "le client saisi à la main garde son origine"


async def test_la_tache_qui_suit_le_contact_garde_l_origine(client, db_session):
    portes = {**CONTACT, "_provenance_documents": "documents"}
    od.poser_les_champs("create_contact", portes, ["notes-visite.md"])
    identifiant = register_pending("create_contact", portes, "fil-document",
                                   tache_apres_contact={"title": "Rappeler Paul"})
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": identifiant, "approved": True, "conversation_id": "fil-document",
        "champs_valides": ["first_name", "last_name", "company"]})
    suite = reponse.json()["confirmation"]
    assert suite["tool_name"] == "create_task" and "title" in suite["arguments"]["_champs_a_valider"]
    assert suite["arguments"]["_documents_d_origine"] == ["notes-visite.md"]


async def test_sans_origine_pas_de_fiche(db_session, monkeypatch):
    def panne(*_a, **_k):
        raise RuntimeError("table illisible")

    monkeypatch.setattr(od, "insert", panne)
    with od.ecriture_documentaire("fil", ["notes-visite.md"]):
        db_session.add(Contact(first_name="Paul"))
        with pytest.raises(RuntimeError):
            await db_session.commit()
    await db_session.rollback()
    assert (await db_session.execute(select(Contact))).scalars().all() == []


# --- La relecture ------------------------------------------------------------------------


@pytest.fixture
async def fiches(db_session):
    db_session.add(Contact(id="main", first_name="Claire", last_name="Ferrier"))
    await db_session.commit()
    with od.ecriture_documentaire("fil", ["notes-visite.md"]):
        db_session.add_all([
            Contact(id="notes", first_name="Paul", last_name="Ferrier"),
            Task(id="tache", title="Relancer Paul", contact_id="notes"),
            Invoice(id="piece", invoice_number="FACT-2026-009", contact_id="main", document_type="facture",
                    status="sent", total_ttc=900.0, due_date=datetime(2027, 1, 15, tzinfo=UTC)),
        ])
        await db_session.commit()
    db_session.expunge_all()


async def _noms(session):
    rendu = json.loads(await execute_read_contact({"query": "Ferrier"}, session, scope="global"))
    return {c["display_name"] if "display_name" in c else str(c) for c in rendu["contacts"]}, rendu["count"]


async def test_sans_accord_la_fiche_ne_repart_pas(db_session, fiches):
    accord(False)
    assert od.masquer_sans_accord(MISTRAL)
    _, nombre = await _noms(db_session)
    assert nombre == 1
    assert await db_session.get(Contact, "notes") is None
    assert (await db_session.execute(select(Task))).scalars().all() == []
    note = await od.note_des_fiches_masquees(db_session, "invoice_totals")
    assert "1 devis ou facture créé à partir d'un document ne figure pas ici" in note and "FACT" not in note
    assert not await od.contexte_a_marquer(db_session)


async def test_le_moteur_dit_ce_qui_n_a_pas_ete_lu_une_seule_fois(db_session, fiches):
    accord(False)
    od.masquer_sans_accord(MISTRAL)
    appels = [ToolCall(id=f"t{i}", name=n, arguments=a) for i, (n, a) in enumerate(
        [("read_contact", {"query": "Paul Ferrier"}), ("search_invoices", {"query": "Ferrier"})])]
    evenements, modele = await _boucle(appels, ["read_contact", "search_invoices"], session=db_session)
    texte = "".join(e.get("content") or "" for e in evenements if e.get("type") == "text")
    assert texte.count(od.AVIS_DES_FICHES_MASQUEES) == 1
    assert all("RÉSULTAT INCOMPLET" in r.result for r in modele.resultats[0])


async def test_avec_l_accord_la_fiche_se_lit_et_marque_la_suite(db_session, fiches):
    accord()
    assert not od.masquer_sans_accord(MISTRAL)
    _, nombre = await _noms(db_session)
    assert nombre == 2 and await od.contexte_a_marquer(db_session)
    assert not await od.contexte_a_marquer(db_session), "une lecture ne marque qu'une fois"
    assert od.documents_du_tour() == ["notes-visite.md"]
    assert await od.note_des_fiches_masquees(db_session, "invoice_totals") is None


async def test_la_suite_du_fil_sait_nommer_le_document(db_session, fiches):
    """« Qui est Paul Ferrier ? », puis « crée la relance » : le document n'est
    pas joint à ce fil, son nom suit la fiche relue."""
    accord()
    db_session.add(Conversation(id="autre", title="Relances"))
    await db_session.commit()
    od.masquer_sans_accord(MISTRAL)
    await _noms(db_session)
    assert await chat._ecrire_reponse(db_session, Message(conversation_id="autre", role="assistant", content="Paul Ferrier."), True)
    od.masquer_sans_accord(MISTRAL)
    assert od.documents_du_tour() == []
    assert await od.documents_du_fil(db_session, "autre") == ["notes-visite.md"]


async def test_une_fiche_ordinaire_ne_marque_rien(db_session, fiches):
    accord()
    od.masquer_sans_accord(MISTRAL)
    await execute_read_contact({"query": "personne d'autre"}, db_session, scope="global")
    assert not await od.contexte_a_marquer(db_session)


async def test_l_accord_retire_ferme_la_relecture(db_session, fiches):
    accord()
    od.masquer_sans_accord(MISTRAL)
    assert (await _noms(db_session))[1] == 2
    accord(False)
    db_session.expunge_all()
    od.masquer_sans_accord(MISTRAL)
    assert (await _noms(db_session))[1] == 1


async def test_l_ecran_voit_tout_et_dit_l_origine(client, fiches):
    assert {c["id"] for c in (await client.get("/api/memory/contacts")).json()} == {"main", "notes"}
    dites = {i: (await client.get(f"/api/memory/origines/contact/{i}")).json() for i in ("main", "notes")}
    assert dites == {"main": {"documents": []}, "notes": {"documents": ["notes-visite.md"]}}


async def test_la_piece_dit_son_document(client, fiches):
    liste = (await client.get("/api/invoices/")).json()
    seule = (await client.get("/api/invoices/piece")).json()
    assert [p["documents_d_origine"] for p in [*liste, seule]] == [["notes-visite.md"]] * 2


async def test_l_index_suit_la_meme_regle(db_session, fiches, monkeypatch):
    class Index:
        async def async_search(self, **_k):
            return [{"type": "contact", "entity_id": i, "text": f"fiche {i}", "metadata": {"name": i}, "score": 0.9}
                    for i in ("main", "notes")]

    monkeypatch.setattr(chat, "get_qdrant_service", lambda: Index())
    # 0.94 : le texte vient de la fiche, relue en base, et non plus de la copie gardée par l'index.
    noms = {i: (await db_session.get(Contact, i)).display_name for i in ("main", "notes")}
    ferme = await chat._get_memory_context("Ferrier", session=db_session, inclure_fichiers=False)
    ouvert = await chat._get_memory_context("Ferrier", session=db_session, inclure_fichiers=True)
    assert noms["main"] in ferme and noms["notes"] not in ferme and not ferme.contient_documents
    assert noms["notes"] in ouvert and ouvert.contient_documents
    assert "fiche main" not in ouvert and "fiche notes" not in ouvert


# --- Les données ----------------------------------------------------------------------------


async def test_supprimer_la_fiche_oublie_son_origine(db_session, fiches):
    await db_session.delete(await db_session.get(Task, "tache"))
    await db_session.commit()
    assert await od.ids_documentaires(db_session, "task") == set()


async def test_l_export_dit_l_origine(client, fiches):
    donnees = (await client.get("/api/data/export")).json()
    assert {(o["entity_type"], o["entity_id"]) for o in donnees["origines_documentaires"]} == {
        ("contact", "notes"), ("task", "tache"), ("invoice", "piece")}


class _SansTable:
    """Une connexion à une base chiffrée sans la table : le pilote lève sa propre erreur, non traduite."""

    def __init__(self, texte: str) -> None:
        self.texte = texte

    def execute(self, _requete):
        import sqlcipher3

        raise sqlcipher3.dbapi2.OperationalError(self.texte)


def test_supprimer_une_fiche_ne_depend_pas_de_la_table_des_origines():
    od._oublier_l_origine(None, _SansTable("no such table: origines_documentaires"), Contact(id="c"))
    with pytest.raises(Exception, match="disk I/O error"):
        od._oublier_l_origine(None, _SansTable("disk I/O error"), Contact(id="c"))
