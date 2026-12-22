"""0.93 (Plateau, passe 7) : « mets tout en vert » marchait, la phrase d'après non.

« Un vert plus foncé » et « un vert plus doux » rendaient une copie « sans aucun changement », « remets les couleurs d'avant » répondait que
le fichier vert était « déjà dans ces couleurs ». Et « le tableau est tout en rouge, on perd de l'argent » passait l'ordre de réparation en rouge."""
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import CLE_REFUS, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.commun import Bilan
from app.services.retouche.couleurs import palette
from app.services.retouche.geste import CLE_D_AVANT, recu, retoucher
from app.services.retouche.recoloriage import demande_de_couleur, ecrire, relire, suite_de_couleur
from app.services.style_document import (
    luminance,
    nuance_relative,
    retour_aux_couleurs,
    style_demande,
)
from docx import Document
from docx.shared import RGBColor

VERT, ORANGE = "2E7D4F", "C4560F"


@pytest.mark.parametrize(("message", "dite"), [
    ("un vert plus foncé", "plus foncé"), ("plus foncé stp", "plus foncé"), ("c'est trop flashy, un vert plus doux", "plus doux"), ("trop foncé", "plus clair"),
    ("un peu plus clair", "plus clair"), ("le vert est trop criard", "plus doux"), ("encore plus foncé", "plus foncé"), ("moins vif stp", "plus doux"),
])
def test_la_nuance_reprend_la_couleur_demandee(message, dite):
    suite = suite_de_couleur(message, ["Mets tout en vert"], ["ordre.docx"])
    assert suite is not None and suite.dites == f"vert {dite}" and suite.cibles != (VERT,) and suite.seule
    assert (luminance(suite.cibles[0]) < luminance(VERT)) is (dite == "plus foncé")


@pytest.mark.parametrize("message", ["écris le total en plus foncé", "une peinture d'un vert plus foncé dans les travaux", "Ajoute un pneu plus doux", "mets un texte plus clair pour le client"])
def test_une_nuance_qui_vise_autre_chose_ne_recolore_rien(message):
    assert nuance_relative(message) is None and suite_de_couleur(message, ["Mets tout en vert"]) is None


def test_deux_nuances_s_ajoutent_et_une_autre_couleur_repart_d_elle():
    une = suite_de_couleur("un vert plus foncé", ["Mets tout en vert"])
    deux = suite_de_couleur("encore plus foncé", ["un vert plus foncé", "Mets tout en vert"])
    assert luminance(deux.cibles[0]) < luminance(une.cibles[0]) and deux.dites == "vert plus foncé"
    assert suite_de_couleur("un bleu plus clair", ["Mets tout en vert"]).dites == "bleu plus clair"
    assert suite_de_couleur("plus foncé", ["Ajoute une ligne"]) is None, "sans couleur demandée avant, rien à foncer"


def test_un_document_de_therese_suit_aussi():
    assert style_demande(["un vert plus foncé", "Fais-moi une affiche, couleurs du garage : vert"])["accents"] != [VERT]
    assert style_demande(["remets les couleurs d'avant", "mets-le en bleu", "Fais-moi une affiche, couleurs du garage : vert"])["accents"] == [VERT]


@pytest.mark.parametrize(("message", "retour"), [
    ("remets les couleurs d'avant", "avant"), ("Reviens aux couleurs d'origine stp", "origine"), ("je préférais les couleurs d'avant", "avant"),
    ("finalement garde les couleurs d'origine", "origine"), ("ajoute une ligne et garde les couleurs d'origine", None),
    ("traduis-le en anglais avec les couleurs d'origine", None), ("remets le prix d'avant", None), ("mets les couleurs de Noël", None),
])
def test_revenir_aux_couleurs(message, retour):
    assert retour_aux_couleurs(message) == retour


@pytest.mark.parametrize("message", [
    "Le tableau est tout en rouge, on perd de l'argent : ajoute une phrase d'explication", "Mon budget est en rouge depuis mars, dis-le dans la lettre",
    "Les comptes sont dans le rouge", "Le forfait Pneus est tout en rouge dans mes ventes, on en vend trop peu : baisse-le à 410 €", "Ajoute que le client a donné son feu vert", "Le budget est dans le vert",
])
def test_un_constat_n_est_pas_une_couleur_demandee(message):
    assert demande_de_couleur(message, None, ["ordre.docx"]) is None


@pytest.mark.parametrize("message", ["Le bon est en bleu, je le voudrais en vert", "Ma carte est en marron, mets-la en vert", "Repeins-moi tout ça en vert", "Que tout passe en vert"])
def test_la_couleur_voulue_se_lit_apres_le_constat(message):
    assert demande_de_couleur(message, None, ["ordre.docx"]).cibles == (VERT,)


# --- Dans la conversation -------------------------------------------------------------------------


def _ordre(tmp_path: Path) -> Path:
    d = Document()
    for texte in ("Ordre de réparation", "Travaux demandés"):
        titre = d.add_paragraph().add_run(texte)
        titre.bold, titre.font.color.rgb = True, RGBColor.from_string(ORANGE)
    d.add_paragraph("Kit de freins avant, posé et contrôlé : 142,00 €")
    d.add_paragraph("Batterie remplacée, ancienne reprise : 118,00 €")
    chemin = tmp_path / "ordre.docx"
    d.save(chemin)
    return chemin


async def _fil(session, source: Path, *suite: tuple[str, str, dict]):
    session.add(Conversation(id="fil", title="Ordre"))
    messages = [("user", "Mets tout en vert", {"attachments": [{"path": str(source)}]}), *suite]
    for rang, (role, texte, extra) in enumerate(messages, 1):
        session.add(Message(conversation_id="fil", role=role, content=texte, created_at=datetime(2027, 1, 4, 9, rang), extra_data=json.dumps(extra) if extra else None))
    await session.commit()


def _copie(source: Path, nom: str, demande: str = "Mets tout en vert") -> tuple[Path, dict]:
    from app.services.skills import get_skills_registry

    copie = Path(get_skills_registry().output_dir) / nom
    ecrire("docx", source, copie, demande_de_couleur(demande), retoucher)
    return copie, {"skill_files": [{"file_name": copie.name, "retouche_de": source.name}]}


@pytest.fixture
def ordre(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    return _ordre(tmp_path)


async def test_un_vert_plus_fonce_change_la_copie(db_session, ordre):
    copie, fait = _copie(ordre, "ordre_nuance.docx")
    await _fil(db_session, ordre, ("assistant", "Voilà", fait), ("user", "un vert plus foncé", {}))
    arguments = {"format": "docx", "content": extract_text(copie), "_style_demande": {"accents": [VERT]}}
    await poser_la_retouche(arguments, db_session, "fil", "un vert plus foncé")
    assert arguments["_retouche_ecran"]["bilan"] == "ses couleurs passées en vert plus foncé"
    avant, apres = arguments["_retouche_ecran"]["couleurs"][0]
    assert avant == VERT and luminance(apres) < luminance(VERT)


async def test_les_couleurs_d_avant_reviennent_avec_le_texte_d_aujourd_hui(db_session, ordre, tmp_path):
    verte, fait = _copie(ordre, "ordre_vert.docx")
    corrigee = verte.with_name("ordre_vert_corrige.docx")
    retoucher("docx", verte, extract_text(verte).replace("142,00", "155,00"), corrigee, message="Passe le kit à 155 €")
    await _fil(db_session, ordre, ("assistant", "Voilà", fait), ("user", "Passe le kit à 155 €", {}),
               ("assistant", "C'est fait", {"skill_files": [{"file_name": corrigee.name, "retouche_de": ordre.name}]}), ("user", "remets les couleurs d'avant", {}))
    arguments = {"format": "docx", "content": extract_text(corrigee), "_style_demande": {"accents": [VERT]}}
    note = await poser_la_retouche(arguments, db_session, "fil", "remets les couleurs d'avant")
    pose = arguments[CLE_RETOUCHE]
    assert pose["chemin"] == str(ordre) and pose[CLE_D_AVANT] == "ses couleurs d'origine" and "couleurs d'origine" in note
    assert arguments["_retouche_ecran"]["changements"][0][1].startswith("155,00") or "155,00" in str(arguments["_retouche_ecran"]["changements"])
    rendu = tmp_path / "rendu.docx"
    retoucher("docx", Path(pose["chemin"]), pose["contenu"], rendu, message=pose["message"])
    assert palette("docx", rendu) == palette("docx", ordre) != palette("docx", corrigee) and "155,00" in extract_text(rendu)


async def test_un_texte_qui_ne_se_reporte_pas_est_dit(db_session, ordre):
    """La version d'avant est rendue sans la correction faite depuis : la personne doit le savoir avant d'accepter."""
    verte, fait = _copie(ordre, "ordre_vert_b.docx")
    corrigee = verte.with_name("ordre_vert_b_corrige.docx")
    retoucher("docx", verte, extract_text(verte).replace("142,00", "155,00"), corrigee, message="Passe le kit à 155 €")
    await _fil(db_session, ordre, ("assistant", "Voilà", fait), ("user", "Passe le kit à 155 €", {}),
               ("assistant", "C'est fait", {"skill_files": [{"file_name": corrigee.name, "retouche_de": ordre.name}]}), ("user", "remets les couleurs d'avant", {}))
    arguments = {"format": "docx", "content": "Tout autre chose, sans rapport avec cet ordre de réparation."}
    note = await poser_la_retouche(arguments, db_session, "fil", "remets les couleurs d'avant")
    assert "à refaire" in arguments["_retouche_ecran"]["avis"][0] and "à refaire" in note and "à refaire" in arguments[CLE_RETOUCHE]["avis"]
    assert "à refaire" in recu("ordre.docx", Bilan(avis=[arguments[CLE_RETOUCHE]["avis"]]), "ses couleurs d'avant")


async def test_sans_autre_version_la_question_se_pose_au_lieu_d_une_copie(db_session, ordre):
    await _fil(db_session, ordre, ("user", "remets les couleurs d'avant", {}))
    arguments = {"format": "docx", "content": extract_text(ordre)}
    assert await poser_la_retouche(arguments, db_session, "fil", "remets les couleurs d'avant") == ""
    assert "pas d'autre version" in arguments[CLE_REFUS] and CLE_RETOUCHE not in arguments


async def test_sans_autre_version_le_reste_de_la_demande_se_fait(db_session, ordre):
    await _fil(db_session, ordre, ("user", "remets les couleurs d'origine et passe la batterie à 125 €", {}))
    arguments = {"format": "docx", "content": extract_text(ordre).replace("118,00", "125,00")}
    await poser_la_retouche(arguments, db_session, "fil", "remets les couleurs d'origine et passe la batterie à 125 €")
    assert CLE_REFUS not in arguments and "125,00" in str(arguments["_retouche_ecran"]["changements"])


def test_le_recu_dit_les_couleurs_rendues():
    assert "avec ses couleurs d'avant" in recu("ordre.docx", Bilan(), "ses couleurs d'avant") and "aucun changement" not in recu("ordre.docx", Bilan(), "ses couleurs d'avant")
    assert relire({"cibles": [VERT], "dites": "vert"}).cibles == (VERT,)


@pytest.mark.parametrize(("message", "sens"), [("un vert plus clair", 1), ("un vert plus foncé", -1), ("c'est trop flashy, un vert plus doux", 1)])
def test_la_nuance_se_voit_dans_le_fichier_et_reste_lisible(ordre, tmp_path, message, sens):
    from app.services.style_document import contraste

    copie, _ = _copie(ordre, f"ordre_{sens}.docx")
    demande = suite_de_couleur(message, ["Mets tout en vert"])
    rendu, _ = ecrire("docx", copie, tmp_path / "s.docx", relire(asdict(demande)), retoucher)
    avant, apres = rendu.couples[0]
    assert avant == VERT and (luminance(apres) - luminance(VERT)) * sens > 0.02
    assert contraste(apres, "FFFFFF") >= 3.0, "un titre clair sur du blanc doit encore se lire"


def test_une_virgule_ne_colle_pas_deux_idees():
    from app.services.style_document import nuances_accolees

    assert nuances_accolees("en vert, clair et net") == "en vert, clair et net" and nuances_accolees("en bleu, plus foncé") == "en bleu foncé"


@pytest.mark.parametrize("message", ["mets-le en bleu plus foncé", "mets-le en bleu, plus foncé, et ajoute un forfait à 89 €", "mets tout en bleu très foncé", "mets tout en bleu foncé"])
def test_la_nuance_dite_avec_la_couleur(message):
    from app.services.style_document import _couleur_lue

    assert demande_de_couleur(message, None, ["forfaits.pptx"]).cibles == (_couleur_lue("bleu fonce"),)
