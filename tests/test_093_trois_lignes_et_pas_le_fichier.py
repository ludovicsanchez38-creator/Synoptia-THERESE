"""0.93 (Plateau, passe 9) : « mets-les d'une couleur qui se remarque » recolorait l'en-tête, pas les trois lignes. Vu à la mesure d'arrivée, corrigé après. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import poser_la_retouche
from app.services.skills.demande_de_document import poser_la_demande
from openpyxl import Workbook


@pytest.fixture
def salon(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    w = Workbook()
    for ligne in (["Client", "Montant TTC", "Réglé"], ["Mme Caire", 103.68, "oui"], ["M. Dol", 207.36, "non"], ["M. Imbert", 144, "non"]):
        w.active.append(ligne)
    from openpyxl.styles import Font, PatternFill

    for case in w.active[1]:
        case.fill, case.font = PatternFill("solid", fgColor="7B1E3A"), Font(color="FFFFFF", bold=True)
    w.save(tmp_path / "salon.xlsx")
    return tmp_path / "salon.xlsx"


async def _joint(session, chemin: Path, message: str) -> None:
    session.add(Conversation(id="fil", title="Salon"))
    session.add(Message(conversation_id="fil", role="user", content=message, created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await session.commit()


@pytest.mark.parametrize("champs", [{"reprise": "corriger"}, {}])
@pytest.mark.parametrize("style", [
    "Surligne en rouge les lignes de « M. Dol » et « M. Imbert » : fond rouge clair et texte rouge foncé.",
    "Surligner en rouge clair les lignes entières « M. Dol | 207,36 | non » et « M. Imbert | 144 | non », avec leur texte en rouge foncé."])
async def test_d_une_couleur_qui_se_remarque_vise_ces_lignes(db_session, salon, tmp_path, champs, style):
    from app.services.retouche.geste import CLE_RETOUCHE, retoucher
    from openpyxl import load_workbook

    message = "J'aimerais voir les gens qui me doivent leurs bouteilles, tu peux me les mettre d'une couleur qui se remarque, du rouge ?"
    await _joint(db_session, salon, message)
    contenu = "| Client | Montant TTC | Réglé |\n| --- | --- | --- |\n| Mme Caire | 103,68 | oui |\n| M. Dol | 207,36 | non |\n| M. Imbert | 144 | non |"
    arguments = {"format": "xlsx", "content": contenu, "style": style, **champs}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert arguments["_retouche_ecran"]["bilan"] == "2 passages mis en valeur"
    pose = arguments[CLE_RETOUCHE]
    retoucher("xlsx", Path(pose["chemin"]), pose["contenu"], tmp_path / "s.xlsx", message=pose["message"], passages=pose["passages"])
    feuille = load_workbook(tmp_path / "s.xlsx").active
    couleurs = {ligne[0].value: [c.font.color.rgb if c.font.color is not None and isinstance(c.font.color.rgb, str) else None for c in ligne] for ligne in feuille.iter_rows()}
    assert len(set(couleurs["M. Dol"])) == 1 and couleurs["M. Dol"] == couleurs["M. Imbert"] != couleurs["Mme Caire"], "la ligne entière, et elle seule"
    assert couleurs["Client"] == ["00FFFFFF"] * 3, "l'en-tête garde ses couleurs"


@pytest.mark.parametrize("style", [
    "En rouge vif et en gras : « M. Dol » ; « M. Imbert » ; « Mme Veran »",
    "« M. Dol » : rouge vif, gras ; « M. Imbert » : rouge vif, gras ; « Mme Veran » : rouge vif, gras",
    "Rouge vif et gras pour les noms « M. Dol » (207,36 €), « M. Imbert » (144,00 €) et « Mme Veran » (51,84 €)",
    "« M. Dol » (207,36 €), « M. Imbert » (144,00 €) et « Mme Veran » (51,84 €) en rouge vif et gras"])
def test_les_trois_impayes_et_pas_le_premier_seulement(style):
    """À l'écran, la carte n'annonçait que « M. Dol » : « ceux qui m'ont pas payée, mets-les-moi d'une couleur qui saute aux yeux »."""
    from app.services.style_document import style_demande

    lu = style_demande(["ceux qui m'ont pas payée, mets-les-moi d'une couleur qui saute aux yeux"], style)
    assert [(m["texte"], m["gras"]) for m in lu["mots"]] == [("M. Dol", True), ("M. Imbert", True), ("Mme Veran", True)]
    assert len({m["couleur"] for m in lu["mots"]}) == 1 and "accents" not in lu


@pytest.mark.parametrize("style", [
    "« M. Dol » en rouge ; « Total » reste comme il est, sans couleur",
    "« M. Dol » en rouge, sauf « Mme Caire »",
    "« M. Dol » en rouge ; les en-têtes « Client » sur fond vert clair",
    "Colonne « Client » : « M. Dol » en rouge",
    "Pour les lignes où la colonne « Réglé » vaut « non » : « M. Dol » en rouge",
    "Titre « Tarifs 2027 » centré ; « M. Dol » en rouge"])
def test_un_passage_cite_pour_autre_chose_reste_tranquille(style):
    from app.services.style_document import style_demande

    assert [m["texte"] for m in style_demande(["mets le en couleur"], style)["mots"]] == ["M. Dol"]
