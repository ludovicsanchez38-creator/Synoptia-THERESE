"""0.92, vague de personas du 16/12 (défaut D-03) : une carte de devis
s'affichait alors qu'elle serait refusée au clic, dès qu'un document avait été
joint.

Constat (Mistral) : notes jointes, carte « Confirmer le brouillon de
facture ou de devis » juste, « Valide la carte » ; au clic, « Rien n'a été
enregistré. Un document a été utilisé dans cette conversation… ». La règle de
provenance ne change pas (elle relève d'une décision de produit) : seule la carte vouée à
l'échec disparaît. La personne lit la même phrase, au moment de la demande.

Données inventées.
"""
from unittest.mock import MagicMock

import app.routers.chat as chat
import pytest
from app.services.llm import ToolCall

from tests.test_092_accord_de_tache import _boucle, _contexte, _files_isolees  # noqa: F401

DEVIS = {"contact_id": "c-fictif", "document_type": "devis",
         "lines": [{"description": "Formation", "quantity": 2, "unit_price": 1800}]}


def _texte(evenements: list[dict]) -> str:
    return "".join(e.get("content") or "" for e in evenements if e.get("type") == "text")


@pytest.mark.asyncio
@pytest.mark.parametrize("outil,arguments", [
    ("create_invoice", DEVIS),
    ("create_contact", {"first_name": "Paul", "last_name": "Ferrier"}),
    ("create_project", {"name": "Formation Ferrier"}),
    ("create_task", {"title": "Relancer Paul Ferrier"}),
    ("create_calendar_event", {"summary": "Point Ferrier", "start": "2026-12-21T10:00:00"}),
])
async def test_apres_un_document_aucune_carte_d_ecriture_vouee_a_l_echec(outil, arguments):
    evenements, modele = await _boucle([ToolCall(id="t1", name=outil, arguments=arguments)], [outil],
                                       contexte=_contexte(contient_documents=True), session=MagicMock())
    assert not [e for e in evenements if e.get("type") == "confirmation_required"]
    assert chat.REFUS_ECRITURE_APRES_DOCUMENT in _texte(evenements)
    rendu = modele.resultats[0][0]
    assert rendu.is_error and "Aucune carte n'a été préparée" in rendu.result


@pytest.mark.asyncio
async def test_une_origine_non_verifiable_dit_sa_vraie_cause_avant_la_carte():
    contexte = _contexte(contient_documents=True)
    contexte.documents_averes = False
    evenements, _ = await _boucle([ToolCall(id="t1", name="create_task", arguments={"title": "Relancer"})],
                                  ["create_task"], contexte=contexte, session=MagicMock())
    assert not [e for e in evenements if e.get("type") == "confirmation_required"]
    texte = _texte(evenements)
    assert chat.REFUS_ECRITURE_ORIGINE_INCONNUE in texte
    assert "Un document a été utilisé" not in texte


@pytest.mark.asyncio
async def test_deux_ecritures_refusees_ne_redisent_la_phrase_qu_une_fois():
    appels = [ToolCall(id="t1", name="create_contact", arguments={"first_name": "Paul", "last_name": "Ferrier"}),
              ToolCall(id="t2", name="create_project", arguments={"name": "Formation Ferrier"})]
    evenements, _ = await _boucle(appels, ["create_contact", "create_project"],
                                  contexte=_contexte(contient_documents=True), session=MagicMock())
    assert _texte(evenements).count(chat.REFUS_ECRITURE_APRES_DOCUMENT) == 1


@pytest.mark.asyncio
async def test_sans_document_la_carte_d_ecriture_reste():
    evenements, _ = await _boucle([ToolCall(id="t1", name="create_task", arguments={"title": "Relancer Paul"})],
                                  ["create_task"], contexte=_contexte(contient_documents=False))
    cartes = [e for e in evenements if e.get("type") == "confirmation_required"]
    assert [c["confirmation"]["tool_name"] for c in cartes] == ["create_task"]
    assert chat.REFUS_ECRITURE_APRES_DOCUMENT not in _texte(evenements)
