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


@pytest.mark.parametrize("demande", [
    "Écris plus grand.",
    "Les clients de l’autre côté de la place ont du mal à lire, surtout en bas.",
    "Je veux pouvoir déchiffrer mon affiche en passant à vélo.",
    "Grossis les lettres, y compris les coordonnées.",
])
@pytest.mark.parametrize("texte,repere", [
    ("# Avis de travaux\n\n**Du 12 au 19 janvier**\n\nL’entrée du bâtiment se fait par la cour.\n\n"
     "www.association-saint-firmin.test", "www.association-saint-firmin.test"),
    ("# Réserver un atelier\n\ncontact@lacier-bleu.test\n\nLe secrétariat est ouvert tous les jours\n\n"
     "## Samedi compris", "contact@lacier-bleu.test"),
])
async def test_un_mot_long_limite_seulement_sa_ligne(tmp_path, monkeypatch, db_session, texte, repere, demande):
    from app.services.skills.demande_de_document import note_sur_l_aspect

    repertoire = registry.SkillsRegistry()
    repertoire._output_dir = tmp_path
    monkeypatch.setattr(registry, "_registry", repertoire)
    source = tmp_path / "panneau.docx"
    avant = _composer(tmp_path, texte, {"grand": True})
    avant.save(source)
    db_session.add(Conversation(id="panneau", title="Panneau"))
    await db_session.commit()
    db_session.add(Message(conversation_id="panneau", role="assistant", content="Voici le panneau.",
                           extra_data=json.dumps({"skill_files": [{"file_name": source.name}]})))
    await db_session.commit()
    appel = {"format": "docx", "title": "Vitrine", "content": texte, "texte_plus_grand": True}
    await poser_la_demande_du_fil(appel, [demande], db_session, "panneau")
    avis = appel["_avis_affiche"]
    assert avis in note_sur_l_aspect(appel, demande)
    apres = _composer(tmp_path, appel["content"], appel["_style_demande"])
    lignes = [p.text for p in avant.paragraphs if p.text.strip()]
    assert lignes == [p.text for p in apres.paragraphs if p.text.strip()]
    tailles = list(zip(_corps(avant), _corps(apres), strict=True))
    assert all(b > a for a, b in tailles)
    depart, arrivee = tailles[lignes.index(repere)]
    assert arrivee < 1.25 * depart
    assert "Toutes les lignes" in avis and "pleine" not in avis and "raccourcis" not in avis
    assert "mot long" in avis
    assert repere in avis and f"de {depart:g} pt à {arrivee:g} pt".replace(".", ",") in avis
