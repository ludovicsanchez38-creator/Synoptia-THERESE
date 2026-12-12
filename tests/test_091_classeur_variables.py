"""Karim, GLM. Un planning avec une variable à remplacer donne trois #NOM?."""

import json
from types import SimpleNamespace

import pytest
from app.routers import chat
from app.services.providers.base import StreamEvent, ToolCall
from app.services.skills.formules_tableur import verifier_classeur
from app.services.tool_confirmations import refus_de_document
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL
from openpyxl import Workbook

DEMANDE = (
    "Mets dans un classeur Excel un planning qui commence le 14 décembre 2026. Cadrage 2 jours ouvrés, "
    "audit 3 jours ouvrés, restitution 1 jour ouvré. Calcule les fins et les débuts au moyen de WORKDAY."
)
BRUT = """| Phase | Durée (jours ouvrés) | Date de début | Date de fin | Formule Excel |
|------|----------------------|---------------|-------------|---------------|
| Cadrage | 2 | 14/12/2026 | 16/12/2026 | =WORKDAY(DATE(2026;12;14); 2-1; ${jours_fériés}) |
| Audit | 3 | 17/12/2026 | 19/12/2026 | =WORKDAY(DATE(2026;12;17); 3-1; ${jours_fériés}) |
| Restitution | 1 | 20/12/2026 | 20/12/2026 | =WORKDAY(DATE(2026;12;20); 1-1; ${jours_fériés}) |

## Notes
- ${jours_fériés} représente la plage contenant les jours fériés de la période"""
REPRIS = """| Phase | Durée (jours ouvrés) | Date de début | Date de fin |
|------|----------------------|---------------|-------------|
| Cadrage | 2 | 14/12/2026 | =WORKDAY(C2,B2-1) |
| Audit | 3 | =WORKDAY(D2,1) | =WORKDAY(C3,B3-1) |
| Restitution | 1 | =WORKDAY(D3,1) | =WORKDAY(C4,B4-1) |"""


DATES_TEXTE = """Étape | Date de début | Date de fin
--- | --- | ---
Cadrage | =WORKDAY("14/12/2026"; 2) | =WORKDAY("14/12/2026"; 2)
Audit | =WORKDAY("14/12/2026"; 2) + 1 | =WORKDAY("14/12/2026"; 2) + 1 + 3
Restitution | =WORKDAY("14/12/2026"; 2) + 1 + 3 + 1 | =WORKDAY("14/12/2026"; 2) + 1 + 3 + 1 + 1"""


DUREE_DECALEE = """| Phase | Durée (jours ouvrés) | Date de début | Date de fin |
| --- | --- | --- | --- |
| Cadrage | 2 | =WORKDAY("2026-12-14"; 0) | =WORKDAY("2026-12-14"; 2; {"6"; "7"}) |
| Audit | 3 | =WORKDAY("2026-12-14"; 2; {"6"; "7"}) + 1 | =WORKDAY("2026-12-14"; 5; {"6"; "7"}) |
| Restitution | 1 | =WORKDAY("2026-12-14"; 5; {"6"; "7"}) + 1 | =WORKDAY("2026-12-14"; 6; {"6"; "7"}) |
| Total | 6 | | |"""


ETAPES_TEXTE = """| Phase | Jours ouvrés | Date de début (formule WORKDAY) | Date de fin (formule WORKDAY) |
|-------|---------------|---------------------------------|-------------------------------|
| Cadrage | 2 | =WORKDAY(DATE(2026;12;14); 0) | =WORKDAY(DATE(2026;12;14); 2) |
| Audit | 3 | =WORKDAY("Cadrage_fin"; 0) | =WORKDAY("Cadrage_fin"; 3) |
| Restitution | 1 | =WORKDAY("Audit_fin"; 0) | =WORKDAY("Audit_fin"; 1) |"""


JOURS_FERIES_VIDES = """| Tâche | Durée (jours ouvrés) | Début | Fin |
| --- | --- | --- | --- |
| Cadrage | 2 | =WORKDAY(DATE(2026;12;14); 0; []) | =WORKDAY(DATE(2026;12;14); 2; []) |
| Audit | 3 | =WORKDAY(WORKDAY(DATE(2026;12;14); 2; []); 1; []) | =WORKDAY(WORKDAY(DATE(2026;12;14); 2; []); 3; []) |
| Restitution | 1 | =WORKDAY(WORKDAY(DATE(2026;12;14); 2; []); 3; []) | =WORKDAY(WORKDAY(DATE(2026;12;14); 2; []); 4; []) |"""


FIN_SUR_DUREE = """| Phase | Début | Durée (jours ouvrés) | Fin (WORKDAY) |
| --- | --- | --- | --- |
| Cadrage | 14/12/2026 | 2 | =WORKDAY(B4,C4) |
| Audit | =WORKDAY(D4,1) | 3 | =WORKDAY(B5,C5) |
| Restitution | =WORKDAY(D5,1) | 1 | =WORKDAY(B6,C6) |"""


DATE_DIVISEE = """| Tâche | Type | Durée (jours ouvrés) | Date de début | Date de fin |
|-------|------|---------------------|---------------|-------------|
| Cadrage | Activité principale | 2 | 14/12/2026 | =WORKDAY(14/12/2026; 2) |
| Audit | Activité principale | 3 | =WORKDAY(14/12/2026; 2;)+TODAY()+1 | =WORKDAY(B3; 3) |
| Restitution | Activité principale | 1 | =WORKDAY(B4; 3;)+TODAY()+1 | =WORKDAY(B5; 1) |"""


DEBUT_SUR_ENTETE = """| Date de début | Tâche | Durée (jours ouvrés) | Date de début calculée | Date de fin calculée |
|---|---|---|---|---|
| 14/12/2026 | Cadrage | 2 | =A1 | =WORKDAY(A1, C1) |
| =WORKDAY(E1, 1) | Audit | 3 | =D2 | =WORKDAY(D2, C2) |
| =WORKDAY(E2, 1) | Restitution | 1 | =D3 | =WORKDAY(D3, C3) |"""


@pytest.mark.asyncio
@pytest.mark.parametrize("proposition", [
    BRUT, DATES_TEXTE, DUREE_DECALEE, ETAPES_TEXTE, JOURS_FERIES_VIDES, FIN_SUR_DUREE, DATE_DIVISEE, DEBUT_SUR_ENTETE,
], ids=["variable", "date-texte", "duree", "etapes-texte", "crochets", "sur-duree", "division", "entete"])
async def test_seul_le_planning_sans_variable_arrive_a_la_confirmation(monkeypatch, proposition):
    cartes = []
    retours = []
    monkeypatch.setattr(chat, "register_pending", lambda nom, args, *a, **k: cartes.append(args) or "planning")

    def appel(contenu, identifiant):
        return ToolCall(id=identifiant, name="generate_document", arguments={
            "format": "xlsx", "title": "Planning", "content": contenu,
        })

    class Double:
        config = SimpleNamespace(provider=SimpleNamespace(value="synthetic"), model="faux")

        async def continue_with_tool_results(self, context, texte, appels, resultats, *args, **kwargs):
            if not retours:
                retours.extend(resultats)
                assert cartes == []
                yield StreamEvent(type="tool_call", tool_call=appel(REPRIS, "corrigé"))
                yield StreamEvent(type="done", stop_reason="tool_calls")
                return
            yield StreamEvent(type="done", stop_reason="end_turn")

    contexte = SimpleNamespace(
        config_effective=None, system_prompt="", messages=[SimpleNamespace(role="user", content=DEMANDE)],
    )
    evenements = [json.loads(e.removeprefix("data: ")) async for e in chat._execute_tools_and_continue(
        Double(), None, contexte, "", [appel(proposition, "brut")], [GENERATE_DOCUMENT_TOOL], "planning", 3,
    )]
    assert retours[0].is_error and "WORKDAY" in retours[0].result
    confirmations = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert [c["arguments"]["content"] for c in confirmations] == [REPRIS]
    assert [c["content"] for c in cartes] == [REPRIS]
    assert "=WORKDAY(D5,1)" in cartes[0]["_apercu_ecran"]


def test_le_controle_du_fichier_repere_la_variable_dans_le_calcul(tmp_path):
    classeur = Workbook()
    feuille = classeur.active
    feuille["E4"] = "=WORKDAY(DATE(2026,12,14), 2-1, ${jours_fériés})"
    feuille["E5"] = '="${jours_fériés}"'
    feuille["E6"] = "=SUM({1,2})"
    classeur.save(tmp_path / "planning.xlsx")
    erreurs = verifier_classeur(tmp_path / "planning.xlsx")
    assert len(erreurs) == 1
    assert "E4" in erreurs[0] and "variable" in erreurs[0]


@pytest.mark.parametrize("valeur", ["=SUM(${postes})", "**=B2*${taux}**", "__=${taux}*C2__"])
def test_variable_dans_un_autre_calcul(valeur):
    contenu = f"Poste | Total\n--- | ---\nFrais | {valeur}"
    refus = refus_de_document({"format": "xlsx", "title": "Frais", "content": contenu})
    assert refus and "variable" in refus
    assert refus_de_document({"format": "docx", "title": "Méthode", "content": contenu}) is None


@pytest.mark.parametrize("valeur", [
    "=WORKDAY(C2,B2-1,$F$2:$F$10)", '=IF(A2="","", "${nom}")', "='Budget ${année}'!B2",
    "Exemple de variable ${taux}", "=SUM({1,2})",
])
def test_garder_les_plages_les_constantes_et_les_exemples(valeur):
    contenu = f"| Nom | Valeur |\n| --- | --- |\n| Exemple | {valeur} |\n\n## Note\n- Utiliser ${{nom}}"
    assert refus_de_document({"format": "xlsx", "title": "Méthode", "content": contenu}) is None


def test_le_controle_du_fichier_repere_la_date_texte_du_planning(tmp_path):
    classeur = Workbook()
    feuille = classeur.active
    feuille["B4"] = '=WORKDAY("14/12/2026", 2)'
    feuille["C6"] = '=WORKDAY("14/12/2026", 2) + 1 + 3 + 1 + 1'
    feuille["D6"] = '=IF(B4="14/12/2026",WORKDAY(DATE(2026,12,14),1),B4)'
    classeur.save(tmp_path / "planning.xlsx")
    erreurs = verifier_classeur(tmp_path / "planning.xlsx")
    assert len(erreurs) == 2
    assert all("date" in e and "WORKDAY" in e for e in erreurs)
    assert "B4" in erreurs[0] and "C6" in erreurs[1]


@pytest.mark.parametrize("valeur", [
    '=IF(A2="","",WORKDAY("14/12/2026",B2-1))',
    '=WORKDAY.INTL( "14/12/2026" , 1, 1)',
    '=SERIE.JOUR.OUVRE("14/12/2026"; B2-1)',
])
def test_redemander_une_vraie_date_de_depart_pour_les_jours_ouvres(valeur):
    tableau = f"| Étape | Date |\n|---|---|\n| Audit | {valeur} |"
    refus = refus_de_document({"format": "xlsx", "title": "Planning", "content": tableau})
    assert refus and "date" in refus and "DATE(" in refus


@pytest.mark.parametrize("valeur", [
    "=WORKDAY(DATE(2026,12,14),B2-1)",
    "=WORKDAY(C2,B2-1)",
    '=IF(B2="14/12/2026",WORKDAY(C2,1),C2)',
    'Exemple de calcul =WORKDAY("14/12/2026";2)',
    '="Exemple WORKDAY(""14/12/2026"",2)"',
    '=WORKDAY("2026-12-14",1)',
])
def test_conserver_les_dates_non_ambigues_et_les_textes_explicatifs(valeur):
    tableau = f"| Étape | Date |\n|---|---|\n| Audit | {valeur} |"
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": tableau}) is None


@pytest.mark.parametrize(("duree", "debut", "fin"), [
    (2, '=WORKDAY("2026-12-14",0)', '=WORKDAY("2026-12-14",2)'),
    (3, "=SERIE.JOUR.OUVRE(DATE(2026;12;14);2)", "=SERIE.JOUR.OUVRE(DATE(2026;12;14);5)"),
    (1, "=WORKDAY(DATE(2026,12,18),0)", "=WORKDAY(DATE(2026,12,18),1)"),
])
def test_la_duree_en_jours_ouvres_compte_le_premier_jour(duree, debut, fin):
    contenu = f"Début | Fin | Durée (jours ouvrés)\n--- | --- | ---\n{debut} | {fin} | {duree}"
    refus = refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu})
    assert refus and "WORKDAY" in refus and "durée" in refus and "moins un" in refus


@pytest.mark.parametrize(("libelle", "debut", "fin"), [
    ("Durée (jours ouvrés)", '=WORKDAY("2026-12-14",0)', '=WORKDAY("2026-12-14",1)'),
    ("Durée (jours ouvrés)", "=WORKDAY(DATE(2026,12,14),4)", "=WORKDAY(DATE(2026,12,14),5)"),
    ("Durée (jours ouvrés)", '=WORKDAY("2026-12-14",0)', '=WORKDAY("2026-12-13",2)'),
    ("Durée (jours ouvrés)", '=WORKDAY("2026-12-13",0)', '=WORKDAY("2026-12-13",2)'),
    ("Durée (jours ouvrés)", '=WORKDAY("2026-12-14",0)', '=WORKDAY("2026-12-14",2,F2:F8)'),
    ("Durée (heures)", '=WORKDAY("2026-12-14",0)', '=WORKDAY("2026-12-14",2)'),
])
def test_ne_pas_deduire_une_duree_sans_deux_bornes_comparables(libelle, debut, fin):
    contenu = f"{libelle} | Début | Fin\n--- | --- | ---\n2 | {debut} | {fin}"
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu}) is None


def test_un_nom_de_phase_entre_guillemets_ne_fournit_pas_une_date(tmp_path):
    classeur = Workbook()
    feuille = classeur.active
    feuille["C5"] = '=WORKDAY("Cadrage_fin", 0)'
    feuille["D6"] = '=IF(B6>0,WORKDAY.INTL("Étape_fin",B6,1),"")'
    feuille["E6"] = '=WORKDAY(INDIRECT("Audit_fin"),1)'
    feuille["F6"] = '=WORKDAY("2026-12-14",1)'
    feuille["G6"] = '="Exemple WORKDAY(""Audit_fin"",1)"'
    classeur.save(tmp_path / "planning.xlsx")
    erreurs = verifier_classeur(tmp_path / "planning.xlsx")
    assert len(erreurs) == 2
    assert all("date" in e and "cellule" in e for e in erreurs)
    assert "C5" in erreurs[0] and "D6" in erreurs[1]


@pytest.mark.parametrize("formule", [
    '=WORKDAY("Cadrage_fin"; 0)',
    '=SERIE.JOUR.OUVRE( "Prise_en_main" ; 1)',
    '=IF(A1="","",WORKDAY("Audit_fin",B3))',
])
def test_reprendre_la_date_au_lieu_du_nom_de_la_phase(formule):
    contenu = f"Phase | Début\n--- | ---\nAudit | {formule}"
    refus = refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu})
    assert refus and "WORKDAY" in refus and "cellule" in refus and "durée moins un" in refus


@pytest.mark.parametrize(("duree", "suffixe"), [
    ("Jours ouvrés", " (formule WORKDAY)"),
    ("Durée (jours ouvrés)", " (formule WORKDAY)"),
    ("Jours ouvrés", ""),
])
def test_reconnaitre_les_titres_du_planning_avant_la_carte(duree, suffixe):
    contenu = (
        f"| Phase | {duree} | Date de début{suffixe} | Date de fin{suffixe} |\n"
        "| --- | --- | --- | --- |\n"
        "| Cadrage | 2 | =WORKDAY(DATE(2026;12;14); 0) | =WORKDAY(DATE(2026;12;14); 2) |"
    )
    refus = refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu})
    assert refus and "durée" in refus and "moins un" in refus


@pytest.mark.parametrize(("autre", "debut", "fin"), [
    ("Durée (jours ouvrés)", "Début", "Fin"),
    ("Phase", "Début prévu", "Fin"),
    ("Phase", "Début", "Fin (hors congés)"),
])
def test_laisser_les_titres_du_planning_ambigus(autre, debut, fin):
    contenu = (
        f"| {autre} | Jours ouvrés | {debut} | {fin} |\n"
        "| --- | --- | --- | --- |\n"
        "| 3 | 2 | =WORKDAY(DATE(2026;12;14); 0) | =WORKDAY(DATE(2026;12;14); 2) |"
    )
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu}) is None


@pytest.mark.parametrize("formule", [
    "=WORKDAY(DATE(2026;12;14); 0; [])",
    "=WORKDAY(WORKDAY(C2,1,[ ]),B2-1)",
    "**=SERIE.JOUR.OUVRE(C2;B2-1;[])**",
    '=IF(B2>0,WORKDAY.INTL(C2,B2-1,1,[]),"")',
])
def test_redemander_le_calcul_sans_liste_vide_de_jours_feries(formule):
    contenu = f"Phase | Fin\n--- | ---\nAudit | {formule}"
    arguments = {"format": "xlsx", "title": "Planning", "content": contenu}
    refus = refus_de_document(arguments)
    assert refus and "crochets" in refus and "jours fériés" in refus and "durée moins un" in refus
    assert refus_de_document({**arguments, "format": "docx"}) is None


@pytest.mark.parametrize("formule", [
    "=WORKDAY(C2,B2-1,F2:F8)",
    '=IF(A2="[]",WORKDAY(C2,B2-1),"")',
    '="Exemple WORKDAY(C2,B2-1,[])"',
    "Exemple =WORKDAY(C2,B2-1,[])",
    "=WORKDAY(C2,B2-1)",
])
def test_conserver_les_calculs_et_les_crochets_dans_le_texte(formule):
    contenu = f"Phase | Fin\n--- | ---\nAudit | {formule}"
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu}) is None


@pytest.mark.parametrize(("titres", "ligne"), [
    ("Début | Durée (jours ouvrés) | Fin (WORKDAY)", "14/12/2026 | 2 | =WORKDAY(A4,B4)"),
    ("Jours ouvrés | Fin | Début", "1 | =SERIE.JOUR.OUVRE($C$2; $A2) | 2026-12-18"),
    ("Fin | Date de début | Jours ouvrés", "**=workday(B4, C4)** | 16/12/2026 | 3"),
])
def test_fin_sur_duree_entiere_depuis_un_jour_ouvre(titres, ligne):
    contenu = f"{titres}\n--- | --- | ---\n{ligne}"
    refus = refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu})
    assert refus and "WORKDAY" in refus and "durée moins un" in refus


@pytest.mark.parametrize(("debut", "fin"), [
    ("14/12/2026", "=WORKDAY(A4,B4-1)"),
    ("14/12/2026", "=WORKDAY(A4,B4,F2:F8)"),
    ("14/12/2026", "=WORKDAY(A4,B5)"),
    ("14/12/2026", "=WORKDAY(A9,B9)"),
    ("14/12/2026", "=WORKDAY(A4,D4)"),
    ("12/12/2026", "=WORKDAY(A4,B4)"),
    ("date à fixer", "=WORKDAY(A4,B4)"),
])
def test_fin_sur_duree_inconnue_ou_deja_inclusive(debut, fin):
    contenu = f"Début | Jours ouvrés | Fin (WORKDAY)\n--- | --- | ---\n{debut} | 2 | {fin}"
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu}) is None


@pytest.mark.parametrize("formule", [
    "=WORKDAY(14/12/2026; 2)",
    "=WORKDAY(WORKDAY( 1 / 2 / 2026 , 1), B2-1)",
    "**=SERIE.JOUR.OUVRE(14/12/2026;B2-1)**",
    '=IF(B2>0,WORKDAY.INTL(14/12/2026,B2-1,1),"")',
])
def test_redemander_la_date_prise_pour_une_division(formule):
    contenu = f"Phase | Fin\n--- | ---\nAudit | {formule}"
    arguments = {"format": "xlsx", "title": "Planning", "content": contenu}
    refus = refus_de_document(arguments)
    assert refus and "division" in refus and "DATE(" in refus and "durée moins un" in refus
    assert refus_de_document({**arguments, "format": "docx"}) is None


@pytest.mark.parametrize("formule", [
    "=WORKDAY(C2,B2-1,F2:F8)",
    '=IF(A2="14/12/2026",WORKDAY(DATE(2026,12,14),1),"")',
    '="Exemple WORKDAY(14/12/2026,2)"',
    "Exemple =WORKDAY(14/12/2026,2)",
    "=WORKDAY(C2,B2/12)",
    "=WORKDAY(C2+14/12/2026,B2-1)",
])
def test_laisser_les_divisions_et_les_exemples_en_texte(formule):
    contenu = f"Phase | Fin\n--- | ---\nAudit | {formule}"
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": contenu}) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "contact"), [
    (DEMANDE, False),
    (DEMANDE.replace("Mets dans un classeur Excel un", "Crée un classeur Excel de"), False),
    (DEMANDE + " Ajoute aussi Claire Essai à mes contacts.", True),
    ("Crée un contact pour Claire Essai et mets son planning dans un classeur Excel.", True),
    ("Mets dans un classeur Excel un planning des contacts à créer pour plus tard.", True),
], ids=["karim", "creation", "contact-apres", "contact-avant", "plus-tard"])
async def test_le_planning_seul_ne_propose_pas_de_creer_un_contact(client, monkeypatch, demande, contact):
    from unittest.mock import AsyncMock

    from app.services.llm import LLMService
    from app.services.providers.base import LLMConfig, LLMProvider

    from tests.test_t4_7_rfc import evenements

    modele = LLMService(LLMConfig(LLMProvider.SYNTHETIC, "hf:zai-org/GLM-4.7-Flash"))
    monkeypatch.setattr(chat, "get_llm_service", lambda: modele)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    recus = set()

    async def flux(contexte, outils):
        recus.update(outil["function"]["name"] for outil in outils)
        if "create_contact" in recus:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="contact", name="create_contact",
                arguments={"first_name": "Claire", "last_name": "Essai"}
                if contact else {"first_name": "Planning", "last_name": "Audit"},
            ))
        if contact or "create_contact" not in recus:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="planning", name="generate_document",
                arguments={"format": "xlsx", "title": "Planning", "content": REPRIS},
            ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(modele, "stream_response_with_tools", flux)
    monkeypatch.setattr(modele, "continue_with_tool_results", suite)
    fil = await client.post("/api/chat/conversations", json={"title": "Planning fictif"})
    assert fil.status_code in (200, 201)
    resultat = await client.post("/api/chat/send", json={
        "message": demande, "conversation_id": fil.json()["id"], "include_memory": False,
    })
    assert resultat.status_code == 200
    cartes = [e["confirmation"] for e in evenements(resultat) if e["type"] == "confirmation_required"]
    attendu = ["create_contact", "generate_document"] if contact else ["generate_document"]
    assert [c["tool_name"] for c in cartes] == attendu
    assert cartes[-1]["arguments"]["format"] == "xlsx"
    assert ("create_contact" in recus) is contact
    assert "read_contact" in recus


@pytest.mark.parametrize("formule", [
    "=WORKDAY(A1, C1)",
    "=SERIE.JOUR.OUVRE(A1;C1-1)",
])
def test_workday_ne_prend_pas_les_entetes_pour_une_date_et_une_duree(formule):
    tableau = DEBUT_SUR_ENTETE.replace("=WORKDAY(A1, C1)", formule)
    refus = refus_de_document({"format": "xlsx", "title": "Planning", "content": tableau})
    assert refus and "en-tête" in refus and "WORKDAY" in refus and "durée moins un" in refus


@pytest.mark.parametrize("formule", ["=WORKDAY(A2,C2-1)", "=WORKDAY(A4,C4-1)", "=WORKDAY(DATE(2026,12,14),1)"])
def test_workday_accepte_des_references_de_donnees_ou_une_date_explicite(formule):
    tableau = f"Début | Phase | Jours ouvrés | Fin\n--- | --- | --- | ---\n14/12/2026 | Audit | 2 | {formule}"
    assert refus_de_document({"format": "xlsx", "title": "Planning", "content": tableau}) is None
