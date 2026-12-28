"""Une frontière explicite ou un état répété dans deux listes de largeurs différentes."""

from types import SimpleNamespace

import pytest
from app.services.skills.habillage_classeur import retoucher_l_aspect
from openpyxl import Workbook
from openpyxl.worksheet.table import Table


@pytest.mark.parametrize('limite', ['déclarées', 'séparées', 'irrégulières'])
def test_les_deux_etats_restent_distincts(limite):
    livre = Workbook()
    f = livre.active
    vide = [None] if limite == 'séparées' else []
    f.append(['Client', 'Prestation', 'Payé', *vide, 'Stagiaire', 'Pièce', 'Prix', 'Payé'])
    f.append(['Lise', 'Pose', 'non', *vide, 'Anatole', 'Soie', 100, 'oui'])
    f.append(['Carole', 'Pose', 'oui', *vide, 'Louis', 'Lin', 85, 'non'])
    if limite == 'déclarées':
        f.add_table(Table(displayName='Atelier', ref='A1:C3'))
        f.add_table(Table(displayName='Stage', ref='D1:G3'))
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre='entete' if i == 1 else 'donnee') for i in [1, 2, 3]]
    dits = []
    mot = {'texte': 'Payé : non', 'colonne': 'Payé', 'critere': 'non', 'couleur': 'C2282D'}
    retoucher_l_aspect(livre, poses, {'mots': [mot]}, dites=dits)
    rouges = {c.coordinate for ligne in f for c in ligne if c.font.color and c.font.color.rgb == '00C2282D'}
    attendues = {f.cell(2, c).coordinate for c in range(1, 4)} | {f.cell(3, c + len(vide)).coordinate for c in range(4, 8)}
    assert (dits, rouges) == (['Lise', 'Louis'], attendues)


@pytest.mark.parametrize("ambigu", [True, False])
async def test_carte_et_copie_avant_accord(tmp_path, db_session, monkeypatch, ambigu):
    await _verifier_carte(tmp_path, db_session, monkeypatch, ambigu, "En rouge les personnes qui n'ont pas payé")


async def _verifier_carte(tmp_path, db_session, monkeypatch, ambigu, message):
    import json
    from pathlib import Path

    from app.models.entities import Conversation, Message
    from app.services.file_parser import extract_text
    from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
    from app.services.retouche.geste import retoucher
    from app.services.skills.demande_de_document import poser_la_demande
    from openpyxl import load_workbook

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = tmp_path / "stage.xlsx"
    livre = Workbook()
    f = livre.active
    f.append(["Client", "Prestation", "Payé", "Stagiaire", "Pièce", "Prix", "Payé"] + (["Note"] if ambigu else []))
    f.append(["Lise", "Pose", "non", "Anatole", "Soie", 100, "oui"] + (["Matin"] if ambigu else []))
    f.append(["Carole", "Pose", "oui", "Louis", "Lin", 85, "non"] + (["Soir"] if ambigu else []))
    livre.save(chemin)
    origine = chemin.read_bytes()
    db_session.add(Conversation(id="stage", title="Stage"))
    db_session.add(Message(conversation_id="stage", role="user", content=message,
                           extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await db_session.commit()
    a = {"format": "xlsx", "content": extract_text(chemin),
         "a_colorer": [{"colonne": "Payé", "valeur": "non", "couleur": "rouge", "surligner": True}]}
    poser_la_demande(a, [message])
    await poser_la_retouche(a, db_session, "stage", message)
    pose = a[CLE_RETOUCHE]
    copie = tmp_path / "sortie.xlsx"
    bilan = retoucher("xlsx", chemin, pose["contenu"], copie, message=message, passages=pose["passages"])
    carte = a["_retouche_ecran"]
    rouges = {c.coordinate for ligne in load_workbook(copie).active for c in ligne
              if (c.font.color and c.font.color.rgb == "00C2282D") or c.fill.fgColor.rgb == "00C2282D"}
    assert chemin.read_bytes() == origine
    if ambigu:
        assert not rouges and not bilan.aspects and not carte["aspects"]
        assert not bilan.introuvables
        assert carte["avis"] == bilan.avis and "Payé" in carte["avis"][0] and "séparer" in carte["avis"][0]
    else:
        assert carte["aspects"] == bilan.aspects == ["Lise", "Louis"]
        assert rouges == {"A2", "B2", "C2", "D3", "E3", "F3", "G3"}


@pytest.mark.parametrize("ambigu", [True, False])
@pytest.mark.parametrize("message", [
    "Sors-moi en rouge les gens à rappeler en fin de mois.",
    "Fais ressortir les retards de règlement des deux côtés.",
    "Je vais pointer les paiements. En rouge ce qui reste à encaisser.",
])
async def test_ce_sont_les_colonnes_qui_decident(tmp_path, db_session, monkeypatch, ambigu, message):
    await _verifier_carte(tmp_path, db_session, monkeypatch, ambigu, message)


def test_trois_listes_dont_une_seule_est_incertaine():
    livre = Workbook()
    f = livre.active
    f.append(["Client", "Payé", "Poste", "Abonné", "Payé", "Dernier rappel", None, "Invité", "Payé"])
    f.append(["Leïla", "non", "Soie", "Anna", "oui", "Jamais", None, "Olga", "non"])
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre="entete" if i == 1 else "donnee") for i in [1, 2]]
    dits, avis = [], []
    mot = {"texte": "Payé : non", "colonne": "Payé", "critere": "non", "couleur": "C2282D"}
    retoucher_l_aspect(livre, poses, {"mots": [mot]}, dites=dits, avis=avis)
    rouges = {c.coordinate for ligne in f for c in ligne if c.font.color and c.font.color.rgb == "00C2282D"}
    assert (dits, rouges) == (["Olga"], {"H2", "I2"})
    assert len(avis) == 1 and "Payé" in avis[0]
