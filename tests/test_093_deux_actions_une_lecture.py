"""0.93 : « Réponds à Lucas que c'est d'accord et note dans mes tâches de préparer la convention ».

La tâche se préparait pendant que le modèle cherchait le mail ; la réponse, prête au tour suivant,
disparaissait sans carte et sans phrase. Une autre action que celles déjà en carte garde la sienne ;
un modèle qui se répète s'arrête comme avant (BUG-121). Personnes et adresses inventées."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.services import workspace_tools
from app.services.email.base_provider import EmailMessageDTO
from app.services.providers.base import LLMProvider

from tests.test_092_relance_annoncee_sans_outil import CONTACT, PROJET, _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

TACHE = {"title": "Préparer la convention", "due_date": "2027-02-15"}
MAIL = {"to": "lucas@exemple.test", "subject": "Votre stage", "body": "C'est d'accord."}
RENDEZ_VOUS = {"summary": "Visite", "start": "2027-01-12T10:00:00", "end": "2027-01-12T11:00:00"}
RAPPEL = {"type": "rappel", "date": "2027-01-12", "heure": "09:00", "texte": "Appeler Lucas"}


@pytest.fixture(autouse=True)
async def boite(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email="atelier@exemple.test", provider="imap", imap_host="i.test",
                                 imap_password="fictif", smtp_host="s.test"))
    fournisseur = MagicMock()
    recu = EmailMessageDTO(id="m1", subject="Stage", from_email="lucas@exemple.test", to_emails=["atelier@exemple.test"],
                           body_plain="Est-ce possible chez vous ?", message_id="<m1@exemple.test>", date=datetime.now(UTC))
    fournisseur.list_messages = AsyncMock(return_value=([recu], None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [], False))
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


def outils(*appels):
    return flux_outils(LLMProvider.SYNTHETIC, list(appels))


@pytest.mark.parametrize("premier,suite", [
    ([("search_emails", {"query": "lucas"}), ("create_task", TACHE)], ("send_email", MAIL)),
    ([("create_task", TACHE)], ("create_calendar_event", RENDEZ_VOUS)),
    ([("create_project", PROJET)], ("programmer", RAPPEL)),
    ([("send_email", MAIL)], ("create_calendar_event", RENDEZ_VOUS)),
    ([("create_calendar_event", RENDEZ_VOUS)], ("send_email", MAIL)),
    ([("programmer", RAPPEL)], ("create_project", PROJET)),
])
async def test_l_action_du_second_tour_a_sa_carte(client, monkeypatch, premier, suite):
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais les deux choses, l'une puis l'autre.", [
        outils(*premier), outils(suite), flux_texte("Tout attend ta confirmation.")])
    assert set(cartes) == {premier[-1][0], suite[0]}


async def test_une_lecture_entre_deux_actions_ne_perd_pas_la_seconde(client, monkeypatch):
    _, cartes, _ = await _jouer(client, monkeypatch, "Note la convention et réponds à Lucas.", [
        outils(("search_emails", {"query": "lucas"}), ("create_task", TACHE)),
        outils(("read_emails", {"query": "from:lucas@exemple.test", "max_results": 1})),
        outils(("send_email", MAIL)), flux_texte("C'est prêt.")])
    assert set(cartes) == {"create_task", "send_email"}


async def test_un_modele_qui_reecrit_le_meme_mail_n_a_qu_une_carte(client, monkeypatch):
    def mail(n):
        return outils(("send_email", MAIL | {"body": f"Version {n}"}))
    appels, cartes, _ = await _jouer(client, monkeypatch, "Réponds à Lucas et note la convention.", [
        outils(("create_task", TACHE)), *(mail(n) for n in range(6))])
    fil = cartes["send_email"]["conversation_id"]
    attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert sorted(c["tool_name"] for c in attente) == ["create_task", "send_email"]
    assert len(appels) == 3


async def test_apres_une_recherche_a_confirmer_rien_ne_part_en_avance(client, monkeypatch):
    """La carte attend ses résultats : le mail qui en dépend ne se prépare pas sans eux."""
    _, cartes, _ = await _jouer(client, monkeypatch, "Cherche le prix du cuivre sur internet et envoie-le à Lucas.", [
        outils(("web_search", {"query": "prix du cuivre"})), outils(("send_email", MAIL)), flux_texte("Voilà.")])
    assert "send_email" not in cartes


async def test_le_devis_d_un_nouveau_client_reste_attache_a_sa_fiche(client, monkeypatch):
    ligne = {"description": "Pose", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20}
    devis = {"document_type": "devis", "lines": [ligne], "lier_au_contact_en_attente": True}
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais un devis pour Paul Ferrier, pose à 100 €.", [
        outils(("create_contact", CONTACT)), outils(("create_invoice", devis)), flux_texte("C'est prêt.")])
    assert "create_contact" in cartes and "create_invoice" not in cartes


@pytest.mark.parametrize("posees,attendu", [
    ({"abc__search_records"}, ["read_emails", "create_contact"]), ({"web_search"}, []), ({"abc__search_records", "web_search"}, []),
    ({"create_contact"}, ["read_emails"])])
def test_une_lecture_de_connecteur_en_carte_n_arrete_pas_la_demande(posees, attendu):
    """« Fais une fiche pour Sophie avec tout ce que tu trouves » s'arrêtait sur une carte Odoo, sans fiche."""
    from app.routers.chat import _suites_apres_une_carte
    from app.services.providers.base import ToolCall

    appels = [ToolCall(id=n, name=n, arguments={}) for n in ("read_emails", "create_contact")]
    assert [a.name for a in _suites_apres_une_carte(appels, posees, {"read_emails", "create_contact"}, set())] == attendu
