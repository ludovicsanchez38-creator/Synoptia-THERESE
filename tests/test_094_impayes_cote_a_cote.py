"""Les cases et la carte désignent les mêmes personnes dans chaque liste."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.habillage_classeur import retoucher_l_aspect
from openpyxl import Workbook, load_workbook

ROUGE = "C2282D"


def _rouges(feuille):
    return {c.coordinate for ligne in feuille for c in ligne
            if (c.font.color and c.font.color.rgb == "00" + ROUGE) or c.fill.fgColor.rgb == "00" + ROUGE}


@pytest.mark.parametrize("dernier", ["Prix", "Forfait"])
@pytest.mark.parametrize("separation", [[], [None], [None, None]])
@pytest.mark.parametrize("message", [
    "ceux qui n'ont pas réglé, en rouge",
    "Rougis-moi les retardataires du week-end.",
    "Les deux listes, ce qui reste à encaisser, je veux le repérer en rouge.",
    "J’ai besoin de rappeler les gens en retard. Fais-les ressortir en rouge.",
])
async def test_carte_et_copie_portent_tous_les_noms(db_session, tmp_path, monkeypatch, separation, message, dernier):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = tmp_path / "sorties.xlsx"
    livre = Workbook()
    f = livre.active
    titres = ["Nom", "Réglé", "Prix"]
    f.append([*titres, *separation, "Nom", "Réglé", dernier])
    noms = []
    cases = set()
    for i in range(10):
        gauche, droite = f"Lise {i}", f"Omar {i}"
        f.append([gauche, "non" if i % 2 else "oui", 32, *separation, droite, "oui" if i % 2 else "non", 41])
        noms.append(gauche if i % 2 else droite)
        debut = 1 if i % 2 else 4 + len(separation)
        cases.update(f.cell(i + 2, c).coordinate for c in range(debut, debut + 3))
    livre.save(chemin)
    origine = chemin.read_bytes()
    db_session.add(Conversation(id="fil", title="Sorties"))
    db_session.add(Message(conversation_id="fil", role="user", content=message,
                           extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await db_session.commit()
    arguments = {"format": "xlsx", "content": extract_text(chemin),
                 "a_colorer": [{"colonne": "Réglé", "valeur": "non", "couleur": "rouge", "surligner": True}]}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    pose = arguments[CLE_RETOUCHE]
    copie = tmp_path / "copie.xlsx"
    bilan = retoucher("xlsx", chemin, pose["contenu"], copie, message=message, passages=pose["passages"])
    assert _rouges(load_workbook(copie).active) == cases
    assert arguments["_retouche_ecran"]["aspects"] == bilan.aspects == noms[1::2] + noms[::2]
    assert chemin.read_bytes() == origine


@pytest.mark.parametrize(("mot", "noms"), [
    ({"texte": "Payé : non", "colonne": "Payé", "critere": "non"}, ["Iris", "Maud", "Ana"]),
    ({"texte": "Maud | 16 | non"}, ["Maud"]),
    ({"texte": "Maud"}, ["Maud"]),
    ({"texte": "non", "ligne": True, "colonne": "Payé"}, ["Iris", "Maud", "Ana"]),
])
def test_un_total_voisin_et_une_liste_decalee(mot, noms):
    livre = Workbook()
    f = livre.active
    f.append([None, "Nom", "Prix", "Payé", None, "Nom", "Prix", "Payé"])
    f.append([None, "Iris", 30, "non", None, "Maud", 16, "non"])
    f.append([None, "Total", 30, None, None, "Ana", 44, "non"])
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre="entete" if i == 1 else "donnee") for i in (1, 2, 3)]
    dits = []
    assert retoucher_l_aspect(livre, poses, {"mots": [dict(mot, couleur=ROUGE)]}, dites=dits)
    assert dits == noms
    assert _rouges(f) == ({'F2', 'G2', 'H2'} if len(noms) == 1 else {'B2', 'C2', 'D2', 'F2', 'G2', 'H2', 'F3', 'G3', 'H3'})


def test_la_regle_de_couleur_reste_dans_sa_liste():
    livre = Workbook()
    f = livre.active
    f.append(["Nom", "Payé", None, "Nom", "Payé"])
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre="entete" if i == 1 else "vide") for i in (1, 2)]
    assert retoucher_l_aspect(livre, poses, {"mots": [{"texte": "impayés", "couleur": ROUGE}]})
    regles = {str(r.sqref): r.rules[0].formula[0] for r in f.conditional_formatting}
    assert set(regles) == {"A2:B2", "D2:E2"}
    assert "$B2" in regles["A2:B2"] and "$E2" in regles["D2:E2"]
