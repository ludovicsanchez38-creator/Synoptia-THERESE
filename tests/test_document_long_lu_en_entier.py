"""Plan 0.91, point 17 duodecies bis : un document long lu jusqu'au bout.

Bernard, consultant RH (campagne du 06/12, Mistral Large) joint l'accord
d'entreprise d'un client : 33 pages, 85 618 caractères. THÉRÈSE n'en reçoit
que les 15 000 premiers caractères (8 pages), sans le dire ; `read_file`
s'arrête à 10 000 sans moyen de lire la suite ; et au quatrième message la
pièce jointe n'est plus transmise du tout. L'annexe des primes (page 31) et
l'exception de Valence (page 32) restent hors d'atteinte, et une réponse
fausse en découle.

Contrat de la 0.91 :
- la part de la fenêtre du modèle fixe ce qu'un document peut occuper : un
  modèle de 128 000 jetons reçoit l'accord de 33 pages en entier ;
- un document qui dépasse est coupé à une limite de page, l'utilisateur lit
  « J'ai lu les pages 1 à N sur 33 », et le modèle sait lire la suite avec
  `read_file` (paramètre `page`) ;
- le document joint reste transmis dans la suite de la conversation ;
- un modèle local garde ses bornes historiques (sa vraie fenêtre est souvent
  de 8 192 jetons).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import Conversation, FileMetadata, Message, Preference
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.file_parser import extract_text
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.memory_tools import execute_memory_tool
from app.services.providers.openai import OpenAIProvider
from reportlab.pdfgen.canvas import Canvas

from tests.test_t4_5_pieces_anciennes import texte_sse

NB_PAGES = 33
BAREME_P31 = "BAREME_PRIMES_ANNEXE_2_PAGE_31"
VALENCE_P32 = "EXCEPTION_VALENCE_ANNEXE_3_PAGE_32"
TELETRAVAIL_P13 = "ARTICLE_12_TELETRAVAIL_PAGE_13"


def _accord_de_33_pages(chemin: Path) -> Path:
    """Un accord synthétique : 33 pages d'environ 2 600 caractères."""
    document = Canvas(str(chemin))
    for page in range(1, NB_PAGES + 1):
        document.setFont("Helvetica", 7)
        lignes = [
            f"Accord TRV 2026, page {page}, alinéa {ligne} : durée du travail, "
            "repos compensateur et primes."
            for ligne in range(32)
        ]
        if page == 13:
            lignes[5] = TELETRAVAIL_P13
        if page == 31:
            lignes[5] = BAREME_P31
        if page == 32:
            lignes[5] = VALENCE_P32
        for numero, ligne in enumerate(lignes):
            document.drawString(30, 810 - numero * 24, ligne)
        document.showPage()
    document.save()
    return chemin


def _contenu_enveloppe(brut: str) -> dict[str, Any]:
    debut = "[Source: fichier]\n"
    fin = "\n[End fichier]"
    assert brut.startswith(debut), brut[:200]
    assert brut.endswith(fin), brut[-200:]
    return json.loads(brut[len(debut):-len(fin)])


def _config_128k() -> LLMConfig:
    return LLMConfig(LLMProvider.MISTRAL, "mistral-large-2512", api_key="factice", context_window=128_000)


@pytest.fixture()
def accord(tmp_path: Path) -> Path:
    chemin = _accord_de_33_pages(tmp_path / "Accord d'entreprise TRV 2026.pdf")
    texte = extract_text(chemin)
    assert texte is not None
    assert texte.count("--- Page ") == NB_PAGES
    # Le cas de Bernard : bien plus que 15 000 caractères, bien moins qu'une fenêtre.
    assert 70_000 < len(texte) < 100_000, len(texte)
    return chemin


# ---------------------------------------------------------------------------
# Le budget suit la fenêtre du modèle
# ---------------------------------------------------------------------------


class TestLeBudgetSuitLaFenetre:
    def test_un_modele_de_128k_recoit_un_accord_de_33_pages(self):
        from app.services.lecture_documents import budget_documents

        assert budget_documents(_config_128k()) >= 100_000

    def test_un_modele_local_garde_ses_bornes_historiques(self):
        from app.services.lecture_documents import (
            BUDGET_LOCAL_DOCUMENT,
            budget_documents,
            taille_partie_lecture,
        )

        local = LLMConfig(LLMProvider.OLLAMA, "qwen3:8b")
        assert budget_documents(local) == BUDGET_LOCAL_DOCUMENT == 15_000
        assert taille_partie_lecture(local) == 10_000

    def test_une_tres_grande_fenetre_ne_fait_pas_exploser_le_cout(self):
        from app.services.lecture_documents import PLAFOND_DOCUMENTS, budget_documents

        enorme = LLMConfig(LLMProvider.MISTRAL, "mistral-large-4-0", api_key="factice")
        assert enorme.context_window >= 1_000_000
        assert budget_documents(enorme) == PLAFOND_DOCUMENTS

    def test_sans_configuration_les_bornes_historiques(self):
        from app.services.lecture_documents import BUDGET_LOCAL_DOCUMENT, budget_documents

        assert budget_documents(None) == BUDGET_LOCAL_DOCUMENT


# ---------------------------------------------------------------------------
# La coupe tombe sur une page et se dit
# ---------------------------------------------------------------------------


class TestLaCoupeSeDit:
    def test_la_coupe_tombe_entre_deux_pages_et_les_compte(self, accord):
        from app.services.lecture_documents import couper_document

        texte = extract_text(accord)
        extrait = couper_document(texte, 30_000)

        assert not extrait.complet
        assert extrait.premiere_page == 1
        assert extrait.total_pages == NB_PAGES
        assert 5 <= extrait.derniere_page < NB_PAGES
        assert extrait.contenu.rstrip().endswith(".")  # page entière, pas une ligne coupée
        assert f"--- Page {extrait.derniere_page + 1} ---" not in extrait.contenu
        assert extrait.page_suivante == extrait.derniere_page + 1

    def test_l_avis_visible_dit_les_pages_lues(self, accord):
        from app.services.lecture_documents import avis_de_lecture, couper_document

        extrait = couper_document(extract_text(accord), 30_000)
        avis = avis_de_lecture(extrait, accord.name)

        assert avis.startswith(f"J'ai lu les pages 1 à {extrait.derniere_page} sur 33 ")
        assert accord.name in avis

    def test_un_document_sans_pages_dit_la_part_lue(self):
        from app.services.lecture_documents import avis_de_lecture, couper_document

        extrait = couper_document("Paragraphe du contrat.\n\n" * 2_000, 12_000)
        avis = avis_de_lecture(extrait, "contrat.docx")

        assert not extrait.complet
        assert extrait.total_pages is None
        assert "J'ai lu le début de « contrat.docx »" in avis
        assert "%" in avis

    def test_un_document_entier_n_a_pas_d_avis(self, accord):
        from app.services.lecture_documents import avis_de_lecture, couper_document

        extrait = couper_document(extract_text(accord), 200_000)
        assert extrait.complet
        assert avis_de_lecture(extrait, accord.name) is None


# ---------------------------------------------------------------------------
# read_file lit la suite
# ---------------------------------------------------------------------------


async def _indexer(session, chemin: Path, conversation_id: str | None = None) -> str:
    fichier = FileMetadata(
        path=str(chemin), name=chemin.name, extension=".pdf", mime_type="application/pdf",
        size=chemin.stat().st_size, chunk_count=110,
        scope="conversation" if conversation_id else "global", scope_id=conversation_id,
    )
    session.add(fichier)
    await session.commit()
    return fichier.id


class TestReadFileLitLaSuite:
    @pytest.mark.asyncio
    async def test_read_file_lit_a_partir_d_une_page(self, db_session, accord):
        identifiant = await _indexer(db_session, accord)
        local = LLMConfig(LLMProvider.OLLAMA, "qwen3:8b")

        brut = await execute_memory_tool(
            "read_file", {"file_id": identifiant, "page": 31}, db_session, llm_config=local,
        )
        resultat = _contenu_enveloppe(brut)

        assert resultat["found"] is True
        assert BAREME_P31 in resultat["contenu"]
        assert VALENCE_P32 in resultat["contenu"]
        assert TELETRAVAIL_P13 not in resultat["contenu"]
        assert resultat["pages"] == "31 à 33 sur 33"
        assert resultat["tronque"] is False

    @pytest.mark.asyncio
    async def test_read_file_donne_la_suite_a_relire(self, db_session, accord):
        identifiant = await _indexer(db_session, accord)
        local = LLMConfig(LLMProvider.OLLAMA, "qwen3:8b")

        premiere = _contenu_enveloppe(await execute_memory_tool(
            "read_file", {"file_id": identifiant}, db_session, llm_config=local,
        ))
        assert premiere["tronque"] is True
        suite = premiere["suite"]
        assert suite["page"] > 1

        lus = [premiere["contenu"]]
        for _ in range(NB_PAGES):
            partie = _contenu_enveloppe(await execute_memory_tool(
                "read_file", {"file_id": identifiant, **suite}, db_session, llm_config=local,
            ))
            lus.append(partie["contenu"])
            if not partie.get("suite"):
                break
            suite = partie["suite"]
        tout = "\n".join(lus)
        # Toutes les pages, sans trou.
        for page in range(1, NB_PAGES + 1):
            assert f"page {page}, alinéa 0" in tout, page

    @pytest.mark.asyncio
    async def test_un_modele_de_128k_lit_l_accord_en_une_fois(self, db_session, accord):
        enregistrer_accord("documents", "mistral", True, "3", [])
        identifiant = await _indexer(db_session, accord)

        resultat = _contenu_enveloppe(await execute_memory_tool(
            "read_file", {"file_id": identifiant}, db_session, llm_config=_config_128k(),
        ))

        assert resultat["tronque"] is False
        assert BAREME_P31 in resultat["contenu"] and VALENCE_P32 in resultat["contenu"]

    @pytest.mark.asyncio
    async def test_une_page_hors_document_se_dit(self, db_session, accord):
        identifiant = await _indexer(db_session, accord)

        brut = await execute_memory_tool(
            "read_file", {"file_id": identifiant, "page": 40}, db_session,
            llm_config=LLMConfig(LLMProvider.OLLAMA, "qwen3:8b"),
        )
        resultat = json.loads(brut)
        assert resultat["found"] is False
        assert "33 pages" in resultat["message"]

    def test_l_outil_annonce_la_lecture_par_page(self):
        from app.services.memory_tools import READ_FILE_TOOL

        proprietes = READ_FILE_TOOL["function"]["parameters"]["properties"]
        assert proprietes["page"]["type"] == "integer"
        assert proprietes["debut"]["type"] == "integer"
        assert READ_FILE_TOOL["function"]["parameters"]["required"] == ["file_id"]


# ---------------------------------------------------------------------------
# La pièce jointe suit la conversation
# ---------------------------------------------------------------------------


class TestLaPieceJointeSuitLaConversation:
    @pytest.mark.asyncio
    async def test_le_document_joint_au_premier_message_est_encore_la_au_dixieme(
        self, db_session, tmp_path,
    ):
        conversation = Conversation(id="conv-accord-long", title="Accord")
        db_session.add(conversation)
        fichier = tmp_path / "accord.txt"
        fichier.write_text("contenu", encoding="utf-8")
        db_session.add(Message(
            conversation_id=conversation.id, role="user", content="Voici l'accord.",
            extra_data=json.dumps({"attachments": [{"path": str(fichier), "name": fichier.name}]}),
        ))
        await db_session.commit()
        for numero in range(2, 11):
            db_session.add(Message(conversation_id=conversation.id, role="user", content=f"Question {numero}"))
            await db_session.commit()

        rejoues, manquants = await chat._pieces_jointes_recentes(conversation.id, db_session, deja_fournis=[])

        assert str(fichier) in rejoues, "la pièce jointe disparaît au fil de la conversation"
        assert not manquants


# ---------------------------------------------------------------------------
# Bout en bout : ce que le fournisseur reçoit vraiment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stream", [False, True], ids=["reponse-complete", "flux-chat"])
async def test_l_accord_de_33_pages_arrive_entier_et_reste_au_quatrieme_message(
    client, monkeypatch, accord, stream,
):
    qdrant = SimpleNamespace(async_add_memories=AsyncMock())
    monkeypatch.setattr(indexation, "get_qdrant_service", lambda: qdrant)
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        session.commit()

    corps_fournisseur: list[str] = []

    async def transport(requete):
        corps_fournisseur.append(json.dumps(json.loads(requete.content), ensure_ascii=False))
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, text=texte_sse("Réponse simulée")
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        config = LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice", context_window=128_000)
        service = LLMService(config)
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        indexe = await client.post("/api/files/index", json={"path": str(accord)})
        assert indexe.status_code == 200, indexe.text

        async def envoyer(message, **champs):
            reponse = await client.post("/api/chat/send", json={
                "message": message, "stream": stream, "include_memory": False,
                "disable_tools": True, **champs,
            })
            assert reponse.status_code == 200, reponse.text
            if stream:
                evenements = [
                    json.loads(ligne[6:]) for ligne in reponse.text.splitlines()
                    if ligne.startswith("data: ") and ligne != "data: [DONE]"
                ]
                assert not any(e["type"] == "error" for e in evenements), evenements
                avis = [e["content"] for e in evenements if e["type"] == "notice"]
                return next(e["conversation_id"] for e in evenements if e["type"] == "done"), avis
            donnees = reponse.json()
            return donnees["conversation_id"], donnees.get("avis") or []

        conversation, avis = await envoyer("Voici l'accord, lis-le.", file_paths=[str(accord)])
        assert BAREME_P31 in corps_fournisseur[-1], "l'annexe 2 (page 31) n'est pas transmise"
        assert VALENCE_P32 in corps_fournisseur[-1], "l'annexe 3 (page 32) n'est pas transmise"
        assert not [a for a in avis if "J'ai lu les pages" in a], avis

        for question in ("Que dit l'article 9 ?", "Et l'article 12 ?", "Le mécanicien de Valence relève-t-il de l'article 9 ?"):
            await envoyer(question, conversation_id=conversation)
        assert len(corps_fournisseur) == 4
        assert VALENCE_P32 in corps_fournisseur[-1], (
            "au quatrième message, le document joint au premier n'est plus transmis"
        )
        assert TELETRAVAIL_P13 in corps_fournisseur[-1]


@pytest.mark.parametrize("stream", [False, True], ids=["reponse-complete", "flux-chat"])
async def test_un_document_qui_depasse_est_annonce_a_l_ecran(client, monkeypatch, accord, stream):
    """Fenêtre étroite (32 000 jetons) : la coupe se voit, page comprise."""
    qdrant = SimpleNamespace(async_add_memories=AsyncMock())
    monkeypatch.setattr(indexation, "get_qdrant_service", lambda: qdrant)
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        session.commit()

    corps_fournisseur: list[str] = []

    async def transport(requete):
        corps_fournisseur.append(json.dumps(json.loads(requete.content), ensure_ascii=False))
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, text=texte_sse("Réponse simulée")
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        config = LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice", context_window=32_000)
        service = LLMService(config)
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        indexe = await client.post("/api/files/index", json={"path": str(accord)})
        assert indexe.status_code == 200, indexe.text
        file_id = indexe.json()["id"]

        reponse = await client.post("/api/chat/send", json={
            "message": "Lis l'accord.", "stream": stream, "include_memory": False,
            "disable_tools": True, "file_paths": [str(accord)],
        })
        assert reponse.status_code == 200, reponse.text
        if stream:
            avis = [
                json.loads(ligne[6:])["content"] for ligne in reponse.text.splitlines()
                if ligne.startswith("data: ") and ligne != "data: [DONE]"
                and json.loads(ligne[6:])["type"] == "notice"
            ]
        else:
            avis = reponse.json().get("avis") or []

        lus = [a for a in avis if a.startswith("J'ai lu les pages 1 à ")]
        assert lus, avis
        assert " sur 33 " in lus[0] and accord.name in lus[0]
        # Le modèle sait où reprendre, hors de l'enveloppe du fichier.
        assert file_id in corps_fournisseur[-1]
        assert "read_file" in corps_fournisseur[-1]
        assert VALENCE_P32 not in corps_fournisseur[-1]


# ---------------------------------------------------------------------------
# La route de contenu se lit jusqu'au bout (files.py)
# ---------------------------------------------------------------------------


async def test_la_route_de_contenu_se_lit_par_parties_jusqu_au_bout(client, monkeypatch, accord):
    """`GET /api/files/{id}/content` coupait à 10 000 caractères sans suite."""
    qdrant = SimpleNamespace(async_add_memories=AsyncMock())
    monkeypatch.setattr(indexation, "get_qdrant_service", lambda: qdrant)
    indexe = await client.post("/api/files/index", json={"path": str(accord)})
    assert indexe.status_code == 200, indexe.text
    file_id = indexe.json()["id"]
    texte = extract_text(accord)

    premiere = (await client.get(f"/api/files/{file_id}/content")).json()
    # Compatibilité : sans paramètre, la première partie garde sa taille.
    assert premiere["content"] == texte[:10_000]
    assert premiere["truncated"] is True
    assert premiere["total"] == len(texte)
    assert premiere["suite"] == 10_000

    lu = premiere["content"]
    suite = premiere["suite"]
    while suite is not None:
        partie = (await client.get(f"/api/files/{file_id}/content", params={"debut": suite, "taille": 30_000})).json()
        lu += partie["content"]
        suite = partie["suite"]
    assert lu == texte
    assert VALENCE_P32 in lu

    trop = await client.get(f"/api/files/{file_id}/content", params={"taille": 10_000_000})
    assert trop.status_code == 422
