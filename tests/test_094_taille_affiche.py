"""L’affiche déjà pleine ne promet pas un agrandissement sans le mesurer."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import poser_la_demande_du_fil, poser_la_retouche
from app.services.skills import get_skills_registry, registry
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import note_sur_l_aspect
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.une_page import _taille
from app.services.workspace_tools import (
    _generate_document,
    drain_generated_files,
    start_generated_files_collection,
)
from docx import Document
from docx.shared import Pt

TEXTE = """# FERMETURE DE L’ATELIER

## Du 2 au 9 janvier inclus

Les commandes seront prêtes à partir du lundi 11 janvier à 9 h.

Pour toute urgence, contactez la permanence de la galerie.

Merci et à bientôt !"""
DEMANDE = "Écris bien plus gros, je veux le lire de loin"


@pytest.fixture(autouse=True)
def _dossier_de_la_galerie(tmp_path, monkeypatch):
    registre = registry.SkillsRegistry()
    registre._output_dir = tmp_path
    registre.register(DocxSkill(tmp_path))
    monkeypatch.setattr(registry, "_registry", registre)


def _points(chemin):
    titre = next(p for p in Document(str(chemin)).paragraphs if p.text == "FERMETURE DE L’ATELIER")
    return f"{_taille(titre.runs[0], titre):g}".replace(".", ",") + " pt"


async def _suite(session, taille=None):
    sortie = Path(get_skills_registry().output_dir)
    avant = sortie / "vitrine.docx"
    await DocxSkill(sortie)._fallback_execute(SkillParams(title="Vitrine", content=TEXTE, metadata={"_affiche": True}), "vitrine", avant)
    if taille:
        doc = Document(str(avant))
        titre = next(p for p in doc.paragraphs if p.text == "FERMETURE DE L’ATELIER")
        for r in titre.runs:
            r.font.size = Pt(taille)
        doc.save(str(avant))
    session.add(Conversation(id="vitrine", title="Vitrine"))
    await session.commit()
    session.add(Message(conversation_id="vitrine", role="assistant", content="Voici l’affiche.", created_at=datetime(2027, 1, 2, 8),
                        extra_data=json.dumps({"skill_files": [{"file_name": avant.name}]})))
    await session.commit()
    a = {"format": "docx", "title": "Vitrine", "content": TEXTE, "texte_plus_grand": True}
    await poser_la_demande_du_fil(a, [DEMANDE], session, "vitrine")
    assert a["_affiche"] and a["_style_demande"]["grand"]
    return avant, a


async def test_ne_rien_promettre_avant_la_mesure(db_session):
    avant, a = await _suite(db_session)
    note = note_sur_l_aspect(a, DEMANDE)
    assert a.get("_titre_affiche_avant") == _points(avant)
    assert _points(avant) in note and "un texte plus gros" not in note
    assert "après" in note


@pytest.mark.parametrize("taille", [None, 19.5, 96])
async def test_la_taille_relue_dans_les_deux_affiches(db_session, taille):
    avant, a = await _suite(db_session, taille)
    original = avant.read_bytes()
    note_sur_l_aspect(a, DEMANDE)
    await poser_la_retouche(a, db_session, "vitrine", DEMANDE)
    start_generated_files_collection()
    recu = await _generate_document(a, db_session)
    [carte] = drain_generated_files()
    apres = avant.parent / carte["file_name"]
    assert avant.read_bytes() == original and avant != apres
    depart, arrivee = _points(avant), _points(apres)
    if taille is None:
        # Demande 23, cycle 2. Sur cette affiche, la mesure laisse de la place.
        assert float(arrivee.split()[0].replace(",", ".")) > float(depart.split()[0].replace(",", "."))
        assert "Toutes les lignes" in a["_avis_affiche"]
        attendu = f"Le titre de l’affiche passe de {depart} à {arrivee}."
    else:
        assert depart != arrivee
        attendu = f"Le titre de l’affiche passe de {depart} à {arrivee}."
    assert attendu in recu and attendu in carte["avertissement"]
    assert carte["rien_ne_manque"]


async def test_bien_plus_grosse_sans_indication_du_modele(db_session):
    avant, _ = await _suite(db_session)
    a = {"format": "docx", "title": "Vitrine", "content": TEXTE, "_titre_affiche_avant": "999 pt"}
    demande = "Bien plus grosse !"
    await poser_la_demande_du_fil(a, [demande], db_session, "vitrine")
    assert a.get("_titre_affiche_avant") == _points(avant)
    assert _points(avant) in note_sur_l_aspect(a, demande)


async def test_changer_la_date_ne_promet_aucune_taille(db_session):
    await _suite(db_session)
    a = {"format": "docx", "title": "Vitrine", "content": TEXTE.replace("11 janvier", "12 janvier"), "_titre_affiche_avant": "999 pt"}
    await poser_la_demande_du_fil(a, ["Le 12 janvier"], db_session, "vitrine")
    assert a["_affiche"] and "_titre_affiche_avant" not in a


async def test_plus_grande_dans_le_texte_ne_grandit_pas_l_affiche(db_session):
    await _suite(db_session)
    a = {"format": "docx", "title": "Vitrine", "content": TEXTE + "\n\nLa plus grande salle reste ouverte."}
    await poser_la_demande_du_fil(a, ["Ajoute « La plus grande salle reste ouverte »"], db_session, "vitrine")
    assert a["_affiche"] and "_titre_affiche_avant" not in a


def test_la_copie_sans_taille_unique_ne_dit_pas_que_le_titre_a_grandi(tmp_path):
    from app.services.skills.une_page import bilan_du_titre

    doc = Document()
    p = doc.add_heading("Le marché", 1)
    p.add_run(" de janvier").font.size = Pt(37)
    copie = tmp_path / "deux-tailles.docx"
    doc.save(copie)
    assert bilan_du_titre(copie, "32 pt") == "Le titre mesurait 32 pt. Je n’ai pas pu vérifier sa taille dans la copie."


async def test_ne_pas_redire_la_taille_au_tour_suivant(db_session):
    await _suite(db_session)
    a = {"format": "docx", "title": "Vitrine", "content": TEXTE.replace("11 janvier", "12 janvier")}
    await poser_la_demande_du_fil(a, ["Le 12 janvier", DEMANDE], db_session, "vitrine")
    assert a["_affiche"] and "_titre_affiche_avant" not in a


async def test_feuille_deja_pleine_avant_accord(db_session):
    avant, a = await _suite(db_session, taille=60)  # Le premier jet remplit mieux sa feuille : 38,5 points laissaient encore un quart à gagner.
    note = note_sur_l_aspect(a, DEMANDE)
    assert _points(avant) in note
    assert "La feuille est pleine" in a["_avis_affiche"]
    assert a["_avis_affiche"] in note and "raccourcis" in note
    assert "Les commandes seront prêtes" in note
