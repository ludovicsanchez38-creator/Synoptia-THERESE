"""Réparation des tableaux de facturation avant la mise en page du classeur."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.services.skills.formules_tableur import libelle_montant_facture, lire_nombre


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
        if len(tables) == 1:
            _separer_cellules_tabulees(tables[0], factures, montants, taux)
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


def _separer_cellules_tabulees(
    table: dict[str, Any], dates: dict[str, datetime], montants: dict[str, int | float], taux: str,
) -> None:
    """Retrouve les six cellules entre deux barres quand le nom de la mission les précède."""
    lignes = table["rows"]
    if (
        table["headers"] != ["Date"] + ["---"] * 6 or len(lignes) != len(dates) + 1
        or any(len(ligne) != 2 or not isinstance(ligne[1], str) for ligne in lignes)
    ):
        return
    *details, total = lignes
    sommes = [f"=SUM({c}2:{c}{len(details) + 1})" for c in "BCD"]
    if str(total[0]).casefold() != "total" or re.split(r"\t+", total[1]) != [total[0], *sommes]:
        return
    postes = []
    vus: set[str] = set()
    for i, (libelle, texte) in enumerate(details, 2):
        champs = re.split(r"\t+", texte)
        nom = str(libelle).casefold()
        if len(champs) != 6 or nom in vus or nom not in dates or champs[1] != libelle:
            return
        montant = lire_nombre(champs[2])
        produit = re.fullmatch(rf"=B{i}\*(\d+(?:[.,]\d+)?)", champs[3])
        if (
            champs[0] != dates[nom].strftime("%d/%m/%Y")
            or montant is None or montant.valeur != montants[nom]
            or not produit or Decimal(produit[1].replace(",", ".")) != Decimal(taux).scaleb(-2)
            or champs[4] != f"=B{i}+C{i}" or champs[5].replace(" ", "") != f"=EDATE(A{i},1)"
        ):
            return
        vus.add(nom)
        postes.append([libelle, dates[nom], montants[nom], *_calculs_de_ligne(i, taux)])

    # Les références tabulées ignorent le nom de la mission. Reconstruire
    # les calculs à partir des données saisies une fois tout le bloc vérifié.
    table["headers"] = ["Mission", "Date", "HT", f"TVA {taux} %", "TTC", "Échéance"]
    table["rows"] = [*postes, [total[0], "", *_sommes(len(postes)), ""]]
    table["_styles_entete"] = []
    table["_styles"] = [[{}, {"format": "DD/MM/YYYY"}] for _ in postes]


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
    """Rétablit les formules inscrites dans les titres ou décalées sur le total."""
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
    ttc = libelle_montant_facture(calculs[1])
    if not _meme_tva(calculs[0], taux) or not ttc or ttc[1].casefold() != "ttc" or ttc[2]:
        return
    exemples = all(nom != brut for nom, brut in zip(calculs, entete[3:6], strict=True))
    if exemples:
        if calculs[2].casefold() != "échéance":
            return
    elif calculs != entete[3:6] or titres[5] != "échéance (30 jours)":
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
    missions = list(zip(postes, noms, strict=True))
    if any(ligne[1] != dates[nom] for ligne, nom in missions):
        return
    # Une mission devenue en-tête échappe au recalage par ligne. Reconstituer
    # le bloc entier si toutes les lignes ont les mêmes références circulaires.
    circulaires = not exemples and _montants_circulaires(postes, total, taux)
    if not circulaires and any(ligne[2] != montants[nom] for ligne, nom in missions):
        return
    if exemples:
        if not all(isinstance(ligne[5], datetime) for ligne in postes):
            return
        if not all(isinstance(c, (int, float)) for ligne in lignes for c in ligne[2:5]):
            return
    elif not circulaires:
        if not _sommes_sur_total(postes, total, taux):
            return
        total[1] = ""

    entete[3:6] = calculs
    for i, (ligne, nom) in enumerate(missions, 2):
        if circulaires:
            ligne[2] = montants[nom]
        ligne[3:6] = _calculs_de_ligne(i, taux)
    if circulaires:
        total[4] = _sommes(len(postes))[-1]
    else:
        total[2:5] = _sommes(len(postes))
    table["rows"] = lignes
    table["_styles"] = styles
    tables[:] = [table]


def _sommes_sur_total(postes: list[list[Any]], total: list[Any], taux: str) -> bool:
    """Les sommes comprennent le total et les deux produits lisent la date de la ligne suivante."""
    if len(postes) < 2 or total[1] != postes[0][1] or total[5] not in ("", "-"):
        return False
    if total[2:5] != [f"=SUM({c}3:{c}{len(postes) + 2})" for c in "CDE"]:
        return False
    taxe = Decimal(taux).scaleb(-2)
    for i, ligne in enumerate(postes, 3):
        for valeur, facteur in zip(ligne[3:5], (taxe, 1 + taxe), strict=True):
            produit = re.fullmatch(rf"=B{i}\*(\d+(?:[.,]\d+)?)", str(valeur))
            if not produit or Decimal(produit[1].replace(",", ".")) != facteur:
                return False
        if not re.fullmatch(r"=DATE\(\d{2},\d{1,2},\d{1,2}\)", str(ligne[5])):
            return False
    return True


def _montants_circulaires(postes: list[list[Any]], total: list[Any], taux: str) -> bool:
    """HT et TTC se citent eux-mêmes, la somme TTC confirme la plage des missions."""
    plage = f"E2:E{len(postes) + 1}"
    if (
        len(postes) < 2 or total[1:4] != ["", "", ""] or total[5] != ""
        or total[4] not in (f"=SOMME({plage})", f"=SUM({plage})")
    ):
        return False
    for i, ligne in enumerate(postes, 2):
        ht, tva, ttc, echeance = (str(c).replace(" ", "").upper() for c in ligne[2:6])
        taxe = re.fullmatch(rf"=C{i}\*(\d+(?:[.,]\d+)?)%", tva)
        if (
            ht != f"=C{i}" or ttc != f"=C{i}+E{i}"
            or not taxe or Decimal(taxe[1].replace(",", ".")) != Decimal(taux)
            or echeance not in (
                f"=DATE(ANNEE(B{i})+1;MOIS(B{i})-1;JOUR(B{i}))+30",
                f"=DATE(YEAR(B{i})+1,MONTH(B{i})-1,DAY(B{i}))+30",
            )
        ):
            return False
    return True
