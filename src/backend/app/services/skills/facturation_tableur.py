"""Réparation des tableaux de facturation avant la mise en page du classeur."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.services.skills.formules_tableur import libelle_montant_facture


def retablir_missions(tables: list[dict[str, Any]], metadata: dict[str, Any]) -> None:
    """Ne reprendre que les données explicites et non ambiguës de la demande."""
    dates = metadata.get("_dates_facturation")
    montants = metadata.get("_montants_ht_facturation")
    taux = metadata.get("_taux_tva_facturation")
    if (
        metadata.get("_echeance_30_jours") is not True
        or not isinstance(dates, dict) or not isinstance(montants, dict)
        or not dates or dates.keys() != montants.keys()
        or not isinstance(taux, str) or not re.fullmatch(r"\d{1,3}(?:\.\d{1,3})?", taux)
        or Decimal(taux) > 100 or any(table.get("_json") for table in tables)
    ):
        return
    try:
        factures = {nom: datetime.fromisoformat(date) for nom, date in dates.items()}
    except (ValueError, TypeError):
        return
    if metadata.get("_formules_facturation") is True:
        _retablir_formules(tables, factures, montants, taux)
    if len(tables) == 1 and len(set(factures.values())) > 1:
        _separer_missions(tables[0], factures, montants, taux)


def _meme_tva(titre: str, taux: str) -> bool:
    tva = libelle_montant_facture(titre)
    return bool(tva and tva[1].casefold() == "tva" and tva[2] and Decimal(tva[2].replace(",", ".")) == Decimal(taux))


# Les références suivent la numérotation Markdown, avant le titre et la ligne vide.
def _calculs_de_ligne(i: int, taux: str) -> list[str]:
    return [f"=C{i}*{taux}%", f"=C{i}+D{i}", f"=B{i}+30"]


def _sommes(nombre: int) -> list[str]:
    return [f"=SUM({c}2:{c}{nombre + 1})" for c in "CDE"]


def _separer_missions(
    table: dict[str, Any], dates: dict[str, datetime], montants: dict[str, int | float], taux: str,
) -> None:
    """Une seule date et une échéance commune pour des missions facturées à des dates distinctes."""
    entete = table["headers"]
    lignes = [ligne for ligne in table["rows"] if ligne]
    if len(entete) != len(dates) + 5 or len(lignes) != 2 or not all(isinstance(c, str) for c in entete):
        return
    titres = [" ".join(c.casefold().split()) for c in entete]
    noms = titres[1:-4]
    if (
        titres[0] not in {"date de facturation", "date de facture"}
        or set(noms) != dates.keys() or titres[-4] != "total ht"
        or not _meme_tva(titres[-3], taux)
        or titres[-2] != "ttc" or titres[-1] not in {"échéance", "échéance (30 jours)"}
    ):
        return
    detail, total = lignes
    if (
        len(detail) != len(entete) or len(total) != len(entete)
        or not isinstance(detail[0], datetime) or detail[1:-4] != [montants[nom] for nom in noms]
        or not all(str(c).startswith("=") for c in detail[-4:])
        or str(total[0]).casefold() not in {"total", "total ttc"} or any(total[1:-4]) or total[-1]
        or not all(c == "" or str(c).startswith("=") for c in total[-4:-1])
    ):
        return

    postes = [
        [entete[i - 1], dates[nom], montants[nom], *_calculs_de_ligne(i, taux)]
        for i, nom in enumerate(noms, 2)
    ]
    table["headers"] = ["Mission", entete[0], "HT", *entete[-3:]]
    table["rows"] = [*postes, [total[0], "", *_sommes(len(postes)), ""]]
    table["_styles_entete"] = []
    table["_styles"] = [[{}, {"format": "DD/MM/YYYY"}] for _ in postes]


def _retablir_formules(
    tables: list[dict[str, Any]], dates: dict[str, datetime], montants: dict[str, int | float], taux: str,
) -> None:
    """Remplace les exemples dans les titres par les calculs demandés, sans évaluer ces exemples."""
    table = tables[0]
    entete = table["headers"]
    if len(entete) < 6 or not all(isinstance(c, str) for c in entete):
        return
    titres = [c.casefold() for c in entete]
    if titres[0] != "mission" or titres[1] not in {"date", "date de facture", "date de facturation"}:
        return
    ht = libelle_montant_facture(titres[2])
    if not ht or ht[1].casefold() != "ht":
        return
    calculs = [re.sub(r"\s*\[=[^\[\]]+\]$", "", titre) for titre in entete[3:6]]
    if (
        any(nom == brut for nom, brut in zip(calculs, entete[3:6], strict=True))
        or not _meme_tva(calculs[0], taux)
        or calculs[1].casefold() != "ttc" or calculs[2].casefold() != "échéance"
    ):
        return

    # Une règle Markdown devant le total a pu donner à la dernière mission
    # la place d'un second en-tête. On ne la réunit qu'après vérification.
    lignes = list(table["rows"])
    styles = list(table["_styles"])
    if len(tables) == 2 and tables[1]["_suite"] and not tables[1]["_ecart"]:
        suite = tables[1]
        lignes.extend([suite["headers"], *suite["rows"]])
        styles.extend([suite["_styles_entete"], *suite["_styles"]])
    elif len(tables) != 1:
        return
    if len(lignes) != len(dates) + 1 or any(len(ligne) != len(entete) for ligne in lignes):
        return
    *postes, total = lignes
    noms = [" ".join(str(ligne[0]).casefold().split()) for ligne in postes]
    if set(noms) != dates.keys() or str(total[0]).casefold() not in {"total", "total ttc"}:
        return
    for ligne, nom in zip(postes, noms, strict=True):
        if ligne[1] != dates[nom] or ligne[2] != montants[nom] or not isinstance(ligne[5], datetime):
            return
    if not all(isinstance(c, (int, float)) for ligne in lignes for c in ligne[2:5]):
        return

    entete[3:6] = calculs
    for i, ligne in enumerate(postes, 2):
        ligne[3:6] = _calculs_de_ligne(i, taux)
    total[2:5] = _sommes(len(postes))
    table["rows"] = lignes
    table["_styles"] = styles
    tables[:] = [table]
