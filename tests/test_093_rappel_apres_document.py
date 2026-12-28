"""0.93, Plateau (passe 3) : un rappel se pose aussi après un document.

Les clients importés d'un tableau gardent leur origine. Lire l'une de ces
fiches fermait « Rappelle-moi lundi d'appeler Yvan » dans une conversation
toute neuve, alors qu'une tâche, un devis ou un rendez-vous s'ouvraient.
Données inventées.
"""
import json
from datetime import date, timedelta

import app.routers.chat as chat
import httpx
from app.models.entities import Contact, Message, OrigineDocumentaire, Programmation
from app.services import origines_documentaires as od
from app.services.consentements import enregistrer_accord as chat_accord
from sqlmodel import select

from tests.test_092_accord_de_tache import _files_isolees  # noqa: F401
from tests.test_093_ecriture_apres_document import (  # noqa: F401
    _carte,
    _sans_masque,
    _valider,
    accord,
)

LUNDI = (date.today() + timedelta(days=6)).isoformat()
RAPPEL = {"type": "rappel", "texte": "Appeler Yvan", "date": LUNDI, "heure": "09:00"}


async def test_le_rappel_se_propose_apres_un_document(db_session):
    accord()
    cartes, texte, _ = await _carte(db_session, "programmer", RAPPEL)
    assert [c["tool_name"] for c in cartes] == ["programmer"]
    assert cartes[0]["arguments"]["_documents_d_origine"] == ["notes-visite.md"]
    assert chat.REFUS_ECRITURE_APRES_DOCUMENT not in texte


async def test_sans_l_accord_documents_le_rappel_reste_ferme(db_session):
    accord(False)
    cartes, texte, _ = await _carte(db_session, "programmer", RAPPEL)
    assert cartes == [] and chat.REFUS_ECRITURE_APRES_DOCUMENT in texte


async def test_le_rappel_valide_garde_son_origine(client, db_session):
    accord()
    _, reponse = await _valider(client, "programmer", RAPPEL, list(RAPPEL))
    assert reponse.status_code == 200, reponse.text
    pose = (await db_session.execute(select(Programmation))).scalars().one()
    assert (pose.texte, pose.le, pose.heure) == ("Appeler Yvan", LUNDI, "09:00")
    origine = (await db_session.execute(select(OrigineDocumentaire))).scalars().one()
    assert (origine.entity_type, origine.entity_id) == ("programmation", pose.id)
    assert json.loads(origine.documents) == ["notes-visite.md"]


async def test_un_rappel_non_coche_ne_se_pose_pas(client, db_session):
    accord()
    _, reponse = await _valider(client, "programmer", RAPPEL, ["texte"])
    assert reponse.status_code == 422
    assert (await db_session.execute(select(Programmation))).scalars().all() == []


async def test_une_fiche_importee_n_empeche_pas_le_rappel(db_session):
    """La fiche vient d'un tableau, la conversation est neuve : le document se nomme encore."""
    db_session.add(Contact(id="yvan", first_name="Yvan", last_name="Pradal"))
    db_session.add(OrigineDocumentaire(entity_type="contact", entity_id="yvan", documents='["clients.xlsx"]'))
    await db_session.commit()
    od.masquer(False)
    od.noter_lecture("contact", ["yvan"])
    assert await od.contexte_a_marquer(db_session)
    assert await od.documents_du_fil(db_session, None) == ["clients.xlsx"]
    assert "programmer" in od.OUTILS


async def test_un_extrait_retrouve_par_la_memoire_porte_le_nom_de_son_fichier(db_session, monkeypatch):
    """« Qu'est-ce que je dois payer ? » : un extrait d'un fichier joint la veille suffisait à refuser le rappel d'après."""
    class Index:
        async def async_search(self, **_):
            return [{"type": "file", "entity_id": "f1", "text": "Caution de 200 €", "score": 0.6,
                     "metadata": {"name": "contrat.docx", "chunk_index": 0, "total_chunks": 1}}]

    monkeypatch.setattr(chat, "get_qdrant_service", Index)
    for permis, attendu in ((True, ["contrat.docx"]), (False, [])):
        od.masquer(False)
        await chat._get_memory_context("Qu'est-ce que je dois payer ?", session=db_session, inclure_fichiers=permis)
        assert await od.documents_du_fil(db_session, None) == attendu


async def test_un_fichier_ouvert_par_le_modele_se_nomme(db_session):
    od.nommer_un_document("hors.docx")
    assert od.documents_du_tour() == [], "hors d'un tour, rien ne se note"
    od.masquer(False)
    for nom in ("notes.docx", "notes.docx", None, ""):
        od.nommer_un_document(nom)
    assert od.documents_du_tour() == ["notes.docx"]


async def test_le_fil_entier_garde_le_nom_du_document(client, db_session, monkeypatch):
    """« Qu'est-ce que je dois payer ? » puis « Rappelle-le-moi » : la mémoire avait rapporté des fiches
    clients importées d'un tableau, la réponse n'en gardait pas le nom et tout refusait ensuite."""
    from tests.test_t4_7_rfc import evenements, preparer
    from tests.test_t4_10_finitions import transport_factory

    db_session.add(Contact(id="yvan", first_name="Yvan", last_name="Pradal"))
    db_session.add(OrigineDocumentaire(entity_type="contact", entity_id="yvan", documents='["clients.xlsx"]'))
    await db_session.commit()

    async def recherche(**_):
        return [{"type": "contact", "entity_id": "yvan", "text": "Yvan Pradal", "score": 0.6, "metadata": {"name": "Yvan"}}]

    for finalite in ("llm", "documents"):
        chat_accord(finalite, "openai", True, "3", ["memory_cards_r2_v1"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport_factory([]))) as http:
        preparer(monkeypatch, http, recherche)
        # 0.94 : une question qui ne nomme personne n'emporte plus aucune fiche ; celle-ci nomme Yvan.
        premier = await client.post("/api/chat/send", json={"message": "Qu'est-ce que je dois à Yvan Pradal ?", "stream": True})
        fil = next(e for e in evenements(premier) if e.get("type") == "done")["conversation_id"]
        second = await client.post("/api/chat/send", json={"message": "Crée une tâche : relancer Paul demain.", "stream": True,
                                                            "conversation_id": fil, "include_memory": False})
    reponse = (await db_session.execute(select(Message).where(Message.conversation_id == fil, Message.role == "assistant")
                                        .order_by(Message.created_at, Message.id))).scalars().first()
    assert json.loads(reponse.extra_data)["documents_d_origine"] == ["clients.xlsx"]
    [carte] = [e["confirmation"] for e in evenements(second) if e.get("type") == "confirmation_required"]
    assert carte["arguments"]["_documents_d_origine"] == ["clients.xlsx"]
