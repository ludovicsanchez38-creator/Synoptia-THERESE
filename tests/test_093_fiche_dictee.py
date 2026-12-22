"""0.93, Plateau (passe 3) : une fiche mémoire dictée ne doit rien à un document.

« Note que Tom prend ses congés du 15 au 20 février » : la recherche en mémoire
avait rapporté au même tour un extrait de fichier. La fiche prenait l'origine
« documents », puis servait partout, et « Crée un projet » était refusé dans
toute conversation neuve. Données inventées.
"""
import json

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import Conversation, Message
from app.services.consentements import enregistrer_accord
from app.services.memory_cards import ecrire

from tests.test_t4_7_rfc import evenements, preparer
from tests.test_t4_10_finitions import fiche as poser_une_fiche
from tests.test_t4_10_finitions import transport_factory

DEMANDE = "Note que Tom prend ses congés du 15 au 20 février"
FICHE = {"kind": "fait", "title": "Congés de Tom", "subject": "congés tom", "content": "Tom prend ses congés du 15 au 20 février"}


async def _ecrire(fiche, documents):
    with get_sync_session() as s:
        s.add(Conversation(id="fil-note", title="Note"))
        s.commit()
        s.add(Message(id="m-note", conversation_id="fil-note", role="user", content=DEMANDE,
                      extra_data=json.dumps({"provenance_documents": "sans_document"})))
        s.commit()
    return await ecrire(fiche, automatique=True, conversation_id="fil-note", message_id="m-note", contient_documents=documents)


@pytest.mark.parametrize("fiche,documents,origine", [
    (FICHE, True, "sans_document"),
    # Le titre vient d'ailleurs : il a pu être lu dans le document.
    ({**FICHE, "title": "Congés de Tom, contrat Ferrier"}, True, "documents"),
    (FICHE, None, "inconnue"), (FICHE, False, "sans_document")])
async def test_ce_que_la_personne_a_dicte_est_a_elle(client, fiche, documents, origine):
    assert (await _ecrire(fiche, documents))["provenance_documents"] == origine


async def test_une_fiche_nee_d_un_document_ne_refuse_plus_une_tache(client, monkeypatch):
    """Elle se nomme sur la carte, qui se valide champ par champ : la garantie d'après un document."""
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", ["memory_cards_r2_v1"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport_factory([]))) as http:
        preparer(monkeypatch, http)
        poser_une_fiche(title="Relances de Paul", subject="relancer paul", content="Relancer Paul le lundi", kind="fait",
                        provenance_documents="documents")
        r = await client.post("/api/chat/send", json={"message": "Crée une tâche : relancer Paul demain.", "stream": True})
    [carte] = [e["confirmation"] for e in evenements(r) if e.get("type") == "confirmation_required"]
    assert carte["arguments"]["_documents_d_origine"] == ["fiche mémoire « Relances de Paul »"]
    assert carte["arguments"]["_champs_a_valider"] == ["title"]
