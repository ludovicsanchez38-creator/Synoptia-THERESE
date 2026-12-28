"""« Mets ce tableau en Excel » : la carte ne dit « absent » que d'une ligne vraiment absente. Données inventées."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.lignes_montrees import ecarts_avec_le_fil
from app.services.skills.xlsx_generator import XlsxSkill

PREMIERES = {
    "dates": ["05/01/2027", "12/01/2027", "19/01/2027"], "dates iso": ["2027-01-05", "2027-01-12", "2027-01-19"], "dates en lettres": ["5 janvier 2027", "12 janvier 2027", "1er février 2027"],
    "montants": ["1 200 €", "80 €", "12,50 €"], "pourcents": ["10 %", "20 %", "5,5 %"], "milliers": ["1 000", "2 000", "3 000"], "liens": ["[Dupont](mailto:d@exemple.invalid)", "[Bon](https://exemple.invalid)", "Roux"],
    "gras": ["**Dupont**", "*Martin*", "`A-12`"], "heures": ["9 h", "10 h 30", "14:00"], "codes": ["001", "002", "010"], "années": ["2024", "2025", "2026"], "retour": ["Dupont<br>Manosque", "Bon", "Roux"],
}


def _wb(tmp_path, contenu):
    return XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Dépenses", content=contenu))


def _tableau(premieres, total):
    lignes = "\n".join(f"| {p} | Objet {n} | {n * 10} € |" for n, p in enumerate(premieres, 1))
    return f"| Repère | Objet | Montant |\n|---|---|---|\n{lignes}" + (f"\n| **Total** | | {total} |" if total else "")


@pytest.mark.parametrize("total", [True, False])
@pytest.mark.parametrize("genre", PREMIERES)
def test_le_meme_tableau_n_est_jamais_accuse(tmp_path, genre, total):
    """Des dépenses datées et leur total : « Libellés absents ou modifiés : 05/01/2027 · 12/01/2027 », alors que tout y était."""
    fil = f"Voici :\n\n{_tableau(PREMIERES[genre], '60 €' if total else '')}\n\nJe te le mets dans un Excel ?"
    assert ecarts_avec_le_fil(_wb(tmp_path, _tableau(PREMIERES[genre], "=SUM(C2:C4)" if total else "")), fil) == []


def test_une_date_ecrite_autrement_est_la_meme(tmp_path):
    fil = _tableau(PREMIERES["dates en lettres"], "60 €")
    assert ecarts_avec_le_fil(_wb(tmp_path, _tableau(["05/01/2027", "12/01/2027", "01/02/2027"], "=SUM(C2:C4)")), fil) == []


@pytest.mark.parametrize(("genre", "perdue"), [("dates", "19/01/2027"), ("montants", "12,50 €"), ("gras", "A-12"), ("codes", "010"), ("dates en lettres", "1er février 2027")])
def test_une_ligne_perdue_est_la_seule_nommee(tmp_path, genre, perdue):
    dit = ecarts_avec_le_fil(_wb(tmp_path, _tableau(PREMIERES[genre][:2], "=SUM(C2:C3)")), _tableau(PREMIERES[genre], "60 €"))
    assert len(dit) == 1 and dit[0].endswith(f"Libellé absent ou modifié dans le fichier : {perdue}")
