"""Le jaune du feutre se lit sur la ligne. Le jaune d'une police garde sa teinte."""

from copy import copy
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.skills.demande_de_document import poser_la_demande
from app.services.style_document import mots_a_colorer
from openpyxl import Workbook, load_workbook

from tests.test_093_sur_une_page_dit_autrement import _joint


@pytest.mark.parametrize(("teinte", "fond", "attendu"), [
    ("jaune fluo", True, "FFFF00"),
    ("jaune", True, "FFFF00"),
    ("jaune fluorescent", True, "FFFF00"),
    ("jaune moutarde", True, "C4921A"),
    ("jaune", False, "E3B019"),
    ("#F2C200", True, "F2C200"),
])
def test_la_couleur_du_feutre_et_celle_du_texte(teinte, fond, attendu):
    mots = mots_a_colorer([{"texte": "Sabine", "couleur": teinte, "surligner": fond}], "xlsx")
    assert mots[0]["couleur"] == attendu


@pytest.mark.parametrize(("message", "teinte"), [
    ("Passe en jaune, comme au Stabilo, les gens qui me doivent encore quelque chose, même une partie.", "jaune fluo"),
    ("Surligne les cotisations en retard en jaune.", "jaune"),
    ("Un trait de feutre jaune fluo pour les adhérents à relancer, s’il te plaît.", "jaune fluo"),
    ("Les lignes de ceux qui n’ont pas tout payé, fais-les ressortir en jaune fluorescent.", "jaune fluorescent"),
])
async def test_le_fond_de_la_ligne_sur_la_carte_et_dans_la_copie(db_session, tmp_path, monkeypatch, message, teinte):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = tmp_path / "Adhésions.xlsx"
    livre = Workbook()
    f = livre.active
    f.append(["Nom", "Cotisation", "Versé", "Reste"])
    for i, (nom, verse) in enumerate([("Nadine", 0), ("Hector", 45), ("Ana", 30)], 2):
        f.append([nom, 45, verse, f"=B{i}-C{i}"])
    livre.save(chemin)
    origine = chemin.read_bytes()
    await _joint(db_session, chemin, message)
    a = {"format": "xlsx", "content": extract_text(chemin), "reprise": "corriger",
         "a_colorer": [{"colonne": "Nom", "valeur": nom, "surligner": True, "couleur": teinte} for nom in ("Nadine", "Ana")]}
    poser_la_demande(a, [message])
    await poser_la_retouche(a, db_session, "fil", message)
    pose = a[CLE_RETOUCHE]
    copie = tmp_path / "copie.xlsx"
    bilan = retoucher("xlsx", chemin, pose["contenu"], copie, message=message, passages=pose["passages"])
    assert a["_retouche_ecran"]["aspects"] == bilan.aspects == ["Nadine", "Ana"]
    resultat = load_workbook(copie).active
    for ligne in resultat:
        for case in ligne:
            original = f[case.coordinate]
            assert case.value == original.value
            if case.row in (2, 4):
                assert case.fill.patternType == "solid" and case.fill.fgColor.rgb[-6:] == "FFFF00"
                assert not case.font.color or case.font.color.type != "rgb" or case.font.color.rgb[-6:] != "FFFF00"
            else:
                assert copy(case.fill) == copy(original.fill)
    assert chemin.read_bytes() == origine


def test_la_carte_montre_le_nom_meme_si_le_groupe_vient_avant(tmp_path):
    chemin = tmp_path / "Vestiaire.xlsx"
    livre = Workbook()
    f = livre.active
    f.append(["Groupe", "Nom", "Badge", "Casier"])
    f.append(["Arts", "Célestin", "absent", 4])
    f.append(["Arts", "Isa", "rendu", 7])
    f.append(["Cuisine", "Anne", "absent", 9])
    livre.save(chemin)
    copie = tmp_path / "copie.xlsx"
    mots = mots_a_colorer([{"colonne": "Badge", "valeur": "absent", "couleur": "jaune", "surligner": True}], "xlsx")
    bilan = retoucher("xlsx", chemin, extract_text(chemin), copie, message="Surligne les badges manquants.", passages=mots)
    assert bilan.aspects == ["Célestin", "Anne"]


@pytest.mark.parametrize("message", [
    "Lesquels sont en retard ? Mets-les en rouge",
    "En rouge, les lignes de la semaine dernière.",
    "Ceux qui restent à payer, écris-les en rouge.",
    "Pour les retards, passe les lignes en rouge.",
])
def test_une_reference_designee_reste_la_reference_de_la_carte(tmp_path, message):
    from app.services.retouche.geste import _lignes_designees

    chemin = tmp_path / "Prêts.xlsx"
    livre = Workbook()
    f = livre.active
    f.append(["Référence", "Client", "Durée"])
    f.append(["L-52", "Parc", 2])
    f.append(["L-77", "Parc", 8])
    livre.save(chemin)
    contenu = "| Référence | Client | Durée |\n| --- | --- | --- |\n| L-52 | Parc | 2 |\n| L-77 | Parc | 8 |"
    demande = {"style": "En rouge la ligne « | L-77 | Parc | 8 | ».", "_style_demande": {"accents": ["C2282D"]}}
    passages = _lignes_designees(demande, message, contenu)
    copie = tmp_path / "copie.xlsx"
    bilan = retoucher("xlsx", chemin, contenu, copie, message=message, passages=passages)
    assert bilan.aspects == ["L-77"]
    resultat = load_workbook(copie).active
    assert resultat["C3"].font.color.rgb[-6:] == "C2282D"
    assert resultat["C2"].font.color == f["C2"].font.color
