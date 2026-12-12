"""Les échéances en mois dans le fichier Excel et sur la carte de confirmation."""

from datetime import datetime

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

INVENTAIRE = """| Poste | Date d’achat | Prix HT (€) | Garantie (mois) | Fin de garantie |
|---|---|---|---|---|
| Poste A | 01/12/2026 | 850 | 24 | =EDATE(B4,C4/0+24) |
| Poste B | 03/12/2026 | 960 | 24 | =EDATE(B5,24) |
| Total du parc | | =SUM(C4:C5) | | |"""


@pytest.mark.asyncio
async def test_la_garantie_utilise_sa_duree_en_mois_sur_la_carte_et_dans_le_fichier(tmp_path):
    params = SkillParams(title="Inventaire du parc informatique", content=INVENTAIRE)
    outil = XlsxSkill(tmp_path)
    apercu = outil.construire_classeur(params)
    assert not list(tmp_path.glob("*.xlsx"))
    fichier = (await outil.execute(params)).file_path
    assert verifier_classeur(fichier) == []
    livre = load_workbook(fichier)
    try:
        for ws in (apercu.active, livre.active):
            assert ws["B4"].value == datetime(2026, 12, 1)
            assert ws["E4"].value == "=EDATE(B4,D4)"
            assert ws["E5"].value == "=EDATE(B5,24)"
            assert ws["E4"].number_format == "DD/MM/YYYY"
            assert ws["C6"].value == "=SUM(C4:C5)"
    finally:
        apercu.close()
        livre.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [
    INVENTAIRE.replace("Garantie (mois)", "Quantité"),
    INVENTAIRE.replace("Garantie (mois)", "Garantie (jours)"),
    INVENTAIRE.replace("C4/0+24", "C4/0+36"),
    INVENTAIRE.replace("C4/0+24", "C4/(12-12)"),
    INVENTAIRE.replace("C4/0+24", "C4/E4"),
])
async def test_une_duree_erronee_sans_correction_certaine_empeche_la_livraison(tmp_path, contenu):
    with pytest.raises(LivrableFaux, match=r"E4 .*donne (#DIV/0!|référence circulaire)"):
        await XlsxSkill(tmp_path).execute(SkillParams(title="Inventaire", content=contenu))
    assert not list(tmp_path.glob("*.xlsx"))


@pytest.mark.asyncio
@pytest.mark.parametrize("duree", ["C4/100+24", "IFERROR(C4/0,24)", "IF(C4=0,C4/0,24)"])
async def test_une_duree_calculee_ou_protegee_reste_inchangee(tmp_path, duree):
    contenu = INVENTAIRE.replace("C4/0+24", duree)
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Inventaire", content=contenu))
    livre = load_workbook(resultat.file_path)
    try:
        assert livre.active["E4"].value == f"=EDATE(B4,{duree})"
    finally:
        livre.close()


@pytest.mark.asyncio
async def test_une_duree_non_evaluable_ne_masque_pas_une_date_invalide(tmp_path):
    contenu = INVENTAIRE.replace("B4,C4/0+24", "A4,MONTH(B4)")
    with pytest.raises(LivrableFaux, match=r"E4 .*donne #VALUE!"):
        await XlsxSkill(tmp_path).execute(SkillParams(title="Inventaire", content=contenu))
    assert not list(tmp_path.glob("*.xlsx"))


INVENTAIRE_DECALE = """| Poste | Date d'achat | Prix d'achat (€) | Fin de garantie (24 mois) |
|---|---|---|---|
| Poste A | 01/12/2026 | 850 | =EDATE(B5,24) |
| Poste B | 03/12/2026 | 960 | =EDATE(B6,24) |
| Total du parc | | =SUM(C5:C6) | |"""

INDICATEURS = """

| Indicateur | Valeur |
|---|---|
| Nombre de postes | =COUNTA(A5:A6) |
| Total | =SUM(C5:C6) |
| Prix moyen | =AVERAGE(C5:C6) |"""


@pytest.mark.asyncio
@pytest.mark.parametrize("suite", ["", INDICATEURS])
async def test_dates_et_total_de_l_inventaire_se_recalent_ensemble(tmp_path, suite):
    outil = XlsxSkill(tmp_path)
    params = SkillParams(title="Inventaire", content=INVENTAIRE_DECALE + suite)
    apercu = outil.construire_classeur(params)
    fichier = (await outil.execute(params)).file_path
    assert verifier_classeur(fichier) == []
    livre = load_workbook(fichier)
    try:
        for ws in (apercu.active, livre.active):
            assert [ws[f"D{i}"].value for i in (4, 5)] == ["=EDATE(B4,24)", "=EDATE(B5,24)"]
            assert ws["C6"].value == "=SUM(C4:C5)"
            if suite:
                assert [ws[f"B{i}"].value for i in (9, 10, 11)] == [
                    "=COUNTA(A4:A5)", "=SUM(C4:C5)", "=AVERAGE(C4:C5)",
                ]
    finally:
        apercu.close()
        livre.close()


@pytest.mark.parametrize("contenu", [
    INVENTAIRE_DECALE.replace("C5:C6", "C4:C5"),
    INVENTAIRE_DECALE.replace("=EDATE(B6,24)", "=EDATE(B5,24)"),
    INVENTAIRE_DECALE + INDICATEURS.replace("A5:A6", "A4:A5"),
    INVENTAIRE_DECALE.replace("01/12/2026", "À définir"),
])
def test_un_decalage_incertain_ne_deplace_pas_toute_la_feuille(tmp_path, contenu):
    livre = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Inventaire", content=contenu))
    try:
        assert livre.active["D4"].value == "=EDATE(B5,24)"
    finally:
        livre.close()


MANDATS = """| Bien | Prix de vente (€) | Taux de commission | Commission (€) | Date de signature | Expiration du mandat (3 mois après signature) |
|---|---|---|---|---|---|
| Amandiers | 320000 | 5 % | =B4*C4 | 02/11/2026 | =EDATE(DATE(2026,11,2),3) |
| Peupliers | 498600 | 5 % | =B5*C5 | 05/11/2026 | =EDATE(DATE(2026,11,5),3) |
| Total | | | =SUM(D4:D5) | | |"""


@pytest.mark.asyncio
async def test_modifier_la_signature_decale_aussi_l_expiration_du_mandat(tmp_path):
    outil = XlsxSkill(tmp_path)
    params = SkillParams(title="Suivi des mandats", content=MANDATS)
    apercu = outil.construire_classeur(params)
    fichier = (await outil.execute(params)).file_path
    livre = load_workbook(fichier)
    try:
        for ws in (apercu.active, livre.active):
            assert [ws[f"F{i}"].value for i in (4, 5)] == ["=EDATE(E4,3)", "=EDATE(E5,3)"]
            assert ws["F4"].number_format == "DD/MM/YYYY"
            assert ws["D6"].value == "=SUM(D4:D5)"
    finally:
        apercu.close()
        livre.close()


@pytest.mark.parametrize("contenu", [
    MANDATS.replace("Date de signature", "Date de visite"),
    MANDATS.replace("05/11/2026", "06/11/2026"),
    MANDATS.replace("Date de signature", "Date de signature initiale"),
    MANDATS.replace("5),3)", "5),4)"),
    MANDATS.replace("Expiration du mandat", "Relance"),
])
def test_un_delai_ou_une_date_de_depart_ambigus_restent_intacts(tmp_path, contenu):
    livre = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Mandats", content=contenu))
    try:
        assert livre.active["F4"].value == "=EDATE(DATE(2026,11,2),3)"
    finally:
        livre.close()


GARANTIES_FIXES = """| Poste | Date d'achat | Prix HT (€) | Durée de garantie (mois) | Fin de garantie |
|---|---|---|---|---|
| Poste A | 01/12/2026 | 850 | 24 | =EDATE(DATE(2026,12,1),24) |
| Poste B | 03/12/2026 | 960 | 24 | =EDATE(DATE(2026,12,3),24) |
| Total du parc | | =SUM(C4:C5) | | |"""

GARANTIES_MOIS_FIXES = GARANTIES_FIXES.replace("DATE(2026,12,1)", "B4").replace("DATE(2026,12,3)", "B5")


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [
    GARANTIES_FIXES,
    GARANTIES_MOIS_FIXES,
    GARANTIES_MOIS_FIXES.replace("Durée de garantie", "Durée garantie").replace("Prix HT", "Prix"),
    GARANTIES_MOIS_FIXES.replace("B5,24", "B5,12").replace("960 | 24", "960 | 12"),
    GARANTIES_FIXES.replace("Durée de garantie", "Garantie").replace("3),24)", "3),12)").replace("960 | 24", "960 | 12"),
])
async def test_la_garantie_suit_l_achat_et_le_nombre_de_mois(tmp_path, contenu):
    outil = XlsxSkill(tmp_path)
    params = SkillParams(title="Inventaire du parc", content=contenu)
    apercu = outil.construire_classeur(params)
    assert not list(tmp_path.glob("*.xlsx"))
    fichier = (await outil.execute(params)).file_path
    livre = load_workbook(fichier)
    try:
        for ws in (apercu.active, livre.active):
            assert [ws[f"E{i}"].value for i in (4, 5)] == ["=EDATE(B4,D4)", "=EDATE(B5,D5)"]
            assert ws["E4"].number_format == "DD/MM/YYYY"
            assert ws["C6"].value == "=SUM(C4:C5)"
        assert verifier_classeur(fichier) == []
    finally:
        apercu.close()
        livre.close()


@pytest.mark.parametrize("contenu", [
    GARANTIES_FIXES.replace("03/12/2026", "04/12/2026"),
    GARANTIES_FIXES.replace("3),24)", "3),36)"),
    GARANTIES_FIXES.replace("960 | 24", "960 | 12"),
    GARANTIES_FIXES.replace("garantie (mois)", "garantie (jours)"),
    GARANTIES_FIXES.replace("Prix HT (€)", "Garantie (mois)"),
    GARANTIES_FIXES.replace("Date d'achat", "Date de contrôle"),
    GARANTIES_FIXES.replace("Fin de garantie", "Date de visite"),
    GARANTIES_FIXES.replace("DATE(2026,12,3)", "B5"),
    "\n".join(ligne for ligne in GARANTIES_FIXES.splitlines() if "Poste B" not in ligne),
])
def test_la_garantie_reste_fixe_si_les_colonnes_ne_correspondent_pas(tmp_path, contenu):
    livre = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Parc", content=contenu))
    try:
        assert livre.active["E4"].value == "=EDATE(DATE(2026,12,1),24)"
    finally:
        livre.close()


@pytest.mark.parametrize("contenu", [
    GARANTIES_MOIS_FIXES.replace("B5,24", "B4,24"),
    GARANTIES_MOIS_FIXES.replace("B5,24", "B5,12"),
    GARANTIES_MOIS_FIXES.replace("garantie (mois)", "garantie (jours)"),
    GARANTIES_MOIS_FIXES.replace("Date d'achat", "Date de contrôle"),
    "\n".join(ligne for ligne in GARANTIES_MOIS_FIXES.splitlines() if "Poste B" not in ligne),
])
def test_la_garantie_reste_fixe_si_seuls_certains_mois_concordent(tmp_path, contenu):
    livre = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Parc", content=contenu))
    try:
        assert livre.active["E4"].value == "=EDATE(B4,24)"
    finally:
        livre.close()
