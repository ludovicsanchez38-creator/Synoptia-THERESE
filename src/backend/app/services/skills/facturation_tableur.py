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
    if len(tables) == 1 and len(set(factures.values())) > 1:
        _separer_missions(tables[0], factures, montants, taux)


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
    tva = libelle_montant_facture(titres[-3])
    if (
        titres[0] not in {"date de facturation", "date de facture"}
        or set(noms) != dates.keys() or titres[-4] != "total ht"
        or not tva or tva[1].casefold() != "tva" or not tva[2] or Decimal(tva[2].replace(",", ".")) != Decimal(taux)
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

    # Les références suivent la numérotation Markdown, avant le titre et la ligne vide.
    postes = [
        [entete[i - 1], dates[nom], montants[nom], f"=C{i}*{taux}%", f"=C{i}+D{i}", f"=B{i}+30"]
        for i, nom in enumerate(noms, 2)
    ]
    sommes = [f"=SUM({c}2:{c}{len(postes) + 1})" for c in "CDE"]
    table["headers"] = ["Mission", entete[0], "HT", *entete[-3:]]
    table["rows"] = [*postes, [total[0], "", *sommes, ""]]
    table["_styles_entete"] = []
    table["_styles"] = [[{}, {"format": "DD/MM/YYYY"}] for _ in postes]
