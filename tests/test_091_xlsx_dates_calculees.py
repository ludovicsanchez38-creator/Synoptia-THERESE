"""0.91, quatrième vague de personas (08/12) : Bruno, inventaire, Synthetic.

Synthetic livre un modèle d'inventaire sans lignes remplies ; « Fin de
garantie (3 ans) » vaut `=IF($E4="","",EDATE($E4,36))` au format Standard.
Une fois les dates d'achat saisies, la colonne affichait 46096, 46397… Le
Markdown ci-dessous est reconstruit depuis le classeur créé : rejoué, il
redonne les mêmes formules et le même score de recalage que `moteur.log`
({2: 16.0, 0: 0.0}).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from app.services.skills import registry
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill, faits_de_facturation_demandes
from openpyxl import load_workbook

from tests.test_t4_7_rfc import evenements

ENTREE_BRUNO = """# Inventaire postes informatiques - Hydro Garnier

| Nom du poste | Utilisateur | Site | Modèle | Date d'achat | Prix HT (€) | Fin de garantie (3 ans) |
|---|---|---|---|---|---|---|
|  |  |  |  |  |  | =IF($E2="","",EDATE($E2,36)) |
|  |  |  |  |  |  | =IF($E3="","",EDATE($E3,36)) |
|  |  |  |  |  |  | =IF($E4="","",EDATE($E4,36)) |
|  |  |  |  |  |  | =IF($E5="","",EDATE($E5,36)) |
|  |  |  |  |  |  | =IF($E6="","",EDATE($E6,36)) |
|  |  |  |  |  |  | =IF($E7="","",EDATE($E7,36)) |
|  |  |  |  |  |  | =IF($E8="","",EDATE($E8,36)) |
|  |  |  |  |  |  | =IF($E9="","",EDATE($E9,36)) |
| Total HT Valence |  |  |  |  | =SUMIF($C$2:$C$9,"Valence",$F$2:$F$9) |  |
| Total HT Romans |  |  |  |  | =SUMIF($C$2:$C$9,"Romans",$F$2:$F$9) |  |
| Total général |  |  |  |  | =SUM($F$2:$F$9) |  |
"""

FACTURATION_ECHEANCES_SUR_DESCRIPTION = """| Date facturation | Échéance | Description | Montant HT | TVA (20%) | TTC |
| --- | --- | --- | --- | --- | --- |
| 01/12/2026 | =EDATE(C2,1) | Mission A | 950,00 | =D2*0,20 | =D2+E2 |
| 01/12/2026 | =EDATE(C3,1) | Mission B | 1 900,00 | =D3*0,20 | =D3+E3 |
| --- | --- | **Total TTC** | =SUM(D2:D3) | =SUM(E2:E3) | =SUM(F2:F3) |"""


async def _feuille(tmp_path: Path, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


@pytest.mark.asyncio
async def test_la_fin_de_garantie_est_au_format_date_meme_vide(tmp_path: Path):
    ws = await _feuille(tmp_path, ENTREE_BRUNO)
    assert ws["G3"].value == "Fin de garantie (3 ans)"
    for ligne in range(4, 12):
        assert ws[f"G{ligne}"].value == f'=IF($E{ligne}="","",EDATE($E{ligne},36))'
        assert ws[f"G{ligne}"].number_format == "DD/MM/YYYY"
    assert ws["F14"].value == "=SUM($F$4:$F$11)"


@pytest.mark.asyncio
async def test_une_echeance_date_plus_delai_dans_un_si_est_une_date(tmp_path: Path):
    contenu = (
        "| Fournisseur | Date de facture | Échéance |\n|---|---|---|\n"
        '| A | | =IF(B2="","",B2+30) |\n| B | | =IF(B3="","",B3+30) |\n'
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["C4"].number_format == "DD/MM/YYYY"
    assert ws["C5"].number_format == "DD/MM/YYYY"


@pytest.mark.asyncio
async def test_un_ecart_de_dates_n_est_pas_une_date(tmp_path: Path):
    contenu = (
        "| Poste | Date d'achat | Date de fin | Date écart |\n|---|---|---|---|\n"
        '| A | | | =IF(B2="","",C2-B2) |\n| B | | | =IF(B3="","",C3-B3) |\n'
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["D4"].number_format == "General"


@pytest.mark.asyncio
async def test_facture_a_30_jours_utilise_sa_date_plutot_que_sa_description(tmp_path):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Facturation", content=FACTURATION_ECHEANCES_SUR_DESCRIPTION,
        metadata={"_echeance_30_jours": True},
    ))
    classeur = load_workbook(resultat.file_path)
    try:
        for ligne in (4, 5):
            assert classeur.active[f"B{ligne}"].value == f"=A{ligne}+30"
            assert classeur.active[f"B{ligne}"].number_format == "DD/MM/YYYY"
            assert classeur.active[f"A{ligne}"].value == datetime(2026, 12, 1)
    finally:
        classeur.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("titres", "mission_a", "mission_b", "colonne_date"),
    [
        (
            "Mission | HT | TVA 20% | TTC | Date | Échéance",
            "Mission A | 950 | =B2*0.20 | =B2+C2 | 02/12/2026 | =EDATE(C2;30)",
            "Mission B | 1900 | =B3*0.20 | =B3+C3 | 04/12/2026 | =EDATE(C3;30)",
            "E",
        ),
        (
            "Description | Date mission | Montant HT | TVA 20% | Montant TTC | Échéance (30 jours)",
            "Mission A | 02/12/2026 | 950.00 | =C2*0.2 | =C2+D2 | =C2+30",
            "Mission B | 04/12/2026 | 1 900.00 | =C3*0.2 | =C3+D3 | =C3+30",
            "B",
        ),
    ],
    ids=["edate-sur-tva", "addition-sur-ht"],
)
async def test_facture_a_30_jours_ne_calcule_pas_l_echeance_sur_un_montant(
    tmp_path, titres, mission_a, mission_b, colonne_date,
):
    contenu = f"| {titres} |\n|---|---|---|---|---|---|\n| {mission_a} |\n| {mission_b} |"
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Facturation", content=contenu, metadata={"_echeance_30_jours": True},
    ))
    classeur = load_workbook(resultat.file_path)
    try:
        for ligne in (4, 5):
            assert classeur.active[f"F{ligne}"].value == f"={colonne_date}{ligne}+30"
            assert classeur.active[f"F{ligne}"].number_format == "DD/MM/YYYY"
    finally:
        classeur.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("formule_proposee", ["=DATE(2026;12;5)+30", "=TODAY()+30"])
@pytest.mark.parametrize("dates_saisies", [True, False], ids=["dates-saisies", "dates-non-verifiees"])
async def test_facture_a_30_jours_utilise_les_dates_saisies_pour_chaque_mission(
    tmp_path, dates_saisies, formule_proposee,
):
    contenu = (
        "| Mission | Date de livraison | Montant HT | TVA 20% | TTC | Échéance |\n"
        "|:---|:---|:---|:---|:---|:---|\n"
        f"| Mission A | 2026-12-02 | 950,00 | =C2*0,20 | =C2+D2 | {formule_proposee} |\n"
        f"| Mission B | 2026-12-04 | 1 900,00 | =C3*0,20 | =C3+D3 | {formule_proposee} |\n"
        "| **Total TTC** | **-** | **2 850,00** | **570,00** | **3 420,00** | **-** |"
    )
    dates = {"mission a": "2026-12-02", "mission b": "2026-12-04"} if dates_saisies else {}
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Facturation - Missions décembre 2026", content=contenu,
        metadata={"_echeance_30_jours": True, "_dates_facturation": dates},
    ))
    classeur = load_workbook(resultat.file_path)
    try:
        for ligne, jour in ((4, 2), (5, 4)):
            assert classeur.active[f"B{ligne}"].value == datetime(2026, 12, jour)
            formule = f"=B{ligne}+30" if dates_saisies else formule_proposee.replace(";", ",")
            assert classeur.active[f"F{ligne}"].value == formule
            assert classeur.active[f"F{ligne}"].number_format == "DD/MM/YYYY"
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_edate_sur_un_libelle_ne_livre_pas_un_classeur_faux(tmp_path):
    with pytest.raises(LivrableFaux) as erreur:
        await XlsxSkill(tmp_path).execute(SkillParams(
            title="Facturation", content=FACTURATION_ECHEANCES_SUR_DESCRIPTION,
        ))
    for ligne in (4, 5):
        assert f"B{ligne} =EDATE(C{ligne},1) donne #VALUE!" in str(erreur.value)
    assert not list(tmp_path.glob("*.xlsx"))


@pytest.mark.asyncio
async def test_des_jours_avant_echeance_restent_un_nombre(tmp_path: Path):
    contenu = (
        "| Contrat | Fin de contrat | Jours avant échéance |\n|---|---|---|\n"
        '| A | | =IF(B2="","",B2-TODAY()) |\n| B | | =IF(B3="","",B3-TODAY()) |\n'
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["C4"].number_format == "General"


@pytest.mark.asyncio
@pytest.mark.parametrize("support", ["carte", "fichier"])
@pytest.mark.parametrize(("delai", "formule"), [
    ("+30 jours", "=B{ligne}+30"),
    ("+ 30 jours", "=B{ligne}+30"),
    ("+30 mois", "=EDATE(B{ligne},30)"),
    ("-30 jours", "=EDATE(B{ligne},30)"),
])
async def test_echeance_avec_signe_sur_les_factures_de_camille(tmp_path: Path, support, delai, formule):
    contenu = """| Référence | Date de facture | Montant TTC (€) | Échéance (+30 jours) | Statut |
|---|---|---|---|---|
| A101 | 04/12/2026 | 125 | =EDATE(B4,30) | Impayée |
| A102 | 08/12/2026 | 480 | =EDATE(B5,30) | Impayée |
| Total TTC | | =SUM(C4:C5) | | |"""
    params = SkillParams(title="Suivi des factures", content=contenu.replace("+30 jours", delai))
    outil = XlsxSkill(tmp_path)
    if support == "carte":
        livre = outil.construire_classeur(params)
        assert not list(tmp_path.glob("*.xlsx"))
    else:
        livre = load_workbook((await outil.execute(params)).file_path)
    try:
        ws = livre.active
        for ligne in (4, 5):
            assert ws[f"D{ligne}"].value == formule.format(ligne=ligne)
            assert ws[f"D{ligne}"].number_format == "DD/MM/YYYY"
        assert ws["C6"].value == "=SUM(C4:C5)"
    finally:
        livre.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("echeance", "formule"),
    [("30 jours", "=B{ligne}+30"), ("1 mois", "=EDATE(B{ligne},1)")],
)
async def test_echeance_de_facturation_respecte_l_unite_annoncee(tmp_path: Path, echeance, formule):
    contenu = (
        f"| Désignation | Date | Montant HT | TVA 20 % | Montant TTC | Échéance ({echeance}) |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| Mission A | 02/12/2026 | 950 | =C2*0.2 | =C2+D2 | =EDATE(B2,1) |\n"
        "| Mission B | 04/12/2026 | 1900 | =C3*0.2 | =C3+D3 | =EDATE(B3,1) |\n"
        "| Total |  | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) |  |\n"
    )
    ws = await _feuille(tmp_path, contenu)
    for ligne in (4, 5):
        assert ws[f"F{ligne}"].value == formule.format(ligne=ligne)
        assert ws[f"F{ligne}"].number_format == "DD/MM/YYYY"


@pytest.mark.asyncio
@pytest.mark.parametrize(("delai", "formule"), [("30 jours", "=E4+30"), ("un mois", "=EDATE(E4,1)")])
@pytest.mark.parametrize("dates_modele", [False, True], ids=["dates-exactes", "dates-recopiees"])
@pytest.mark.parametrize("source", ["outil", "tableau-dans-le-fil", "bloc-excel"])
async def test_le_classeur_confirme_garde_l_unite_demandee_si_l_entete_l_omet(
    client, monkeypatch, tmp_path, delai, formule, dates_modele, source,
):
    demande = (
        "Crée un classeur Excel de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
        "mission B le 4 décembre pour 1 900 € HT. TVA 20 %, TTC et échéance à "
        f"{delai} avec formules, plus un total TTC."
    )
    contenu = (
        "| Description | Montant HT | TVA 20 % | Montant TTC | Date de facture | Échéance | Total TTC |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
        "| Mission A | 950 | =B2*0.20 | =B2+C2 | 02/12/2026 | =EDATE(E2,1) | =SUM(D2:D3) |\n"
        "| Mission B | 1900 | =B3*0.20 | =B3+C3 | 04/12/2026 | =EDATE(E3,1) | |"
    )
    if dates_modele:
        contenu = contenu.replace("02/12/2026", "01/12/2026").replace("04/12/2026", "01/12/2026")
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    async def flux(contexte, outils):
        assert contexte.messages[-1].content == demande
        if source == "outil":
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="facturation", name="generate_document",
                arguments={"format": "xlsx", "title": "Facturation", "content": contenu},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            tableau = f"```excel\n{contenu}\n```" if source == "bloc-excel" else contenu
            yield StreamEvent(type="text", content="# Facturation\n\n" + tableau)
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="text", content="Tu peux confirmer la création du classeur.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    conversation = (await client.post("/api/chat/conversations", json={"title": "Facturation"})).json()
    reponse = await client.post("/api/chat/send", json={
        "conversation_id": conversation["id"], "message": demande, "stream": True, "include_memory": False,
    })
    [carte] = [e["confirmation"] for e in evenements(reponse) if e["type"] == "confirmation_required"]
    grille = carte["arguments"]["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert {ligne[0]: ligne[4] for ligne in grille if ligne[0] in {"Mission A", "Mission B"}} == {
        "Mission A": "02/12/2026", "Mission B": "04/12/2026",
    }
    assert formule in carte["arguments"]["_apercu_ecran"]
    assert not list(registre.output_dir.glob("*.xlsx"))
    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "conversation_id": conversation["id"], "approved": True,
    })
    assert accord.status_code == 200 and accord.json()["status"] == "executed"
    [document] = accord.json()["skill_files"]
    classeur = load_workbook(registre.output_dir / document["file_name"])
    try:
        assert classeur.active["E4"].value == datetime(2026, 12, 2)
        assert classeur.active["E5"].value == datetime(2026, 12, 4)
        assert classeur.active["F4"].value == formule
        assert classeur.active["F5"].value == formule.replace("E4", "E5")
    finally:
        classeur.close()


def test_une_date_de_facturation_ambigue_n_est_pas_imposee():
    demande = (
        "Crée le classeur de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
        "mission A le 4 décembre 2026 pour 950 € HT, mission B le 3 janvier pour 1 900 € HT, "
        "mission C le 13 janvier 2027 pour 880 € HT."
    )
    dates, montants, taux = faits_de_facturation_demandes(demande)
    assert dates == {"mission c": "2027-01-13"}
    assert montants == {"mission b": 1900, "mission c": 880}
    assert taux is None


# Karim, Mistral. La première phase est numérotée 3 dans le Markdown
# reconstitué à partir du classeur, 4 après la pose du titre et de l’en-tête.
PLANNING_KARIM = """# Planning, démarrage le 14/12/2026

| Phase | Début | Durée (jours ouvrés) | Fin |
|---|---|---|---|
| Cadrage | 14/12/2026 | 2 | =WORKDAY(B3,C3-1) |
| Audit | =WORKDAY(D3,1) | 3 | =WORKDAY(B4,C4-1) |
| Restitution | =WORKDAY(D4,1) | 1 | =WORKDAY(B5,C5-1) |

## Récapitulatif

| Élément | Valeur |
|---|---|
| Date de démarrage | 14/12/2026 |
| Date de fin du projet | =D5 |
| Durée totale (jours ouvrés) | =SUM(C3:C5) |
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("premiere", [2, 3, 4])
async def test_le_planning_ouvre_lit_la_duree_de_sa_phase_et_la_fin_precedente(tmp_path, premiere):
    from app.services.skills.apercu_classeur import apercu_du_classeur

    contenu = PLANNING_KARIM
    for ligne in ([5, 4, 3] if premiere == 4 else [3, 4, 5]):
        for colonne in "BCD":
            contenu = contenu.replace(f"{colonne}{ligne}", f"{colonne}{ligne + premiere - 3}")
    apercu = apercu_du_classeur(contenu, "Planning")
    assert not list(tmp_path.iterdir())
    ws = await _feuille(tmp_path, contenu)
    assert ws["B4"].value == datetime(2026, 12, 14)
    for ligne in range(4, 7):
        assert ws[f"D{ligne}"].value == f"=WORKDAY(B{ligne},C{ligne}-1)"
        assert apercu and ws[f"D{ligne}"].value in apercu
        assert ws[f"D{ligne}"].number_format == "DD/MM/YYYY"
        if ligne > 4:
            assert ws[f"B{ligne}"].value == f"=WORKDAY(D{ligne - 1},1)"
            assert ws[f"B{ligne}"].value in apercu


@pytest.mark.asyncio
async def test_le_recapitulatif_du_planning_lit_la_fin_et_la_duree_des_phases(tmp_path):
    from app.services.skills.apercu_classeur import apercu_du_classeur

    apercu = apercu_du_classeur(PLANNING_KARIM, "Planning")
    ws = await _feuille(tmp_path, PLANNING_KARIM)
    recap = ws.parent["Récapitulatif"]
    assert recap["B5"].value == "='Données'!D6"
    assert recap["B5"].number_format == "DD/MM/YYYY"
    assert recap["B6"].value == "=SUM('Données'!C4:C6)"
    assert apercu and recap["B5"].value in apercu and recap["B6"].value in apercu


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [
    PLANNING_KARIM.replace("Date de fin du projet", "Code de suivi"),
    PLANNING_KARIM.replace("=D5", "=D4"),
    PLANNING_KARIM.replace("Durée totale (jours ouvrés)", "Montant à payer"),
    PLANNING_KARIM.replace("=SUM(C3:C5)", "6"),
])
async def test_le_recapitulatif_du_planning_sans_lien_certain_garde_sa_reference(tmp_path, contenu):
    ws = await _feuille(tmp_path, contenu)
    valeur = ws.parent["Récapitulatif"]["B5"].value
    assert "!" not in valeur


PLANNING_NOMS = """| Tâche | Durée (jours ouvrés) | Date de début | Date de fin |
|-------|---------------------|---------------|-------------|
| Cadrage | 2 | 14/12/2026 | =WORKDAY(A2; B2-1) |
| Audit | 3 | 16/12/2026 | =WORKDAY(A3; B3-1) |
| Restitution | 1 | 19/12/2026 | =WORKDAY(A4; B4-1) |"""
DEMANDE_PLANNING = (
    "Mets dans un classeur Excel un planning qui commence le 14 décembre 2026. Cadrage 2 jours ouvrés, "
    "audit 3 jours ouvrés, restitution 1 jour ouvré. Calcule les fins et les débuts au moyen de WORKDAY."
)


@pytest.mark.asyncio
async def test_le_planning_en_jours_ouvres_utilise_les_dates_et_les_fins_precedentes(tmp_path):
    from app.services.skills.apercu_classeur import poser_apercu_du_classeur

    arguments = {"format": "xlsx", "title": "Planning", "content": PLANNING_NOMS}
    poser_apercu_du_classeur(arguments, demande=DEMANDE_PLANNING)
    assert not list(tmp_path.iterdir())
    ws = await _feuille(tmp_path, arguments["content"])
    assert ws["C4"].value == datetime(2026, 12, 14)
    for ligne in range(4, 7):
        assert ws[f"D{ligne}"].value == f"=WORKDAY(C{ligne},B{ligne}-1)"
        assert ws[f"D{ligne}"].value in arguments["_apercu_ecran"]
        if ligne > 4:
            assert ws[f"C{ligne}"].value == f"=WORKDAY(D{ligne - 1},1)"
            assert ws[f"C{ligne}"].value in arguments["_apercu_ecran"]


@pytest.mark.parametrize(("demande", "contenu"), [
    (DEMANDE_PLANNING.replace("et les débuts ", ""), PLANNING_NOMS),
    (DEMANDE_PLANNING.replace("3 jours", "4 jours"), PLANNING_NOMS),
    (DEMANDE_PLANNING.replace("14 décembre", "15 décembre"), PLANNING_NOMS),
    (DEMANDE_PLANNING + " La restitution commence le 22 décembre 2026.", PLANNING_NOMS),
    (DEMANDE_PLANNING, PLANNING_NOMS.replace("16/12", "17/12")),
    (DEMANDE_PLANNING, PLANNING_NOMS.replace("WORKDAY(A3", "WORKDAY(C3")),
    (DEMANDE_PLANNING, PLANNING_NOMS.replace("Tâche", "Échéance")),
])
def test_garder_les_jours_ouvres_en_cas_de_doute(demande, contenu):
    from app.services.skills.apercu_classeur import poser_apercu_du_classeur

    arguments = {"format": "xlsx", "title": "Planning", "content": contenu}
    poser_apercu_du_classeur(arguments, demande=demande)
    assert arguments["content"] == contenu
