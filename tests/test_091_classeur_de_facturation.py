from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from app.services.skills import registry
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules
from app.services.skills.xlsx_generator import XlsxSkill, faits_de_facturation_demandes
from openpyxl import load_workbook
from openpyxl.styles.numbers import is_date_format

from tests.test_t4_7_rfc import evenements

DEMANDE = (
    "Crée un classeur Excel de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
    "mission B le 4 décembre pour 1 900 € HT. TVA 20 %, TTC et échéance à 30 jours avec formules, "
    "plus un total TTC."
)
CONTENU = (
    "| Mission | Date de facture | Montant HT | TVA (20 %) | TTC | Échéance (30 jours) |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| Mission A | 02/12/2026 | 950 | =C2*20% | =C2+D2 | =B2+30 |\n"
    "| Mission B | 04/12/2026 | 1900 | =C3*20% | =C3+D3 | =B3+30 |"
)
FACTURATION_SUR_LIBELLE = """
Date | Mission | HT | TVA 20 % | TTC | Échéance
--- | --- | --- | --- | --- | ---
02/12/2026 | Mission A | 950,00 | =B2*0,20 | =B2+C2 | =A2+30
04/12/2026 | Mission B | 1 900,00 | =B3*0,20 | =B3+C3 | =A3+30
 | | | | | Total TTC
 | | | | =SUM(D2:D3) |
"""
FACTURATION_TOTAL_DUPLIQUE = """
| Description de la mission | HT | TVA (20%) | TTC | Date de facturation | Échéance (30 jours) | Total TTC |
|---|---|---|---|---|---|---|
| Mission A | 950 | =B2*0.20 | =B2+C2 | 02/12/2026 | =EDATE(E2,1) | =SUM(D2:D3) |
| Mission B | 1900 | =B3*0.20 | =B3+C3 | 04/12/2026 | =EDATE(E3,1) | - |
| Total | =SUM(B2:B3) | =SUM(C2:C3) | =SUM(D2:D3) | - | - | =SUM(D2:D3) |
"""
FACTURATION_PAR_COLONNE = """
Mission A - 02/12/2026 | Mission B - 04/12/2026
---|---
Date | 02/12/2026 | 04/12/2026
Description | Mission A | Mission B
Montant HT | =B2 | =C2
TVA (20%) | =B3*0,2 | =C3*0,2
Montant TTC | =B3+B4 | =C3+C4
Échéance | 01/01/2027 | 03/01/2027
---|---
TOTAL TTC | =SUM(B5:C5) |
"""
FACTURATION_PRIX_UNITAIRE = """
| Désignation | Quantité | Prix unitaire HT (€) | TVA (%) | Total HT (€) | Total TTC (€) | Échéance (30 J) | Date de facturation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Mission A | 1 | 950 | =C2*20% | =B2*C2 | =E2*(1+C2) | =DATE(ANNEE(DATE(2026;12;4)); MOIS(DATE(2026;12;4)); JOUR(DATE(2026;12;4)))+30 | 11/12/2026 |
| Mission B | 1 | 1900 | =C3*20% | =B3*C3 | =E3*(1+C3) | =DATE(ANNEE(DATE(2026;12;4)); MOIS(DATE(2026;12;4)); JOUR(DATE(2026;12;4)))+30 | 11/12/2026 |
| --- | --- | --- | --- | =SUM(E2:E3) | =SUM(F2:F3) | | |
| | | | | | | | |
| **TOTAL TTC** | | | | | | | |
| | | | | | =F5 | | |

**Notes**
- TVA : 20 %
- Échéance : 30 jours après la facturation (du 4 décembre 2026)
"""
FACTURATION_SEPARATEURS_MIXTES = (
    "Référence\t|\tDescription\t|\tDate\t|\tHT\t|\tTVA 20%\t|\tTTC\t|\tÉchéance\n"
    "---\t---\t---\t---\t---\t---\t---\t---\n"
    "MISS-A\t|\tMission A - Décembre 2026\t|\t02/12/2026\t|=C2\t|=C2*0.20\t|=C2+C3\t|=B2+30\n"
    "MISS-B\t|\tMission B - Décembre 2026\t|\t04/12/2026\t|=C3\t|=C3*0.20\t|=C3+C4\t|=B3+30\n"
    "---\t---\t---\t---\t---\t---\t---\t---\n"
    "\t|\tTOTAL\t|\t\t|=SUM(C2:C3)\t|=SUM(D2:D3)\t|=SUM(E2:E3)\t|\t"
)


@pytest.mark.asyncio
async def test_facturation_excel_garde_les_colonnes_avec_separateurs_mixtes(tmp_path):
    skill = XlsxSkill(tmp_path)
    dates, montants, taux = faits_de_facturation_demandes(DEMANDE)
    params = SkillParams(
        title="Facturation - Missions décembre 2026",
        content=FACTURATION_SEPARATEURS_MIXTES,
        metadata={
            "_dates_facturation": dates,
            "_montants_ht_facturation": montants,
            "_taux_tva_facturation": taux,
            "_echeance_30_jours": True,
        },
    )
    apercu = skill.construire_classeur(params)
    try:
        assert [cellule.value for cellule in apercu.active[3]] == [
            "Référence", "Description", "Date", "HT", "TVA 20%", "TTC", "Échéance",
        ]
        assert not list(tmp_path.iterdir())
        resultat = await skill.execute(params)
        classeur = load_workbook(resultat.file_path)
        try:
            feuille = classeur.active
            assert feuille["A6"].value is None
            assert feuille["B6"].value == "TOTAL"
            assert feuille["G6"].value is None
            assert [feuille[adresse].value for adresse in ("G4", "G5")] == ["=C4+30", "=C5+30"]
            valeurs = valeurs_des_formules(classeur)
            assert valeurs["Données", 4, 6] == 1140
            assert valeurs["Données", 5, 6] == 2280
            assert valeurs["Données", 6, 6] == 3420
        finally:
            classeur.close()
    finally:
        apercu.close()


FACTURATION_REFERENCES_AU_TOTAL = """
Mission | Date | Montant HT | TVA 20 % | Montant TTC | Échéance
--- | --- | --- | --- | --- | ---
Mission A | 02/12/2026 | =B2 | =C2*20% | =C2+D2 | =EDATE(B2,1)
Mission B | 04/12/2026 | =B4 | =C4*20% | =C4+D4 | =EDATE(B4,1)
Total TTC |  |  |  | =SUM(E2:E3) |
"""


@pytest.mark.asyncio
async def test_facturation_excel_relit_la_mission_et_non_la_ligne_du_total(tmp_path):
    skill = XlsxSkill(tmp_path)
    dates, montants, taux = faits_de_facturation_demandes(DEMANDE)
    params = SkillParams(
        title="Facturation - Missions décembre 2026",
        content=FACTURATION_REFERENCES_AU_TOTAL,
        metadata={
            "_dates_facturation": dates,
            "_montants_ht_facturation": montants,
            "_taux_tva_facturation": taux,
            "_echeance_30_jours": True,
        },
    )
    apercu = skill.construire_classeur(params)
    try:
        assert [c.value for c in apercu.active[5][2:6]] == [1900, "=C5*20%", "=C5+D5", "=B5+30"]
        assert not list(tmp_path.iterdir())
        resultat = await skill.execute(params)
        classeur = load_workbook(resultat.file_path)
        try:
            assert [c.value for c in classeur.active[4][2:6]] == [950, "=C4*20%", "=C4+D4", "=B4+30"]
            assert [c.value for c in classeur.active[5][2:6]] == [c.value for c in apercu.active[5][2:6]]
            assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
        finally:
            classeur.close()
    finally:
        apercu.close()


def _facturation_avec_prix_unitaire(demande=DEMANDE):
    dates, montants, taux = faits_de_facturation_demandes(demande)
    return SkillParams(
        title="Classeur de facturation - Missions décembre 2026",
        content=FACTURATION_PRIX_UNITAIRE,
        metadata={
            "_dates_facturation": dates,
            "_montants_ht_facturation": montants,
            "_taux_tva_facturation": taux,
            "_echeance_30_jours": True,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("taux_demande", [True, False])
async def test_facturation_excel_ne_prend_pas_le_prix_unitaire_pour_la_tva(tmp_path, taux_demande):
    skill = XlsxSkill(tmp_path)
    demande = DEMANDE if taux_demande else DEMANDE.replace("TVA 20 %, ", "")
    params = _facturation_avec_prix_unitaire(demande)
    apercu = skill.construire_classeur(params)
    assert not list(tmp_path.glob("*.xlsx"))
    resultat = await skill.execute(params)
    classeur = load_workbook(resultat.file_path)
    try:
        valeurs = valeurs_des_formules(classeur)
        assert valeurs["Données", 6, 6] == (3420 if taux_demande else 4515350)
        for ligne in (4, 5):
            adresse = f"F{ligne}"
            formule = f"=E{ligne}*(1+20%)" if taux_demande else f"=E{ligne}*(1+C{ligne})"
            assert classeur.active[adresse].value == apercu.active[adresse].value == formule
    finally:
        apercu.close()
        classeur.close()


def test_facturation_excel_relit_la_date_de_chaque_mission(tmp_path):
    classeur = XlsxSkill(tmp_path).construire_classeur(_facturation_avec_prix_unitaire())
    try:
        cellules = [classeur.active[adresse] for adresse in ("G4", "G5")]
        assert [cellule.value for cellule in cellules] == ["=H4+30", "=H5+30"]
        assert all(is_date_format(cellule.number_format) for cellule in cellules)
    finally:
        classeur.close()


def test_facturation_excel_relit_le_total_ttc_dans_le_recapitulatif(tmp_path):
    classeur = XlsxSkill(tmp_path).construire_classeur(_facturation_avec_prix_unitaire())
    try:
        assert classeur.active["F7"].value is None
        assert classeur.active["F9"].value == "=F6"
        valeurs = valeurs_des_formules(classeur)
        assert valeurs["Données", 9, 6] == valeurs["Données", 6, 6] == 3420
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_facturation_excel_recale_les_missions_par_colonne(tmp_path):
    skill = XlsxSkill(tmp_path)
    dates, montants, taux = faits_de_facturation_demandes(DEMANDE)
    params = SkillParams(
        title="Classeur facturation - Missions A et B",
        content=FACTURATION_PAR_COLONNE,
        metadata={
            "_dates_facturation": dates,
            "_montants_ht_facturation": montants,
            "_taux_tva_facturation": taux,
            "_echeance_30_jours": True,
        },
    )
    resultat = await skill.execute(params)
    classeur = load_workbook(resultat.file_path)
    try:
        valeurs = valeurs_des_formules(classeur)
        assert [classeur.active[adresse].value for adresse in ("B6", "C6")] == [950, 1900]
        assert valeurs["Données", 8, 2] == 1140
        assert valeurs["Données", 8, 3] == 2280
        assert valeurs["Données", 10, 2] == 3420
        assert classeur.active["B9"].value == "=B4+30"
        assert classeur.active["C9"].value == "=C4+30"
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_facturation_excel_livre_le_total_ttc_repete(tmp_path):
    skill = XlsxSkill(tmp_path)
    params = SkillParams(
        title="Suivi de facturation",
        content=FACTURATION_TOTAL_DUPLIQUE,
        metadata={"_echeance_30_jours": True},
    )
    apercu = skill.construire_classeur(params)
    assert not list(tmp_path.glob("*.xlsx"))
    resultat = await skill.execute(params)
    classeur = load_workbook(resultat.file_path)
    try:
        assert apercu.active["G6"].value == classeur.active["G6"].value == "=D6"
        valeurs = valeurs_des_formules(classeur)
        assert valeurs["Données", 6, 4] == valeurs["Données", 6, 7] == 3420
    finally:
        apercu.close()
        classeur.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("contact_demande", [False, True])
async def test_facturation_excel_propose_la_carte_demandee(client, monkeypatch, contact_demande):
    from app.services import llm

    simulation = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))
    monkeypatch.setattr(chat, "get_llm_service", lambda: simulation)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    outils_recus = set()

    async def flux(contexte, outils):
        if not contact_demande and "Laisse les champs facultatifs vides" not in contexte.system_prompt:
            yield StreamEvent(type="text", content="Veux-tu que j’ajoute ton nom et ton adresse professionnelle ?")
            yield StreamEvent(type="done", stop_reason="end_turn")
            return
        outils_recus.update(outil["function"]["name"] for outil in outils)
        if "create_contact" in outils_recus:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="contact", name="create_contact",
                arguments={"first_name": "Claire", "last_name": "Essai"}
                if contact_demande else {"first_name": "Client", "last_name": "Facturation"},
            ))
        if contact_demande or "create_contact" not in outils_recus:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="classeur", name="generate_document",
                arguments={"format": "xlsx", "title": "Facturation décembre 2026", "content": CONTENU},
            ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(simulation, "stream_response_with_tools", flux)
    monkeypatch.setattr(simulation, "continue_with_tool_results", suite)

    fil = await client.post("/api/chat/conversations", json={"title": "Facturation fictive"})
    assert fil.status_code in (200, 201)
    demande = DEMANDE + (" Ajoute aussi Claire Essai à mes contacts." if contact_demande else "")
    resultat = await client.post("/api/chat/send", json={
        "conversation_id": fil.json()["id"], "message": demande, "include_memory": False,
    })
    assert resultat.status_code == 200
    cartes = [e["confirmation"] for e in evenements(resultat) if e["type"] == "confirmation_required"]
    attendu = ["create_contact", "generate_document"] if contact_demande else ["generate_document"]
    assert [carte["tool_name"] for carte in cartes] == attendu
    assert cartes[-1]["arguments"]["format"] == "xlsx"
    assert ("create_invoice" in outils_recus) is contact_demande


@pytest.mark.asyncio
@pytest.mark.parametrize(("origine_echeance", "ht_autoreferent"), [
    (None, False), ("", False), (" à compter d’aujourd’hui", False), (None, True),
])
async def test_facturation_excel_recale_tva_et_ttc_avant_accord(
    client, monkeypatch, tmp_path: Path, origine_echeance: str | None, ht_autoreferent: bool,
):
    from app.services import llm

    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    simulation = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))
    monkeypatch.setattr(chat, "get_llm_service", lambda: simulation)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    demande = DEMANDE
    contenu = FACTURATION_SUR_LIBELLE
    if origine_echeance is not None:
        demande = demande.replace("à 30 jours", "à 30 jours" + origine_echeance)
        contenu = contenu.replace("=A2+30", "=TODAY()+30").replace("=A3+30", "=TODAY()+30")
    if ht_autoreferent:
        contenu = (
            CONTENU.replace("| 950 |", "| =C2 |").replace("| 1900 |", "| =$C$3 |")
            + "\n| Total | | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | |"
        )

    async def flux(contexte, outils):
        assert contexte.messages[-1].content == demande
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="classeur", name="generate_document", arguments={
                "format": "xlsx", "title": "Facturation décembre 2026", "content": contenu,
            },
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(simulation, "stream_response_with_tools", flux)
    monkeypatch.setattr(simulation, "continue_with_tool_results", suite)
    fil = (await client.post("/api/chat/conversations", json={"title": "Facturation fictive"})).json()
    reponse = await client.post("/api/chat/send", json={
        "conversation_id": fil["id"], "message": demande, "include_memory": False,
    })
    [carte] = [e["confirmation"] for e in evenements(reponse) if e["type"] == "confirmation_required"]
    apercu = carte["arguments"]["_apercu_classeur"]["feuilles"][0]["lignes"]
    attendues = {"D4": "=C4*0.20", "E4": "=C4+D4", "D5": "=C5*0.20", "E5": "=C5+D5", "E7": "=SUM(E4:E5)"}
    if ht_autoreferent:
        attendues.update({
            "C4": 950, "C5": 1900, "D4": "=C4*20%", "D5": "=C5*20%",
            "C6": "=SUM(C4:C5)", "D6": "=SUM(D4:D5)", "E6": "=SUM(E4:E5)", "E7": None,
        })
        assert apercu[2][2] == "950,00 €"
        assert apercu[3][2] == "1\u202f900,00 €"
    colonne_date = "B" if ht_autoreferent else "A"
    for ligne in (4, 5):
        attendues[f"F{ligne}"] = "=TODAY()+30" if origine_echeance else f"={colonne_date}{ligne}+30"
        assert apercu[ligne - 2][3:6] == [attendues[f"{colonne}{ligne}"] for colonne in "DEF"]
    assert not list(registre.output_dir.glob("*.xlsx"))

    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "conversation_id": fil["id"], "approved": True,
    })
    assert accord.status_code == 200 and accord.json()["status"] == "executed"
    [document] = accord.json()["skill_files"]
    classeur = load_workbook(registre.output_dir / document["file_name"])
    try:
        assert {cellule: classeur.active[cellule].value for cellule in attendues} == attendues
    finally:
        classeur.close()


FACTURATION_REGROUPEE = """
| Date de facturation | Mission A | Mission B | Total HT | TVA 20 % | TTC | Échéance (30 jours) |
| --- | --- | --- | --- | --- | --- | --- |
| 01/12/2026 | 950 € | 1 900 € | =C2+B2 | =D2*0.2 | =D2+E2 | =TODAY()+30 |
| | | | | | | |
| TOTAL TTC | | | =D2 | | =F2 | |
"""


def _carte_de_facturation(contenu, demande=DEMANDE):
    from app.services.skills.apercu_classeur import poser_apercu_du_classeur

    arguments = {
        "format": "xlsx", "title": "Facturation décembre 2026", "content": contenu,
        "_echeance_30_jours": chat._echeance_de_classeur_a_30_jours(demande),
    }
    poser_apercu_du_classeur(arguments, demande=demande)
    return arguments


@pytest.mark.asyncio
async def test_facturation_separe_les_echeances_regroupees_sur_une_ligne(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_REGROUPEE)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[:2] for ligne in lignes[2:4]] == [["Mission A", "02/12/2026"], ["Mission B", "04/12/2026"]]
    assert [ligne[5] for ligne in lignes[2:4]] == ["=B4+30", "=B5+30"]
    assert not list(tmp_path.iterdir())

    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        feuille = classeur.active
        for n, montant in ((4, 950), (5, 1900)):
            assert feuille[f"C{n}"].value == montant
            assert feuille[f"B{n}"].value.strftime("%d/%m/%Y") == lignes[n - 2][1]
            assert feuille[f"F{n}"].value == lignes[n - 2][5]
            assert is_date_format(feuille[f"F{n}"].number_format)
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
        feuille["C4"] = 1000
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3480
    finally:
        classeur.close()


@pytest.mark.parametrize("demande", [
    DEMANDE.replace("1 900", "1 800"),
    DEMANDE.replace("4 décembre", "2 décembre"),
    DEMANDE.replace("20 %", "10 %"),
    DEMANDE.replace("à 30 jours", "à 30 jours à compter d’aujourd’hui"),
    DEMANDE.replace("mission B", "mission A"),
])
def test_facturation_garde_le_tableau_groupe_si_les_faits_ne_concordent_pas(demande):
    arguments = _carte_de_facturation(FACTURATION_REGROUPEE, demande)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[1][1:3] == ["Mission A", "Mission B"]
    assert lignes[2][-1] == "=TODAY()+30"


FACTURATION_FIGEE = """
Mission | Date de facture | HT (€) | TVA (20 %) [=D2*0.2] | TTC [=D2+E2] | Échéance [=EDATE(C2;-30)] | Observations
--- | --- | --- | ---: | ---: | ---: | ---
Mission A | 02/12/2026 | 950 | 190 | 1 140 | 01/01/2027 | Prestation
Mission B | 04/12/2026 | 1 900 | 380 | 2 280 | 03/01/2027 | Prestation
--- | --- | --- | --- | ---: | --- | ---
TOTAL | - | 2 850 | 570 | 3 420 | - | TTC global
"""


@pytest.mark.asyncio
async def test_facturation_calcule_les_valeurs_figees_sous_les_formules(client, monkeypatch, tmp_path):
    from app.services import llm

    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    simulation = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))
    monkeypatch.setattr(chat, "get_llm_service", lambda: simulation)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))

    consignes = []

    async def flux(contexte, outils):
        consignes.append(contexte.system_prompt)
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="classeur", name="generate_document", arguments={
                "format": "xlsx", "title": "Facturation décembre 2026", "content": FACTURATION_FIGEE,
            },
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(simulation, "stream_response_with_tools", flux)
    monkeypatch.setattr(simulation, "continue_with_tool_results", suite)
    fil = (await client.post("/api/chat/conversations", json={"title": "Facturation fictive"})).json()
    reponse = await client.post("/api/chat/send", json={
        "conversation_id": fil["id"], "message": DEMANDE, "include_memory": False,
    })
    [carte] = [e["confirmation"] for e in evenements(reponse) if e["type"] == "confirmation_required"]
    apercu = carte["arguments"]["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert apercu[1][3:6] == ["TVA (20 %)", "TTC", "Échéance"]
    assert "dans les cellules de données" in consignes[0]
    assert not list(registre.output_dir.glob("*.xlsx"))
    for n in (4, 5):
        assert apercu[n - 2][3:6] == [f"=C{n}*20%", f"=C{n}+D{n}", f"=B{n}+30"]

    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "conversation_id": fil["id"], "approved": True,
    })
    assert accord.status_code == 200 and accord.json()["status"] == "executed"
    [document] = accord.json()["skill_files"]
    classeur = load_workbook(registre.output_dir / document["file_name"])
    try:
        feuille = classeur.active
        for n in (4, 5):
            assert [c.value for c in feuille[n][3:6]] == apercu[n - 2][3:6]
            assert is_date_format(feuille[f"F{n}"].number_format)
            assert feuille[f"G{n}"].value == "Prestation"
        assert feuille["G6"].value == "TTC global"
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
        feuille["C4"] = 1000
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs["Données", 6, c] for c in (3, 4, 5)] == [2900, 580, 3480]
    finally:
        classeur.close()


@pytest.mark.parametrize(("demande", "contenu"), [
    (DEMANDE.replace("avec formules", "sans formules"), FACTURATION_FIGEE),
    (DEMANDE.replace("1 900", "1 800"), FACTURATION_FIGEE),
    (DEMANDE, FACTURATION_FIGEE.replace("Mission B", "Mission A")),
    (DEMANDE, FACTURATION_FIGEE.replace("Échéance [=EDATE(C2;-30)]", "Échéance")),
    (DEMANDE, FACTURATION_FIGEE.replace("2 280", "=C3+D3")),
])
def test_facturation_garde_les_valeurs_si_le_calcul_est_ambigu(demande, contenu):
    lignes = _carte_de_facturation(contenu, demande)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[1][3] == "TVA (20 %) [=D2*0.2]"
    assert lignes[2][3] == "190,00 €"


FACTURATION_MISSIONS_ABREGEES = """
| Mission | Date | Description | Montant HT | TVA (20%) | Montant TTC | Échéance |
| --- | --- | --- | --- | --- | --- | --- |
| A | 02/12/2026 | Prestation Services | =D2 | =D2*0.20 | =D2+E2 | =EDATE(C2,30) |
| B | 04/12/2026 | Prestation Services | =D3 | =D3*0.20 | =D3+E3 | =EDATE(C3,30) |
| Total | - | - | =SUM(D2:D3) | =SUM(E2:E3) | =SUM(F2:F3) | - |
"""


@pytest.mark.asyncio
async def test_facturation_identifie_la_mission_abregee_malgre_la_description(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_MISSIONS_ABREGEES)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[3] for ligne in lignes[2:4]] == ["950,00 €", "1\u202f900,00 €"]
    assert not list(tmp_path.iterdir())
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        for i, montant in ((4, 950), (5, 1900)):
            assert classeur.active[f"C{i}"].value == "Prestation Services"
            assert classeur.active[f"D{i}"].value == montant
            assert classeur.active[f"G{i}"].value == f"=B{i}+30"
        assert valeurs_des_formules(classeur)["Données", 6, 6] == 3420
    finally:
        classeur.close()


@pytest.mark.parametrize("contenu", [
    FACTURATION_MISSIONS_ABREGEES.replace("04/12/2026", "03/12/2026"),
    FACTURATION_MISSIONS_ABREGEES.replace("| B |", "| A |"),
    FACTURATION_MISSIONS_ABREGEES.replace("| B |", "| C |"),
    FACTURATION_MISSIONS_ABREGEES.replace("| Mission |", "| Référence |"),
])
def test_facturation_ne_devine_pas_la_mission_abregee(contenu):
    lignes = _carte_de_facturation(contenu)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[3] for ligne in lignes[2:4]] == ["=D4", "=D5"]


FACTURATION_ECHEANCES_ADDITIONNEES = """
Date | Mission | Montant HT | TVA (20%) | Total TTC | Échéance
--- | --- | --- | --- | --- | ---
02/12/2026 | Mission A | 950 | =C2*0.20 | =C2+E2 | =EDATE(A2,1)
04/12/2026 | Mission B | 1 900 | =C3*0.20 | =C3+E3 | =EDATE(A3,1)
--- | **TOTAL** | **2 850** | **=SUM(D2:D3)** | **=SUM(F2:F3)** | ---
"""


@pytest.mark.asyncio
async def test_facturation_totalise_les_ttc_et_non_les_echeances(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_ECHEANCES_ADDITIONNEES)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4][1:6] == ["TOTAL", "=SUM(C4:C5)", "=SUM(D4:D5)", "=SUM(E4:E5)", "---"]
    assert not list(tmp_path.iterdir())
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        assert [c.value for c in classeur.active[6][1:6]] == lignes[4][1:6]
        assert [classeur.active[f"F{i}"].value for i in (4, 5)] == ["=A4+30", "=A5+30"]
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
        classeur.active["C5"] = 2000
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs["Données", 6, c] for c in (3, 4, 5)] == [2950, 590, 3540]
    finally:
        classeur.close()


@pytest.mark.parametrize("contenu", [
    FACTURATION_ECHEANCES_ADDITIONNEES.replace("2 850", "2 500"),
    FACTURATION_ECHEANCES_ADDITIONNEES.replace("**TOTAL**", "Autre montant"),
    FACTURATION_ECHEANCES_ADDITIONNEES.replace("Échéance", "Montant remisé"),
    FACTURATION_ECHEANCES_ADDITIONNEES.replace("=SUM(D2:D3)", "570"),
])
def test_facturation_ne_deplace_pas_un_total_non_corrobore(contenu):
    lignes = _carte_de_facturation(contenu)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4][4] == "=SUM(F4:F5)"


FACTURATION_DATE_ECHEANCE = """
Date | Mission | Montant HT | TVA (20%) | Montant TTC | Échéance (en jours) | Date d'échéance
--- | --- | --- | --- | --- | --- | ---
02/12/2026 | Mission A | 950 | =C2*0.20 | =C2*1.20 | 30 | =EDATE(A2,1)
04/12/2026 | Mission B | 1900 | =C3*0.20 | =C3*1.20 | 30 | =EDATE(A3,1)
--- | TOTAL | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | | |
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("titre", ["Date d'échéance", "Date d’échéance"])
async def test_facturation_date_echeance_applique_les_trente_jours_demandes(tmp_path, titre):
    arguments = _carte_de_facturation(FACTURATION_DATE_ECHEANCE.replace("Date d'échéance", titre))
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[6] for ligne in lignes[2:4]] == ["=A4+30", "=A5+30"]
    assert not list(tmp_path.iterdir())
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        for i in (4, 5):
            assert classeur.active[f"F{i}"].value == 30
            assert not is_date_format(classeur.active[f"F{i}"].number_format)
            assert classeur.active[f"G{i}"].value == lignes[i - 2][6]
            assert is_date_format(classeur.active[f"G{i}"].number_format)
    finally:
        classeur.close()


def test_facturation_date_echeance_conserve_le_mois_demande():
    contenu = FACTURATION_DATE_ECHEANCE.replace("Échéance (en jours) | ", "").replace("30 | ", "")
    contenu = contenu.replace("--- | --- | --- | --- | --- | --- | ---", "--- | --- | --- | --- | --- | ---")
    arguments = _carte_de_facturation(contenu, DEMANDE.replace("30 jours", "un mois"))
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[5] for ligne in lignes[2:4]] == ["=EDATE(A4,1)", "=EDATE(A5,1)"]


FACTURATION_RAPPELS_SUR_DATES = """
| Date | Mission | Montant HT | TVA (20%) | Montant TTC | Échéance | Total TTC |
| --- | --- | --- | --- | --- | --- | --- |
| 02/12/2026 | Mission A | =B2 | =C2*0.2 | =C2+D2 | =DATE(YEAR(A2),MONTH(A2),DAY(A2)+30) | =SUM(F2:F3) |
| 04/12/2026 | Mission B | =B3 | =C3*0.2 | =C3+D3 | =DATE(YEAR(A3),MONTH(A3),DAY(A3)+30) |  |
|  |  | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) |  | =SUM(F2:F3) |
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("ht_saisis", [False, True])
async def test_facturation_rappels_sur_dates_suivent_le_total_ttc(tmp_path, ht_saisis):
    contenu = FACTURATION_RAPPELS_SUR_DATES
    if ht_saisis:
        contenu = contenu.replace("=B2", "950").replace("=B3", "1900")
    arguments = _carte_de_facturation(contenu)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[2][6] == "=E6"
    assert [ligne[2] for ligne in lignes[2:4]] == ["950,00 €", "1\u202f900,00 €"]
    assert not list(tmp_path.iterdir())
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        feuille = classeur.active
        assert feuille["G4"].value == feuille["G6"].value == "=E6"
        assert feuille["F6"].value is None
        for ht, attendu in ((950, 3420), (1000, 3480)):
            feuille["C4"] = ht
            valeurs = valeurs_des_formules(classeur)
            assert [valeurs["Données", i, j] for i, j in ((6, 5), (4, 7), (6, 7))] == [attendu] * 3
    finally:
        classeur.close()


@pytest.mark.parametrize("contenu", [
    FACTURATION_RAPPELS_SUR_DATES.replace("=SUM(E2:E3)", "=SUM(D2:D3)"),
    FACTURATION_RAPPELS_SUR_DATES.replace("Total TTC", "Autre total"),
    FACTURATION_RAPPELS_SUR_DATES.replace("Mission B", "Mission C"),
    FACTURATION_RAPPELS_SUR_DATES.replace("=B3", "2100"),
    FACTURATION_RAPPELS_SUR_DATES.replace("=C3*0.2", "=C3*0.1"),
    FACTURATION_RAPPELS_SUR_DATES.replace("TVA (20%)", "TVA (10%)"),
    FACTURATION_RAPPELS_SUR_DATES.replace("=SUM(F2:F3)", "=SUM(F2:F4)", 1),
])
def test_facturation_rappels_sur_dates_sans_concordance(contenu):
    lignes = _carte_de_facturation(contenu)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[2][2] == "=B4"
    assert lignes[2][6] != "=E6"


FACTURATION_TOTAL_DATE = """
| Date | Mission | HT | TVA (20%) | TTC | Échéance |
| --- | --- | --- | --- | --- | --- |
| 02/12/2026 | Mission A | =C2 | =C2*20% | =C2+D2 | =EDATE(A2,1) |
| 04/12/2026 | Mission B | =C3 | =C3*20% | =C3+D3 | =EDATE(A3,1) |
| | **TOTAL** | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | =EDATE(MAX(A2:A3),1) |
"""


@pytest.mark.asyncio
async def test_facturation_seules_les_missions_ont_une_echeance(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_TOTAL_DATE)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[5] for ligne in lignes[2:4]] == ["=A4+30", "=A5+30"]
    assert lignes[4] == ["", "TOTAL", "=SUM(C4:C5)", "=SUM(D4:D5)", "=SUM(E4:E5)"]
    assert not list(tmp_path.glob("*.xlsx"))
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        assert classeur.active["F6"].value is None
        assert [classeur.active[f"F{i}"].value for i in (4, 5)] == ["=A4+30", "=A5+30"]
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
    finally:
        classeur.close()


@pytest.mark.parametrize(("demande", "contenu", "attendu"), [
    (DEMANDE.replace("30 jours", "un mois"), FACTURATION_TOTAL_DATE, "=EDATE(MAX(A4:A5),1)"),
    (DEMANDE, FACTURATION_TOTAL_DATE.replace("EDATE(MAX(A2:A3),1)", "MAX(F2:F3)"), "=MAX(F4:F5)"),
    (DEMANDE, FACTURATION_TOTAL_DATE.replace("Mission B", "Mission C"), "=EDATE(MAX(A4:A5),1)"),
])
def test_facturation_conserve_un_calcul_de_synthese_distinct(demande, contenu, attendu):
    lignes = _carte_de_facturation(contenu, demande)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4][5] == attendu


FACTURATION_TVA_CIRCULAIRE = """
| Description | Date de facturation | Montant HT | TVA (20%) | Montant TTC | Échéance (30 jours) |
| --- | --- | --- | --- | --- | --- |
| Mission A | 02/12/2026 | 950 | =D2*0.20 | =D2+E2 | =EDATE(B2, 1) |
| Mission B | 04/12/2026 | 1900 | =D3*0.20 | =D3+E3 | =EDATE(B3, 1) |
| TOTAL | | =SUM(D2:D3) | =E2+E3 | =F2+F3 | |
"""
FACTURATION_TVA_CIRCULAIRE_SOMMES = """
| Désignation | Date | Montant HT | TVA 20 % | Montant TTC | Échéance (30 j) |
| --- | --- | --- | --- | --- | --- |
| Mission A | 02/12/2026 | 950 | =D2*0.2 | =D2+E2 | =EDATE(B2,1) |
| Mission B | 04/12/2026 | 1900 | =D3*0.2 | =D3+E3 | =EDATE(B3,1) |
| Total | | =SUM(D2:D3) | =SUM(E2:E3) | =SUM(F2:F3) | |
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [FACTURATION_TVA_CIRCULAIRE, FACTURATION_TVA_CIRCULAIRE_SOMMES])
async def test_facturation_recale_les_autoreferences_de_tva_et_les_sommes(tmp_path, contenu):
    arguments = _carte_de_facturation(contenu)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    for i in (4, 5):
        assert lignes[i - 2][3:6] == [f"=C{i}*20%", f"=C{i}+D{i}", f"=B{i}+30"]
    assert lignes[4][2:] == ["=SUM(C4:C5)", "=SUM(D4:D5)", "=SUM(E4:E5)"]
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=contenu, metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        feuille = classeur.active
        for i in (4, 5):
            assert [c.value for c in feuille[i][3:6]] == lignes[i - 2][3:6]
        assert feuille["F6"].value is None
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs["Données", 6, c] for c in (3, 4, 5)] == [2850, 570, 3420]
        feuille["C4"] = 1000
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3480
    finally:
        classeur.close()


@pytest.mark.parametrize("contenu", [
    FACTURATION_TVA_CIRCULAIRE.replace("=D3*0.20", "=D3*0.10"),
    FACTURATION_TVA_CIRCULAIRE.replace("20%", "10%"),
    FACTURATION_TVA_CIRCULAIRE.replace("1900", "1800"),
    FACTURATION_TVA_CIRCULAIRE.replace("=F2+F3", "=F2+F4"),
    FACTURATION_TVA_CIRCULAIRE.replace("=D3+E3", "=C3+E3"),
])
def test_facturation_garde_le_refus_si_le_decalage_n_est_pas_etabli(contenu):
    lignes = _carte_de_facturation(contenu)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[2][3] == "=D4*0.20"


FACTURATION_HT_SUR_DATE = """
Mission | Date | Montant HT (€) | TVA 20 % (€) | TTC (€) | Échéance
--- | --- | --- | --- | --- | ---
Mission A | 02/12/2026 | =B2 | =C2*20% | =C2*1,20 | =DATE(YEAR(B2); MONTH(B2); DAY(B2)) + 30
Mission B | 04/12/2026 | =B3 | =C3*20% | =C3*1,20 | =DATE(YEAR(B3); MONTH(B3); DAY(B3)) + 30
Total TTC | - | =SUM(C2:C3) | - | =SUM(E2:E3) | -
"""


@pytest.mark.asyncio
async def test_facturation_retablit_un_ht_qui_reproduit_la_date_de_sa_mission(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_HT_SUR_DATE)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[2] for ligne in lignes[2:4]] == ["950,00 €", "1\u202f900,00 €"]
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        assert [classeur.active[f"C{i}"].value for i in (4, 5)] == [950, 1900]
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs["Données", i, 5] for i in (4, 5, 6)] == [1140, 2280, 3420]
    finally:
        classeur.close()


@pytest.mark.parametrize(("contenu", "attendu"), [
    (FACTURATION_HT_SUR_DATE.replace("02/12/2026", "03/12/2026"), "=B4"),
    (FACTURATION_HT_SUR_DATE.replace("=B2 |", "=B3 |"), "=B5"),
    (FACTURATION_HT_SUR_DATE.replace("Mission A", "Mission C"), "=B4"),
    (FACTURATION_HT_SUR_DATE.replace("=B2 |", "=500+450 |"), "=500+450"),
])
def test_facturation_ne_remplace_pas_un_ht_non_corrobore(contenu, attendu):
    lignes = _carte_de_facturation(contenu)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[2][2] == attendu


FACTURATION_LIBELLE_SUR_HT = """
| Date | Mission | Montant HT | TVA 20 % | Montant TTC | Échéance |
| --- | --- | --- | --- | --- | --- |
| 02/12/2026 | Mission A | 950 | =C2*0.20 | =C2+E2 | =EDATE(A2;30) |
| 04/12/2026 | Mission B | 1 900 | =C3*0.20 | =C3+E3 | =EDATE(A3;30) |
| | | **TOTAL** | =SUM(C2:C3) | =SUM(E2:E3) | |
"""


@pytest.mark.asyncio
async def test_facturation_libere_le_total_ht_occupe_par_le_libelle(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_LIBELLE_SUR_HT)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4] == ["", "TOTAL", "=SUM(C4:C5)", "", "=SUM(E4:E5)"]
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        assert [c.value for c in classeur.active[6][1:5]] == ["TOTAL", "=SUM(C4:C5)", None, "=SUM(E4:E5)"]
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs["Données", 6, c] for c in (3, 5)] == [2850, 3420]
    finally:
        classeur.close()


@pytest.mark.parametrize("contenu", [
    FACTURATION_LIBELLE_SUR_HT.replace("| | | **TOTAL**", "| | Rappel | **TOTAL**"),
    FACTURATION_LIBELLE_SUR_HT.replace("=SUM(C2:C3)", "=SUM(D2:D3)"),
    FACTURATION_LIBELLE_SUR_HT.replace("=SUM(E2:E3)", "=SUM(E2:E4)"),
])
def test_facturation_ne_deplace_pas_le_libelle_si_le_total_est_ambigu(contenu):
    lignes = _carte_de_facturation(contenu)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4][2] == "TOTAL"


FACTURATION_DATE_DE_LA_MISSION = """
| Date de la mission | Mission | Montant HT | TVA (20%) | TTC | Échéance |
| --- | --- | --- | --- | --- | --- |
| 2026-12-02 | Mission A | 950 | =C2*20% | =C2+D2 | =EDATE(B2,30) |
| 2026-12-04 | Mission B | 1900 | =C3*20% | =C3+D3 | =EDATE(B3,30) |
| | TOTAL | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | |
"""


@pytest.mark.asyncio
async def test_facturation_echeance_de_la_mission_depuis_sa_date(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_DATE_DE_LA_MISSION)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[5] for ligne in lignes[2:4]] == ["=A4+30", "=A5+30"]
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        for i in (4, 5):
            cellule = classeur.active[f"F{i}"]
            assert cellule.value == f"=A{i}+30"
            assert is_date_format(cellule.number_format)
    finally:
        classeur.close()


@pytest.mark.parametrize(("demande", "contenu"), [
    (DEMANDE.replace("30 jours", "un mois"), FACTURATION_DATE_DE_LA_MISSION),
    (DEMANDE, FACTURATION_DATE_DE_LA_MISSION.replace("Date de la mission", "Date de la relance")),
])
def test_facturation_sans_delai_ou_date_de_la_mission(demande, contenu):
    lignes = _carte_de_facturation(contenu, demande)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[5] for ligne in lignes[2:4]] == ["=EDATE(B4,30)", "=EDATE(B5,30)"]


FACTURATION_AVEC_STATUT = """
Mission | Date de facturation | HT | TVA (20%) | TTC | Échéance (30 jours) | Statut
--- | --- | --- | --- | --- | --- | ---
Mission A | 02/12/2026 | 950 | =C2*20% | =C2+D2 | =B2+30 | Payée
Mission B | 04/12/2026 | 1 900 | =C3*20% | =C3+D3 | =B3+30 | Payée
TOTAL | | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | | -
"""


@pytest.mark.asyncio
@pytest.mark.parametrize(("precision", "statut"), [
    ("", "Non renseigné"),
    (" Les deux missions ont été payées.", "Payée"),
])
async def test_facturation_statut_de_paiement_dans_la_carte_et_le_fichier(
    client, monkeypatch, tmp_path, precision, statut,
):
    from app.services import llm

    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    simulation = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))
    monkeypatch.setattr(chat, "get_llm_service", lambda: simulation)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))

    async def flux(contexte, outils):
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="classeur", name="generate_document", arguments={
                "format": "xlsx", "title": "Facturation", "content": FACTURATION_AVEC_STATUT,
            },
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    monkeypatch.setattr(simulation, "stream_response_with_tools", flux)
    fil = (await client.post("/api/chat/conversations", json={"title": "Facturation fictive"})).json()
    reponse = await client.post("/api/chat/send", json={
        "conversation_id": fil["id"], "message": DEMANDE + precision, "include_memory": False,
    })
    [carte] = [e["confirmation"] for e in evenements(reponse) if e["type"] == "confirmation_required"]
    apercu = carte["arguments"]["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[6] for ligne in apercu[2:4]] == [statut, statut]
    assert not list(registre.output_dir.glob("*.xlsx"))
    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "conversation_id": fil["id"], "approved": True,
    })
    assert accord.status_code == 200 and accord.json()["status"] == "executed"
    [chemin] = registre.output_dir.glob("*.xlsx")
    classeur = load_workbook(chemin)
    try:
        assert [classeur.active[f"G{i}"].value for i in (4, 5)] == [statut, statut]
    finally:
        classeur.close()


@pytest.mark.parametrize(("premiere", "provenance"), [(False, "sans_document"), (True, "documents")])
def test_facturation_statut_de_paiement_conserve_avec_une_autre_source(premiere, provenance):
    from app.services.skills.apercu_classeur import poser_apercu_du_classeur

    arguments = {
        "format": "xlsx", "title": "Facturation", "content": FACTURATION_AVEC_STATUT,
        "_provenance_documents": provenance, "_reglement_inconnu": True,
    }
    poser_apercu_du_classeur(arguments, demande=DEMANDE, premiere_demande=premiere)
    assert "_reglement_inconnu" not in arguments
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert [ligne[6] for ligne in lignes[2:4]] == ["Payée", "Payée"]


FACTURATION_SOMMES_SUR_TOTAL = """
Mission | Date de facturation | HT | TVA (20%) | TTC | Échéance (30 jours) | Statut
--- | --- | --- | --- | --- | --- | ---
Mission A | 02/12/2026 | 950,00 | =B3*0,20 | =B3*1,20 | =DATE(27,1,2) | Payée
Mission B | 04/12/2026 | 1 900,00 | =B4*0,20 | =B4*1,20 | =DATE(27,1,4) | Payée
--- | --- | --- | --- | --- | --- | ---
TOTAL | 02/12/2026 | =SUM(C3:C4) | =SUM(D3:D4) | =SUM(E3:E4) | - | -

"""


@pytest.mark.asyncio
async def test_facturation_exclut_le_total_des_trois_sommes(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_SOMMES_SUR_TOTAL)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4][1:5] == ["", "=SUM(C4:C5)", "=SUM(D4:D5)", "=SUM(E4:E5)"]
    for i in (4, 5):
        assert lignes[i - 2][3:6] == [f"=C{i}*20%", f"=C{i}+D{i}", f"=B{i}+30"]
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        assert [c.value for c in classeur.active[6][2:5]] == lignes[4][2:5]
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs["Données", 6, c] for c in (3, 4, 5)] == [2850, 570, 3420]
        classeur.active["C4"] = 1000
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3480
    finally:
        classeur.close()


@pytest.mark.parametrize(("demande", "contenu"), [
    (DEMANDE.replace("avec formules", "sans formules"), FACTURATION_SOMMES_SUR_TOTAL),
    (DEMANDE.replace("1 900", "1 800"), FACTURATION_SOMMES_SUR_TOTAL),
    (DEMANDE, FACTURATION_SOMMES_SUR_TOTAL.replace("=B4*1,20", "=B4*1,10")),
    (DEMANDE, FACTURATION_SOMMES_SUR_TOTAL.replace("=SUM(E3:E4)", "=SUM(E2:E3)")),
])
def test_facturation_sans_les_faits_de_la_demande_les_sommes_visent_leurs_lignes(demande, contenu):
    """0.94 : ce modèle compte l'en-tête en ligne 2. Sans ce décalage-là, la somme prenait une mission et elle-même
    (`=SUM(C5:C6)` en C6), et le classeur était refusé après l'accord. La demande n'a pas à le prouver."""
    lignes = _carte_de_facturation(contenu, demande)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[4][2] == "=SUM(C4:C5)"


FACTURATION_TABULEE = (
    "Date\t\t\t\t\t\t\t| --- | --- | --- | --- | --- | --- |\n"
    "Mission A\t\t\t\t\t\t\t\t| 02/12/2026\t\tMission A\t\t950\t\t=B2*0.20\t\t=B2+C2\t\t=EDATE(A2, 1) |\n"
    "Mission B\t\t\t\t\t\t\t\t| 04/12/2026\t\tMission B\t\t1900\t\t=B3*0.20\t\t=B3+C3\t\t=EDATE(A3, 1) |\n"
    "\t\tTotal\t\t\t\t\t\t|\t\tTotal\t\t=SUM(B2:B3)\t\t=SUM(C2:C3)\t\t=SUM(D2:D3)\t\t|"
)


@pytest.mark.asyncio
async def test_facturation_tabulee_retablit_les_formules_de_chaque_mission(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_TABULEE)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[1] == ["Mission", "Date", "HT", "TVA 20 %", "TTC", "Échéance"]
    assert lignes[4][2:] == ["=SUM(C4:C5)", "=SUM(D4:D5)", "=SUM(E4:E5)"]
    assert not list(tmp_path.iterdir())
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        for i in (4, 5):
            ligne = classeur.active[i]
            assert [c.value for c in ligne[3:]] == lignes[i - 2][3:] == [f"=C{i}*20%", f"=C{i}+D{i}", f"=B{i}+30"]
            assert is_date_format(ligne[5].number_format)
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
        classeur.active["C5"] = 2000
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3540
    finally:
        classeur.close()


@pytest.mark.parametrize(("demande", "contenu"), [
    (DEMANDE.replace("avec formules", "sans formules"), FACTURATION_TABULEE),
    (DEMANDE.replace("20 %", "10 %"), FACTURATION_TABULEE),
    (DEMANDE.replace("1 900", "1 800"), FACTURATION_TABULEE),
    (DEMANDE, FACTURATION_TABULEE.replace("04/12/2026", "05/12/2026")),
    (DEMANDE, FACTURATION_TABULEE.replace("Mission B", "Mission C", 1)),
    (DEMANDE, FACTURATION_TABULEE.replace("=B3+C3", "=B3-C3")),
    (DEMANDE, FACTURATION_TABULEE.replace("=SUM(D2:D3)", "=SUM(D2:D4)")),
])
def test_facturation_tabulee_ne_remplace_pas_un_tableau_ambigu(demande, contenu):
    lignes = _carte_de_facturation(contenu, demande)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[1][0] == "Date"
    assert "=B2*0.20" in lignes[2][1]


FACTURATION_DOUBLE_ENTETE = """
Mission | Date de facturation | Montant HT (€) | TVA 20% (€) | Montant TTC (€) | Échéance (30 jours)
---|---|---|---|---|---
Mission A | 02/12/2026 | =C2 | =C2*20% | =C2+E2 | =DATE(ANNEE(B2)+1; MOIS(B2)-1; JOUR(B2)) + 30
Mission B | 04/12/2026 | =C3 | =C3*20% | =C3+E3 | =DATE(ANNEE(B3)+1; MOIS(B3)-1; JOUR(B3)) + 30
---|---|---|---|---|---
TOTAL TTC | | | | =SOMME(E2:E3) | |
"""


@pytest.mark.asyncio
async def test_facturation_double_entete_reprend_aussi_la_derniere_mission(tmp_path):
    arguments = _carte_de_facturation(FACTURATION_DOUBLE_ENTETE)
    lignes = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[3][2].startswith("1") and lignes[3][4] == "=C5+D5"
    assert lignes[4][1:] == ["", "", "", "=SUM(E4:E5)"]
    fichier = await XlsxSkill(tmp_path).execute(SkillParams(
        title=arguments["title"], content=arguments["content"], metadata=arguments,
    ))
    classeur = load_workbook(fichier.file_path)
    try:
        for i, ht in ((4, 950), (5, 1900)):
            ligne = classeur.active[i]
            assert ligne[2].value == ht
            assert [c.value for c in ligne[3:]] == lignes[i - 2][3:] == [f"=C{i}*20%", f"=C{i}+D{i}", f"=B{i}+30"]
            assert is_date_format(ligne[5].number_format)
        assert valeurs_des_formules(classeur)["Données", 6, 5] == 3420
    finally:
        classeur.close()


@pytest.mark.parametrize(("demande", "contenu"), [
    (DEMANDE.replace("avec formules", "sans formules"), FACTURATION_DOUBLE_ENTETE),
    (DEMANDE.replace("20 %", "10 %"), FACTURATION_DOUBLE_ENTETE),
    (DEMANDE, FACTURATION_DOUBLE_ENTETE.replace("04/12/2026", "05/12/2026")),
    (DEMANDE, FACTURATION_DOUBLE_ENTETE.replace("=C3*20%", "=C3*10%")),
    (DEMANDE, FACTURATION_DOUBLE_ENTETE.replace("=C3+E3", "=C3-E3")),
    (DEMANDE, FACTURATION_DOUBLE_ENTETE.replace("=SOMME(E2:E3)", "=SOMME(E2:E4)")),
])
def test_facturation_double_entete_sans_recoupement(demande, contenu):
    lignes = _carte_de_facturation(contenu, demande)["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert lignes[3][2] == "=C5"
