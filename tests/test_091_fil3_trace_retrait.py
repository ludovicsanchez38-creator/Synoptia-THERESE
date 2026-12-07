"""0.91 fil 3 (Karim, Camille, Kimi) : un fichier créé était nié après coup.

Après une confirmation, l'interface importe son reçu (« Document XLSX créé »,
refus du contrôle) par `/api/chat/cache-migration`, sans provenance : il est
« inconnue », donc retiré du contexte sans accord « documents ». Le modèle
relisait une carte annoncée, sous une trace qui sonnait comme un reproche
(« Écrire qu'une carte attend ne crée aucune carte »), et plus aucune suite :
Kimi écrivait que le classeur « n'a en réalité jamais été généré ».

Maintenant : le filtre décide seul, rien du message retiré ne part, et une
trace fixe du logiciel dit ce qui s'est passé à sa place.
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_sync_session
from app.models.entities import Conversation, Message, Preference
from app.routers import chat
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.provenance_documents import AVIS_HISTORIQUE
from app.services.providers.base import StreamEvent

PROSE_CARTE = ("Le classeur est prêt à être généré : valide la carte ci-dessus pour lancer la création "
               "du fichier Excel.")
RECU_FICHIER = "Document XLSX créé : Suivi de facturation - CONFIDENTIEL_FIL3.xlsx."
REFUS = ("Le classeur n'a pas été créé, il serait faux : Données!D15 =SUM(D13:D15) donne référence "
         "circulaire CONFIDENTIEL_FIL3. Aucun fichier n'a été créé.")


def _service(envois):
    async def transport(*args, **kwargs):
        envois.append(args)
        yield StreamEvent(type="text", content="Réponse suivante.")

    service = LLMService(LLMConfig(LLMProvider.OPENAI, "modele-fictif", api_key="factice"))
    service._provider = SimpleNamespace(stream=transport)
    service._ensure_provider = AsyncMock()
    return service


def _fil_envoye(envoi) -> list[tuple[str, str]]:
    """(rôle, contenu) des messages réellement passés au transport."""
    for arg in envoi:
        if isinstance(arg, list) and arg and isinstance(arg[0], dict) and "role" in arg[0]:
            return [(m["role"], m["content"] if isinstance(m["content"], str) else json.dumps(m["content"]))
                    for m in arg]
    raise AssertionError("aucune liste de messages dans l'envoi")


async def _fil_avec_recu_importe(client, recu: str, skill_files: list | None, documents: bool) -> str:
    enregistrer_accord("llm", "openai", True, "3", [])
    if documents:
        enregistrer_accord("documents", "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        conv = Conversation(title="Fil fictif")
        session.add(conv)
        session.commit()
        cid = conv.id
        for role, contenu, extra in (
            ("user", "Prépare-moi un classeur Excel de suivi de facturation.", {"provenance_documents": "sans_document"}),
            ("assistant", PROSE_CARTE, {"provenance_documents": "sans_document", "cartes_outils": ["generate_document"]}),
        ):
            session.add(Message(conversation_id=cid, role=role, content=contenu, extra_data=json.dumps(extra)))
            session.commit()
    local = {"id": "local-recu-fil3", "role": "assistant", "content": recu}
    if skill_files:
        local |= {"skillFiles": skill_files, "skillFile": skill_files[0]}
    # Ce que fait la sauvegarde continue de l'interface après « Confirmer ».
    rep = await client.post("/api/chat/cache-migration",
                            json={"conversations": [{"id": cid, "title": "Fil fictif", "messages": [local]}]})
    assert rep.status_code == 200
    return cid


FICHIER = [{"file_id": "f1", "file_name": "Suivi de facturation - CONFIDENTIEL_FIL3.xlsx", "format": "xlsx"}]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(("recu", "skill_files", "trace"), [
    (RECU_FICHIER, FICHIER, "fichier"),  # Karim
    (REFUS, None, "refus"),  # Camille
])
async def test_un_recu_retire_laisse_une_trace_fixe_et_rien_de_son_contenu(client, monkeypatch, stream, recu, skill_files, trace):
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = await _fil_avec_recu_importe(client, recu, skill_files, documents=False)
    rep = await client.post("/api/chat/send", json={
        "message": "Oui, mets-le dans un classeur Excel avec les formules.", "conversation_id": cid,
        "include_memory": False, "stream": stream, "disable_tools": True,
    })
    assert rep.status_code == 200
    fil = _fil_envoye(envois[-1])
    contenus = "\n".join(c for _, c in fil)
    # Le filtre retire toujours le reçu importé : aucun de ses mots ne part.
    assert "CONFIDENTIEL_FIL3" not in contenus and "D15" not in contenus
    # À sa place, la trace fixe, au même rang.
    roles_contenus = [(r, c) for r, c in fil if r != "system"]
    assert roles_contenus[2] == ("assistant", chat.TRACES_DE_RETRAIT[trace])
    assert roles_contenus[-1][1] == "Oui, mets-le dans un classeur Excel avec les formules."
    # La trace du tour de carte est un constat, sans la règle qui sonnait comme un reproche.
    assert roles_contenus[1] == ("assistant", f"{chat.TRACE_TOUR_DE_CARTE}\n{PROSE_CARTE}")
    assert "ne crée aucune carte" not in contenus
    # L'avis à l'écran reste dû : une partie du fil n'a pas été relue.
    assert AVIS_HISTORIQUE in rep.text or json.dumps(AVIS_HISTORIQUE)[1:-1] in rep.text


async def test_avec_l_accord_documents_le_recu_part_tel_quel_sans_trace(client, monkeypatch):
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = await _fil_avec_recu_importe(client, RECU_FICHIER, FICHIER, documents=True)
    rep = await client.post("/api/chat/send", json={
        "message": "Et maintenant ?", "conversation_id": cid, "include_memory": False,
        "stream": False, "disable_tools": True,
    })
    assert rep.status_code == 200
    contenus = [c for r, c in _fil_envoye(envois[-1]) if r != "system"]
    assert RECU_FICHIER in contenus
    assert not any(c.startswith("[Trace du logiciel : à ce tour") for c in contenus)


def test_la_trace_ne_depend_que_de_la_categorie():
    fichier = Message(conversation_id="c", role="assistant", content="n'importe quoi CONFIDENTIEL",
                      extra_data=json.dumps({"skill_files": FICHIER}))
    refus = Message(conversation_id="c", role="assistant", content="Rien n’a été enregistré. CONFIDENTIEL")
    reponse = Message(conversation_id="c", role="assistant", content="Le fichier temoin.txt dit CONFIDENTIEL")
    question = Message(conversation_id="c", role="user", content="Lis ce PDF CONFIDENTIEL")
    assert chat._trace_si_retire(fichier) == chat.TRACES_DE_RETRAIT["fichier"]
    assert chat._trace_si_retire(refus) == chat.TRACES_DE_RETRAIT["refus"]
    assert chat._trace_si_retire(reponse) == chat.TRACES_DE_RETRAIT["assistant"]
    assert chat._trace_si_retire(question) == chat.TRACES_DE_RETRAIT["user"]
    for trace in chat.TRACES_DE_RETRAIT.values():
        assert "CONFIDENTIEL" not in trace and trace.startswith("[Trace du logiciel : ")
