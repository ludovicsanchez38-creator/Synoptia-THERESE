"""Une affiche agrandie garde ses mots, sa ponctuation et une seule feuille."""

import json
from datetime import datetime

import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import poser_la_demande_du_fil
from app.services.skills import registry
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.une_page import _taille, pages_estimees

ANNONCE = """# LE MARCHÉ REVIENT !

## SAMEDI 18 JUIN

Place du village

**Ouverture à 9 h**

Entrée libre"""


def _composer(dossier, texte, style):
    doc, avis = DocxSkill(dossier).composer(SkillParams(
        title="Vitrine", content=texte, metadata={"_affiche": True, "_style_demande": style}))
    assert not avis
    return doc


def _corps(doc):
    return [max(_taille(r, p) for r in p.runs if r.text.strip()) for p in doc.paragraphs if p.text.strip()]


def test_une_affiche_remplit_la_page_et_gagne_un_quart(tmp_path):
    avant = _composer(tmp_path, ANNONCE, {"grand": True})
    apres = _composer(tmp_path, ANNONCE, {"grand": True, "agrandir_affiche": True})
    assert all(b >= 1.25 * a for a, b in zip(_corps(avant), _corps(apres), strict=True))
    for doc in (avant, apres):
        assert 0.80 <= pages_estimees(doc) <= 0.95


@pytest.mark.parametrize("demande", [
    "Les passants doivent pouvoir le lire de loin.",
    "On peine à déchiffrer mon panneau depuis la voiture.",
    "Mets des caractères qui se voient de l’autre trottoir.",
    "Je veux pouvoir enlever mes lunettes pour lire ça.",
])
async def test_la_taille_ne_change_pas_la_ponctuation(tmp_path, monkeypatch, db_session, demande):
    repertoire = registry.SkillsRegistry()
    repertoire._output_dir = tmp_path
    monkeypatch.setattr(registry, "_registry", repertoire)
    avant = _composer(tmp_path, ANNONCE, {"grand": True})
    avant.save(tmp_path / "marche.docx")
    db_session.add(Conversation(id="marche", title="Affiche"))
    await db_session.commit()
    db_session.add(Message(conversation_id="marche", role="assistant", content="Voici la première affiche.",
                           created_at=datetime(2027, 1, 2, 8),
                           extra_data=json.dumps({"skill_files": [{"file_name": "marche.docx"}]})))
    await db_session.commit()
    a = {"format": "docx", "title": "Vitrine", "content": ANNONCE.replace("!", "?"), "texte_plus_grand": True}
    await poser_la_demande_du_fil(a, [demande], db_session, "marche")
    assert a["content"] == ANNONCE
    assert a["_style_demande"]["agrandir_affiche"]


def test_la_police_demandee_reste_prioritaire(tmp_path):
    doc = _composer(tmp_path, ANNONCE, {"police": "Georgia", "grand": True, "agrandir_affiche": True})
    assert doc.styles["Normal"].font.name == doc.styles["Title"].font.name == "Georgia"


def test_la_question_de_la_personne_ne_change_pas_le_titre():
    from app.services.retouche.geste import _ponctuation_affiche

    avant = [("C’est ouvert !", 32.0)]
    apres = "# C’est ouvert ?"
    assert _ponctuation_affiche(avant, apres, "Tu peux aussi le grossir ?") == "# C’est ouvert !"
    assert _ponctuation_affiche(avant, apres, "Écris « C’est ouvert ? » en plus gros.") == apres
