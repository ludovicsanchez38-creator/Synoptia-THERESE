"""0.93 (Plateau, passe 10) : « les pas payées en rouge » sur cent quatre-vingts commandes.

Le modèle décrivait les lignes en une phrase, que le moteur relisait : seul le mot « non » rougissait, ou bien le classeur était refait avec un en-tête
rouge et aucune ligne colorée. Le modèle dit maintenant la colonne et la valeur, et le moteur trouve les lignes dans le fichier. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.demande_de_document import poser_la_demande
from app.services.style_document import _style_propose
from openpyxl import Workbook, load_workbook

ROUGE = "les pas payées en rouge"


@pytest.fixture
def commandes(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    w = Workbook()
    w.active.append(["N°", "Client", "Repas", "Montant TTC", "Payé"])
    for k in range(60):
        w.active.append([k + 1, "Mme Blanc" if k % 5 else "M. Dol", "non", 68.4 + k, "oui" if k % 3 else ("non" if k % 2 else None)])
    w.active.append(["Total", None, None, "=SUM(D2:D61)", None])
    w.save(tmp_path / "commandes.xlsx")
    return tmp_path / "commandes.xlsx"


def _rouges(chemin: Path, fond: bool = False) -> list[int]:
    feuille = load_workbook(chemin).active
    lues = []
    for ligne in feuille.iter_rows(min_row=2):
        couleurs = [(c.fill.fgColor.rgb if fond else c.font.color.rgb if c.font.color is not None else None) for c in ligne]
        if all(isinstance(c, str) and c not in ("00000000", "FF000000") for c in couleurs):
            lues.append(ligne[0].row)
    return lues


def _pose(chemin: Path, a_colorer, message: str = ROUGE) -> dict:
    arguments = {"format": "xlsx", "content": extract_text(chemin), "a_colorer": a_colorer}
    poser_la_demande(arguments, [message])
    return arguments


@pytest.mark.parametrize("a_colorer", [
    [{"colonne": "Payé", "valeur": "non", "couleur": "rouge"}], '[{"colonne": "payé", "valeur": "Non", "couleur": "rouge vif"}]', {"colonne": "Paye", "valeur": "non", "couleur": "rouje"}])
def test_chaque_ligne_ou_la_colonne_dit_non(commandes, tmp_path, a_colorer):
    arguments = _pose(commandes, a_colorer)
    assert "accents" not in arguments["_style_demande"], "le rouge est à ces lignes, pas au classeur"
    bilan = retoucher("xlsx", commandes, arguments["content"], tmp_path / "s.xlsx", message=ROUGE, passages=arguments["_style_demande"]["mots"])
    attendues = [k + 2 for k in range(60) if k % 3 == 0 and k % 2]
    assert _rouges(tmp_path / "s.xlsx") == attendues, "les lignes entières, sans celles dont le repas est « non », ni le total"
    assert bilan.en_clair() == f"{len(attendues)} passages mis en valeur" and set(bilan.aspects) <= {"Mme Blanc", "M. Dol"}


def test_les_cases_vides_se_nomment_aussi(commandes, tmp_path):
    arguments = _pose(commandes, [{"colonne": "Payé", "valeur": "non", "couleur": "rouge"}, {"colonne": "Payé", "valeur": "", "couleur": "orange", "surligner": True}])
    retoucher("xlsx", commandes, arguments["content"], tmp_path / "s.xlsx", message=ROUGE, passages=arguments["_style_demande"]["mots"])
    assert _rouges(tmp_path / "s.xlsx", fond=True) == [k + 2 for k in range(60) if k % 6 == 0], "le total, sans mention de paiement, n'est pas une commande"


def test_une_ligne_recopiee_en_entier_est_celle_la_seule(commandes, tmp_path):
    """« 2 | Mme Blanc | non | 69.4 | oui » : cinquante commandes de Mme Blanc, une seule à colorer."""
    arguments = _pose(commandes, [{"texte": "| 2 | Mme Blanc | non | 69,40 € | oui |", "couleur": "rouge"}])
    retoucher("xlsx", commandes, arguments["content"], tmp_path / "s.xlsx", message=ROUGE, passages=arguments["_style_demande"]["mots"])
    assert _rouges(tmp_path / "s.xlsx") == [3]


async def test_une_valeur_que_la_colonne_n_a_pas_revient_au_modele(db_session, commandes):
    db_session.add(Conversation(id="fil", title="Commandes"))
    db_session.add(Message(conversation_id="fil", role="user", content=ROUGE, created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"attachments": [{"path": str(commandes)}]})))
    await db_session.commit()
    arguments = _pose(commandes, [{"colonne": "Payé", "valeur": "impayé", "couleur": "rouge"}])
    await poser_la_retouche(arguments, db_session, "fil", ROUGE)
    assert "aucune ligne où « Payé » est « impayé »" in arguments[CLE_A_REVOIR] and "non, oui, vide" in arguments[CLE_A_REVOIR]
    juste = _pose(commandes, [{"colonne": "Payé", "valeur": "non", "couleur": "rouge"}])
    await poser_la_retouche(juste, db_session, "fil", ROUGE)
    assert CLE_A_REVOIR not in juste and juste[CLE_RETOUCHE]["passages"][0]["critere"] == "non"


async def test_un_classeur_neuf_les_colore_aussi():
    await init_skills()
    contenu = "| Client | Montant | Statut |\n| --- | --- | --- |\n| Dupin | 300 | Payé |\n| Roche | 450 | Non payé |\n| Lebrun | 300 | Non payé |"
    arguments = {"format": "xlsx", "content": contenu, "a_colorer": [{"colonne": "Statut", "valeur": "Non payé", "couleur": "rouge"}]}
    poser_la_demande(arguments, ["un excel de mes locations, les pas payés en rouge"])
    registre = get_skills_registry()
    reponse = await registre.execute("xlsx-pro", SkillExecuteRequest(prompt="Locations", title="Locations", context={k: v for k, v in arguments.items() if k.startswith("_")}), contenu)
    feuille = load_workbook(Path(registre.output_dir) / reponse.file_name).active
    encres = {ligne[0].value: ligne[0].font.color.rgb for ligne in feuille.iter_rows() if ligne[0].value in ("Dupin", "Roche", "Lebrun")}
    assert encres["Roche"] == encres["Lebrun"] != encres["Dupin"]


@pytest.mark.parametrize("a_colorer", ["les impayés", [], None, [{"couleur": "rouge"}], [{"texte": "M. Dol", "couleur": "joli"}], ["rouge"]])
def test_un_champ_mal_rempli_ne_colore_rien(commandes, a_colorer):
    arguments = _pose(commandes, a_colorer, "ajoute une ligne")
    assert not (arguments.get("_style_demande") or {}).get("mots") and "a_colorer" not in arguments


def test_dans_un_word_le_passage_se_cite():
    arguments = {"format": "docx", "content": "Samedi : 10 h - 19 h", "a_colorer": [{"texte": "Samedi", "couleur": "vert"}, {"colonne": "Jour", "valeur": "Lundi", "couleur": "rouge"}]}
    poser_la_demande(arguments, ["le samedi en vert, le lundi en rouge"])
    assert [m["texte"] for m in arguments["_style_demande"]["mots"]] == ["Samedi", "Lundi"] and not any("critere" in m for m in arguments["_style_demande"]["mots"])


def test_une_phrase_du_modele_qui_cite_trente_lignes_ne_repeint_pas_le_classeur():
    dit = "Colorer en rouge l’intégralité de chacune des lignes suivantes : « | 1 | Mme Blanc | 68.4 | non | » ; « | 2 | Mme Nicolas | 51.84 | non | ». Ne colorer aucune autre ligne."
    lu = _style_propose(dit)
    assert "accents" not in lu and [m["texte"] for m in lu["mots"]] == ["1 | Mme Blanc | 68.4 | non", "2 | Mme Nicolas | 51.84 | non"]
    assert _style_propose("Accents bordeaux, titre « Tarifs 2027 » centré").get("accents"), "une couleur du document reste au document"
