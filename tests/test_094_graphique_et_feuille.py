"""Le graphique demandé se pose, la feuille à remplir a ses lignes, la lettre en PDF est une lettre. Données inventées."""
import io

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pdf_generator import PdfSkill
from app.services.skills.xlsx_generator import XlsxSkill, constats_graphiques_du_classeur
from pypdf import PdfReader

MOIS = ("Janvier", "Février", "Mars", "Avril")
DEBOUT = "| Mois | Nombre de courses |\n|---|---|\n" + "".join(f"| {m} | {40 + i} |\n" for i, m in enumerate(MOIS))
COUCHE = "| | " + " | ".join(MOIS) + " | Total |\n|---|---|---|---|---|---|\n| Ventes | 4200 | 7800 | 5100 | 5600 | =SUM(B2:E2) |\n| Achats | 1900 | 3300 | 2200 | 2500 | =SUM(B3:E3) |\n| Résultat | =B2-B3 | =C2-C3 | =D2-D3 | =E2-E3 | =F2-F3 |"


def _wb(tmp_path, contenu, **meta):
    return XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Courses", content=contenu, metadata=meta))


@pytest.mark.parametrize("consigne", ["histogramme ; X = Mois ; Y = Courses", "barres ; X = Mois ; Y = Trajets", "barres ; X = Période ; Y = Nombre de courses"])
def test_un_titre_presque_juste_suffit(tmp_path, consigne):
    """« Aucune colonne « Mois », « Courses » », alors que la feuille avait les deux."""
    wb = _wb(tmp_path, f"{DEBOUT}\nGraphique : {consigne}")
    trace, = wb.active._charts
    assert "$B$4:$B$7" in trace.series[0].val.numRef.f and constats_graphiques_du_classeur(wb) == []


def test_deux_colonnes_de_nombres_et_un_titre_inconnu_ne_se_devinent_pas(tmp_path):
    wb = _wb(tmp_path, "| Mois | Ventes | Achats |\n|---|---|---|\n| Janvier | 4 | 2 |\n| Février | 5 | 3 |\n\nGraphique : barres ; X = Mois ; Y = Marge")
    assert not wb.active._charts and constats_graphiques_du_classeur(wb) == ["graphique non créé : aucune colonne « Marge » dans les tableaux"]


def test_les_mois_en_colonnes_se_tracent_aussi(tmp_path):
    wb = _wb(tmp_path, f"{COUCHE}\n\nGraphique : courbe ; X = Mois ; Y = Ventes, Résultat")
    trace, = wb.active._charts
    assert [s.val.numRef.f.split("!")[1] for s in trace.series] == ["$B$4:$E$4", "$B$6:$E$6"], "le total n'est pas un mois"
    assert trace.series[0].cat.numRef.f.split("!")[1] == "$B$3:$E$3"


def test_une_vingtaine_de_lignes_a_remplir_ont_des_cases(tmp_path):
    wb = _wb(tmp_path, "| Date | Client | Objet | Prix (€) | Acompte (€) |\n|---|---|---|---|---|\n" + "| | | | | |\n" * 20 + "| Total | | | =SUM(D2:D21) | =SUM(E2:E21) |")
    ws = wb.active
    for ligne in (4, 13, 23):
        assert ws.cell(ligne, 2).border.left.style and ws.row_dimensions[ligne].height >= 30
    assert ws["D24"].value == "=SUM(D4:D23)" and "€" in ws["D10"].number_format and ws["A10"].number_format == "DD/MM/YYYY"
    assert ws.page_setup.orientation == "portrait"


def test_une_ligne_vide_avant_le_total_reste_une_respiration(tmp_path):
    ws = _wb(tmp_path, "| Poste | Prix (€) |\n|---|---|\n| Bois | 12 |\n| Colle | 3 |\n| | |\n| Total | =SUM(B2:B3) |").active
    assert ws["A6"].value is None and not ws["A6"].border.bottom.style


def test_une_lettre_en_pdf_n_a_pas_le_nom_du_fichier_en_titre(tmp_path):
    lettre = ("Camille Fournel\nAtelier Fournel\n\nDurance Habitat\n5 place de l'Hôtel de Ville\n04100 Manosque\n\nManosque, le 28 décembre 2026\n\nObjet : tableau électrique\n\n"
              "Madame, Monsieur,\n\nLe tableau du hall doit être remplacé.\n\n- essais\n\nVeuillez agréer, Madame, Monsieur, l'expression de nos salutations distinguées.\n\nCamille Fournel")
    page = PdfReader(io.BytesIO(PdfSkill(tmp_path)._construire(SkillParams(title="Courrier Durance", content=lettre)))).pages[0]
    places = {}
    page.extract_text(visitor_text=lambda t, cm, tm, *_: places.setdefault(t.strip(), tm[4]) if t.strip() else None)
    lu = " ".join(places)
    assert "Courrier Durance" not in lu and all(x in lu for x in ("Objet", "Le tableau du hall", "essais", "salutations"))
    assert places["Durance Habitat"] > places["Atelier Fournel"] + 200
