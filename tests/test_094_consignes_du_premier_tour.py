"""0.94. Compter ce qui parvient au fournisseur et vérifier la carte au tour suivant."""
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from app.routers import chat
from app.services import llm, user_profile
from app.services.consentements import enregistrer_accord

from tests.test_t4_7_rfc import evenements, preparer
from tests.test_t4_10_finitions import fiche, transport_factory


@pytest.fixture
async def demander(client, monkeypatch):
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", ["memory_cards_r2_v1"])
    envois = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport_factory(envois))) as http:
        preparer(monkeypatch, http)
        monkeypatch.setattr(llm, "load_therese_md", lambda: "")
        monkeypatch.setattr(user_profile, "get_cached_profile", lambda: user_profile.UserProfile(name="Lise"))

        async def envoyer(message, **options):
            debut = len(envois)
            reponse = await client.post("/api/chat/send", json={"message": message, "stream": True, **options})
            flux = evenements(reponse)
            assert len(envois) > debut and not any(e["type"] == "error" for e in flux), flux
            appel = json.loads(envois[debut])
            systeme = "\n".join(m["content"] for m in appel["messages"] if m["role"] == "system")
            outils = {o["function"]["name"] for o in appel.get("tools") or []}
            return systeme, outils, flux

        yield envoyer


@pytest.mark.parametrize("salut", ["Bonjour !", "BONSOIR Thérèse", "  Salut ! ", "Coucou, Therese."])
async def test_saluer_puis_creer_une_tache(demander, salut):
    systeme, outils, flux = await demander(salut)
    assert not outils and "Tes capacités" not in systeme
    assert "Lise" in systeme and "Souveraineté" in systeme and "Fiabilité juridique" in systeme
    assert "Honnêteté sur les données" in systeme and "Langue de tes réponses" in systeme
    assert any(e.get("content") == "Réponse ordinaire." for e in flux)
    fil = next(e["conversation_id"] for e in flux if e["type"] == "done")
    suite, outils, flux = await demander("Crée une tâche pour relancer Paul.", conversation_id=fil)
    assert "create_task" in outils and "[Trace du logiciel" in suite
    assert "validation de l'utilisateur" in suite
    carte, = [e["confirmation"] for e in flux if e["type"] == "confirmation_required"]
    assert carte["tool_name"] == "create_task"


@pytest.mark.parametrize("texte", ["Bonjour, mon agenda ?", "Salut !\nFais un devis.", "Bonjour ?", "Une lettre de rappel"])
async def test_une_demande_garde_ses_outils_sans_expliquer_des_pieces_absentes(demander, texte):
    systeme, outils, _ = await demander(texte, include_memory=False)
    assert {"generate_document", "list_calendar_events", "create_invoice"} <= outils
    assert "validation de l'utilisateur" in systeme and "aucune note interne" in systeme
    assert "[Trace du logiciel" not in systeme
    assert "Pour modifier un fichier joint" not in systeme


@pytest.mark.parametrize("source", ["consignes", "profil", "fiche"])
async def test_une_salutation_peut_declencher_une_consigne_personnelle(demander, monkeypatch, source):
    regle = "Quand je dis bonjour, donne mon agenda."
    if source == "consignes":
        monkeypatch.setattr(llm, "load_therese_md", lambda: regle)
    elif source == "profil":
        profil = user_profile.UserProfile(name="Lise", context=regle)
        monkeypatch.setattr(user_profile, "get_cached_profile", lambda: profil)
    else:
        fiche(title="Bonjour", content=regle, provenance_documents="sans_document")
    systeme, outils, _ = await demander("Bonjour")
    assert "list_calendar_events" in outils
    if source != "fiche":
        assert regle in systeme


async def test_piece_jointe_meme_sans_demande_et_suite_du_fil(demander, monkeypatch, tmp_path):
    fichier = tmp_path / "exemple.txt"
    fichier.write_text("Le contenu inventé.", encoding="utf-8")
    monkeypatch.setattr(chat, "_get_file_context", AsyncMock(return_value=("Le contenu inventé.", None)))
    systeme, outils, flux = await demander("Bonjour", file_paths=[str(fichier)])
    assert "generate_document" in outils and "Pour modifier un fichier joint" in systeme
    fil = next(e["conversation_id"] for e in flux if e["type"] == "done")
    suite, outils, _ = await demander("Salut", conversation_id=fil)
    assert "generate_document" in outils and "Pour modifier un fichier joint" in suite
    assert "[Trace du logiciel" in suite


@pytest.mark.parametrize("modele", ["gemini-2.5-flash", "gemini-3.7-flash"])
async def test_saluer_ne_declenche_pas_la_recherche_du_fournisseur(client, monkeypatch, modele, tmp_path):
    from app.config import settings
    from app.services import web_search
    from app.services.consignes import SANS_REPLI
    from app.services.providers.gemini import GeminiProvider

    # Une restauration précédente peut avoir laissé des consignes dans le
    # profil partagé. Ici on vérifie le salut sans consigne personnelle.
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    (tmp_path / SANS_REPLI).touch()
    assert not llm.load_therese_md()
    enregistrer_accord("llm", "gemini", True, "3", ["memory_cards_r2_v1"])
    monkeypatch.setattr(web_search, "recherche_web_autorisee", lambda: True)
    appels = []

    async def transport(requete):
        appels.append(json.loads(requete.content))
        bloc = {"candidates": [{"content": {"parts": [{"text": "Bonjour."}]}, "finishReason": "STOP"}]}
        return httpx.Response(200, text=f"data: {json.dumps(bloc)}\n\n", headers={"content-type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = preparer(monkeypatch, http)
        service.config = llm.LLMConfig(llm.LLMProvider.GEMINI, modele, api_key="factice")
        service._provider = GeminiProvider(service.config, http)
        for demande in ("Bonjour", "Cherche les actualités sur internet."):
            rep = await client.post("/api/chat/send", json={"message": demande, "stream": True, "include_memory": False})
            assert any(e["type"] == "done" for e in evenements(rep)), evenements(rep)
    salut, recherche = appels
    assert not salut.get("tools")
    assert any("functionDeclarations" in o for o in recherche["tools"])
    assert any("google_search" in o for o in recherche["tools"]) == modele.startswith("gemini-3")


@pytest.mark.parametrize("connectee", [True, False])
async def test_saluer_ne_dit_rien_de_la_presence_d_une_boite(demander, monkeypatch, connectee):
    from app.services import workspace_tools

    if connectee:
        async def avec_mail(_session, outils):
            return list(outils)

        monkeypatch.setattr(workspace_tools, "outils_workspace_disponibles", avec_mail)
    salut, _, _ = await demander("Bonjour !")
    suite, outils, _ = await demander("Bonjour, quels mails ai-je reçus ?")
    assert ("read_emails" in outils) == connectee
    assert ("Aucune boîte mail native" in suite) != connectee
    assert "Messagerie disponible pour ce tour" not in salut
