"""« On ne loue plus le Pigeonnier, enlève-le des tarifs », quand une réservation en lit le tarif : le classeur se refaisait sans ses formules, sans un mot.

La demande revient au modèle, avec les lignes qui s'en servent ; et si le classeur se refait quand même, la carte dit que des calculs deviennent des nombres. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import _refait
from app.services.skills.demande_de_document import poser_la_demande
from openpyxl import Workbook, load_workbook

from tests.test_093_sur_une_page_dit_autrement import _joint


def _gite(chemin: Path) -> Path:
    w = Workbook()
    f = w.active
    f.title = "Réservations"
    for x in (["Client", "Logement", "Nuits", "À payer"], ["Roux", "La Grange", 3, "=C2*Tarifs!B2"], ["Haddad", "Le Pigeonnier", 2, "=C3*Tarifs!B3"],
              ["Blanc", "La Grange", 1, "=C4*Tarifs!B2"], ["Total", None, None, "=SUM(D2:D4)"]):
        f.append(x)
    t = w.create_sheet("Tarifs")
    for x in (["Logement", "La nuit"], ["La Grange", 90], ["Le Pigeonnier", 84], ["Le Fournil", 70]):
        t.append(x)
    w.save(chemin)
    return chemin


async def _demander(session, source, message, contenu, *cites, reprise=False):
    if not reprise:
        await _joint(session, source, message)
    arguments = {"format": "xlsx", "content": contenu, "reprise": "corriger", "a_retirer": list(cites)}
    poser_la_demande(arguments, [message])
    note = await poser_la_retouche(arguments, session, "fil", message)
    return arguments, note


@pytest.fixture
def gite(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    return _gite(tmp_path / "gite.xlsx")


async def test_la_demande_revient_au_modele_avec_les_lignes_qui_s_en_servent(gite, db_session):
    lu = extract_text(gite)
    ligne = next(x for x in lu.split("\n") if x.startswith("Le Pigeonnier"))
    arguments, note = await _demander(db_session, gite, "On ne loue plus le Pigeonnier, enlève-le des tarifs.", "\n".join(x for x in lu.split("\n") if x != ligne), "Le Pigeonnier")
    assert CLE_RETOUCHE not in arguments and "Haddad" in arguments[CLE_A_REVOIR] and "Réservations" in arguments[CLE_A_REVOIR]
    assert "Roux" not in arguments[CLE_A_REVOIR], "seulement celles qui le lisent"
    # Le modèle a droit à deux reprises ; ensuite le classeur se refait, et la carte le dit.
    assert "deviennent de simples nombres" in arguments["_aspect_inchange"] and "deviennent de simples nombres" in note


async def test_une_ligne_que_personne_ne_lit_part_sans_question(gite, db_session, tmp_path):
    lu = extract_text(gite)
    ligne = next(x for x in lu.split("\n") if x.startswith("Le Fournil"))
    arguments, _ = await _demander(db_session, gite, "Enlève le Fournil des tarifs.", "\n".join(x for x in lu.split("\n") if x != ligne), "Le Fournil")
    assert CLE_RETOUCHE in arguments and CLE_A_REVOIR not in arguments and "_aspect_inchange" not in arguments


async def test_le_total_d_une_partie_enlevee_revient_aussi(tmp_path, db_session, monkeypatch):
    """« Enlève toute la partie eau chaude » : le total général lisait son sous-total, et le modèle a gardé l'ancien montant."""
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    w = Workbook()
    f = w.active
    for x in (["Poste", "Total"], ["Ballon", 900], ["Sous-total eau chaude", "=SUM(B2:B2)"], ["Mitigeur", 300], ["Bonde", 40], ["Sous-total salle d'eau", "=SUM(B4:B5)"], ["Total HT", "=B3+B6"]):
        f.append(x)
    w.save(tmp_path / "devis.xlsx")
    lu = extract_text(tmp_path / "devis.xlsx")
    retirees = [x for x in lu.split("\n") if x.startswith(("Ballon", "Sous-total eau chaude"))]
    arguments, _ = await _demander(db_session, tmp_path / "devis.xlsx", "Enlève toute la partie eau chaude.", "\n".join(x for x in lu.split("\n") if x not in retirees), *retirees)
    assert "Total HT" in arguments[CLE_A_REVOIR]
    # La reprise demandée aboutit : le modèle écrit la formule qui s'en passe, dans les lignes de son texte.
    neuf = "\n".join(x for x in lu.split("\n") if x not in retirees)
    neuf = "\n".join("Total HT | =B4" if x.startswith("Total HT") else x for x in neuf.split("\n"))
    arguments, _ = await _demander(db_session, tmp_path / "devis.xlsx", "Enlève toute la partie eau chaude.", neuf, *retirees, reprise=True)
    assert CLE_RETOUCHE in arguments and CLE_A_REVOIR not in arguments and len(arguments["_retouche_ecran"]["retires"]) == 2


def test_la_phrase_ne_se_dit_que_si_des_calculs_se_perdent(gite, tmp_path):
    assert "simples nombres" in _refait("gite.xlsx", gite, "Roux | La Grange | 3 | 270")
    assert "simples nombres" not in _refait("gite.xlsx", gite, "\n".join(["Roux | 3 | =C2*Tarifs!B2 |"] * 4))
    w = load_workbook(gite)
    del w["Réservations"]
    w.save(tmp_path / "tarifs.xlsx")
    assert "simples nombres" not in _refait("tarifs.xlsx", tmp_path / "tarifs.xlsx", "La Grange | 90")
