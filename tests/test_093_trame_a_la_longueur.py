"""0.93, Plateau (passe 3) : « deux pages au plus » donnait quatorze sections à rédiger une par une."""
from types import SimpleNamespace

from app.services.document_orchestrator import build_outline_prompt, build_section_context


def test_la_trame_suit_la_longueur_demandee():
    consigne = build_outline_prompt("Proposition", "Deux pages au plus.")
    assert "trois à cinq pour une ou deux pages" in consigne and "Le titre du document n'est pas une section" in consigne


def test_une_section_ne_prend_que_sa_part():
    section = SimpleNamespace(id="s1", title="Tarifs", brief="Les prix", depth=0, status="vide", content="", summary=None)
    consigne = build_section_context(SimpleNamespace(brief="Deux pages au plus.", title="Proposition"), [section], section)
    assert "cette section n'en prend que sa part" in consigne
