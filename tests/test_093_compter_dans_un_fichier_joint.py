"""0.93 (Plateau, passe 7) : « Combien de clients habitent Mane, et combien n'ont pas de mail ? » sur un .csv de 290 lignes.

Réponse : 44, puis 13 et 62. En vrai : 44, 10 et 40. Le modèle comptait à l'œil. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.comptage_fichier import COMPTER, compter, outils_de_comptage
from app.services.contexte_execution import LECTURE_SEULE
from app.services.workspace_tools import WORKSPACE_TOOL_NAMES, execute_workspace_tool


@pytest.fixture
def clients(tmp_path) -> Path:
    lignes = ["Prénom;Nom;Mail;Téléphone;Adresse"]
    for k in range(700):
        ville = "04300 Mane" if k % 5 == 0 else "04150 Banon"
        lignes.append(f"P{k};N{k};{'' if k % 7 == 0 else f'c{k}@exemple.test'};06 00 00 {k // 100:02d} {k % 100:02d};{k} rue du Four, {ville}")
    (tmp_path / "clients.csv").write_text("\n".join(lignes), encoding="cp1252")
    return tmp_path / "clients.csv"


MANE = {"colonne": "adresse", "test": "contient", "valeur": "Mane"}
SANS = {"colonne": "Mail", "test": "vide"}


def test_les_comptes_portent_sur_toutes_les_lignes(clients):
    rendu = compter(clients, [{"libelle": "à Mane", "filtres": [MANE]}, {"libelle": "sans mail", "filtres": [SANS]},
                              {"libelle": "les deux", "filtres": [MANE, SANS]}, {"libelle": "tous"}, {"libelle": "x", "filtres": [{"colonne": "Ville", "test": "vide"}]}])
    assert [c.get("nombre") for c in rendu["comptes"]] == [140, 100, 20, 700, None], "la lecture du modèle s'arrête à cinq cents lignes"
    assert "aucune colonne" in rendu["comptes"][4]["error"] and len(rendu["comptes"][2]["lignes"]) == 20


def test_un_excel_a_titre_avec_total_et_formules(tmp_path):
    w = openpyxl.Workbook()
    f = w.active
    for ligne in (["Heures de décembre"], [], ["Mécanicien", "Client", "Heures", "Montant"], ["Ada", "Lemoine", 1.5, "=C4*62"], ["Léo", "Rivière", 2.25, "=C5*62"],
                  ["Ada", "Ambulances", 6, "=C6*58"], ["Total", None, "=SUM(C4:C6)", "=SUM(D4:D6)"]):
        f.append(ligne)
    w.save(tmp_path / "heures.xlsx")
    compte = compter(tmp_path / "heures.xlsx", [{"libelle": "par mécanicien", "par": "Mécanicien", "somme": "Montant"}, {"libelle": "longues", "filtres": [
        {"colonne": "Heures", "test": "plus_grand", "valeur": "2"}], "somme": "heures"}])["comptes"]
    assert compte[0]["nombre"] == 3 and {p["valeur"]: p["nombre"] for p in compte[0]["par"]} == {"Ada": 2, "Léo": 1}
    assert compte[0]["somme"].replace("\u202f", "").replace("\u00a0", "").startswith("580") and compte[1]["nombre"] == 2 and compte[1]["somme"].startswith("8,25")


async def test_l_outil_s_offre_avec_un_tableau_et_une_question(db_session, clients, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    db_session.add(Conversation(id="fil", title="Clients"))
    db_session.add(Message(conversation_id="fil", role="user", content="combien sans mail ?", created_at=datetime(2027, 1, 4, 9),
                           extra_data=json.dumps({"attachments": [{"path": str(clients)}]})))
    db_session.add(Conversation(id="vide", title="Rien"))
    await db_session.commit()
    assert [o["function"]["name"] for o in await outils_de_comptage(db_session, "fil", ["combien sans mail ?"])] == [COMPTER]
    assert not await outils_de_comptage(db_session, "fil", ["mets-le en vert"]) and not await outils_de_comptage(db_session, "vide", ["combien sans mail ?"])
    lu = await execute_workspace_tool(COMPTER, {"comptes": [{"libelle": "sans mail", "filtres": [SANS]}]}, db_session, conversation_id="fil")
    assert '"nombre": 100' in lu and "cite-les tels quels" in lu
    assert "Aucun .csv" in await execute_workspace_tool(COMPTER, {"comptes": [{"libelle": "x"}]}, db_session, conversation_id="vide")


def test_l_outil_ne_fait_que_lire():
    from app.services import contexte_execution

    assert COMPTER in WORKSPACE_TOOL_NAMES
    assert any(isinstance(v, dict) and v.get(COMPTER) == LECTURE_SEULE for v in vars(contexte_execution).values())
