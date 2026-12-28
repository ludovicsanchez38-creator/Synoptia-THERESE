"""Une date en plus grand sur une affiche n’en réduit aucune autre ligne."""

import json

import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import poser_la_demande_du_fil
from app.services.skills import registry
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import note_sur_l_aspect
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.une_page import _taille, pages_estimees
from docx import Document

TEXTE = """# LE MARCHÉ DE NUIT

## Tous les mercredis

**Prochain rendez-vous le 27 juillet à 20 h**

Artisanat, brocante et petite restauration

Quai des pêcheurs"""
DATE = "27 juillet"


def _tailles(doc):
    return [max(_taille(r, p) for r in p.runs if r.text.strip()) for p in doc.paragraphs if p.text.strip()]


async def _affiche(tmp_path, nom, contenu, style):
    chemin = tmp_path / (nom + ".docx")
    params = SkillParams(title="Marché", content=contenu, metadata={"_affiche": True, "_style_demande": style})
    await DocxSkill(tmp_path)._fallback_execute(params, nom, chemin)
    return Document(chemin)


async def test_date_plus_grande_sans_reduire_le_titre(tmp_path):
    avant = await _affiche(tmp_path, "avant", TEXTE, {"grand": True})
    style = {"grand": True, "mots": [{"texte": DATE, "grand": True, "couleur": "C2282D"}]}
    apres = await _affiche(tmp_path, "apres", TEXTE, style)
    assert [p.text for p in avant.paragraphs] == [p.text for p in apres.paragraphs]
    assert all(b >= a for a, b in zip(_tailles(avant), _tailles(apres), strict=True))
    assert _tailles(apres)[2] > _tailles(avant)[2]
    assert pages_estimees(apres) <= 0.95
    date, = [r for p in apres.paragraphs for r in p.runs if r.text == DATE]
    assert str(date.font.color.rgb) == "C2282D"


async def _reprendre(tmp_path, monkeypatch, session, message):
    registre = registry.SkillsRegistry()
    registre._output_dir = tmp_path
    registre.register(DocxSkill(tmp_path))
    monkeypatch.setattr(registry, "_registry", registre)
    avant = await _affiche(tmp_path, "vitrine", TEXTE, {"grand": True})
    session.add(Conversation(id="marche", title="Marché"))
    await session.commit()
    session.add(Message(conversation_id="marche", role="assistant", content="Marché",
                        extra_data=json.dumps({"skill_files": [{"file_name": "vitrine.docx"}]})))
    await session.commit()
    a = {"format": "docx", "title": "Marché", "content": TEXTE, "texte_plus_grand": True,
         "_avis_affiche": "La copie est garantie."}
    await poser_la_demande_du_fil(a, [message], session, "marche")
    note = note_sur_l_aspect(a, message)
    assert a.get("_avis_affiche") and a["_avis_affiche"] in note and "garantie" not in note
    apres = await _affiche(tmp_path, "sortie", TEXTE, a["_style_demande"])
    assert pages_estimees(apres) <= 0.95
    tailles = list(zip(_tailles(avant), _tailles(apres), strict=True))
    assert all(b >= a for a, b in tailles)
    if not all(b > a for a, b in tailles):
        assert "pleine" in a["_avis_affiche"]
    else:
        assert "pleine" not in a["_avis_affiche"]


async def test_relecture_avant_accord(tmp_path, monkeypatch, db_session):
    await _reprendre(tmp_path, monkeypatch, db_session, "Écris plus gros")


@pytest.mark.parametrize("demande", [
    "Les gens attendent sur le trottoir, il faut que ça se lise de là.",
    "On n’y voit rien sans lunettes, augmente les caractères.",
    "Pense aux personnes assises au fond de la salle.",
])
async def test_taille_demandee_dans_les_champs(tmp_path, monkeypatch, db_session, demande):
    await _reprendre(tmp_path, monkeypatch, db_session, demande)
