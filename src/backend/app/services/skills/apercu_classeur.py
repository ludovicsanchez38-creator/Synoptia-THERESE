"""Aperçu d'un classeur sur la carte de confirmation (THÉRÈSE 0.90.2).

Campagne Nadia du 08/12, défaut 4 : la carte montrait les arguments du
modèle (`5`, `=C2*D2/100`) alors que le fichier contenait 0,05 affiché
« 5 % » et `=C4*D4`. Deux écarts : la conversion des taux en fraction
(`taux_en_fraction.py`) et les lignes de titre posées au-dessus du tableau.

L'aperçu lit donc le classeur construit en mémoire par le même code que
l'exécution (`XlsxSkill.construire_classeur`), sans écrire de fichier,
cellule par cellule : valeurs telles que le tableur les affichera, formules
telles qu'elles seront écrites. Si la construction échoue, ou si le contenu
part par la voie du code Python, aucun aperçu : la carte garde le contenu
écrit par le modèle, jamais une carte cassée.
"""

from __future__ import annotations

import datetime
import logging
import re
from pathlib import Path
from typing import Any, TypedDict

from app.services.skills.markdown_table import cellules_markdown

logger = logging.getLogger(__name__)

#: Écrite sous les tableaux dont des cases se modifient (`habillage_classeur`).
NOTE_DES_SAISIES = "Les cases à fond jaune se modifient, le reste se recalcule."

CLE_APERCU = "_apercu_ecran"
CLE_GRILLE = "_apercu_classeur"
_LIMITE_APERCU = 280
_LITTERAL = re.compile(r'"([^"]*)"')


class FeuilleApercu(TypedDict):
    onglet: str | None
    lignes: list[list[str]]


class GrilleApercu(TypedDict, total=False):
    feuilles: list[FeuilleApercu]
    tronque: bool
    # 0.92 (défauts du 14/12, point 4) : ce que le fichier aura vraiment,
    # graphiques et formules sur du vide, dit avant l'accord.
    constats: list[str]


def _nombre_a_la_francaise(valeur: float, decimales: int, groupes: bool) -> str:
    texte = f"{valeur:,.{decimales}f}" if groupes else f"{valeur:.{decimales}f}"
    return texte.replace(",", " ").replace(".", ",")


def _decimales(section: str) -> int:
    partie = section.split(".", 1)
    return len(re.match(r"0*", partie[1]).group(0)) if len(partie) == 2 else 0  # type: ignore[union-attr]


#: « 01/07/2026 » dans une colonne « Mois » se lit « juillet 2026 ».
FORMAT_DU_MOIS = "mmmm yyyy"
_MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def colonne_de_mois(entete: str, valeurs: list[Any]) -> bool:
    """Une colonne « Mois » où le modèle a écrit le premier jour de chaque mois."""
    dates = [v for v in valeurs if isinstance(v, (datetime.datetime, datetime.date))]
    return bool(re.match(r"\s*mois\b", entete, re.IGNORECASE)) and len(dates) > 1 and all(d.day == 1 for d in dates)


def valeur_affichee(valeur: Any, format_: str | None) -> str:
    """La cellule telle que le tableur l'affichera (format simple compris)."""
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        return "VRAI" if valeur else "FAUX"
    if isinstance(valeur, (datetime.datetime, datetime.date)):
        return f"{_MOIS[valeur.month - 1]} {valeur.year}" if (format_ or "").lower() == FORMAT_DU_MOIS else valeur.strftime("%d/%m/%Y")
    if isinstance(valeur, str):
        return valeur
    if not isinstance(valeur, (int, float)):
        return str(valeur)
    section = (format_ or "General").split(";", 1)[0]
    litteraux = "".join(_LITTERAL.findall(section))
    nu = _LITTERAL.sub("", section)
    if re.search(r"[yYjJdD]", nu) and not re.search(r"[0#]", nu) and 1 <= valeur < 2_958_466:
        # Une date calculée (« =EDATE(B2,1) ») est un nombre de jours : elle se lit en date.
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(valeur))).strftime("%d/%m/%Y")
    if nu.strip().lower() == "general" or not re.search(r"[0#]", nu):
        if float(valeur).is_integer():
            return str(int(valeur)) + litteraux
        return str(valeur).replace(".", ",") + litteraux
    if "%" in nu:
        texte = _nombre_a_la_francaise(valeur * 100, _decimales(nu.replace("%", "").strip()), False)
        return f"{texte} %"
    # Ce qui suit le dernier chiffre du format, espaces compris (`#,##0.00" €"`).
    fin = max(section.rfind("0"), section.rfind("#"))
    suffixe = section[fin + 1:].replace('"', "").replace("\\", "")
    texte = _nombre_a_la_francaise(float(valeur), _decimales(nu.replace("€", "").strip()), "," in nu)
    return texte + suffixe


def _lire_cellules(wb: Any, limite: int = _LIMITE_APERCU) -> tuple[str, GrilleApercu]:
    blocs: list[str] = []
    feuilles: list[FeuilleApercu] = []
    caracteres = 0
    tronque = False
    plusieurs = len(wb.worksheets) > 1
    for feuille in wb.worksheets:
        lignes: list[str] = []
        grille: list[list[str]] = []
        for rangee in feuille.iter_rows():
            cellules = [valeur_affichee(c.value, c.number_format) for c in rangee]
            while cellules and cellules[-1] == "":
                cellules.pop()
            if cellules == [NOTE_DES_SAISIES]:
                continue  # mode d'emploi du fichier, pas une donnée à relire
            if cellules:
                ligne = " | ".join(cellules)
                lignes.append(ligne)
                # La limite porte sur les lignes visibles. Une colonne qui
                # franchit la limite reste dans sa cellule.
                if caracteres < limite:
                    grille.append([
                        cellule if len(cellule) <= _LIMITE_APERCU else cellule[:_LIMITE_APERCU] + "…"
                        for cellule in cellules
                    ])
                else:
                    tronque = True
                caracteres += len(ligne) + 1
        if lignes:
            blocs.append((f"Onglet « {feuille.title} » :\n" if plusieurs else "") + "\n".join(lignes))
        if grille:
            feuilles.append({"onglet": feuille.title if plusieurs else None, "lignes": grille})
    return "\n\n".join(blocs), {"feuilles": feuilles, "tronque": tronque}


def _constats_du_classeur(wb: Any, constats_graphiques: list[str], graphiques_demandes: bool) -> list[str]:
    """Les mêmes constats que le reçu : graphiques posés ou absents, calculs sur du vide."""
    from app.services.skills.bilan_classeur import bilan_du_classeur, phrase_du_vide

    bilan = bilan_du_classeur(wb)
    constats: list[str] = []
    n = len(bilan.graphiques)
    if n:
        constats.append(f"{n} graphique{'s' if n > 1 else ''} : " + ", ".join(bilan.graphiques) + ".")
    elif graphiques_demandes or constats_graphiques:
        constats.append("Aucun graphique dans ce classeur.")
    constats.extend(c[0].upper() + c[1:] + "." for c in constats_graphiques)
    if vide := phrase_du_vide(bilan):
        constats.append(vide[0].upper() + vide[1:] + ".")
    return constats


def _merite_un_apercu(wb: Any) -> bool:
    """Une formule ou un pourcentage : là seulement le fichier peut différer
    de ce que le modèle a écrit. Sinon la carte garde son contenu actuel."""
    for feuille in wb.worksheets:
        for rangee in feuille.iter_rows():
            for c in rangee:
                if isinstance(c.value, str) and c.value.startswith("=") and len(c.value) > 1:
                    return True
                if isinstance(c.value, (int, float)) and "%" in (c.number_format or ""):
                    return True
    return False


def _plages_filtrees(wb: Any) -> tuple[str, ...]:
    """Indiquer les filtres seulement si chaque feuille en porte un."""
    plages = tuple(ws.auto_filter.ref for ws in wb.worksheets)
    return plages if all(plages) else ()


def repere_du_filtre(plages: tuple[str, ...]) -> str:
    """La ligne 1 du tableau Markdown et celle de la feuille peuvent différer."""
    if len(plages) != 1:
        return ""
    adresse = re.fullmatch(r"[A-Z]{1,3}([1-9]\d*):[A-Z]{1,3}[1-9]\d*", plages[0])
    if not adresse:
        return ""
    return f"filtre sur {plages[0]}, en-tête à la ligne {adresse[1]}"


def repere_du_fichier_cree(chemin: Path) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(chemin, keep_links=False)
    try:
        return repere_du_filtre(_plages_filtrees(wb))
    finally:
        wb.close()


def _construire_apercu(
    content: str, title: str | None, *, echeance_30_jours: bool = False,
    dates_facturation: dict[str, str] | None = None,
    montants_ht_facturation: dict[str, int | float] | None = None,
    taux_tva_facturation: str | None = None, formules_facturation: bool = False,
    filtres_colonnes: bool = False, reglement_inconnu: bool = False,
    graphiques_demandes: bool = False, tableau_du_fil: str = "",
) -> tuple[tuple[str, GrilleApercu] | None, tuple[str, ...]]:
    try:
        from app.services.skills.base import SkillParams
        from app.services.skills.code_executor import extract_python_code
        from app.services.skills.registry import get_skills_registry
        from app.services.skills.xlsx_generator import XlsxSkill

        contenu = (content or "").strip()
        if not contenu or extract_python_code(contenu):
            return None, ()
        registre = get_skills_registry()
        # Même titre que l'exécution (`_generate_document` puis le registre).
        titre = (
            title
            or registre._extract_title_from_content(contenu)
            or registre._extract_title(title or contenu[:120])
        )
        skill = registre.get("xlsx-pro")
        if not isinstance(skill, XlsxSkill):
            skill = XlsxSkill(registre.output_dir)
        wb = skill.construire_classeur(SkillParams(
            title=titre, content=contenu, metadata={
                "_echeance_30_jours": echeance_30_jours,
                "_filtres_colonnes": filtres_colonnes,
                "_dates_facturation": dates_facturation,
                "_montants_ht_facturation": montants_ht_facturation,
                "_taux_tva_facturation": taux_tva_facturation,
                "_formules_facturation": formules_facturation,
                "_reglement_inconnu": reglement_inconnu,
                "_graphiques_demandes": graphiques_demandes,
            },
        ))
        try:
            filtres = _plages_filtrees(wb) if filtres_colonnes else ()
            from app.services.skills.xlsx_generator import constats_graphiques_du_classeur

            constats = _constats_du_classeur(wb, constats_graphiques_du_classeur(wb), graphiques_demandes)
            if tableau_du_fil:
                from app.services.skills.lignes_montrees import ecarts_avec_le_fil

                ecarts = ecarts_avec_le_fil(wb, tableau_du_fil)
                constats.extend(ecarts)
            else:
                ecarts = []
            if not (dates_facturation or montants_ht_facturation or constats) and not _merite_un_apercu(wb):
                return None, filtres
            texte, grille = _lire_cellules(wb, 4000 if ecarts else _LIMITE_APERCU)
            if not texte:
                return None, filtres
            if constats:
                texte += "\n\n" + "\n".join(constats)
                grille["constats"] = constats
            return (texte, grille), filtres
        finally:
            wb.close()
    except Exception:  # noqa: BLE001 - jamais de carte cassée : l'aperçu actuel reste
        logger.debug("Aperçu du classeur impossible, la carte garde le contenu", exc_info=True)
        return None, ()


def apercu_du_classeur(content: str, title: str | None = None) -> str | None:
    """Ce que le classeur contiendra, ou None pour garder l'aperçu actuel."""
    apercu, _ = _construire_apercu(content, title)
    return apercu[0] if apercu else None


def _postes_chiffres(demande: str, noms: list[str], unite: str) -> list[str] | None:
    """Un seul groupe énumère ces postes dans l’ordre, avec leur unité."""
    demande = demande.casefold()
    if any(not re.fullmatch(r"\w[\w ’'-]*", nom) or demande.count(nom.casefold()) != 1 for nom in noms):
        return None
    calcul = r"(?:total|somme)" if unite == "h" else r"parts?(?: de chaque poste| par poste)? en (?:%|pourcentage) du total"
    for groupe in re.findall(r"\(([^()]*)\)", demande):
        elements = [element.strip() for element in groupe.split(",")]
        if len(elements) != len(noms) + 1:
            continue
        if not re.fullmatch(calcul + r"(?: (?:par|avec) (?:des |une )?formules?)?", elements[-1]):
            continue
        valeurs = []
        for nom, element in zip(noms, elements[:-1], strict=True):
            chiffre = re.fullmatch(rf"{re.escape(nom.casefold())}\s+([1-9][0-9]{{0,11}})\s*{unite}", element)
            if not chiffre:
                break
            valeurs.append(chiffre[1])
        else:
            return valeurs
    return None


def _reprendre_postes_circulaires(contenu: str, demande: str) -> str:
    """GLM écrit B2 = B2 sur chaque poste chiffré, puis somme ces cellules.

    Ne reprendre les chiffres dictés que si tout le tableau correspond.
    La carte et l’accord utilisent alors le même contenu rectifié.
    """
    if "=B2" not in contenu or not demande:
        return contenu
    lignes = contenu.strip().splitlines()
    if len(lignes) < 5 or not all(ligne.startswith("|") and ligne.endswith("|") for ligne in lignes):
        return contenu
    entete = cellules_markdown(lignes[0])
    if not re.fullmatch(r"\|(?:\s*-{2,}\s*\|)+", lignes[1]):
        return contenu
    if entete[1:] == ["Durée (heures)"]:
        unite = "h"
    elif entete[1:] == ["Montant (€)", "Part du total (%)"]:
        unite = "€"
    else:
        return contenu
    donnees = [cellules_markdown(ligne) for ligne in lignes[2:]]
    if any(len(ligne) != 2 for ligne in donnees):
        return contenu
    n = next((i for i, ligne in enumerate(donnees) if ligne[0].casefold() == "total"), 0)
    if n < 2 or donnees[n][1] != f"=SUM(B2:B{n + 1})":
        return contenu
    postes, parts = donnees[:n], donnees[n + 1:]
    if any(formule != f"=B{i}" for i, (_, formule) in enumerate(postes, 2)):
        return contenu
    noms = [nom for nom, _ in postes]
    if unite == "€":
        # Le modèle répète sous le total un rapport circulaire pour chaque
        # poste et laisse vide la colonne des parts annoncée en en-tête.
        rapport = f"=B{n + 2}/B{n + 3}*100"
        if parts != [[f"Part {nom} %", rapport] for nom in noms]:
            return contenu
    elif parts:
        return contenu
    valeurs = _postes_chiffres(demande, noms, unite)
    if not valeurs:
        return contenu
    resultat = lignes[:2]
    for i, (nom, valeur) in enumerate(zip(noms, valeurs, strict=True), 2):
        part = f" =B{i}/$B${n + 2} |" if parts else ""
        resultat.append(f"| {nom} | {valeur} |{part}")
    return "\n".join([*resultat, lignes[n + 2]])


def _reprendre_planning_ouvre(contenu: str, demande: str) -> str:
    """Un planning dont WORKDAY lit les noms et dont les débuts comptent les week-ends."""
    if "WORKDAY(" not in contenu or not re.search(
        r"\bcalcul(?:e|er)\b[^.?!]*\bdébuts?\b[^.?!]*\bworkday\b", demande, re.IGNORECASE
    ):
        return contenu
    from app.services.skills.xlsx_generator import _date_a_la_francaise

    lignes = contenu.strip().splitlines()
    if len(lignes) < 4 or not all(ligne.startswith("|") and ligne.endswith("|") for ligne in lignes):
        return contenu
    if cellules_markdown(lignes[0]) != ["Tâche", "Durée (jours ouvrés)", "Date de début", "Date de fin"]:
        return contenu
    if not re.fullmatch(r"\|(?:\s*-{2,}\s*\|){4}", lignes[1]):
        return contenu
    # La demande fournit un seul départ et les durées, sans date imposée
    # pour les étapes suivantes. Chaque durée doit correspondre à sa tâche.
    dates = re.findall(r"\b(?:\d{1,2}\s+[^\W\d_]+\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})\b", demande)
    if len(dates) != 1 or (depart := _date_a_la_francaise(dates[0])) is None:
        return contenu
    postes = [cellules_markdown(ligne) for ligne in lignes[2:]]
    if any(len(poste) != 4 for poste in postes):
        return contenu
    if re.findall(r"\d+", demande.replace(dates[0], "")) != [poste[1] for poste in postes]:
        return contenu
    resultat = lignes[:2]
    jours = 0
    for i, (nom, duree, debut, fin) in enumerate(postes, 2):
        date = _date_a_la_francaise(debut)
        if (
            not re.fullmatch(r"\w[\w ’'-]*", nom)
            or not re.fullmatch(r"[1-9]\d{0,3}", duree)
            or not re.search(rf"\b{re.escape(nom)}\s+{duree}\s+jours? ouvrés?\b", demande, re.IGNORECASE)
            or date is None or (date - depart).days != jours
            or re.sub(r"\s", "", fin).replace(";", ",") != f"=WORKDAY(A{i},B{i}-1)"
        ):
            return contenu
        jours += int(duree)
        debut_calcule = debut if i == 2 else f"=WORKDAY(D{i - 1},1)"
        resultat.append(f"| {nom} | {duree} | {debut_calcule} | =WORKDAY(C{i},B{i}-1) |")
    return "\n".join(resultat)


def poser_apercu_du_classeur(
    arguments: dict[str, Any], *, demande: str = "", premiere_demande: bool = False, tableau_du_fil: str = "",
) -> tuple[str, ...]:
    """Pose l’aperçu et rend les plages des filtres posés sur toutes les feuilles."""
    arguments.pop("_dates_facturation", None)
    arguments.pop("_montants_ht_facturation", None)
    arguments.pop("_taux_tva_facturation", None)
    arguments.pop("_formules_facturation", None)
    arguments.pop("_reglement_inconnu", None)
    arguments.pop("_graphiques_demandes", None)
    if str(arguments.get("format") or "").lower() != "xlsx":
        return ()
    from app.services.skills.graphiques_classeur import graphiques_demandes

    # 0.92 (défauts du 14/12, point 7) : « un Excel avec des graphiques »
    # pose un vrai graphique, ou le reçu dit pourquoi il manque.
    if graphiques_demandes(demande):
        arguments["_graphiques_demandes"] = True
    from app.services.skills.xlsx_generator import faits_de_facturation_demandes

    if isinstance(arguments.get("content"), str):
        contenu = _reprendre_postes_circulaires(arguments["content"], demande)
        arguments["content"] = _reprendre_planning_ouvre(contenu, demande)
    dates, montants, taux = faits_de_facturation_demandes(demande)
    if dates:
        arguments["_dates_facturation"] = dates
    if montants:
        arguments["_montants_ht_facturation"] = montants
    if taux is not None:
        arguments["_taux_tva_facturation"] = taux
    if montants and re.search(r"\bavec\s+(?:des\s+)?formules?\b", demande, re.IGNORECASE):
        arguments["_formules_facturation"] = True
    # Une facture saisie dans un fil neuf n’atteste pas du règlement.
    # Garder le statut issu d’une pièce, d’un échange ou d’une indication de paiement.
    if (
        montants and premiere_demande and arguments.get("_provenance_documents") == "sans_document"
        and not re.search(r"\b(?:pay|paiement|régl|règl|encaiss|versé|acquitt|sold|impay|virement|reçu)", demande, re.I)
    ):
        arguments["_reglement_inconnu"] = True
    title = arguments.get("title")
    apercu, filtres = _construire_apercu(
        str(arguments.get("content") or ""), title if isinstance(title, str) else None,
        echeance_30_jours=arguments.get("_echeance_30_jours") is True,
        filtres_colonnes=arguments.get("_filtres_colonnes") is True,
        dates_facturation=dates,
        montants_ht_facturation=montants,
        taux_tva_facturation=taux,
        formules_facturation=arguments.get("_formules_facturation") is True,
        reglement_inconnu=arguments.get("_reglement_inconnu") is True,
        graphiques_demandes=arguments.get("_graphiques_demandes") is True, tableau_du_fil=tableau_du_fil,
    )
    if apercu:
        arguments[CLE_APERCU], arguments[CLE_GRILLE] = apercu
    else:
        arguments.pop(CLE_APERCU, None)
        arguments.pop(CLE_GRILLE, None)
    return filtres
