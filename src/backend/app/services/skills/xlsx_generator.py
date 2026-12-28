"""
THERESE v2 - Excel Generator Skill

Génère des fichiers Excel (.xlsx) avec le style Synoptia.
Approche code-execution avec fallback parser legacy.
"""

import datetime
import json
import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.services.skills.base import FileFormat, SkillParams, SkillResult
from app.services.skills.bilan_classeur import (
    attendu_du_code,
    bilan_du_fichier,
    phrase_du_vide,
    phrases_de_ce_qui_manque,
)
from app.services.skills.code_executor import (
    CodeGenSkill,
    LivrableInexploitable,
)
from app.services.skills.facturation_tableur import retablir_missions
from app.services.skills.formules_tableur import (
    ENTETES_LIBELLE_FACTURE,
    FORMAT_EUROS_CENTIMES,
    correction_de_formule,
    decaler_lignes,
    format_pourcentage,
    formule_dangereuse,
    libelle_montant_facture,
    lire_nombre,
    nommer_l_onglet,
    onglets_manquants,
    references_de,
    remettre_l_ecriture,
    reparer_classeur,
    sommes_hors_de_leur_colonne,
    texte_incompatible_avec_une_date,
    totaux_sans_onglet,
    traduire_formule,
    valeurs_des_formules,
    verifier_classeur,
)
from app.services.skills.graphiques_classeur import extraire_consignes, poser_graphiques
from app.services.skills.guides_de_format import GUIDE_EXCEL
from app.services.skills.habillage_classeur import (
    habiller,
    preparer_l_impression,
    retoucher_l_aspect,
)
from app.services.skills.logo_office import logo_excel
from app.services.skills.markdown_table import cellules_markdown
from app.services.skills.marques_document import liens_en_clair
from app.services.skills.prompts_de_code import PROMPTS
from app.services.skills.quantites_ecrites import calculer_les_quantites
from app.services.skills.tableau_sans_entete import rendre_l_entete_aux_formules
from app.services.skills.taux_en_fraction import format_du_taux, fractions_des_taux
from app.services.skills.tva_au_centime import tva_au_centime
from app.services.style_document import palette_des_pages
from openpyxl import Workbook
from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import Token
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import coordinate_from_string

logger = logging.getLogger(__name__)


# Palette Synoptia pour Excel
SYNOPTIA_COLORS = {
    "header_bg": "0F1E6D",
    "header_text": "E6EDF7",
    "row_alt": "F5F7FA",
    "accent_cyan": "22D3EE",
    "accent_magenta": "E11D8D",
    "input_blue": "3B82F6",
    "formula_black": "1A1A2E",
    "link_green": "22C55E",
}


class XlsxSkill(CodeGenSkill):
    """
    Skill de génération de fichiers Excel.

    Crée des fichiers .xlsx professionnels avec le style Synoptia.
    Approche code-execution : le LLM génère du code openpyxl.
    Fallback automatique vers l'ancien parser Markdown/JSON.
    """

    skill_id = "xlsx-pro"
    name = "Tableur Excel Professionnel"
    description = "Génère un fichier Excel structuré avec le style Synoptia"
    output_format = FileFormat.XLSX

    def __init__(self, output_dir: Path):
        super().__init__(output_dir)

    def get_system_prompt_addition(self) -> str:
        """Consigne de la voie code (0.93) : la même que dans une conversation.
        Les couleurs viennent de la demande, plus de ce texte."""
        return PROMPTS["xlsx"]

    def get_markdown_prompt_addition(self) -> str:
        """Instructions Markdown pour modèles non code-capable."""
        return """
## Instructions pour génération de fichier Excel

Génère les données du tableur sous forme de tableaux Markdown.
Chaque tableau sera converti en un onglet Excel.
Commence chaque tableau par ## Nom de l'onglet.

### Format attendu
Utilise le format tableau Markdown standard :

## Données principales
| Header1 | Header2 | Header3 |
|---------|---------|---------|
| valeur1 | valeur2 | valeur3 |
| valeur4 | valeur5 | valeur6 |

### Règles
- Utilise des données réalistes et cohérentes
- Les nombres doivent être écrits sans formatage (ex: 1500, pas 1 500 €)
- Tu peux créer plusieurs tableaux (= plusieurs onglets)
- Ajoute un tableau de résumé si pertinent
- Pour un graphique, ajoute sous le tableau une ligne « Graphique : courbe ; X = Date ; Y = Cours » (courbe, barres ou secteurs ; X et Y sont des titres de colonnes)
- Une formule s'écrit en anglais avec des virgules : =SUM(B2:B5), =IF(C2>0,B2/C2,0), jamais =SOMME(B2;B5)
- Dans une formule, la ligne d'en-tête du tableau est la ligne 1 et la première ligne de données la ligne 2 ; une ligne vide entre deux tableaux d'un même onglet compte aussi pour une ligne

NE génère PAS de code Python. Écris directement les tableaux de données.
""" + GUIDE_EXCEL

    def _texte_court_voulu(self, contenu: str, metadata: dict[str, Any]) -> bool:
        """Même sur une seule ligne, un tableau JSON se contrôle comme le tableau Markdown."""
        if not contenu.startswith("{"):
            return False
        try:
            tableau = json.loads(contenu)
        except json.JSONDecodeError:
            return False
        return all(isinstance(tableau.get(cle), list) and tableau[cle] for cle in ("headers", "rows")) and all(
            isinstance(ligne, list) for ligne in tableau["rows"]
        )

    async def _fallback_execute(
        self, params: SkillParams, file_id: str, output_path: Path
    ) -> SkillResult:
        """
        Fallback : ancien parser Markdown/JSON -> openpyxl.

        Args:
            params: Paramètres de génération
            file_id: ID du fichier pré-généré
            output_path: Chemin de sortie pré-calculé

        Returns:
            Résultat avec chemin vers le fichier généré
        """
        wb, constats = self.construire_classeur_et_constats(params)
        logo_excel(wb)
        wb.save(str(output_path))

        # Calculer la taille
        file_size = output_path.stat().st_size

        logger.info(f"Generated XLSX (fallback): {output_path} ({file_size} bytes)")

        return SkillResult(
            file_id=file_id,
            file_path=output_path,
            file_name=output_path.name,
            file_size=file_size,
            mime_type=self.get_mime_type(),
            format=self.output_format,
            constats_graphiques=constats,
        )

    def avertissement_du_livrable(
        self, chemin: Path, params: SkillParams, *, code: str | None, constats: list[str]
    ) -> str | None:
        """0.92 (défauts du 14/12, points 7 et 3) : le reçu dit ce qui manque.

        Le classeur rendu sans graphique alors que la demande en voulait, les
        onglets ou formules que le code prévoyait et que le repli n'a pas pu
        reproduire, les formules qui ne lisent que des cellules vides.
        """
        bilan = bilan_du_fichier(chemin)
        attendu = attendu_du_code(code)
        _, consignes = extraire_consignes(params.content)
        if params.metadata.get("_graphiques_demandes") is True or consignes:
            attendu.graphiques = max(attendu.graphiques, 1)
        manques = phrases_de_ce_qui_manque(bilan, attendu)
        if constats:
            raisons = " ; ".join(constats)
            if not bilan.graphiques:
                manques = [m for m in manques if "graphique" not in m]
                manques.insert(0, f"aucun graphique ({raisons})")
            else:
                manques.append(raisons)
        morceaux: list[str] = []
        if code:
            morceaux.append(
                "Le code prévu pour ce classeur n'a pas pu s'exécuter : THÉRÈSE l'a "
                "reconstruit à partir des tableaux, avec la mise en page standard."
            )
        if manques:
            morceaux.append("Ce qui manque : " + " ; ".join(manques) + ".")
        if vide := phrase_du_vide(bilan):
            morceaux.append(vide[0].upper() + vide[1:] + ".")
        return " ".join(morceaux) or None

    def construire_classeur(self, params: SkillParams) -> Workbook:
        """Le classeur du repli, construit en mémoire, prêt à enregistrer.

        0.90.2 (Nadia, défaut 4) : l'aperçu de la carte lit ce même classeur,
        construit par ce même code, pour montrer ce qui sera écrit.
        0.92 : graphiques compris (voir `construire_classeur_et_constats`).
        """
        contenu, consignes = extraire_consignes(params.content)
        tables = self._parse_markdown_tables(contenu)
        if not tables:
            # Revue 30/08 : sans tableau compris, le repli inventait les
            # colonnes A/B/C et livrait un classeur vide. Échec franc.
            raise LivrableInexploitable(
                "le contenu produit n'est pas exploitable (aucun tableau de données)"
            )

        for data in tables:
            # « ## Feuille : Chantiers », tel que le classeur joint a été lu : l'onglet s'appelle « Chantiers ».
            if isinstance(titre_lu := data.get("title"), str):
                data["title"] = re.sub(r"^\s*(?:feuille|onglet)\s*(?:\d+\s*)?:\s*(?=\S)", "", titre_lu, flags=re.IGNORECASE)
        if len(tables) == 1 and not tables[0].get("_json"):
            _eviter_le_double_total_des_heures(tables[0])
        retablir_missions(tables, params.metadata)
        self._sections_du_meme_onglet(tables)
        wb = Workbook()
        noms_pris: set[str] = set()
        feuilles: list[list[dict[str, Any]]] = []
        for data in tables:
            if data.get("_suite") and feuilles:
                feuilles[-1].append(data)
            else:
                feuilles.append([data])
        titres = [str(groupe[0].get("title") or "Données") for groupe in feuilles]
        noms = [self._nom_onglet(titre, noms_pris) for titre in titres]
        _citer_les_onglets(tables, titres, noms)
        poses: list[_Pose] = []
        for index, (groupe, nom) in enumerate(zip(feuilles, noms, strict=True)):
            if index == 0:
                ws = wb.active
                assert ws is not None
                ws.title = nom
            else:
                ws = wb.create_sheet(nom)
            titre = _titre_du_classeur(groupe[0], params.title) if index == 0 else None
            lignes_posees = self._ecrire_feuille(ws, groupe, params.title, titre=titre)
            poses.extend(lignes_posees)
            if params.metadata.get("_filtres_colonnes") is True:
                # Excel autorise un filtre simple par feuille. Les titres,
                # sections suivantes et pied de page restent hors de sa plage.
                lignes_du_tableau = [
                    pose.ligne for pose in lignes_posees
                    if pose.table == 0 and pose.genre in ("entete", "donnee")
                ]
                # La synthèse reste visible quand un filtre masque les postes.
                while len(lignes_du_tableau) > 1 and _ligne_de_total(ws, lignes_du_tableau[-1]):
                    lignes_du_tableau.pop()
                colonnes = len(groupe[0].get("headers") or ())
                if colonnes and len(lignes_du_tableau) > 1:
                    ws.auto_filter.ref = f"A{lignes_du_tableau[0]}:{get_column_letter(colonnes)}{lignes_du_tableau[-1]}"

        _reprendre_dates_de_facturation(wb, poses, params.metadata.get("_dates_facturation"))
        self._recaler_formules(wb, poses)
        _reprendre_montants_ht_de_facturation(wb, poses, params.metadata)
        calculer_les_quantites(wb)
        self._nommer_l_onglet_des_donnees(wb, poses)
        self._formules_pour_les_totaux(wb, poses)
        _totaux_lus_dans_un_autre_onglet(wb, poses)
        _totaux_d_un_modele_vide(wb, poses)
        self._somme_de_bloc_decalee(wb, poses)
        self._formules_par_ligne(wb, poses)
        self._formule_isolee_qui_lit_une_autre_ligne(wb, poses)
        rendre_l_entete_aux_formules(wb, [(p.feuille, p.table, p.ligne) for p in poses if p.genre == "donnee" and p.markdown])
        # 0.90.2 : la somme d'une colonne se range sous cette colonne ; ce
        # qui ne se range pas est refusé par `verifier_classeur`.
        sommes_hors_de_leur_colonne(wb, corriger=True)
        self._recaler_les_parts_du_total(wb, poses)
        self._recaler_les_parts_sous_le_total(wb, poses)
        self._formats_des_montants_et_des_dates(
            wb, poses, echeance_30_jours=params.metadata.get("_echeance_30_jours") is True,
            dates_facturation=params.metadata.get("_dates_facturation"),
        )
        self._formats_des_taux(wb, poses)
        tva_au_centime(wb)
        for ws in wb.worksheets:
            self._auto_fit_columns(ws)
        # 0.93 : couleurs du document, totaux, formats, largeurs. Sur le
        # classeur calculé, sans déplacer une ligne ni toucher une formule ;
        # avant les graphiques, dont les axes reprennent les formats.
        palette = palette_des_pages(params.metadata.get("_style_demande"))
        try:
            habiller(wb, poses, palette)
            retoucher_l_aspect(wb, poses, params.metadata.get("_style_demande"))
        except Exception:  # noqa: BLE001 - un classeur juste part même sans habillage
            logger.exception("[xlsx-pro] habillage du classeur impossible")
        constats = poser_graphiques(
            wb, _tableaux_du_repli(poses), consignes,
            demandes=params.metadata.get("_graphiques_demandes") is True,
            palette=palette,
        )
        preparer_l_impression(wb, poses)
        # Sans valeur en cache, demander au tableur de tout recalculer.
        wb.calculation.fullCalcOnLoad = True
        setattr(wb, _CONSTATS_GRAPHIQUES, constats)
        return wb

    def construire_classeur_et_constats(self, params: SkillParams) -> tuple[Workbook, list[str]]:
        """Le classeur, et les graphiques qui n'ont pas pu être posés (raison en clair).

        0.92 (défauts du 14/12, point 7) : les lignes « Graphique : … » du
        modèle, ou la demande d'un graphique, posent de vrais graphiques sur
        les cellules remplies (`graphiques_classeur`). L'aperçu de la carte
        passe par `construire_classeur` et lit les constats sur le classeur.
        """
        wb = self.construire_classeur(params)
        return wb, constats_graphiques_du_classeur(wb)

    @staticmethod
    def _sections_du_meme_onglet(tables: list[dict[str, Any]]) -> None:
        """Un `## Titre` dont les formules lisent la feuille d'avant y reste.

        Essai du 08/12 (Synthetic, notes de frais de Camille) : « ## Total
        par collaborateur » ouvrait un onglet, mais ses formules sans nom
        d'onglet (`=SUMIF($B$2:$B$7,A11,…)`, `=SUM(B11:B13)`) numérotaient
        tout comme une seule feuille. Sur l'onglet neuf elles lisaient des
        cellules vides ou elles-mêmes (refus « référence circulaire »).
        Quand une formule de la section lit, sans nom d'onglet, une ligne
        au-delà de ce que la section occupe (titre compris), la section
        suit la feuille d'avant : une ligne vide, son titre sur une ligne,
        puis son tableau. Une section qui se suffit à elle-même garde son
        onglet.
        """
        ici = "\x00"
        for index, table in enumerate(tables):
            if index == 0 or table.get("_suite") or table.get("_json"):
                continue
            lignes = table.get("rows") or []
            plus_loin = 0
            for row in lignes:
                for valeur in row:
                    if isinstance(valeur, str) and valeur.startswith("="):
                        for nom, _c1, _l1, _c2, l2 in references_de(valeur, ici):
                            if nom == ici:
                                plus_loin = max(plus_loin, l2)
            if plus_loin > len(lignes) + 3:
                table["_suite"] = True
                table["_ecart"] = True
                table["_intertitre"] = str(table.get("title") or "")
                logger.info(
                    "[xlsx-pro] repli : section « %s » gardée sur l'onglet précédent",
                    table["_intertitre"],
                )

    def _parse_content(self, content: str) -> dict[str, Any]:
        """
        Parse le contenu en structure de données Excel.

        Args:
            content: Contenu généré par le LLM

        Returns:
            Dictionnaire avec headers, rows et formulas
        """
        # Essayer de parser comme JSON
        try:
            # Chercher un bloc JSON dans le contenu
            json_match = re.search(r'\{[\s\S]*"headers"[\s\S]*\}', content)
            if json_match:
                return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

        tables = self._parse_markdown_tables(content)
        return tables[0] if tables else {"title": "", "headers": [], "rows": [], "formulas": {}}

    def _nom_onglet(self, titre: str, pris: set[str]) -> str:
        brut = re.sub(r"[\[\]:*?/\\]", " ", titre).strip() or "Données"
        brut = brut[:31].rstrip()
        nom = brut
        indice = 2
        while nom in pris:
            suffixe = f" ({indice})"
            nom = brut[: 31 - len(suffixe)] + suffixe
            indice += 1
        pris.add(nom)
        return nom

    def _parse_markdown_tables(self, content: str) -> list[dict[str, Any]]:
        """Découpe le Markdown en tableaux, dans l'ordre de leurs lignes.

        Un `## Titre` ouvre un onglet. Plusieurs `# Titre` suivis chacun
        d'un tableau jouent le même rôle. Un `# Titre` isolé reste le titre
        du classeur.
        0.91 : le modèle numérote ses formules comme si le Markdown était
        la feuille. Chaque ligne de tableau devient donc une ligne de la
        feuille, et un blanc entre deux tableaux d'un même onglet une ligne
        vide ; une ligne de séparation `|---|` n'en est pas une. Avant, un
        second tableau sans `##` perdait son en-tête dans le premier et
        partait sur un autre onglet, loin des cellules que ses formules
        lisaient (suivi des devis d'Hélène). Une ligne sans `|` au début
        (« Poste | Montant ») est acceptée quand elle a des voisines.
        Sans aucun tableau, on ne fabrique plus A/B/C.
        """
        debut = content.lstrip()
        if debut.startswith("## "):
            debut = debut.partition("\n")[2].lstrip()
        if not debut.startswith("|") and "|" not in debut.partition("\n")[0]:
            try:
                json_match = re.search(r'\{[\s\S]*"headers"[\s\S]*\}', content)
                if json_match:
                    payload = json.loads(json_match.group())
                    if payload.get("headers"):
                        payload["_json"] = True
                        return [payload]
            except json.JSONDecodeError:
                pass

        lignes = self._lignes_avec_separateurs_mixtes(content)
        if self._tableau_entier_repete(lignes):
            lignes = lignes[:len(lignes) // 2]
        de_tableau = [self._ligne_de_tableau(lignes, i) for i in range(len(lignes))]

        # Le modèle emploie parfois le même niveau de titre pour tous ses onglets.
        # Ne compter que les titres qui introduisent réellement un tableau.
        titres_de_tableaux: set[int] = set()
        titre_en_attente = None
        for i, ligne in enumerate(lignes):
            if ligne.startswith("# "):
                titre_en_attente = i
            elif ligne.startswith("## "):
                titre_en_attente = None
            elif titre_en_attente is not None and de_tableau[i] and any(cellules_markdown(ligne)):
                titres_de_tableaux.add(titre_en_attente)
                titre_en_attente = None
        titres_onglets = titres_de_tableaux if len(titres_de_tableaux) > 1 else set()

        tables: list[dict[str, Any]] = []
        titre = "Données"
        de_section = False  # le titre vient d'un titre d'onglet explicite
        titre_document = ""  # le « # » écrit par le modèle avant son premier tableau
        onglet_ouvert = False  # un tableau a déjà été posé dans l'onglet
        dans_tableau = False
        ecart = False
        courant: dict[str, Any] | None = None

        def _ouvrir(entete: list[str], *, suite: bool, avec_ecart: bool) -> dict[str, Any]:
            valeurs, styles = self._cellules(entete)
            table: dict[str, Any] = {
                "title": titre,
                "headers": valeurs,
                "rows": [],
                "formulas": {},
                "_suite": suite,
                "_ecart": avec_ecart,
                "_de_section": de_section,
                "_styles_entete": styles,
                "_styles": [],
            }
            tables.append(table)
            return table

        for i, ligne in enumerate(lignes):
            if ligne.startswith("## ") or i in titres_onglets:
                titre = ligne.partition(" ")[2].strip() or "Données"
                de_section = True
                onglet_ouvert = False
                dans_tableau = False
                ecart = False
                courant = None
                continue
            if ligne.startswith("# ") and not tables and not titre_document:
                titre_document = ligne[2:].strip()
                continue
            if self._ligne_de_separation(ligne):
                # La ligne d'au-dessus était l'en-tête d'un tableau collé au
                # précédent : elle quitte les données de celui-ci.
                if (
                    dans_tableau
                    and courant is not None
                    and courant["rows"]
                    and courant["rows"][-1] is not _LIGNE_VIDE
                ):
                    brute = courant.pop("_derniere_brute")
                    courant["rows"].pop()
                    courant["_styles"].pop()
                    courant = _ouvrir(brute, suite=True, avec_ecart=False)
                continue
            if not de_tableau[i]:
                if dans_tableau:
                    ecart = True
                dans_tableau = False
                continue
            cellules = cellules_markdown(ligne)
            if not cellules or not any(cellules):
                # Camille, 08/12 : Synthetic sépare ses lignes de dépenses de
                # son bloc de totaux par une ligne `| | | |` et la compte
                # dans ses formules. Sautée, elle décalait d'une ligne tout
                # ce qui suit : critères des SUMIF sur la ligne voisine,
                # totaux qui s'incluaient eux-mêmes. Elle garde sa place,
                # vide, sans compter comme une donnée.
                if dans_tableau and courant is not None:
                    courant["rows"].append(_LIGNE_VIDE)
                    courant["_styles"].append([])
                    courant["_derniere_brute"] = cellules
                continue
            if not dans_tableau or courant is None:
                courant = _ouvrir(
                    cellules, suite=onglet_ouvert, avec_ecart=onglet_ouvert and ecart
                )
                onglet_ouvert = True
                dans_tableau = True
                ecart = False
                continue
            valeurs, styles = self._cellules(cellules)
            courant["rows"].append(valeurs)
            courant["_styles"].append(styles)
            courant["_derniere_brute"] = cellules

        for table in tables:
            table.pop("_derniere_brute", None)
        if tables and titre_document:
            tables[0]["_titre_document"] = titre_document
        return tables

    def _tableau_entier_repete(self, lignes: list[str]) -> bool:
        """Deux copies sans titre dont les deux sommes lisent le premier bloc."""
        milieu = len(lignes) // 2
        if milieu < 5 or lignes[milieu] or lignes[:milieu - 1] != lignes[milieu + 1:-1]:
            return False
        if not self._ligne_de_separation(lignes[1]) or not all(
            self._ligne_de_tableau(lignes, i) for i in range(milieu) if i != 1
        ):
            return False
        total = cellules_markdown(lignes[milieu - 1])
        if not total or total[0].casefold() not in ("total", "total général"):
            return False
        # La copie de GLM omet parfois la cellule vide après la somme.
        copie = cellules_markdown(lignes[-1])
        if total != copie and total != [*copie, ""]:
            return False
        # L’en-tête compte pour une ligne dans le classeur du modèle,
        # la règle Markdown pour aucune.
        for colonne, valeur in enumerate(total[1:], 2):
            lettre = get_column_letter(colonne)
            if _formule_compacte(valeur) == f"=SUM({lettre}2:{lettre}{milieu - 2})":
                return True
        return False

    @staticmethod
    def _lignes_avec_separateurs_mixtes(content: str) -> list[str]:
        """Écarte les règles tabulées des tableaux qui séparent les cellules par des barres."""
        lignes = []
        ligne_mixte = False
        for brute in content.strip(" \r\n").split("\n"):
            brute = brute.strip(" \r")
            if ligne_mixte and re.fullmatch(r" *-{2,} *(?:\t *-{2,} *)+", brute):
                continue
            ligne_mixte = brute.count("\t|") >= 2
            if ligne_mixte:
                # Une tabulation avant la première barre ou après la dernière
                # appartient à une cellule vide dans cette disposition.
                if brute.startswith("\t|"):
                    brute = "|" + brute
                if brute.endswith("|\t"):
                    brute += "|"
            lignes.append(brute.strip())
        return lignes

    @staticmethod
    def _ligne_de_separation(ligne: str) -> bool:
        return "|" in ligne and bool(re.fullmatch(r"\|?(\s*:?-{2,}:?\s*\|?)+", ligne))

    def _ligne_de_tableau(self, lignes: list[str], i: int) -> bool:
        ligne = lignes[i]
        if not ligne or ligne.startswith("#") or self._ligne_de_separation(ligne):
            return False
        if ligne.startswith("|"):
            return True
        if "|" not in ligne:
            return False
        voisines = [lignes[j] for j in (i - 1, i + 1) if 0 <= j < len(lignes)]
        return any("|" in v for v in voisines)

    def _cellules(self, cellules: list[str]) -> tuple[list[Any], list[dict[str, Any]]]:
        valeurs: list[Any] = []
        styles: list[dict[str, Any]] = []
        for cellule in cellules:
            valeur, style = _valeur_de_cellule(cellule)
            valeurs.append(valeur)
            styles.append(style)
        return valeurs, styles

    def _parse_markdown_table(self, content: str) -> dict[str, Any]:
        """Parse le premier tableau Markdown. Plus d'en-têtes A/B/C inventés."""
        tables = self._parse_markdown_tables(content)
        if tables:
            return tables[0]
        return {"title": "", "headers": [], "rows": [], "formulas": {}}

    def _add_data(self, ws, data: dict[str, Any], title: str) -> None:
        """Pose un seul tableau (ancien contrat, gardé pour ses appelants)."""
        self._ecrire_feuille(ws, [data], title)

    def _ecrire_feuille(
        self, ws: Any, tables: list[dict[str, Any]], title: str, *, titre: str | None = None
    ) -> list["_Pose"]:
        """
        Pose les tableaux d'un onglet avec le style Synoptia.

        Titre en ligne 1, ligne vide, puis les tableaux l'un sous l'autre à
        partir de la ligne 3, chacun précédé d'une ligne vide quand le
        Markdown en avait une. Rend la position de chaque ligne posée, dont
        le recalage des formules a besoin.

        Args:
            ws: Worksheet
            tables: tableaux de l'onglet, dans l'ordre
            title: Titre du document
            titre: titre à poser en ligne 1 à la place de celui du premier tableau
        """
        # Styles
        header_fill = PatternFill(start_color=SYNOPTIA_COLORS["header_bg"],
                                  end_color=SYNOPTIA_COLORS["header_bg"],
                                  fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True,
                          color=SYNOPTIA_COLORS["header_text"])
        data_font = Font(name="Calibri", size=10)
        data_font_bold = Font(name="Calibri", size=10, bold=True)
        formula_font = Font(name="Calibri", size=10, color=SYNOPTIA_COLORS["formula_black"])
        formula_font_bold = Font(name="Calibri", size=10, bold=True,
                                 color=SYNOPTIA_COLORS["formula_black"])
        alt_fill = PatternFill(start_color=SYNOPTIA_COLORS["row_alt"],
                               end_color=SYNOPTIA_COLORS["row_alt"],
                               fill_type="solid")
        thin_border = Border(
            left=Side(style='thin', color='CCCCCC'),
            right=Side(style='thin', color='CCCCCC'),
            top=Side(style='thin', color='CCCCCC'),
            bottom=Side(style='thin', color='CCCCCC')
        )
        center_align = Alignment(horizontal='center', vertical='center')
        left_align = Alignment(horizontal='left', vertical='center')
        right_align = Alignment(horizontal='right', vertical='center')

        largeur = max(
            [len(t.get("headers") or []) for t in tables]
            + [len(r) for t in tables for r in (t.get("rows") or [])]
            + [1]
        )

        # Titre du document (ligne 1)
        # B-825 : sans en-tête, len([]) donnait end_column=0 (fusion invalide).
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=largeur)
        title_cell = ws.cell(row=1, column=1)
        title_cell.value = titre or (tables[0].get("title", title) if tables else title)
        title_cell.font = Font(name="Calibri", size=16, bold=True,
                              color=SYNOPTIA_COLORS["header_bg"])
        title_cell.alignment = center_align
        ws.row_dimensions[1].height = 30

        # Ligne vide
        ws.row_dimensions[2].height = 10

        poses: list[_Pose] = []
        ligne = 3
        for numero, data in enumerate(tables):
            if numero and data.get("_ecart"):
                ligne += 1
            markdown = not data.get("_json")
            if numero and data.get("_intertitre"):
                intertitre = ws.cell(row=ligne, column=1)
                intertitre.value = data["_intertitre"]
                intertitre.font = Font(name="Calibri", size=12, bold=True,
                                       color=SYNOPTIA_COLORS["header_bg"])
                poses.append(_Pose(ws.title, ligne, "vide", numero, markdown))
                ligne += 1

            # En-tête
            headers = data.get("headers", [])
            styles_entete = data.get("_styles_entete") or []
            for col_idx, header in enumerate(headers, start=1):
                cell = ws.cell(row=ligne, column=col_idx)
                self._poser_valeur(cell, header)
                style = styles_entete[col_idx - 1] if col_idx - 1 < len(styles_entete) else {}
                if style.get("format"):
                    cell.number_format = style["format"]
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align
                cell.border = thin_border
            ws.row_dimensions[ligne].height = 25
            poses.append(_Pose(ws.title, ligne, "entete", numero, markdown))
            ligne += 1

            # Données
            styles_lignes = data.get("_styles") or []
            for indice, row in enumerate(data.get("rows", [])):
                if row is _LIGNE_VIDE:
                    poses.append(_Pose(ws.title, ligne, "vide", numero, markdown))
                    ligne += 1
                    continue
                styles = styles_lignes[indice] if indice < len(styles_lignes) else []
                for col_idx, value in enumerate(row, start=1):
                    cell = ws.cell(row=ligne, column=col_idx)
                    formule = self._poser_valeur(cell, value)
                    style = styles[col_idx - 1] if col_idx - 1 < len(styles) else {}
                    gras = bool(style.get("gras"))
                    if style.get("format"):
                        cell.number_format = style["format"]
                    if formule:
                        cell.font = formula_font_bold if gras else formula_font
                        cell.alignment = right_align
                    else:
                        cell.font = data_font_bold if gras else data_font
                        # Alignement selon le type
                        cell.alignment = (
                            right_align
                            if isinstance(value, (int, float, datetime.datetime))
                            else left_align
                        )
                    cell.border = thin_border

                # Alternance de couleurs
                if ligne % 2 == 0:
                    for col_idx in range(1, len(headers) + 1):
                        ws.cell(row=ligne, column=col_idx).fill = alt_fill
                poses.append(_Pose(ws.title, ligne, "donnee", numero, markdown))
                ligne += 1

            # Formules données par adresse (charge JSON) : posées telles quelles.
            for cell_ref, formula in (data.get("formulas") or {}).items():
                try:
                    cell = ws[cell_ref]
                    self._poser_valeur(cell, formula)
                    cell.font = formula_font
                    cell.alignment = right_align
                except Exception as e:
                    logger.warning(f"Could not add formula to {cell_ref}: {e}")

        # Footer Synoptia, deux lignes sous le dernier tableau
        footer_row = ligne + 2
        ws.cell(row=footer_row, column=1).value = "Rédigé avec l’IA de THÉRÈSE"
        ws.cell(row=footer_row, column=1).font = Font(name="Calibri", size=8, italic=True,
                                                      color="999999")
        return poses

    @staticmethod
    def _poser_valeur(cell: Any, value: Any) -> bool:
        """Écrit une valeur ; True si c'est une formule active.

        Une formule dangereuse (lien DDE, autre classeur, appel réseau)
        reste un texte lisible, jamais une formule.
        """
        if isinstance(value, str) and value.startswith("=") and len(value) > 1:
            formule = traduire_formule(value)
            if formule_dangereuse(formule):
                cell.value = value
                cell.data_type = "s"
                return False
            cell.value = formule
            return True
        cell.value = value
        return False

    def _recaler_formules(self, wb: Any, poses: list["_Pose"]) -> None:
        """Choisit le décalage des formules Markdown selon les données visées.

        Le modèle compte d'ordinaire la ligne d'en-tête du Markdown comme
        ligne 1 (Karim, Hélène, Syn le 06/12) ; la feuille la pose en
        ligne 3. Certains comptent déjà le titre (contrat de BUG-130). On
        garde le décalage dont les références tombent sur des données (et
        sur la ligne de la formule quand elle lit sa propre ligne) ; à
        égalité, +2.
        """
        lignes_markdown = {(p.feuille, p.ligne) for p in poses if p.markdown}
        formules = [
            (ws, cell)
            for ws in wb.worksheets
            for row in ws.iter_rows()
            for cell in row
            if cell.data_type == "f" and (ws.title, cell.row) in lignes_markdown
        ]
        if not formules:
            return
        donnees = _cellules_de_donnees(wb, poses)
        # 0.94 : un modèle qui compte le titre comme ligne 1 met l'en-tête en ligne 2 (Mistral le fait). Sans le
        # décalage de +1, chaque ligne calculait celle du dessous. À égalité, +2 puis 0 restent les premiers choix.
        decalages: tuple[int, ...] = (2, 0, 1)
        if _echeances_et_total_une_ligne_trop_bas(formules):
            decalages = (2, 0, -1)
        # Entre deux tableaux d'une même feuille, il compte la ligne vide, ne la compte pas, ou compte aussi le titre.
        passages: list[tuple[int, int | None]] = [(decalage, None) for decalage in decalages]
        if any(p.table for p in poses if p.markdown and p.genre == "entete"):
            passages += [(decalage, ecart) for ecart in (0, 1, 2, 3) for decalage in decalages]
        scores: dict[tuple[int, int | None], float] = {}
        for passage in passages:
            lignes = _lignes_du_modele(poses, *passage)
            score = 0.0
            for ws, cell in formules:
                decalee = _renumeroter(cell.value, ws.title, lignes) if lignes else decaler_lignes(cell.value, passage[0])
                score += _score_des_references(decalee, ws.title, cell.row, cell.column, donnees, wb.sheetnames)
            scores[passage] = round(score, 6)
        choisi = max(scores, key=scores.__getitem__)
        logger.info("[xlsx-pro] repli : formules recalées de %s ligne(s) (%s)", choisi, scores)
        lignes = _lignes_du_modele(poses, *choisi)
        for ws, cell in formules:
            if lignes:
                cell.value = _renumeroter(cell.value, ws.title, lignes)
            elif choisi[0]:
                cell.value = decaler_lignes(cell.value, choisi[0])

    def _nommer_l_onglet_des_donnees(self, wb: Any, poses: list["_Pose"]) -> None:
        """Une plage sans nom d'onglet qui vise le tableau d'un autre onglet
        reçoit le nom de cet onglet, quand c'est certain.

        Camille, cinquième vague (Synthetic) : sur l'onglet « Total par
        collaborateur », `=SUMIF($B$2:$B$7,"Camille Roux",$D$2:$D$7)`, recalé
        en `$B$4:$B$9`, se lisait lui-même (référence circulaire, refus deux
        fois de suite). La section garde son onglet (ses plages ne dépassent
        pas ce qu'elle occupe, `_sections_du_meme_onglet` ne la déplace pas),
        mais ses formules visent l'onglet des données. Conditions, toutes
        requises :
        - formule posée depuis le Markdown, plage de plusieurs cellules
          sans nom d'onglet ;
        - lue sur son propre onglet, une de ses plages est vide ou contient
          la formule (ou contient une formule déjà retenue sans être un
          tableau exact de cet onglet : le total des totaux) ;
        - toutes ses plages sans nom retombent exactement sur les lignes de
          données d'un tableau d'un autre onglet (en-tête au-dessus, rien ou
          une ligne de total dessous) ;
        - un seul onglet candidat pour toutes les formules retenues de
          l'onglet.
        Le récapitulatif de facturation de Karim suit le même principe pour
        les références directes à un total HT, TVA ou TTC. Le contrôle
        signale les références encore ambiguës.
        """
        lignes_markdown = {(p.feuille, p.ligne) for p in poses if p.markdown}
        par_feuille: dict[str, list[Any]] = {}
        for manquant in onglets_manquants(wb) + totaux_sans_onglet(wb):
            par_feuille.setdefault(manquant.feuille, []).append(manquant)
        for feuille, liste in par_feuille.items():
            ws = wb[feuille]
            candidats = {tuple(m.candidats) for m in liste}
            if len(candidats) != 1:
                continue
            (seul,) = candidats
            if len(seul) != 1:
                continue
            cellules = [ws[m.cellule] for m in liste]
            if not all((feuille, c.row) in lignes_markdown for c in cellules):
                continue
            for cellule in cellules:
                if (feuille, cellule.row - 1) in lignes_markdown:
                    _relier_la_fin_du_planning(cellule, wb[seul[0]])
                cellule.value = nommer_l_onglet(cellule.value, seul[0])
            logger.info(
                "[xlsx-pro] repli : %d formule(s) de l'onglet « %s » lisent l'onglet « %s »",
                len(cellules), feuille, seul[0],
            )

    def _formules_pour_les_totaux(self, wb: Any, poses: list["_Pose"]) -> None:
        """Un total chiffré égal à la somme de sa colonne devient =SUM(...).

        Les testeurs recevaient des totaux figés que le tableur ne
        recalcule pas. On ne remplace que la ligne « Total » d'un tableau
        dont le chiffre est exactement la somme des lignes au-dessus : un
        total différent reste le chiffre du modèle.
        """
        par_table: dict[tuple[str, int], list[_Pose]] = {}
        for pose in poses:
            if pose.genre == "donnee" and pose.markdown:
                par_table.setdefault((pose.feuille, pose.table), []).append(pose)
        for (feuille, _table), lignes in par_table.items():
            ws = wb[feuille]
            for position, pose in enumerate(lignes):
                libelle = ws.cell(row=pose.ligne, column=1).value
                if not isinstance(libelle, str) or not re.match(
                    r"^(sous[- ]?)?total\b", libelle.strip(), re.IGNORECASE
                ):
                    continue
                au_dessus = [p.ligne for p in lignes[:position]]
                if len(au_dessus) < 2:
                    continue
                for colonne in range(2, ws.max_column + 1):
                    cell = ws.cell(row=pose.ligne, column=colonne)
                    total = cell.value
                    if not isinstance(total, (int, float)) or isinstance(total, bool):
                        continue
                    valeurs = [ws.cell(row=r, column=colonne).value for r in au_dessus]
                    if any(isinstance(v, str) and v.startswith("=") for v in valeurs):
                        continue
                    nombres = [
                        v for v in valeurs
                        if isinstance(v, (int, float)) and not isinstance(v, bool)
                    ]
                    if len(nombres) < 2 or abs(sum(nombres) - total) > 0.005:
                        continue
                    lettre = get_column_letter(colonne)
                    cell.value = f"=SUM({lettre}{au_dessus[0]}:{lettre}{au_dessus[-1]})"
                    cell.alignment = Alignment(horizontal='right', vertical='center')

    def _somme_de_bloc_decalee(self, wb: Any, poses: list["_Pose"]) -> None:
        """Le total d'un bloc décalé d'une ligne en entier se recale sur le bloc.

        Camille, 08/12 (Synthetic) : sous « ## Total par collaborateur », le
        modèle a compté une seule ligne entre ses deux tableaux quand la
        feuille en pose deux (ligne vide et intertitre) ; « TOTAL » valait
        `=SUM(B13:B16)` sur un bloc en 14-17 : l'en-tête au lieu de Karim,
        229,50 au lieu de 327,50. Corrigé seulement si c'est certain :
        ligne de total d'un tableau du repli, collée sous au moins deux
        lignes de données du même tableau ; au moins deux colonnes y portent
        un `=SUM(Xa:Xb)` d'une seule colonne, la leur, sans `$` ni onglet,
        toutes décalées du même pas (une ligne vers le haut ou vers le bas)
        par rapport au bloc et de même longueur que lui ; aucune autre
        colonne de la ligne ne lit le bloc juste ; vers le haut, la ligne
        prise en trop ne porte aucun nombre. Sinon la formule reste, et le
        contrôle du classeur la refuse avec une phrase.
        """
        for feuille, _entete, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            for ligne in lignes:
                if not _ligne_de_total(ws, ligne):
                    continue
                bloc: list[int] = []
                precedente = ligne - 1
                while precedente in lignes and not _ligne_de_total(ws, precedente):
                    bloc.insert(0, precedente)
                    precedente -= 1
                if len(bloc) < 2:
                    continue
                debut, fin = bloc[0], bloc[-1]
                pas: dict[int, int] = {}
                for colonne in range(1, ws.max_column + 1):
                    cell = ws.cell(row=ligne, column=colonne)
                    valeur = cell.value
                    if cell.data_type != "f" or not isinstance(valeur, str):
                        continue
                    trouve = _SOMME_UNE_COLONNE.match(valeur.replace(" ", ""))
                    if not trouve:
                        continue
                    lettre_1, l1, lettre_2, l2 = trouve.groups()
                    if not lettre_1.upper() == lettre_2.upper() == get_column_letter(colonne):
                        continue
                    haut, bas = int(l1) - debut, int(l2) - fin
                    pas[colonne] = haut if haut == bas else 99
                decalages = set(pas.values())
                if len(pas) < 2 or len(decalages) != 1:
                    continue
                decalage = decalages.pop()
                if decalage not in (-1, 1):
                    continue
                if decalage == -1 and any(
                    _est_nombre(ws.cell(row=debut - 1, column=colonne).value) for colonne in pas
                ):
                    continue
                if any(
                    not any(
                        ws.cell(row=r, column=colonne).value not in (None, "")
                        for r in bloc
                    )
                    for colonne in pas
                ):
                    continue
                for colonne in pas:
                    cell = ws.cell(row=ligne, column=colonne)
                    lettre = get_column_letter(colonne)
                    corrigee = f"=SUM({lettre}{debut}:{lettre}{fin})"
                    logger.info(
                        "[xlsx-pro] repli : %s!%s%d %s ne couvrait pas son bloc, corrigée en %s",
                        feuille, lettre, ligne, cell.value, corrigee,
                    )
                    cell.value = corrigee

    def _formules_par_ligne(self, wb: Any, poses: list["_Pose"]) -> None:
        """Une colonne calculée à la main redevient une formule.

        Campagne du 07/12 : Mistral écrit le TTC, les honoraires et les
        jours écoulés en chiffres (Camille, Nadia). Une colonne devient
        formule seulement si la même relation avec des colonnes à sa
        gauche tient sur chaque ligne de données du tableau (au centime,
        au jour près pour les jours écoulés) : somme, différence, produit,
        produit en pourcentage, taux de TVA, jours depuis une date, date
        plus un délai fixe. Sinon le chiffre du modèle reste.
        """
        aujourdhui = datetime.datetime.combine(datetime.date.today(), datetime.time())
        for feuille, entete, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            _recaler_formules_de_facturation(ws, entete, lignes)
            lignes = [ligne for ligne in lignes if not _ligne_de_total(ws, ligne)]
            if len(lignes) < 2:
                continue
            # Relations lues sur les chiffres du modèle, avant toute écriture :
            # le TTC se retrouve depuis une TVA qui devient elle-même formule.
            valeurs = {
                colonne: [ws.cell(row=ligne, column=colonne).value for ligne in lignes]
                for colonne in range(1, ws.max_column + 1)
            }
            modeles = {
                cible: _relation_de_colonne(valeurs, cible, aujourdhui)
                for cible in range(2, ws.max_column + 1)
            }
            # Camille, sixième vague : TVA à 20 % et 10 % selon les lignes,
            # écrite en chiffres ; une ligne à la fois, quand c'est certain.
            par_ligne = {
                cible: _tva_par_ligne(ws, entete, lignes, valeurs, cible)
                for cible, modele in modeles.items() if modele is None
            }
            for cible, modele in modeles.items():
                formules = (
                    [modele.format(l=ligne) for ligne in lignes] if modele is not None
                    else par_ligne.get(cible)
                )
                if formules is None:
                    continue
                for ligne, formule in zip(lignes, formules, strict=True):
                    cell = ws.cell(row=ligne, column=cible)
                    cell.value = formule
                    cell.alignment = Alignment(horizontal='right', vertical='center')

    def _formule_isolee_qui_lit_une_autre_ligne(self, wb: Any, poses: list["_Pose"]) -> None:
        """La seule formule d'une colonne qui lit une autre ligne lit la sienne.

        Essai du 08/12 (Mistral, notes de frais) : TVA du taxi `=D2*0.1` sur
        la ligne 3, quand les cinq autres lignes lisent leur propre montant ;
        12,00 € de TVA pour 45,00 € HT, annoncé « créé ». Excel appelle cela
        une formule incohérente. Corrigé seulement si c'est certain : au moins
        trois autres formules de la colonne, toutes sur leur seule ligne, et
        une seule référence de la formule isolée qui vise une autre ligne de
        données du même tableau, dans une autre colonne, sans `$` ni nom d'onglet.
        """
        for feuille, _entete, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            donnees = [ligne for ligne in lignes if not _ligne_de_total(ws, ligne)]
            for colonne in range(1, ws.max_column + 1):
                formules = {
                    ligne: str(ws.cell(row=ligne, column=colonne).value)
                    for ligne in donnees
                    if ws.cell(row=ligne, column=colonne).data_type == "f"
                }
                ailleurs = {
                    # Masquer les chaînes sans déplacer les références à corriger.
                    ligne: [m for m in _CELLULE_SIMPLE.finditer(_masquer_textes_excel(f))
                            if int(m.group(2)) != ligne]
                    for ligne, f in formules.items()
                }
                isolees = [ligne for ligne, refs in ailleurs.items() if refs]
                if len(isolees) != 1 or len(formules) < 4:
                    continue
                ligne = isolees[0]
                if len(ailleurs[ligne]) != 1 or "!" in formules[ligne]:
                    continue
                visee = ailleurs[ligne][0]
                if int(visee.group(2)) not in donnees or visee.group(1).upper() == get_column_letter(colonne):
                    continue
                corrigee = (
                    formules[ligne][: visee.start(2)] + str(ligne) + formules[ligne][visee.end(2):]
                )
                logger.info(
                    "[xlsx-pro] repli : %s!%s%d %s lisait une autre ligne, corrigée en %s",
                    feuille, get_column_letter(colonne), ligne, formules[ligne], corrigee,
                )
                ws.cell(row=ligne, column=colonne).value = corrigee

    def _recaler_les_parts_du_total(self, wb: Any, poses: list["_Pose"]) -> None:
        """Une colonne « % du total » peut lire le dernier poste au lieu du total.

        Une somme exacte du bloc est requise. Si le modèle n’a calculé
        que les 100 % du total, son rapport doit viser cette même somme.
        Sinon, ne corriger que le diviseur erroné commun à tous les postes.
        """
        for feuille, entete, lignes in _tableaux_du_repli(poses):
            if entete is None or len(lignes) < 3 or lignes != list(range(lignes[0], lignes[-1] + 1)):
                continue
            ws = wb[feuille]
            *postes, total = lignes
            if not _ligne_de_total(ws, total) or any(_ligne_de_total(ws, r) for r in postes):
                continue
            for colonne in range(2, ws.max_column + 1):
                libelle = str(ws.cell(row=entete, column=colonne).value).strip().casefold()
                if libelle not in ("% du total", "part du total (%)", "pourcentage du total"):
                    continue
                cellules = [ws.cell(row=r, column=colonne) for r in postes]
                if all(c.value in (None, "") for c in cellules):
                    _completer_parts_absentes(ws, colonne, postes, total)
                    continue
                formules = [str(c.value).replace(" ", "") for c in cellules]
                premiere = _PART_DU_TOTAL.fullmatch(formules[0])
                if premiere is None:
                    continue
                lettre = premiere["colonne"].upper()
                source = column_index_from_string(lettre)
                if source == colonne or source > ws.max_column:
                    continue
                somme = str(ws.cell(row=total, column=source).value).replace(" ", "").replace("$", "").upper()
                if somme != f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})":
                    continue
                if not all(
                    (part := _PART_DU_TOTAL.fullmatch(formule)) is not None
                    and part["colonne"].upper() == lettre and int(part["ligne"]) == ligne
                    and int(part["diviseur"]) == postes[-1]
                    for ligne, formule in zip(postes, formules, strict=True)
                ):
                    continue
                for cellule, formule in zip(cellules, formules, strict=True):
                    cellule.value = _PART_DU_TOTAL.sub(rf"\g<rapport>{total}\g<centiemes>", formule)

    def _recaler_les_parts_sous_le_total(self, wb: Any, poses: list["_Pose"]) -> None:
        """Relie les lignes « % du poste » au total quand leur diviseur commun est vide."""
        for feuille, _, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            totaux = [indice for indice, ligne in enumerate(lignes) if _ligne_de_total(ws, ligne)]
            if len(totaux) != 1:
                continue
            indice = totaux[0]
            postes, total, parts = lignes[:indice], lignes[indice], lignes[indice + 1:]
            if len(postes) < 2 or len(parts) != len(postes) or postes != list(range(postes[0], total)):
                continue
            if any(
                not (libelle := str(ws.cell(row=poste, column=1).value or "").strip())
                or str(ws.cell(row=part, column=1).value).strip().casefold() != f"% {libelle.casefold()}"
                for poste, part in zip(postes, parts, strict=True)
            ):
                continue
            for cellule_total in ws[total][1:]:
                lettre = cellule_total.column_letter
                somme = str(cellule_total.value).replace(" ", "").replace("$", "").upper()
                if somme != f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})":
                    continue
                cellules = [ws.cell(row=part, column=cellule_total.column) for part in parts]
                rapports = [
                    _PART_SUR_UNE_LIGNE.fullmatch(str(cellule.value).replace(" ", "").upper())
                    for cellule in cellules
                ]
                if any(
                    rapport is None or rapport["numerateur"].replace("$", "") != f"{lettre}{poste}"
                    for rapport, poste in zip(rapports, postes, strict=True)
                ):
                    continue
                diviseurs = {rapport["diviseur"] for rapport in rapports if rapport is not None}
                if len(diviseurs) != 1:
                    continue
                diviseur = next(iter(diviseurs))
                colonne_diviseur, ligne_diviseur = coordinate_from_string(diviseur)
                if ligne_diviseur != total:
                    continue
                if (
                    column_index_from_string(colonne_diviseur) <= ws.max_column
                    and ws[diviseur.replace("$", "")].value not in (None, "")
                ):
                    continue
                for cellule, rapport in zip(cellules, rapports, strict=True):
                    assert rapport is not None
                    cellule.value = f"={rapport['numerateur']}/{cellule_total.coordinate}"
                format_ = _format_pourcentage(cellules)
                for cellule in cellules:
                    cellule.number_format = format_

    def _formats_des_montants_et_des_dates(
        self, wb: Any, poses: list["_Pose"], *, echeance_30_jours: bool, dates_facturation: Any,
    ) -> None:
        """Montant au format monétaire, résultat de date affiché en date.

        Bruno : `=EDATE(D4,36)` restait au format Général et s'affichait
        45363. Camille : « Montant HT (€) » en nombres sans format. Une
        colonne dont l'en-tête annonce des euros prend le format monétaire ;
        une formule sans format prend celui que son calcul donne (date pour
        EDATE ou date + délai, entier pour un écart de dates, monétaire pour
        une somme ou un produit de montants).
        """
        for feuille, entete, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            if entete is None:
                continue
            for colonne in range(1, ws.max_column + 1):
                if not _entete_monetaire(ws.cell(row=entete, column=colonne).value):
                    continue
                for ligne in lignes:
                    cell = ws.cell(row=ligne, column=colonne)
                    if cell.number_format not in _FORMATS_NEUTRES:
                        continue
                    if cell.data_type == "f" or _est_nombre(cell.value):
                        cell.number_format = FORMAT_EUROS_CENTIMES
        self._colonnes_de_dates_calculees(
            wb, poses, echeance_30_jours=echeance_30_jours, dates_facturation=dates_facturation,
        )
        lignes_du_repli = {(p.feuille, p.ligne) for p in poses}
        # Une formule peut lire une autre formule (=D4+30 sur =B4+C4) : on
        # repasse tant qu'un format se découvre.
        for _passe in range(5):
            change = False
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for cell in row:
                        if (
                            cell.data_type == "f"
                            and cell.number_format == "General"
                            and (ws.title, cell.row) in lignes_du_repli
                        ):
                            format_ = _format_du_resultat(wb, ws.title, str(cell.value))
                            if format_:
                                cell.number_format = format_
                                change = True
            if not change:
                break

    def _colonnes_de_dates_calculees(
        self, wb: Any, poses: list["_Pose"], *, echeance_30_jours: bool, dates_facturation: Any,
    ) -> None:
        """Une colonne de dates calculées garde le format date, même vide.

        Bruno, 08/12 (Synthetic) : modèle d'inventaire sans lignes remplies,
        « Fin de garantie (3 ans) » en `=IF($E4="","",EDATE($E4,36))` au
        format Standard ; une fois les dates d'achat saisies, la colonne
        affichait 46096, 46397… Le calcul ne se reconnaissait pas (la date
        est dans un IF, la cellule lue est vide). Une colonne dont l'en-tête
        dit une date ou une échéance, et dont chaque formule de données est
        un calcul de date (EDATE, EOMONTH, WORKDAY, DATE, ou une colonne de
        dates plus un délai), éventuellement dans un `IF(…,"",…)` qui rend
        vide, prend le format date sur ces formules.

        Un délai de 30 jours demandé dans le chat s'applique à une échéance
        non qualifiée calculée à partir de la date de facture de la ligne.
        Si la formule lit un libellé ou un montant et que la ligne donne une
        seule date de facturation identifiable, l'échéance utilise cette date.
        """
        for feuille, entete, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            if entete is None:
                continue
            titres = {
                cellule.column: _libelle_de_facturation(cellule.value)
                for cellule in ws[entete]
            }
            colonnes_de_dates = {colonne for colonne, titre in titres.items() if _entete_de_date(titre)}
            dates_facture = _colonnes_date_de_facturation(titres)
            for colonne in colonnes_de_dates:
                cellules = [
                    ws.cell(row=ligne, column=colonne)
                    for ligne in lignes
                    if not _ligne_de_total(ws, ligne)
                ]
                libelle = titres[colonne]
                if libelle == "fin de garantie":
                    _retablir_duree_de_garantie(ws, titres, cellules)
                if expiration := re.fullmatch(r"expiration du mandat \(([1-9]\d*) mois après signature\)", libelle):
                    _lier_expirations_aux_signatures(ws, titres, cellules, expiration[1])
                delai_dans_entete = bool(_ECHEANCE_30_JOURS.fullmatch(libelle))
                delai_dans_demande = echeance_30_jours and libelle.replace("’", "'") in {
                    "échéance", "échéance de paiement", "date d'échéance",
                }
                if delai_dans_entete or delai_dans_demande:
                    for cellule in cellules:
                        _recaler_echeance_a_30_jours(
                            cellule, titres, dates_facture, delai_dans_entete, dates_facturation,
                            delai_demande=echeance_30_jours,
                        )
                formules = [c for c in cellules if c.data_type == "f"]
                if not formules or any(
                    not _calcul_de_date(ws, str(c.value), colonnes_de_dates) for c in formules
                ):
                    continue
                for cell in formules:
                    if cell.number_format in _FORMATS_NEUTRES:
                        cell.number_format = _FORMAT_DATE

    def _formats_des_taux(self, wb: Any, poses: list["_Pose"]) -> None:
        """Un taux écrit en fraction s'affiche en pourcentage.

        Nadia (Synthetic, 08/12) : « Taux honoraires » à 0,05 au format
        Général ; Karim (les deux fournisseurs) : « Part (%) » `=B4/$B$8`
        affichée 0,2245. Une colonne dont l'en-tête dit un taux (« % »,
        taux, part, commission, remise, marge), sans « € », prend le format
        pourcentage quand chacune de ses données est une fraction entre 0
        et 1 ou une division ; sa ligne Total aussi. Une cellule seule suit
        la même règle quand le libellé à sa gauche dit un taux (« Taux de
        TVA | 0.2 »). Rien d'autre n'est deviné : « TVA 20 % » qui porte
        des montants (`=C4*0.2`) reste en euros.
        """
        for feuille, entete, lignes in _tableaux_du_repli(poses):
            ws = wb[feuille]
            if entete is not None:
                for colonne in range(1, ws.max_column + 1):
                    if not _libelle_de_taux(ws.cell(row=entete, column=colonne).value):
                        continue
                    donnees = [
                        ws.cell(row=ligne, column=colonne)
                        for ligne in lignes
                        if not _ligne_de_total(ws, ligne)
                    ]
                    donnees = [c for c in donnees if c.value not in (None, "")]
                    if donnees and _taux_deja_en_centiemes(
                        ws.cell(row=entete, column=colonne).value, donnees
                    ):
                        # Nadia, Karim (cinquième vague) : « 5 » sous « Taux
                        # (%) », `=B4/$B$8*100` sous « Part (%) ». Les calculs
                        # divisent déjà par 100 (`=G4*H4/100`) : un format
                        # pourcentage afficherait 500 %. 0.90.2 (Ludo, 08/12) :
                        # le taux devient une vraie fraction et ses lecteurs
                        # perdent leur `/100`, pour qu'une saisie « 6 % »
                        # reste juste. Si une lecture n'est pas comprise, le
                        # nombre reste en centièmes, affiché sans signe « % ».
                        totaux = [
                            ws.cell(row=ligne, column=colonne)
                            for ligne in lignes
                            if _ligne_de_total(ws, ligne)
                        ]
                        totaux = [
                            c for c in totaux
                            if c.number_format in _FORMATS_NEUTRES
                            and (c.data_type == "f" or _est_nombre(c.value))
                        ]
                        if self._taux_en_fraction(wb, feuille, donnees + totaux):
                            continue
                        format_ = _format_centiemes(donnees)
                        for ligne in lignes:
                            cell = ws.cell(row=ligne, column=colonne)
                            if cell.number_format in _FORMATS_NEUTRES and (
                                cell in donnees
                                or (_ligne_de_total(ws, ligne) and cell.data_type == "f")
                            ):
                                cell.number_format = format_
                        continue
                    if not donnees or not all(_fraction_ou_division(c) for c in donnees):
                        continue
                    if not all(c.number_format in _FORMATS_NEUTRES for c in donnees):
                        continue
                    format_ = _format_pourcentage(donnees)
                    for ligne in lignes:
                        cell = ws.cell(row=ligne, column=colonne)
                        if cell.number_format in _FORMATS_NEUTRES and (
                            cell in donnees
                            or (_ligne_de_total(ws, ligne) and cell.data_type == "f")
                        ):
                            cell.number_format = format_
            for ligne in lignes:
                for colonne in range(2, ws.max_column + 1):
                    cell = ws.cell(row=ligne, column=colonne)
                    if (
                        cell.number_format in _FORMATS_NEUTRES
                        and _est_nombre(cell.value)
                        and 0 < cell.value < 1
                        and _libelle_de_taux(ws.cell(row=ligne, column=colonne - 1).value)
                    ):
                        cell.number_format = _format_pourcentage([cell])

    @staticmethod
    def _taux_en_fraction(wb: Any, feuille: str, cellules: list[Any]) -> bool:
        """5 sous « Taux (%) » devient 0,05 au format pourcentage.

        Les formules qui lisent ces taux perdent leur `/100`. La garde :
        chaque formule du classeur est calculée avant et après ; tout
        résultat qui bouge (hors les taux eux-mêmes, divisés par 100)
        annule la conversion. Rend False quand rien n'a changé.
        """
        cibles = [(feuille, c.row, c.column) for c in cellules]
        nouvelles = fractions_des_taux(wb, cibles)
        if not nouvelles:
            return False
        try:
            avant = valeurs_des_formules(wb)
        except Exception:  # noqa: BLE001 - sans preuve, on ne convertit pas
            return False
        anciennes = {
            cle: (wb[cle[0]].cell(row=cle[1], column=cle[2]).value,
                  wb[cle[0]].cell(row=cle[1], column=cle[2]).number_format)
            for cle in set(nouvelles) | set(cibles)
        }
        for (nom, ligne, colonne), valeur in nouvelles.items():
            wb[nom].cell(row=ligne, column=colonne).value = valeur
        try:
            apres = valeurs_des_formules(wb)
        except Exception:  # noqa: BLE001
            apres = None
        ensemble = set(cibles)

        def pareil(cle: tuple[str, int, int]) -> bool:
            a, b = avant.get(cle), apres.get(cle) if apres is not None else None
            if _est_nombre(a) and cle in ensemble:
                a = a / 100
            if _est_nombre(a) and _est_nombre(b):
                return bool(abs(a - b) <= 1e-9 * max(1.0, abs(a)))
            return bool(a == b) and not (a is None and cle in nouvelles)

        if apres is None or set(avant) != set(apres) or not all(pareil(c) for c in avant):
            logger.info("Taux en centièmes gardés tels quels (%s) : recalcul différent", feuille)
            for (nom, ligne, colonne), (valeur, format_) in anciennes.items():
                cell = wb[nom].cell(row=ligne, column=colonne)
                cell.value = valeur
                cell.number_format = format_
            return False
        decimales = 1 if any(c.data_type == "f" for c in cellules) else 0
        for cell in cellules:
            if _est_nombre(cell.value):
                centiemes = round(cell.value * 100, 6)
                if centiemes != round(centiemes):
                    decimales = max(decimales, 1 if round(centiemes, 1) == centiemes else 2)
        for cell in cellules:
            cell.number_format = format_du_taux(
                cell.value if cell.data_type != "f" else None, decimales
            )
        return True

    def controler_livrable(self, chemin: Path, *, du_code: bool) -> list[str]:
        """Répare (chemin code) puis vérifie le classeur avant l'annonce."""
        erreurs: list[str] = []
        if du_code:
            erreurs.extend(reparer_classeur(chemin))
        erreurs.extend(verifier_classeur(chemin))
        if du_code and not erreurs:
            logo_excel(chemin)
        return erreurs

    def _auto_fit_columns(self, ws) -> None:
        """Ajuste automatiquement la largeur des colonnes."""
        for col_idx, column_cells in enumerate(ws.columns, start=1):
            max_length = 0
            column_letter = get_column_letter(col_idx)

            for cell in column_cells:
                try:
                    if cell.value:
                        cell_length = len(str(cell.value))
                        max_length = max(max_length, cell_length)
                except Exception as e:  # noqa: BLE001
                    logger.debug("Erreur calcul largeur cellule: %s", e)

            # Limiter entre 10 et 50 caractères
            adjusted_width = min(max(max_length + 2, 10), 50)
            ws.column_dimensions[column_letter].width = adjusted_width


# Attribut posé sur le classeur construit : les graphiques non posés et leur raison.
_CONSTATS_GRAPHIQUES = "_therese_constats_graphiques"


def constats_graphiques_du_classeur(wb: Any) -> list[str]:
    constats = getattr(wb, _CONSTATS_GRAPHIQUES, None)
    return list(constats) if isinstance(constats, list) else []


@dataclass
class _Pose:
    """Une ligne posée par le repli : feuille, numéro, genre, tableau."""

    feuille: str
    ligne: int
    genre: str  # "entete", "donnee" ou "vide" (ligne `| | |` gardée)
    table: int
    markdown: bool


# Ligne de tableau sans aucun contenu : posée vide, jamais lue comme donnée.
_LIGNE_VIDE: list[Any] = []


# Quatre premières lettres du mois, abréviations courantes comprises.
_MOIS = {
    "janv": 1, "janu": 1, "févr": 2, "fevr": 2, "fév": 2, "mars": 3, "avri": 4, "avr": 4,
    "mai": 5, "juin": 6, "juil": 7, "août": 8, "aout": 8, "sept": 9, "sep": 9,
    "octo": 10, "oct": 10, "nove": 11, "nov": 11, "déce": 12, "dece": 12, "déc": 12,
    "dec": 12,
}


def _date_a_la_francaise(texte: str) -> datetime.datetime | None:
    """« 07/10/2026 » -> 7 octobre 2026 (relance 0.91 : restait un texte,
    impossible à trier ni à soustraire). « 2026-11-05 », la forme que
    Mistral écrit (Camille, 07/12), aussi. Date impossible ou sans année :
    texte, inchangé."""
    texte = texte.strip()
    trouve = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})", texte)
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", texte)
    en_lettres = re.fullmatch(r"(\d{1,2})(?:er)?\s+([^\W\d_]+)\.?\s+(\d{4})", texte)
    if trouve:
        jour, mois, annee = (int(g) for g in trouve.groups())
        if len(trouve.group(3)) == 2:
            annee += 2000
    elif iso:
        annee, mois, jour = (int(g) for g in iso.groups())
    elif en_lettres and en_lettres.group(2).lower()[:4] in _MOIS:
        jour, annee = int(en_lettres.group(1)), int(en_lettres.group(3))
        mois = _MOIS[en_lettres.group(2).lower()[:4]]
    else:
        return None
    try:
        return datetime.datetime(annee, mois, jour)
    except ValueError:
        return None


_ENTETES_DATE_FACTURE = {"date de facture", "date facturation", "date de facturation"}
_DATE_SANS_ANNEE = r"\d{1,2}(?:er)?\s+[^\W\d_]+\.?"
_LIGNE_FACTURATION = re.compile(
    rf"(?P<libelle>[^|\n]{{1,120}}?)\s+le\s+(?P<date>{_DATE_SANS_ANNEE}(?:\s+\d{{4}})?|"
    r"\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{1,2}-\d{1,2})\s+pour\s+(?P<ht>[\d\s.,]+)\s*€\s+HT",
    re.IGNORECASE,
)


def _libelle_de_facturation(texte: Any) -> str:
    return " ".join(texte.casefold().split()) if isinstance(texte, str) else ""


def faits_de_facturation_demandes(demande: str) -> tuple[dict[str, str], dict[str, int | float], str | None]:
    """Lit les dates, les montants HT des missions et le taux de TVA explicitement saisis."""
    if not re.search(r"\bfacturation\b", demande, re.IGNORECASE):
        return {}, {}, None
    dates: dict[str, str] = {}
    montants: dict[str, int | float] = {}
    libelles_vus: set[str] = set()
    precedente: datetime.datetime | None = None
    for morceau in re.split(r"[;\n]|[,.](?=\s+[^\d])", demande):
        fait = _LIGNE_FACTURATION.fullmatch(morceau.strip().removesuffix("."))
        if fait is None:
            precedente = None
            continue
        libelle = _libelle_de_facturation(fait["libelle"])
        texte_date = fait["date"]
        date = _date_a_la_francaise(texte_date)
        if date is None and precedente and re.fullmatch(_DATE_SANS_ANNEE, texte_date, re.IGNORECASE):
            completee = _date_a_la_francaise(f"{texte_date} {precedente.year}")
            if completee and completee.month == precedente.month:
                date = completee
        precedente = date
        if libelle in libelles_vus:
            dates.pop(libelle, None)
            montants.pop(libelle, None)
        else:
            if date:
                dates[libelle] = date.date().isoformat()
            texte_ht = fait["ht"].strip()
            montant = lire_nombre(texte_ht) if len(texte_ht) <= 32 else None
            if montant is not None:
                montants[libelle] = montant.valeur
        libelles_vus.add(libelle)
    taux_saisis = {
        Decimal(taux.replace(",", "."))
        for taux in re.findall(r"\bTVA\s+(\d{1,3}(?:[.,]\d{1,3})?)\s*%", demande, re.IGNORECASE)
    }
    taux = next(iter(taux_saisis)) if len(taux_saisis) == 1 else None
    return dates, montants, str(taux) if taux is not None and taux <= 100 else None


def _libelle_avec_date_de_facturation(texte: Any, dates: dict[str, str]) -> str:
    libelle = _libelle_de_facturation(texte)
    mission, _, suffixe = libelle.rpartition(" (")
    if mission in dates and suffixe.endswith(")"):
        date = _date_a_la_francaise(suffixe[:-1])
        if date and date.date().isoformat() == dates[mission]:
            return mission
    mission, _, mois = libelle.rpartition(" - ")
    if mission in dates and re.fullmatch(r"[^\W\d_]+ \d{4}", mois):
        date = _date_a_la_francaise(f"1 {mois}")
        if date and date.strftime("%Y-%m") == dates[mission][:7]:
            return mission
    return libelle


def _reconnaitre_missions_abregees(
    ws: Any, entete: int, lignes: list[int], dates: dict[str, str], montants: dict[str, int | float],
) -> dict[int, str]:
    """Dans la colonne Mission, A peut désigner Mission A si les dates confirment chaque libellé."""
    titres = {c.column: _libelle_de_facturation(c.value) for c in ws[entete]}
    missions = [c for c, titre in titres.items() if titre == "mission"]
    sources = _colonnes_date_de_facturation(titres)
    if len(missions) != 1 or len(sources) != 1 or dates.keys() != montants.keys():
        return {}
    noms = {}
    for ligne in lignes:
        if _ligne_de_total(ws, ligne):
            continue
        nom = _libelle_de_facturation(ws.cell(ligne, missions[0]).value)
        date = ws.cell(ligne, sources[0]).value
        if not nom or not _est_date(date):
            return {}
        mission = f"mission {nom}"
        if dates.get(mission) != date.isoformat()[:10]:
            return {}
        noms[ligne] = mission
    if len(noms) != len(dates) or set(noms.values()) != dates.keys():
        return {}
    return noms


def _reprendre_montants_ht_de_facturation(wb: Workbook, poses: list[_Pose], metadata: dict[str, Any]) -> None:
    """Rétablit les montants saisis dans les blocs de facturation mal référencés."""
    montants = metadata.get("_montants_ht_facturation")
    if not isinstance(montants, dict) or not montants:
        return
    dates = metadata.get("_dates_facturation")
    dates = dates if isinstance(dates, dict) else {}
    taux = metadata.get("_taux_tva_facturation")
    taux_saisi = Decimal(taux) if isinstance(taux, str) and re.fullmatch(r"\d{1,3}(?:\.\d{1,3})?", taux) else None
    delai_saisi = metadata.get("_echeance_30_jours") is True
    for feuille, entete, lignes in _tableaux_du_repli(poses):
        if entete is None:
            continue
        ws = wb[feuille]
        colonnes_libelle = [
            cellule.column for cellule in ws[entete]
            if _libelle_de_facturation(cellule.value) in ENTETES_LIBELLE_FACTURE
        ]
        colonnes_ht = [
            cellule.column for cellule in ws[entete]
            if (montant := libelle_montant_facture(cellule.value)) and montant[1].casefold() == "ht"
        ]
        missions = _reconnaitre_missions_abregees(ws, entete, lignes, dates, montants)
        if len(colonnes_ht) != 1 or (not missions and len(colonnes_libelle) != 1):
            if taux_saisi is not None and delai_saisi:
                _recaler_facturation_par_colonne(ws, entete, lignes, dates, montants, taux_saisi)
            continue
        if missions:
            libelles = [missions.get(ligne, "") for ligne in lignes]
        else:
            libelles = [
                _libelle_avec_date_de_facturation(ws.cell(ligne, colonnes_libelle[0]).value, dates)
                for ligne in lignes
            ]
        nombres = Counter(libelles)
        lignes_saisies = {
            ligne: (montants[libelle], dates.get(libelle))
            for ligne, libelle in zip(lignes, libelles, strict=True)
            if nombres[libelle] == 1 and _est_nombre(montants.get(libelle))
        }
        if metadata.get("_reglement_inconnu") is True:
            for colonne in ws[entete]:
                if _libelle_de_facturation(colonne.value) not in {"statut", "statut de paiement", "règlement"}:
                    continue
                for ligne in lignes_saisies:
                    statut = ws.cell(ligne, colonne.column)
                    if _libelle_de_facturation(statut.value) in {"payé", "payée", "réglé", "réglée"}:
                        statut.value = "Non renseigné"
        if taux_saisi is not None:
            _recaler_ttc_avec_prix_unitaire(ws, entete, colonnes_ht[0], lignes_saisies, taux_saisi)
            if delai_saisi:
                _recaler_bloc_de_facturation(ws, entete, lignes, lignes_saisies, taux_saisi)
                _recaler_facturation_sur_dates(ws, entete, lignes, lignes_saisies, taux_saisi)
        colonnes_date = _colonnes_date_de_facturation({
            c.column: _libelle_de_facturation(c.value) for c in ws[entete]
        })
        for ligne, (montant_saisi, jour) in lignes_saisies.items():
            cellule = ws.cell(ligne, colonnes_ht[0])
            if cellule.data_type != "f":
                continue
            reference = cellule.value[1:].strip().replace("$", "").upper()
            if reference == cellule.coordinate:
                cellule.value = montant_saisi
            elif len(colonnes_date) == 1 and jour:
                # Ne corriger que la copie directe de la date de cette mission,
                # quand le libellé et le jour confirment tous deux le HT saisi.
                source = ws.cell(ligne, colonnes_date[0])
                if (reference == source.coordinate and _est_date(source.value)
                        and source.value.isoformat()[:10] == jour):
                    cellule.value = montant_saisi


def _recaler_ttc_avec_prix_unitaire(
    ws: Any, entete: int, ht: int, lignes_saisies: dict[int, tuple[int | float, str | None]], taux: Decimal,
) -> None:
    """Remplace le prix unitaire utilisé comme taux par la TVA donnée dans la demande."""
    titres = {c.column: _libelle_de_facturation(c.value) for c in ws[entete]}
    quantites = [c for c, titre in titres.items() if titre == "quantité"]
    prix = [c for c, titre in titres.items() if titre in {"prix unitaire ht", "prix unitaire ht (€)"}]
    ttc = [
        c for c, titre in titres.items()
        if (montant := libelle_montant_facture(titre)) and montant[1].casefold() == "ttc"
    ]
    if len(quantites) != 1 or len(prix) != 1 or len(ttc) != 1:
        return
    for ligne, (montant_saisi, _) in lignes_saisies.items():
        quantite, unitaire = ws.cell(ligne, quantites[0]), ws.cell(ligne, prix[0])
        total_ht, total_ttc = ws.cell(ligne, ht), ws.cell(ligne, ttc[0])
        if not (_est_nombre(quantite.value) and _est_nombre(unitaire.value)):
            continue
        if Decimal(str(quantite.value)) * Decimal(str(unitaire.value)) != Decimal(str(montant_saisi)):
            continue
        refs_ht = (quantite.coordinate, unitaire.coordinate)
        if _formule_compacte(total_ht.value) not in {"=" + "*".join(refs_ht), "=" + "*".join(refs_ht[::-1])}:
            continue
        if _formule_compacte(total_ttc.value) == f"={total_ht.coordinate}*(1+{unitaire.coordinate})":
            total_ttc.value = f"={total_ht.coordinate}*(1+{taux}%)"


def _formule_compacte(valeur: Any) -> str:
    return re.sub(r"[\s$]", "", valeur).upper() if isinstance(valeur, str) else ""


def _recaler_rappels_sur_echeances(
    ws: Any, titres: dict[int, str], roles: tuple[list[int], ...], postes: list[int], total: int,
    lignes_saisies: dict[int, tuple[int | float, str | None]], taux: Decimal,
) -> None:
    """Répare ensemble les HT sur le libellé et les deux rappels TTC sur les dates."""
    (libelle,), (date,), (echeance,), (ht,), (tva,), (ttc, rappel) = roles
    if titres[rappel] != "total ttc" or titres[ttc] == "total ttc":
        return
    entete_tva = libelle_montant_facture(titres[tva])
    if not entete_tva or not entete_tva[2] or Decimal(entete_tva[2].replace(",", ".")) != taux:
        return

    def somme(colonne: int) -> str:
        lettre = get_column_letter(colonne)
        return f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"

    rappels = [ws.cell(ligne, rappel) for ligne in (postes[0], total)]
    if (
        any(_formule_compacte(cellule.value) != somme(echeance) for cellule in rappels)
        or any(ws.cell(ligne, rappel).value not in (None, "") for ligne in postes[1:])
        or ws.cell(total, echeance).value not in (None, "")
        or any(_formule_compacte(ws.cell(total, c).value) != somme(c) for c in (ht, tva, ttc))
    ):
        return
    for ligne in postes:
        montant, jour = lignes_saisies[ligne]
        origine = ws.cell(ligne, date).value
        montant_ht, montant_tva = ws.cell(ligne, ht), ws.cell(ligne, tva)
        produit = _PRODUIT_DE_TVA.fullmatch(_formule_compacte(montant_tva.value))
        if (
            not _est_date(origine) or origine.isoformat()[:10] != jour
            or (montant_ht.value != montant
                and _formule_compacte(montant_ht.value) != f"={ws.cell(ligne, libelle).coordinate}")
            or not produit or produit[1] != montant_ht.coordinate
            or Decimal(produit[2]).scaleb(-2 if produit[3] else 0) != taux.scaleb(-2)
            or _formule_compacte(ws.cell(ligne, ttc).value) != f"={montant_ht.coordinate}+{montant_tva.coordinate}"
        ):
            return
    for ligne in postes:
        ws.cell(ligne, ht).value = lignes_saisies[ligne][0]
    for cellule in rappels:
        cellule.value = f"={ws.cell(total, ttc).coordinate}"


def _recaler_facturation_sur_dates(
    ws: Any, entete: int, lignes: list[int], lignes_saisies: dict[int, tuple[int | float, str | None]], taux: Decimal,
) -> None:
    """Répare les formules qui prennent une date ou la ligne du total pour un montant."""
    if len(lignes) < 3 or lignes != list(range(entete + 1, lignes[-1] + 1)):
        return
    *postes, total = lignes
    if set(postes) != lignes_saisies.keys():
        return
    titres = {c.column: _libelle_de_facturation(c.value) for c in ws[entete]}
    roles = (
        [c for c, titre in titres.items() if titre in ENTETES_LIBELLE_FACTURE],
        _colonnes_date_de_facturation(titres),
        [c for c, titre in titres.items() if titre in {"échéance", "échéance de paiement"}],
        *([
            c for c, titre in titres.items()
            if _entete_monetaire(titre)
            and (montant := libelle_montant_facture(titre)) and montant[1].upper() == nature
        ] for nature in ("HT", "TVA", "TTC")),
    )
    if any(len(colonnes) != 1 for colonnes in roles[:-1]):
        return
    if len(roles[-1]) == 2:
        _recaler_rappels_sur_echeances(ws, titres, roles, postes, total, lignes_saisies, taux)
        return
    if len(roles[-1]) != 1:
        return
    (libelle,), (date,), (echeance,), (ht,), (tva,), (ttc,) = roles
    if not _ligne_de_total(ws, total) and _libelle_de_facturation(ws.cell(total, libelle).value) not in {
        "total", "total ttc",
    }:
        return

    def somme(colonne: int) -> str:
        lettre = get_column_letter(colonne)
        return f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"

    sommes_decalees = (date, ht, tva, ttc) == tuple(range(date, date + 4)) and all(
        _formule_compacte(ws.cell(total, c).value) == somme(c - 1) for c in (ht, tva, ttc)
    )
    somme_ttc_alignee = (
        _formule_compacte(ws.cell(total, ttc).value) == somme(ttc)
        and ws.cell(total, date).value in (None, "")
    )
    if not (sommes_decalees or somme_ttc_alignee):
        return

    # Le total des montants n’est pas une troisième facture. Ne pas lui
    # ajouter un mois calendaire quand les missions sont à trente jours.
    derniere_date = f"MAX({ws.cell(postes[0], date).coordinate}:{ws.cell(postes[-1], date).coordinate})"
    echeance_total = ws.cell(total, echeance)
    if (
        somme_ttc_alignee and _formule_compacte(echeance_total.value) == f"=EDATE({derniere_date},1)"
        and all(_formule_compacte(ws.cell(total, c).value) == somme(c) for c in (ht, tva))
        and all(
            _est_date(ws.cell(i, date).value)
            and ws.cell(i, date).value.isoformat()[:10] == lignes_saisies[i][1]
            and _formule_compacte(ws.cell(i, echeance).value) == f"=EDATE({ws.cell(i, date).coordinate},1)"
            for i in postes
        )
    ):
        echeance_total.value = None

    a_corriger = []
    for ligne in postes:
        source = ws.cell(ligne, date)
        if not _est_date(source.value) or source.value.isoformat()[:10] != lignes_saisies[ligne][1]:
            continue
        formules = tuple(_formule_compacte(ws.cell(ligne, c).value) for c in (ht, tva, ttc, echeance))
        produit = _PRODUIT_DE_TVA.fullmatch(formules[1])
        if produit is None or Decimal(produit[2]).scaleb(-2 if produit[3] else 0) != taux.scaleb(-2):
            continue
        if sommes_decalees:
            montant_ht, _, montant_ttc, fin = formules
            date_suivante = f"{source.column_letter}{ligne + 1}"
            if (
                montant_ht == f"={source.coordinate}" and produit[1] == source.coordinate
                and montant_ttc == f"={source.coordinate}+{date_suivante}"
                and fin == f"={ws.cell(ligne, libelle).coordinate}+30"
            ):
                a_corriger.append(ligne)
        elif any(
            _facturation_sur_une_ligne(ws, formules, produit[1], lue, date, ht, tva)
            for lue in (ligne, total)
        ):
            a_corriger.append(ligne)

    if sommes_decalees and a_corriger != postes:
        return
    for ligne in a_corriger:
        montant_ht, montant_tva = ws.cell(ligne, ht), ws.cell(ligne, tva)
        montant_ht.value = lignes_saisies[ligne][0]
        montant_tva.value = f"={montant_ht.coordinate}*{taux}%"
        ws.cell(ligne, ttc).value = f"={montant_ht.coordinate}+{montant_tva.coordinate}"
        ws.cell(ligne, echeance).value = f"={ws.cell(ligne, date).coordinate}+30"
    if sommes_decalees:
        for colonne in (ht, tva, ttc):
            ws.cell(total, colonne).value = somme(colonne)


def _facturation_sur_une_ligne(
    ws: Any, formules: tuple[str, ...], source_tva: str,
    ligne: int, date: int, ht: int, tva: int,
) -> bool:
    """Le HT lit une date et toutes les formules ciblent cette même ligne."""
    ref_date, ref_ht, ref_tva = (ws.cell(ligne, c).coordinate for c in (date, ht, tva))
    montant_ht, _, montant_ttc, fin = formules
    return (
        montant_ht == f"={ref_date}" and source_tva == ref_ht
        and montant_ttc == f"={ref_ht}+{ref_tva}"
        and fin in {f"=EDATE({ref_date},1)", f"={ref_date}+30"}
    )


def _recaler_facturation_par_colonne(
    ws: Any, entete: int, lignes: list[int], dates: dict[str, str],
    montants: dict[str, int | float], taux: Decimal,
) -> None:
    """Rétablit les formules d'un tableau dont chaque mission occupe une colonne."""
    if lignes != list(range(entete + 1, entete + 6)):
        return
    date, description, ht, tva, ttc = lignes
    echeance, total = ttc + 1, ttc + 2
    libelles = [_libelle_de_facturation(ws.cell(ligne, 1).value) for ligne in (*lignes, echeance, total)]
    if (libelles[0] != "date" or libelles[1] not in ENTETES_LIBELLE_FACTURE
            or libelles[2] not in {"ht", "montant ht"} or libelles[4] not in {"ttc", "montant ttc"}
            or libelles[5:] != ["échéance", "total ttc"]):
        return
    taux_affiche = libelle_montant_facture(libelles[3])
    if (taux_affiche is None or taux_affiche[1].casefold() != "tva" or taux_affiche[2] is None
            or Decimal(taux_affiche[2].replace(",", ".")) != taux):
        return
    colonnes = range(2, ws.max_column + 1)
    missions = [_libelle_de_facturation(ws.cell(description, colonne).value) for colonne in colonnes]
    if len(missions) < 2 or len(set(missions)) != len(missions) or set(missions) != montants.keys():
        return
    derniere = get_column_letter(ws.max_column)
    cellule_total = ws.cell(total, 2)
    if (cellule_total.value != f"=SUM(B{ttc - 1}:{derniere}{ttc - 1})"
            or any(ws.cell(total, colonne).value not in (None, "") for colonne in range(3, ws.max_column + 1))):
        return
    for colonne, mission in zip(colonnes, missions, strict=True):
        lettre = get_column_letter(colonne)
        origine = ws.cell(date, colonne).value
        limite = ws.cell(echeance, colonne).value
        produit = _PRODUIT_DE_TVA.fullmatch(str(ws.cell(tva, colonne).value))
        if (not _est_date(origine) or origine.isoformat()[:10] != dates.get(mission)
                or limite != origine + datetime.timedelta(days=30)
                or ws.cell(ht, colonne).value != f"={lettre}{date}"
                or produit is None or produit[1] != f"{lettre}{ht - 1}"
                or Decimal(produit[2]).scaleb(-2 if produit[3] else 0) != taux.scaleb(-2)
                or ws.cell(ttc, colonne).value != f"={lettre}{ht - 1}+{lettre}{tva - 1}"):
            return

    for colonne, mission in zip(colonnes, missions, strict=True):
        lettre = get_column_letter(colonne)
        ws.cell(ht, colonne).value = montants[mission]
        ws.cell(ht, colonne).number_format = FORMAT_EUROS_CENTIMES
        ws.cell(tva, colonne).value = f"={lettre}{ht}*{taux}%"
        ws.cell(ttc, colonne).value = f"={lettre}{ht}+{lettre}{tva}"
        ws.cell(echeance, colonne).value = f"={lettre}{date}+30"
    cellule_total.value = f"=SUM(B{ttc}:{derniere}{ttc})"


def _recaler_tva_circulaire(
    ws: Any, postes: list[int], total: int, date: int, ht: int,
    lignes_saisies: dict[int, tuple[int | float, str | None]], taux: Decimal,
) -> None:
    """TVA sur elle-même, TTC sur TVA et TTC, trois totaux décalés vers la droite."""
    tva, ttc, echeance = ht + 1, ht + 2, ht + 3
    for ligne in postes:
        montant, jour = lignes_saisies[ligne]
        origine = ws.cell(ligne, date).value
        taxe, prix = ws.cell(ligne, tva), ws.cell(ligne, ttc)
        produit = _PRODUIT_DE_TVA.fullmatch(_formule_compacte(taxe.value))
        if (
            not _est_date(origine) or origine.isoformat()[:10] != jour
            or ws.cell(ligne, ht).value != montant
            or not produit or produit[1] != taxe.coordinate
            or Decimal(produit[2]).scaleb(-2 if produit[3] else 0) != taux.scaleb(-2)
            or _formule_compacte(prix.value) != f"={taxe.coordinate}+{prix.coordinate}"
        ):
            return
    if ws.cell(total, echeance).value not in (None, ""):
        return
    for colonne in (ht, tva, ttc):
        lettre = get_column_letter(colonne + 1)
        somme = f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"
        addition = "=" + "+".join(f"{lettre}{i}" for i in postes)
        if _formule_compacte(ws.cell(total, colonne).value) not in (somme, addition):
            return

    for ligne in postes:
        montant_ht = ws.cell(ligne, ht).coordinate
        ws.cell(ligne, tva).value = f"={montant_ht}*{taux}%"
        ws.cell(ligne, ttc).value = f"={montant_ht}+{ws.cell(ligne, tva).coordinate}"
    for colonne in (ht, tva, ttc):
        lettre = get_column_letter(colonne)
        ws.cell(total, colonne).value = f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"


def _recaler_bloc_de_facturation(
    ws: Any, entete: int, lignes: list[int], lignes_saisies: dict[int, tuple[int | float, str | None]], taux: Decimal,
) -> None:
    """Recale ensemble les missions et le total si toutes leurs références ont le même écart."""
    if len(lignes) < 3 or lignes != list(range(entete + 1, lignes[-1] + 1)):
        return
    *postes, total = lignes
    if set(postes) != lignes_saisies.keys() or not _ligne_de_total(ws, total):
        return
    titres = {c.column: _libelle_de_facturation(c.value) for c in ws[entete]}
    dates = _colonnes_date_de_facturation(titres)
    echeances = [c for c, titre in titres.items() if _ECHEANCE_30_JOURS.fullmatch(titre)]
    colonnes: dict[str, list[int]] = {}
    for c, titre in titres.items():
        if (montant := libelle_montant_facture(titre)) and _entete_monetaire(titre):
            colonnes.setdefault(montant[1].upper(), []).append(c)
    if (len(dates) != 1 or len(echeances) != 1 or set(colonnes) != {"HT", "TVA", "TTC"}
            or any(len(indices) != 1 for indices in colonnes.values())):
        return
    ht, tva, ttc = (colonnes[nature][0] for nature in ("HT", "TVA", "TTC"))
    (date,), (echeance,) = dates, echeances
    taux_entete = libelle_montant_facture(titres[tva])
    if taux_entete is None or taux_entete[2] is None or Decimal(taux_entete[2].replace(",", ".")) != taux:
        return
    if (tva, ttc, echeance) == (ht + 1, ht + 2, ht + 3):
        _recaler_tva_circulaire(ws, postes, total, date, ht, lignes_saisies, taux)
        return
    decalage = ttc - ht
    if decalage <= 0 or tva + decalage != date or date + decalage <= ws.max_column:
        return
    colonnes_decalees = [c + decalage for c in (ht, tva, ttc)]
    if any(c not in titres for c in colonnes_decalees):
        return
    formules: dict[int, str] = {}
    for ligne in postes:
        ref_ttc, ref_date, ref_echeance_decalee = (
            f"{get_column_letter(c)}{ligne}" for c in (ttc, date, date + decalage)
        )
        tva_proposee = _PRODUIT_DE_TVA.fullmatch(str(ws.cell(ligne, tva).value))
        origine = ws.cell(ligne, date).value
        delai = _ECHEANCE_A_RECALER.fullmatch(str(ws.cell(ligne, echeance).value))
        if (not _est_date(origine) or origine.isoformat()[:10] != lignes_saisies[ligne][1]
                or ws.cell(ligne, ht).value != f"={ref_ttc}" or not tva_proposee
                or tva_proposee[1].upper() != ref_date
                or Decimal(tva_proposee[2]).scaleb(-2 if tva_proposee[3] else 0) != taux.scaleb(-2)
                or ws.cell(ligne, ttc).value != f"={ref_ttc}+{ref_date}"
                or not delai or (delai["mois"] or delai["jours"]).upper() != ref_echeance_decalee):
            return
        formules[ligne] = f"={get_column_letter(ht)}{ligne}*{tva_proposee[2]}{tva_proposee[3]}"

    def somme(colonne: int) -> str:
        lettre = get_column_letter(colonne)
        return f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"

    sommes_proposees = {c.column: c.value for c in ws[total] if c.data_type == "f"}
    colonnes_montants = [ht, tva, ttc]
    if (list(sommes_proposees) not in (colonnes_montants, colonnes_decalees)
            or list(sommes_proposees.values()) != [somme(c) for c in colonnes_decalees]):
        return
    if any(ws.cell(total, c).value not in (None, "") for c in (ht, tva, ttc) if c not in sommes_proposees):
        return
    for ligne, formule in formules.items():
        ws.cell(ligne, ht).value = lignes_saisies[ligne][0]
        ws.cell(ligne, tva).value = formule
        ws.cell(ligne, ttc).value = f"={get_column_letter(ht)}{ligne}+{get_column_letter(tva)}{ligne}"
        ws.cell(ligne, echeance).value = f"={get_column_letter(date)}{ligne}+30"
    for colonne in sommes_proposees:
        ws.cell(total, colonne).value = None
    for colonne in (ht, tva, ttc):
        ws.cell(total, colonne).value = somme(colonne)


def _reprendre_dates_de_facturation(wb: Workbook, poses: list[_Pose], dates: Any) -> None:
    """Rétablit les dates saisies quand l'en-tête et le libellé identifient la cellule."""
    if not isinstance(dates, dict) or not dates:
        return
    for feuille, entete, lignes in _tableaux_du_repli(poses):
        if entete is None:
            continue
        ws = wb[feuille]
        titres = [_libelle_de_facturation(cellule.value) for cellule in ws[entete]]
        colonnes_date = [i for i, titre in enumerate(titres, 1) if titre in _ENTETES_DATE_FACTURE]
        colonnes_libelle = [i for i, titre in enumerate(titres, 1) if titre in ENTETES_LIBELLE_FACTURE]
        if len(colonnes_date) != 1 or len(colonnes_libelle) != 1:
            continue
        libelles = [_libelle_de_facturation(ws.cell(ligne, colonnes_libelle[0]).value) for ligne in lignes]
        nombres = Counter(libelles)
        for ligne, libelle in zip(lignes, libelles, strict=True):
            texte_date = dates.get(libelle)
            cellule = ws.cell(ligne, colonnes_date[0])
            if nombres[libelle] != 1 or not isinstance(texte_date, str) or not _est_date(cellule.value):
                continue
            date = _date_a_la_francaise(texte_date)
            if date is not None:
                cellule.value = date


def _titre_du_classeur(premier: dict[str, Any], titre_demande: str) -> str | None:
    """Le titre de la ligne 1 du premier onglet, ou None pour garder l'actuel.

    Bruno, 08/12 : « # Inventaire des postes informatiques - Hydrosud »
    devenait « Données » en A1 (le nom d'onglet par défaut, posé comme titre
    depuis le 30/08, « Tableau » avant). Seul ce titre par défaut, que
    personne n'a écrit, est remplacé : par le « # » du modèle, sinon par le
    titre de l'appel. Un intertitre « ## » du premier tableau reste en A1.
    """
    if premier.get("_json") or premier.get("_de_section"):
        return None
    if premier.get("_titre_document"):
        return str(premier["_titre_document"])
    return titre_demande.strip() or None


# Deux bornes calculées depuis la même date et sans calendrier particulier
# donnent la durée inclusive par simple différence des décalages. GLM
# ajoute parfois les numéros des jours de la semaine dans les jours fériés.
_BORNE_OUVREE = re.compile(
    r'=WORKDAY\((?:"(\d{4}-\d{2}-\d{2})"|DATE\((\d{4}),(\d{1,2}),(\d{1,2})\)),'
    r'(\d{1,6})(?:,\{"[1-7]"(?:[;,]"[1-7]")*\})?\)'
)


_ONGLET_CITE = re.compile(r"'((?:[^']|'')+)'!|(?<![\w'.])([^\W\d][\w.]*)!")


def _cle_d_onglet(nom: str) -> str:
    plat = unicodedata.normalize("NFKD", nom.casefold())
    return re.sub(r"[\W_]+", "", "".join(c for c in plat if not unicodedata.combining(c)))


def _citer_les_onglets(tables: list[dict[str, Any]], titres: list[str], noms: list[str]) -> None:
    """Le modèle cite l'onglet tel qu'il l'a pensé : « Hypotheses », « 'Chiffre d'affaires'! », « Recettes / Dépenses », un titre coupé
    à trente et un signes. Une apostrophe non doublée rendait le fichier illisible pour Excel, et il était annoncé créé (0.94)."""
    if len(noms) < 2:
        return
    exacts: dict[str, set[str]] = {}
    connus: dict[str, set[str]] = {}
    for texte, nom in (*zip(titres, noms, strict=True), *((n, n) for n in noms)):
        exacts.setdefault(texte.casefold(), set()).add(nom)
        connus.setdefault(_cle_d_onglet(texte), set()).add(nom)

    def ecrire(nom: str) -> str:
        return nom + "!" if re.fullmatch(r"[^\W\d]\w*", nom) else "'" + nom.replace("'", "''") + "'!"

    def retrouver(m: re.Match[str]) -> str:
        cite = m[1].replace("''", "'") if m[1] else m[2]
        if cite in noms:
            return ecrire(cite)
        cle = _cle_d_onglet(cite)
        # « Lot 1.2 » et « Lot 12 » ont la même clé. La casse seule ne les confond pas.
        candidats = exacts.get(cite.casefold()) or connus.get(cle)
        if not candidats and len(cle) >= 4:
            candidats = {n for c, groupe in connus.items()
                         if c.startswith(cle) or cle.startswith(c) or c.endswith(cle) for n in groupe}
        return ecrire(next(iter(candidats))) if candidats and len(candidats) == 1 else m[0]

    apostrophes = {t: n for t, n in (*zip(titres, noms, strict=True), *((n, n) for n in noms)) if re.search("['’]", t)}
    for table in tables:
        for rang in table.get("rows") or []:
            for j, valeur in enumerate(rang):
                if not (isinstance(valeur, str) and valeur.startswith("=") and "!" in valeur):
                    continue
                # Dans « =IF(Stocks!B2=0,"Rupture de stock!","OK") », seul le premier ! vise une feuille.
                morceaux = re.split(r'("(?:[^"]|"")*")', valeur)
                for i in range(0, len(morceaux), 2):
                    code = morceaux[i]
                    for titre, nom in apostrophes.items():
                        for ecrit in {titre, titre.replace("’", "'"), titre.replace("'", "’")}:
                            code = code.replace(f"'{ecrit}'!", ecrire(nom))
                    morceaux[i] = _ONGLET_CITE.sub(retrouver, code)
                rang[j] = "".join(morceaux)


def _borne_ouvree(cellule: str) -> tuple[datetime.date, int] | None:
    formule, _ = _valeur_de_cellule(cellule)
    if not isinstance(formule, str) or not formule.startswith("="):
        return None
    borne = _BORNE_OUVREE.fullmatch(_formule_compacte(traduire_formule(formule)))
    if not borne:
        return None
    try:
        origine = datetime.date.fromisoformat(borne[1]) if borne[1] else datetime.date(
            int(borne[2]), int(borne[3]), int(borne[4]),
        )
    except ValueError:
        return None
    if origine.year <= 1900 or origine.weekday() >= 5:
        return None
    return origine, int(borne[5])


def _fin_ajoute_la_duree(debut: str, fin: str, colonnes: list[int], rang: int) -> bool:
    """WORKDAY(B4,C4) saute le premier jour lorsque B4 est déjà ouvré."""
    origine = _date_a_la_francaise(debut.strip(" *"))
    if not origine or origine.weekday() >= 5:
        return False
    valeur, _ = _valeur_de_cellule(fin)
    if not isinstance(valeur, str) or not valeur.startswith("="):
        return False
    # Les références doivent viser la même ligne, avant ou après les deux
    # lignes de présentation que le classeur ajoute au-dessus du tableau.
    calcul = _formule_compacte(traduire_formule(valeur))
    refs = re.fullmatch(r"=WORKDAY\(([A-Z]{1,3})([1-9]\d{0,6}),([A-Z]{1,3})\2\)", calcul)
    duree, depart, _ = colonnes
    return bool(
        refs and int(refs[2]) in (rang, rang + 2)
        and column_index_from_string(refs[1]) == depart + 1
        and column_index_from_string(refs[3]) == duree + 1
    )


def _workday_sur_entete(cellules: list[str], titres: list[str]) -> bool:
    """Dans un tableau Markdown, la ligne 1 porte les titres, même après recalage."""
    for cellule in cellules:
        if "=" not in cellule:
            continue
        valeur, _ = _valeur_de_cellule(cellule)
        if not isinstance(valeur, str) or not valeur.startswith("="):
            continue
        calcul = _formule_compacte(traduire_formule(valeur))
        refs = re.fullmatch(r"=WORKDAY\(([A-Z]{1,3})1,([A-Z]{1,3})1(?:-1)?\)", calcul)
        if refs:
            debut, duree = (column_index_from_string(c) - 1 for c in refs.groups())
            if (max(debut, duree) < len(titres) and titres[debut] == "début"
                    and titres[duree] == "durée (jours ouvrés)"):
                return True
    return False


def _erreur_de_planning(contenu: str) -> str | None:
    titres: list[str] = []
    colonnes: list[int] = []
    rang = 1
    for ligne in contenu.splitlines():
        if "|" not in ligne or ligne.lstrip().startswith("#"):
            colonnes = []
            titres = []
            continue
        cellules = cellules_markdown(ligne)
        if "=" not in ligne:
            if not XlsxSkill._ligne_de_separation(ligne.strip()):
                rang = 1
                # GLM et Mistral précisent parfois la fonction dans le titre.
                # Normaliser avant de contrôler l'unicité de chaque colonne.
                titres = [
                    c.strip(" *").casefold().removeprefix("date de ")
                    .removesuffix(" (formule workday)").removesuffix(" (workday)")
                    for c in cellules
                ]
                titres = ["durée (jours ouvrés)" if t == "jours ouvrés" else t for t in titres]
                requis = ("durée (jours ouvrés)", "début", "fin")
                colonnes = [titres.index(t) for t in requis] if all(titres.count(t) == 1 for t in requis) else []
            continue
        rang += 1
        if rang == 2 and titres and _workday_sur_entete(cellules, titres):
            return "WORKDAY vise l’en-tête. Utilise la première ligne de données pour le début et la durée"
        if not colonnes or len(cellules) <= max(colonnes):
            continue
        duree, debut, fin = (cellules[i] for i in colonnes)
        if not re.fullmatch(r"[1-9]\d{0,5}", duree):
            continue
        premiere, derniere = _borne_ouvree(debut), _borne_ouvree(fin)
        if _fin_ajoute_la_duree(debut, fin, colonnes, rang) or (
            premiere and derniere and premiere[0] == derniere[0] and derniere[1] - premiere[1] + 1 != int(duree)
        ):
            return "la durée en jours ouvrés ne correspond pas aux dates"
    return None


def correction_de_tableau(contenu: str) -> str | None:
    """Repérer avant la carte une formule que le contrôle du fichier refuserait."""
    for ligne in contenu.splitlines():
        if "|" not in ligne or "=" not in ligne or ligne.lstrip().startswith("#"):
            continue
        for cellule in cellules_markdown(ligne):
            if "${" not in cellule and '"' not in cellule and "[" not in cellule and "/" not in cellule:
                continue
            valeur, _ = _valeur_de_cellule(cellule)
            if not isinstance(valeur, str) or not valeur.startswith("="):
                continue
            conseil: str | None = correction_de_formule(valeur)
            if conseil:
                if re.search(r"\b(?:WORKDAY|SERIE\.JOUR\.OUVRE)(?:\.INTL)?\s*\(", valeur, re.IGNORECASE):
                    conseil += (
                        ". Pour WORKDAY, indique les jours fériés uniquement s’ils sont fournis. "
                        "Calcule les fins depuis le début et la durée moins un jour, puis chaque début "
                        "au premier jour ouvré après la fin précédente si les phases se suivent"
                    )
                return conseil
    if "jours ouvrés" in contenu.casefold() and (erreur := _erreur_de_planning(contenu)):
        return (
            f"{erreur}. Compte le début comme premier jour. "
            "Pour la fin, utilise WORKDAY avec le début et la durée moins un jour. "
            "Enchaîne les phases avec WORKDAY(fin précédente, 1). N’ajoute que les jours fériés fournis"
        )
    return None


def _valeur_de_cellule(texte: str) -> tuple[Any, dict[str, Any]]:
    """Valeur et style d'une cellule Markdown.

    `**Total**` -> « Total » en gras ; « 1 500 € », « 50 % », « 0,2 » ->
    nombres avec leur format ; « 04100 » reste un texte (B-797) ; une
    formule est gardée telle quelle (traduite et recalée à la pose).
    """
    style: dict[str, Any] = {}
    brut = liens_en_clair(texte.strip())
    # « `=SUM(B2:B5)` » restait un texte, et le total ne se calculait pas ; « *Matin* » gardait ses étoiles (0.94).
    if entoure := re.fullmatch(r"(`|\*\*\*|\*(?!\*)|_(?!_)|~~)(?=\S)(.+?)(?<=\S)\1", brut):
        style["gras"] = entoure[1] == "***"
        brut = entoure[2].strip()
    gras = re.fullmatch(r"(\*\*|__)(.+?)\1", brut)
    if gras:
        brut = gras.group(2).strip()
        style["gras"] = True
    brut = re.sub(r"\*\*(.+?)\*\*", r"\1", brut)
    if brut.startswith("=") and len(brut) > 1:
        if en_euros := re.fullmatch(r"(=.*[\w)%])\s*(?:€|EUR|euros?)", brut):
            brut, style["format"] = en_euros[1], FORMAT_EUROS_CENTIMES  # « =SUM(B2:B3) € »
        return remettre_l_ecriture(brut), style
    date = _date_a_la_francaise(brut)
    if date is not None:
        style["format"] = "DD/MM/YYYY"
        return date, style
    nombre = lire_nombre(brut)
    if nombre is None:
        return brut, style
    if nombre.format:
        style["format"] = nombre.format
    return nombre.valeur, style


_FORMAT_DATE = "DD/MM/YYYY"
_FORMATS_NEUTRES = {"General", "#,##0", "#,##0.00"}
_TAUX_DE_TVA = (0.2, 0.1, 0.055, 0.021, 1.2, 1.1, 1.055, 1.021)
_REF = r"\$?[A-Z]{1,3}\$?\d+"
_ADDITION_DE_CELLULES = re.compile(rf"^=\s*({_REF})\s*\+\s*({_REF})\s*$", re.IGNORECASE)
_PRODUIT_DE_TVA = re.compile(rf"^=\s*({_REF})\s*\*\s*(\d+(?:\.\d+)?)(%?)\s*$", re.IGNORECASE)
# Le repli corrige les mois calendaires et les références simples décalées.
_ECHEANCE_30_JOURS = re.compile(
    r"^échéance(?: de paiement)?\s*(?:\(\s*(?:\+\s*)?30\s+(?:j\.?|jours)\s*\)|à\s+30\s+jours)$", re.IGNORECASE,
)
_ECHEANCE_A_RECALER = re.compile(
    rf"^=\s*(?:EDATE\(\s*(?P<mois>{_REF})\s*,\s*(?:1|30)\s*\)|"
    rf"(?P<jours>{_REF})\s*\+\s*30)\s*$",
    re.IGNORECASE,
)
_DATE_EXCEL_LITERAL = r"DATE\([0-9]{4},[0-9]{1,2},[0-9]{1,2}\)"
_ECHEANCE_SUR_DATE_FIXE = re.compile(
    rf"=(?:{_DATE_EXCEL_LITERAL}|DATE\(YEAR\((?P<date>{_DATE_EXCEL_LITERAL})\),"
    r"MONTH\((?P=date)\),DAY\((?P=date)\)\))\+30",
)
_ECHEANCE_DEPUIS_AUJOURDHUI = re.compile(r"^=\s*TODAY\(\s*\)\s*\+\s*30\s*$", re.IGNORECASE)
_ECART_DE_DATES = re.compile(rf"^=\s*(TODAY\(\)|{_REF})\s*-\s*({_REF})\s*$", re.IGNORECASE)
_ECART_DANS_LE_CALCUL = re.compile(rf"(?:TODAY\(\)|{_REF})\s*-\s*((?:(?:'[^']+'|[\w.]+)!)?{_REF})", re.IGNORECASE)
_TERME = rf"\s*[+-]\s*(?:\d+(?:\.\d+)?|{_REF})"
_DATE_PLUS_DELAI = re.compile(rf"^=\s*({_REF})((?:{_TERME})*)\s*$", re.IGNORECASE)
_FONCTION_DE_DATE = re.compile(
    r"^=\s*(EDATE|EOMONTH|WORKDAY(\.INTL)?|DATE|TODAY)\s*\(", re.IGNORECASE
)
_ENTETE_DE_DATE = re.compile(
    r"\bdates?\b|[ée]ch[ée]ance|expiration|\bfin de (garantie|contrat|validit[ée]|location)"
    r"|\brenouvellement\b|\bp[ée]remption\b",
    re.IGNORECASE,
)
# `=IF(condition,"",calcul)` ou `=IF(condition,calcul,"")` : la branche calculée.
_SI_VIDE_SINON = re.compile(r'^=\s*IF\((.+?),\s*""\s*,\s*(.+)\)\s*$', re.IGNORECASE)
_SI_CALCUL_SINON_VIDE = re.compile(r'^=\s*IF\((.+?),\s*(.+?)\s*,\s*""\s*\)\s*$', re.IGNORECASE)


def _entete_de_date(entete: Any) -> bool:
    """« Date d'achat », « Fin de garantie (3 ans) », « Échéance » : une date.
    « Nombre de jours », « Délai (jours) » : non."""
    if not isinstance(entete, str):
        return False
    if _ECHEANCE_30_JOURS.fullmatch(entete):
        return True
    if re.search(r"\bjours?\b|\bnombre\b|\bdur[ée]e\b|\bd[ée]lai\b", entete, re.IGNORECASE):
        return False
    return bool(_ENTETE_DE_DATE.search(entete))


def _lier_expirations_aux_signatures(
    ws: Any, titres: dict[int, str], cellules: list[Any], mois: str,
) -> None:
    """Relie la date de départ à la signature si toute la colonne la reproduit."""
    signatures = [i for i, t in titres.items() if t == "date de signature"]
    if len(signatures) != 1 or len(cellules) < 2:
        return
    for cellule in cellules:
        date = ws.cell(cellule.row, signatures[0]).value
        if not _est_date(date):
            return
        attendu = f"=EDATE(DATE({date.year},{date.month},{date.day}),{mois})"
        if _formule_compacte(cellule.value) != attendu:
            return
    for cellule in cellules:
        signature = ws.cell(cellule.row, signatures[0])
        cellule.value = f"=EDATE({signature.coordinate},{mois})"


def _retablir_duree_de_garantie(ws: Any, titres: dict[int, str], cellules: list[Any]) -> None:
    """Relier les fins de garantie à la date d’achat et à la durée en mois."""
    achats = [i for i, t in titres.items() if t.replace("’", "'") == "date d'achat"]
    libelles = {"garantie (mois)", "durée de garantie (mois)", "durée garantie (mois)"}
    durees = [i for i, t in titres.items() if t in libelles]
    if len(achats) != 1 or len(durees) != 1:
        return
    constantes: list[tuple[Any, str]] = []
    mois_fixes: list[tuple[Any, str]] = []
    for cellule in cellules:
        achat = ws.cell(cellule.row, achats[0])
        duree = ws.cell(cellule.row, durees[0])
        if not _est_date(achat.value) or not _est_nombre(duree.value):
            continue
        liee = f"=EDATE({achat.coordinate},{duree.coordinate})"
        calcul = _formule_compacte(cellule.value)
        date, mois = achat.value, duree.value
        if 0 < mois < 10000 and mois == int(mois):
            fixe = f"=EDATE(DATE({date.year},{date.month},{date.day}),{int(mois)})"
            if calcul == fixe:
                constantes.append((cellule, liee))
                continue
            if calcul == f"=EDATE({achat.coordinate},{int(mois)})":
                mois_fixes.append((cellule, liee))
                continue
        # Un prix divisé par zéro ne remplace pas la durée de cette ligne.
        formule = re.fullmatch(
            rf"=EDATE\({achat.coordinate},[A-Z]{{1,3}}{cellule.row}/0\+([1-9]\d{{0,3}})\)",
            calcul,
        )
        if formule and int(formule[1]) == duree.value:
            cellule.value = liee

    # Ne pas modifier une ligne isolée ni une colonne qui mélange
    # plusieurs façons de calculer la garantie.
    for colonne in (constantes, mois_fixes):
        if len(colonne) == len(cellules) and len(colonne) >= 2:
            for cellule, liee in colonne:
                cellule.value = liee


def _colonnes_date_de_facturation(titres: dict[int, str]) -> list[int]:
    colonnes = [colonne for colonne, titre in titres.items() if titre in _ENTETES_DATE_FACTURE]
    if colonnes or not all(
        any(re.search(rf"\b{mention}\b", titre) for titre in titres.values())
        for mention in ("ht", "ttc")
    ):
        return colonnes
    return [colonne for colonne, titre in titres.items() if titre in {"date", "date mission", "date de mission", "date de la mission"}]


def _recaler_echeance_a_30_jours(
    cellule: Any, titres: dict[int, str], dates_facture: list[int], delai_dans_entete: bool,
    dates_facturation: Any, *, delai_demande: bool,
) -> None:
    if cellule.data_type != "f":
        return
    if _ECHEANCE_SUR_DATE_FIXE.fullmatch(_formule_compacte(cellule.value)) or (
        delai_demande and _ECHEANCE_DEPUIS_AUJOURDHUI.fullmatch(cellule.value)
    ):
        _recaler_echeance_sur_date_saisie(cellule, titres, dates_facture, dates_facturation)
        return
    formule = _ECHEANCE_A_RECALER.fullmatch(cellule.value)
    if formule is None:
        return
    reference = formule["mois"] or formule["jours"]
    lettre, ligne = coordinate_from_string(reference.replace("$", ""))
    source = column_index_from_string(lettre)
    if ligne != cellule.row or source == cellule.column or source not in titres:
        return
    feuille = cellule.parent
    origine = feuille.cell(row=ligne, column=source)
    if _cellule_date(origine):
        if delai_dans_entete or source in dates_facture:
            cellule.value = f"={reference}+30"
        return
    if len(dates_facture) != 1:
        return
    date_facture = feuille.cell(row=ligne, column=dates_facture[0])
    origine_incompatible = _entete_monetaire(titres[source]) or (
        origine.data_type == "s" and texte_incompatible_avec_une_date(origine.value)
    )
    if origine_incompatible and _est_date(date_facture.value):
        cellule.value = f"={date_facture.coordinate}+30"


def _recaler_echeance_sur_date_saisie(
    cellule: Any, titres: dict[int, str], dates_facture: list[int], dates_facturation: Any,
) -> None:
    """La date de la ligne sert de base si elle reprend celle donnée pour la mission."""
    if not isinstance(dates_facturation, dict) or not dates_facturation:
        return
    colonnes_libelle = [colonne for colonne, titre in titres.items() if titre in ENTETES_LIBELLE_FACTURE]
    colonnes_date = dates_facture or [colonne for colonne, titre in titres.items() if titre == "date de livraison"]
    if len(colonnes_libelle) != 1 or len(colonnes_date) != 1:
        return
    feuille, ligne = cellule.parent, cellule.row
    libelle = _libelle_de_facturation(feuille.cell(ligne, colonnes_libelle[0]).value)
    date_saisie = dates_facturation.get(libelle)
    origine = feuille.cell(ligne, colonnes_date[0])
    if _est_date(origine.value) and origine.value.strftime("%Y-%m-%d") == date_saisie:
        cellule.value = f"={origine.coordinate}+30"


def _calcul_de_date(ws: Any, formule: str, colonnes_de_dates: set[int]) -> bool:
    """Le calcul rend une date : fonction de date, ou une colonne de dates
    plus un délai en nombre, éventuellement dans un IF qui rend vide."""
    branche = formule
    for motif in (_SI_VIDE_SINON, _SI_CALCUL_SINON_VIDE):
        trouve = motif.match(formule)
        if trouve:
            branche = "=" + trouve.group(2).strip()
            break
    if re.search(r"DATEDIF|DATEVALUE|NETWORKDAYS|YEARFRAC", branche, re.IGNORECASE):
        return False
    if _FONCTION_DE_DATE.match(branche) and not re.match(
        r"^=\s*TODAY\(\)\s*-", branche, re.IGNORECASE
    ):
        return not re.search(r"\)\s*-\s*\$?[A-Z]", branche)
    delai = _DATE_PLUS_DELAI.match(branche)
    if not delai or "-" in (delai.group(2) or ""):
        return False
    termes = re.findall(_REF, delai.group(2) or "", re.IGNORECASE)
    if termes:
        return False
    premiere = re.match(r"\$?([A-Z]{1,3})\$?\d+", delai.group(1), re.IGNORECASE)
    if premiere is None or not delai.group(2):
        return False
    return column_index_from_string(premiere.group(1).upper()) in colonnes_de_dates


_MIN_MAX = re.compile(r"^=\s*(MIN|MAX)\s*\(", re.IGNORECASE)


def _est_nombre(valeur: Any) -> bool:
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def _est_date(valeur: Any) -> bool:
    return isinstance(valeur, (datetime.datetime, datetime.date))


def _colonnes_d_un_tableau(ws: Any, lignes: list[int]) -> dict[int, list[Any]]:
    """Valeurs de chaque colonne sur les lignes de données, sans ligne de total."""
    gardees = [ligne for ligne in lignes if not _ligne_de_total(ws, ligne)]
    return {
        colonne: [ws.cell(row=ligne, column=colonne).value for ligne in gardees]
        for colonne in range(1, ws.max_column + 1)
    } if gardees else {}


def _plage_d_onglet(feuille: str, colonne: int, lignes: list[int]) -> str:
    nom = feuille.replace("'", "''")
    lettre = get_column_letter(colonne)
    return f"'{nom}'!${lettre}${lignes[0]}:${lettre}${lignes[-1]}"


def _totaux_lus_dans_un_autre_onglet(wb: Any, poses: list[_Pose]) -> None:
    """Un total chiffré d'une synthèse qui reprend un autre onglet devient formule.

    Campagne du 08/12 (Camille, Bruno ; relevé dans la synthèse : « totaux
    d'un second onglet encore figés ») et vérifié sur la candidate 0.92 :
    l'onglet « Synthèse » recopiait 165, 340, 62 et 505 alors que l'onglet des
    dépenses portait les montants. Le tableur ne les recalculait pas quand
    une dépense changeait. Deux cas, seulement quand c'est certain :
    - la ligne d'un libellé « Total… » ou « Somme… » égale à la somme d'une
      seule colonne de nombres d'un tableau d'un autre onglet : =SUM(…) ;
    - une colonne dont chaque ligne vaut la somme, dans un tableau d'un autre
      onglet, des montants dont la catégorie est le libellé de la ligne (au
      moins deux lignes, une seule colonne candidate) : =SUMIF(…).
    Un chiffre qui ne correspond pas, ou à plusieurs colonnes, reste le
    chiffre du modèle.
    """
    tableaux = [
        (feuille, [ligne for ligne in lignes if not _ligne_de_total(wb[feuille], ligne)])
        for feuille, entete, lignes in _tableaux_du_repli(poses) if entete is not None
    ]
    tableaux = [(feuille, lignes) for feuille, lignes in tableaux if len(lignes) >= 2]

    def nombre(valeur: Any) -> bool:
        return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)

    sources: list[tuple[str, list[int], dict[int, list[Any]]]] = [
        (feuille, lignes, _colonnes_d_un_tableau(wb[feuille], lignes)) for feuille, lignes in tableaux
    ]
    for feuille, _entete, lignes in _tableaux_du_repli(poses):
        ws = wb[feuille]
        autres = [source for source in sources if source[0] != feuille]
        if not autres:
            continue
        categories = [ligne for ligne in lignes if not _ligne_de_total(ws, ligne)]
        for colonne in range(2, ws.max_column + 1):
            # Les catégories : chaque ligne vaut un SUMIF de l'autre onglet.
            valeurs = [ws.cell(row=ligne, column=colonne).value for ligne in categories]
            libelles = [ws.cell(row=ligne, column=1).value for ligne in categories]
            if (
                len(categories) >= 2 and all(nombre(v) for v in valeurs)
                and all(isinstance(t, str) and t.strip() for t in libelles)
            ):
                candidats: list[tuple[str, list[int], int, int]] = []
                for source, lignes_source, colonnes in autres:
                    for cle, textes in colonnes.items():
                        if not all(isinstance(t, str) for t in textes):
                            continue
                        presentes = {" ".join(t.casefold().split()) for t in textes}
                        if not all(" ".join(str(t).casefold().split()) in presentes for t in libelles):
                            continue
                        for montant, chiffres in colonnes.items():
                            if montant == cle or not all(nombre(v) for v in chiffres):
                                continue
                            if all(
                                abs(sum(
                                    v for t, v in zip(textes, chiffres, strict=True)
                                    if " ".join(t.casefold().split()) == " ".join(str(lib).casefold().split())
                                ) - valeur) <= 0.005
                                for lib, valeur in zip(libelles, valeurs, strict=True)
                            ):
                                candidats.append((source, lignes_source, cle, montant))
                if len(candidats) == 1:
                    source, lignes_source, cle, montant = candidats[0]
                    for ligne in categories:
                        ws.cell(row=ligne, column=colonne).value = (
                            f"=SUMIF({_plage_d_onglet(source, cle, lignes_source)},A{ligne},"
                            f"{_plage_d_onglet(source, montant, lignes_source)})"
                        )
                    logger.info(
                        "[xlsx-pro] repli : %d total(aux) de « %s » lisent l'onglet « %s »",
                        len(categories), feuille, source,
                    )
            # Le total général : la somme d'une colonne de l'autre onglet.
            for ligne in lignes:
                libelle = ws.cell(row=ligne, column=1).value
                cellule = ws.cell(row=ligne, column=colonne)
                if not (
                    isinstance(libelle, str)
                    and re.match(r"^\s*(?:total|somme|montant total)\b", libelle, re.IGNORECASE)
                    and nombre(cellule.value)
                ):
                    continue
                trouves = [
                    (source, lignes_source, numero)
                    for source, lignes_source, colonnes in autres
                    for numero, chiffres in colonnes.items()
                    if len(chiffres) >= 2 and all(nombre(v) for v in chiffres)
                    and abs(sum(chiffres) - cellule.value) <= 0.005
                ]
                if len(trouves) == 1:
                    source, lignes_source, numero = trouves[0]
                    cellule.value = f"=SUM({_plage_d_onglet(source, numero, lignes_source)})"


def _ligne_de_total(ws: Any, ligne: int) -> bool:
    libelle = ws.cell(row=ligne, column=1).value
    return isinstance(libelle, str) and bool(
        re.match(r"^(sous[- ]?)?total\b", libelle.strip(), re.IGNORECASE)
    )


def _eviter_le_double_total_des_heures(tableau: dict[str, Any]) -> None:
    """Un suivi isolé peut répéter la somme générale sur chaque tâche."""
    titres = tableau["headers"]
    lignes = tableau["rows"]
    if [str(t).casefold() for t in titres[1:]] != ["durée (heures)", "total (heures)"]:
        return
    if len(lignes) < 3 or any(len(ligne) != 3 for ligne in lignes):
        return
    somme = f"=SUM(B2:B{len(lignes)})"
    if (
        str(lignes[-1][0]).casefold() != "total"
        or _formule_compacte(lignes[-1][1]) != somme
        or any(not _est_nombre(ligne[1]) for ligne in lignes[:-1])
        or any(_formule_compacte(ligne[2]) != somme for ligne in lignes)
        or any(str(ligne[0]).startswith("=") for ligne in lignes)
    ):
        return
    # La seule somme utile est déjà sous les durées. Aucun autre tableau
    # ni aucune autre formule ne peut lire la colonne redondante.
    tableau["headers"] = titres[:2]
    tableau["rows"] = [ligne[:2] for ligne in lignes]


def _relier_la_fin_du_planning(duree: Any, phases: Any) -> None:
    """La durée a un seul onglet source. La date juste au-dessus peut le viser aussi."""
    recap = duree.parent
    if duree.column != 2 or str(recap.cell(duree.row, 1).value).casefold() != "durée totale (jours ouvrés)":
        return
    somme = _SOMME_UNE_COLONNE.fullmatch(_formule_compacte(duree.value))
    if not somme or somme[1] != somme[3] or int(somme[2]) < 2:
        return
    fin = recap.cell(duree.row - 1, 2)
    if str(recap.cell(fin.row, 1).value).casefold() != "date de fin du projet":
        return
    cible = re.fullmatch(r"=([A-Z]{1,3})([1-9]\d{0,6})", _formule_compacte(fin.value))
    if not cible or cible[2] != somme[4]:
        return
    ligne, colonne = int(cible[2]), column_index_from_string(cible[1])
    if colonne > phases.max_column or ligne > phases.max_row:
        return
    if colonne <= recap.max_column and ligne <= recap.max_row and recap.cell(ligne, colonne).value is not None:
        return
    entete = int(somme[2]) - 1
    if (
        str(phases.cell(entete, column_index_from_string(somme[1])).value).casefold() == "durée (jours ouvrés)"
        and str(phases.cell(entete, colonne).value).casefold() == "fin"
        and _formule_compacte(phases.cell(ligne, colonne).value).startswith("=WORKDAY(")
    ):
        fin.value = nommer_l_onglet(fin.value, phases.title)
        fin.number_format = _FORMAT_DATE


def _completer_parts_absentes(ws: Any, colonne: int, postes: list[int], total: int) -> None:
    """Complète une colonne vide dont le seul rapport est le total divisé par sa propre somme."""
    source = colonne - 1
    lettre = get_column_letter(source)
    somme = f"SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"
    if (
        _formule_compacte(ws.cell(total, source).value) != f"={somme}"
        or _formule_compacte(ws.cell(total, colonne).value) != f"={lettre}{total}/{somme}"
    ):
        return
    montants = [ws.cell(ligne, source).value for ligne in postes]
    if not all(_est_nombre(montant) for montant in montants) or sum(montants) == 0:
        return
    for ligne in postes:
        ws.cell(ligne, colonne).value = f"={lettre}{ligne}/${lettre}${total}"


def _totaux_d_un_modele_vide(wb: Any, poses: list["_Pose"]) -> None:
    """0.93 (Plateau, passe 3) : « un Excel pour suivre mes locations », trente lignes vides.

    Le modèle compte mal ses lignes vides : `=SUM(E4:E33)` écrit en E33 se lisait
    lui-même, et le classeur était refusé après l'accord. Dans une colonne encore
    vide, le total de la colonne ne peut être que celui des lignes du dessus."""
    for total in [p for p in poses if p.genre == "donnee"]:
        ws = wb[total.feuille]
        if not _ligne_de_total(ws, total.ligne):
            continue
        lignes = {p.ligne for p in poses if p.feuille == total.feuille and p.table == total.table and p.genre in ("donnee", "vide")}
        debut = total.ligne
        while debut - 1 in lignes and not _ligne_de_total(ws, debut - 1):
            debut -= 1
        fin = total.ligne - 1
        if fin - debut < 1:
            continue
        for colonne in range(1, ws.max_column + 1):
            cellule = ws.cell(row=total.ligne, column=colonne)
            lettre = get_column_letter(colonne)
            trouve = _SOMME_UNE_COLONNE.match(cellule.value.replace(" ", "")) if isinstance(cellule.value, str) else None
            if trouve is None or not trouve[1].upper() == trouve[3].upper() == lettre:
                continue
            haut, bas = int(trouve[2]) - debut, int(trouve[4]) - fin
            if (haut, bas) == (0, 0) or abs(haut) > 3 or abs(bas) > 3 or any(
                    ws.cell(row=r, column=colonne).value not in (None, "") for r in range(debut, fin + 1)):
                continue
            logger.info("[xlsx-pro] total d'un modèle vide recalé : %s!%s%d", total.feuille, lettre, total.ligne)
            cellule.value = f"=SUM({lettre}{debut}:{lettre}{fin})"


def _tableaux_du_repli(poses: list[_Pose]) -> list[tuple[str, int | None, list[int]]]:
    """(feuille, ligne d'en-tête, lignes de données) de chaque tableau Markdown."""
    tableaux: dict[tuple[str, int], tuple[list[int | None], list[int]]] = {}
    for pose in poses:
        if not pose.markdown:
            continue
        entete, lignes = tableaux.setdefault((pose.feuille, pose.table), ([None], []))
        if pose.genre == "entete":
            entete[0] = pose.ligne
        elif pose.genre == "donnee":
            lignes.append(pose.ligne)
    return [(feuille, e[0], lignes) for (feuille, _), (e, lignes) in tableaux.items()]


# `=SUM(B13:B16)` : une seule colonne, sans `$` ni nom d'onglet.
_SOMME_UNE_COLONNE = re.compile(r"^=SUM\(([A-Z]{1,3})(\d+):([A-Z]{1,3})(\d+)\)$", re.IGNORECASE)

# `=B4/$B$6*100` : le numérateur et le diviseur sont dans la même colonne.
_PART_DU_TOTAL = re.compile(
    r"(?P<rapport>=(?P<colonne>[A-Z]{1,3})(?P<ligne>\d+)/\$(?P=colonne)\$)"
    r"(?P<diviseur>\d+)(?P<centiemes>\*100)?",
    re.IGNORECASE,
)
_PART_SUR_UNE_LIGNE = re.compile(rf"=(?P<numerateur>{_REF})/(?P<diviseur>\$?[A-Z]{{1,3}}\$?[1-9]\d{{0,6}})")

# Référence à une seule cellule, sans `$` ni nom d'onglet devant (« D2 »).
def _masquer_textes_excel(formule: str) -> str:
    """Deux guillemets consécutifs dans un texte Excel représentent un guillemet."""
    return re.sub(r'"[^"]*"', lambda texte: " " * len(texte[0]), formule)


_CELLULE_SIMPLE = re.compile(r"(?<![A-Za-z0-9_$!:.])([A-Z]{1,3})(\d+)(?![\d(:!])")

# Karim, vague 15. Le diviseur additionne les montants de la colonne du poste.
_PART_SUR_SOMME = re.compile(r"=(?P<col>[A-Z]{1,3})\d+/SUM\((?P=col)\d+:(?P=col)\d+\)")


def _part_sur_somme(cellule: Any) -> bool:
    return cellule.data_type == "f" and _PART_SUR_SOMME.fullmatch(_formule_compacte(cellule.value)) is not None


_DIVISION = re.compile(
    rf"^=\s*(?:ROUND\(\s*)?\(?\s*{_REF}\s*\)?\s*/\s*\(?\s*{_REF}\s*\)?\s*(?:,\s*\d+\s*\))?\s*$",
    re.IGNORECASE,
)


def _libelle_de_taux(texte: Any) -> bool:
    """« Taux honoraires », « Part (%) », « Commission », « Remise » : un
    taux. « Taux journalier (€/jour) » : un montant."""
    if not isinstance(texte, str) or "€" in texte:
        return False
    return "%" in texte or bool(re.search(
        r"\b(taux|parts?|pourcentage|commissions?|remises?|marges?)\b", texte, re.IGNORECASE
    ))


def _fraction_ou_division(cell: Any) -> bool:
    if cell.data_type == "f":
        return bool(_DIVISION.match(str(cell.value).replace(" ", ""))) or _part_sur_somme(cell)
    return _est_nombre(cell.value) and 0 <= cell.value <= 1


# `=B4/$B$8*100`, `=100*B4/B8`, `=ROUND(B4/B8*100,1)` : un taux déjà en centièmes.
_FOIS_CENT = re.compile(r"^=(?:ROUND\()?(?:100\*.+|.+\*100)(?:,\d+\))?$", re.IGNORECASE)


def _taux_deja_en_centiemes(entete: Any, cellules: list[Any]) -> bool:
    """En-tête qui dit « % » (pas « € ») et données écrites en centièmes :
    nombres de 0 à 100 dont au moins un dépasse 1, ou formules × 100."""
    if not isinstance(entete, str) or "€" in entete:
        return False
    if "%" not in entete and not re.search(r"\bpourcentage\b", entete, re.IGNORECASE):
        return False
    if not all(c.number_format in _FORMATS_NEUTRES for c in cellules):
        return False
    au_dela_de_un = False
    for cell in cellules:
        if cell.data_type == "f":
            if not _FOIS_CENT.match(str(cell.value).replace(" ", "")):
                return False
            au_dela_de_un = True
        elif _est_nombre(cell.value) and 0 <= cell.value <= 100:
            au_dela_de_un = au_dela_de_un or cell.value > 1
        else:
            return False
    return au_dela_de_un


def _format_centiemes(cellules: list[Any]) -> str:
    """« 5 » pour 5, « 5,5 » pour 5,5, « 22,5 » pour 22,456… (formule).

    Repli du taux en centièmes (conversion annulée ou non tentée) : aucun
    signe « % » sur le nombre 5, qui inviterait à taper « 6 % » (le tableur
    enregistre 0,06). L'en-tête « (%) » dit l'unité ; on tape 6.
    """
    decimales = 1 if any(c.data_type == "f" for c in cellules) else 0
    for cell in cellules:
        if _est_nombre(cell.value) and cell.value != round(cell.value):
            decimales = max(decimales, 1 if round(cell.value, 1) == cell.value else 2)
    return "0" if decimales == 0 else "0." + "0" * decimales


def _format_pourcentage(cellules: list[Any]) -> str:
    """Conserver deux décimales pour les parts dont le diviseur est une somme."""
    if any(_part_sur_somme(cell) for cell in cellules):
        return str(format_pourcentage(2))
    decimales = 1 if any(c.data_type == "f" for c in cellules) else 0
    for cell in cellules:
        if _est_nombre(cell.value):
            centiemes = round(cell.value * 100, 6)
            if centiemes != round(centiemes):
                decimales = max(decimales, 1 if round(centiemes, 1) == centiemes else 2)
    # L'espace de « 5 % » vaut aussi pour « 22,5 % » (avec « 0.0% », LibreOffice
    # écrit « 22,5% »). Affichage seul, valeur inchangée.
    return str(format_pourcentage(decimales))


def _entete_monetaire(entete: Any) -> bool:
    """« Montant HT (€) », « TTC », « TVA 20 % » : des euros. « Honoraires
    (%) », « Taux », « Jours », « Date » : non."""
    if not isinstance(entete, str):
        return False
    texte = entete.strip()
    if "€" in texte or re.search(r"\bEUR\b", texte):
        return True
    # 0.93 : « Part du CA » affichait 0,44 €.
    if re.search(r"\btaux\b|\bjours?\b|\bdates?\b|quantit|\bnombre\b|^(?:parts?|poids|proportion|ratio|pourcentage)\b",
                 texte, re.IGNORECASE):
        return False
    if "%" in texte and not re.search(r"\bTVA\b", texte, re.IGNORECASE):
        return False
    # 0.90.2 : « TVA (%) » annonce un taux (20), pas des euros ; « TVA 20 % »
    # reste une colonne de montants.
    if re.search(r"\(\s*%\s*\)", texte):
        return False
    return bool(re.search(
        r"\b(HT|TTC|TVA|montants?|prix|co[uû]ts?|honoraires|CA)\b", texte, re.IGNORECASE
    ))


def _recaler_formules_de_facturation(ws: Any, entete: int | None, lignes: list[int]) -> None:
    """Recale des calculs de TVA et de TTC quand les colonnes sont identifiables."""
    if entete is None:
        return
    colonnes: dict[str, list[int]] = {}
    for cellule in ws[entete]:
        libelle = libelle_montant_facture(cellule.value)
        if libelle is not None and _entete_monetaire(cellule.value):
            colonnes.setdefault(libelle[1].upper(), []).append(cellule.column)
    colonnes_ttc = colonnes.get("TTC", [])
    if len(colonnes_ttc) == 1:
        _recaler_rappel_du_total_ttc(ws, entete, lignes, colonnes_ttc[0])
    if set(colonnes) != {"HT", "TVA", "TTC"} or any(len(indices) != 1 for indices in colonnes.values()):
        return
    ht, tva, ttc = (colonnes[nature][0] for nature in ("HT", "TVA", "TTC"))
    lettre_tva = get_column_letter(tva)
    lettre_ttc = get_column_letter(ttc)
    colonnes_libelle = [
        cellule.column_letter for cellule in ws[entete]
        if _libelle_de_facturation(cellule.value) in ENTETES_LIBELLE_FACTURE
    ]
    libelle_tva = libelle_montant_facture(ws.cell(row=entete, column=tva).value)
    taux_affiche = libelle_tva[2] if libelle_tva else None
    lignes_de_donnees = [ligne for ligne in lignes if not _ligne_de_total(ws, ligne)]
    tva_recalee = False
    for ligne in lignes_de_donnees:
        cellule = ws.cell(row=ligne, column=ttc)
        addition = _ADDITION_DE_CELLULES.fullmatch(str(cellule.value))
        if cellule.data_type != "f" or addition is None:
            continue
        montant_ht = ws.cell(row=ligne, column=ht)
        montant_tva = ws.cell(row=ligne, column=tva)
        if any(c.data_type != "f" and not _est_nombre(c.value) for c in (montant_ht, montant_tva)):
            continue
        gauche, droite = (reference.upper() for reference in addition.groups())
        if len(colonnes_libelle) == 1 and taux_affiche and _recaler_tva_sur_libelle(
            montant_ht, montant_tva, cellule, colonnes_libelle[0], (gauche, droite), taux_affiche,
        ):
            tva_recalee = True
            continue
        if gauche.replace("$", "") == cellule.coordinate:
            gauche, droite = droite, gauche
        if gauche.replace("$", "") == montant_ht.coordinate and droite.replace("$", "") == cellule.coordinate:
            cellule.value = f"={gauche}+{droite.replace(lettre_ttc, lettre_tva, 1)}"
    if tva_recalee:
        _recaler_total_ttc_sur_deux_lignes(ws, lignes_de_donnees, tva, ttc)
    _recaler_total_ttc_decale(ws, entete, lignes, ht, tva, ttc)


def _recaler_rappel_du_total_ttc(ws: Any, entete: int, lignes: list[int], ttc: int) -> None:
    """Relie le rappel « Total TTC » à la somme du tableau qui le précède."""
    if len(lignes) < 5:
        return
    *postes, total, titre, rappel = lignes
    if postes != list(range(entete + 1, total)) or titre != total + 2 or rappel != titre + 1:
        return
    libelles = [_libelle_de_facturation(c.value) for c in ws[titre] if c.value not in (None, "")]
    if libelles != ["total ttc"] or any(c.value not in (None, "") for c in ws[total + 1]):
        return
    cellule = ws.cell(rappel, ttc)
    if any(c is not cellule and c.value not in (None, "") for c in ws[rappel]):
        return
    lettre = cellule.column_letter
    if _formule_compacte(cellule.value) != f"={lettre}{total + 1}":
        return
    somme = ws.cell(total, ttc)
    if _formule_compacte(somme.value) == f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})":
        cellule.value = f"={somme.coordinate}"


def _recaler_tva_sur_libelle(
    ht: Any, tva: Any, ttc: Any, colonne_libelle: str, termes: tuple[str, str], taux_affiche: str,
) -> bool:
    """La TVA lit le libellé et le TTC additionne ce même libellé au HT."""
    produit = _PRODUIT_DE_TVA.fullmatch(str(tva.value))
    if tva.data_type != "f" or produit is None or not _est_nombre(ht.value):
        return False
    source, taux, pourcentage = produit.groups()
    libelle = f"{colonne_libelle}{ht.row}"
    references = {terme.replace("$", "") for terme in termes}
    if source.replace("$", "").upper() != libelle or references != {libelle, ht.coordinate}:
        return False
    if Decimal(taux).scaleb(-2 if pourcentage else 0) != Decimal(taux_affiche.replace(",", ".")).scaleb(-2):
        return False
    reference_ht = source.upper().replace(colonne_libelle, ht.column_letter, 1)
    tva.value = f"={reference_ht}*{taux}{pourcentage}"
    ttc.value = f"={ht.coordinate}+{tva.coordinate}"
    return True


def _recaler_total_ttc_sur_deux_lignes(ws: Any, lignes: list[int], tva: int, ttc: int) -> None:
    """Un libellé seul « Total TTC » surmonte la somme de la colonne voisine."""
    if len(lignes) < 4 or lignes != list(range(lignes[0], lignes[-1] + 1)):
        return
    *postes, ligne_libelle, ligne_total = lignes
    libelles = [c.value for c in ws[ligne_libelle] if c.value not in (None, "")]
    if len(libelles) != 1 or _libelle_de_facturation(libelles[0]) != "total ttc":
        return
    cellules = [c for c in ws[ligne_total] if c.value not in (None, "")]
    if len(cellules) != 1 or cellules[0].column not in (tva, ttc):
        return
    (total,) = cellules
    lettre_tva = get_column_letter(tva)
    if str(total.value).upper() != f"=SUM({lettre_tva}{postes[0]}:{lettre_tva}{postes[-1]})":
        return
    if not all(ws.cell(row=ligne, column=ttc).data_type == "f" for ligne in postes):
        return
    lettre_ttc = get_column_letter(ttc)
    cible = ws.cell(row=ligne_total, column=ttc)
    if cible is not total:
        total.value = None
        cible.alignment = Alignment(horizontal='right', vertical='center')
    cible.value = f"=SUM({lettre_ttc}{postes[0]}:{lettre_ttc}{postes[-1]})"


def _recaler_total_ttc_decale(ws: Any, entete: int, lignes: list[int], ht: int, tva: int, ttc: int) -> None:
    """Recale la dernière ligne quand le TTC additionne la TVA ou les dates voisines."""
    if len(lignes) < 3 or lignes != list(range(entete + 1, lignes[-1] + 1)):
        return
    *postes, total = lignes
    if not all(
        _est_nombre(ws.cell(row, ht).value) and ws.cell(row, ttc).data_type == "f"
        and ws.cell(row, tva).data_type == "f"
        for row in postes
    ):
        return
    def somme(colonne: int) -> str:
        lettre = get_column_letter(colonne)
        return f"=SUM({lettre}{postes[0]}:{lettre}{postes[-1]})"

    cellules = {
        c.column: str(c.value).strip().upper()
        for c in ws[total]
        if c.value is not None and str(c.value).strip() not in {"", "-", "–"}
    }
    # Le libellé a pris la place du HT et poussé sa somme sous la TVA.
    # Le TTC déjà aligné confirme la plage, la colonne des missions doit être libre.
    if cellules == {ht: "TOTAL", tva: somme(ht), ttc: somme(ttc)}:
        libelles = [c.column for c in ws[entete] if _libelle_de_facturation(c.value) in ENTETES_LIBELLE_FACTURE]
        if len(libelles) == 1 and ws.cell(total, libelles[0]).value in (None, ""):
            ws.cell(total, libelles[0]).value = ws.cell(total, ht).value
            ws.cell(total, ht).value = somme(ht)
            ws.cell(total, tva).value = None
        return

    # Le TTC peut additionner les dates de la colonne suivante. La ligne
    # de total et les deux autres montants doivent confirmer la plage.
    echeance = ttc + 1
    if ttc < ws.max_column and cellules.get(ttc) == somme(echeance):
        libelles = [c.column for c in ws[entete] if _libelle_de_facturation(c.value) in ENTETES_LIBELLE_FACTURE]
        total_ht = ws.cell(total, ht).value
        if (
            len(libelles) == 1 and cellules.get(libelles[0]) in {"TOTAL", "TOTAL TTC"}
            and _libelle_de_facturation(ws.cell(entete, echeance).value) == "échéance"
            and cellules.get(echeance, "").strip("-") == ""
            and _est_nombre(total_ht)
            and Decimal(str(total_ht)) == sum(Decimal(str(ws.cell(ligne, ht).value)) for ligne in postes)
            and cellules.get(tva) == somme(tva)
        ):
            ws.cell(total, ht).value = somme(ht)
            ws.cell(total, ttc).value = somme(ttc)
        return
    if cellules.get(ttc) != somme(tva):
        return
    if len(cellules) == 1:
        ws.cell(total, ttc).value = somme(ttc)
        return

    # Dans la ligne « Total TTC », les trois sommes sont décalées d'une
    # colonne et l'échéance lit le total de TVA comme si c'était une date.
    libelles = [colonne for colonne, valeur in cellules.items() if valeur == "TOTAL TTC"]
    if len(libelles) != 1 or len(cellules) != 5:
        return
    (libelle,) = libelles
    if cellules.get(ht) != somme(libelle) or cellules.get(tva) != somme(ht):
        return
    echeances = [
        colonne for colonne, valeur in cellules.items()
        if valeur == f"={get_column_letter(tva)}{total}"
        and _libelle_de_facturation(ws.cell(entete, colonne).value).startswith("échéance")
    ]
    if len(echeances) == 1:
        for colonne in (ht, tva, ttc):
            ws.cell(total, colonne).value = somme(colonne)
        ws.cell(total, echeances[0]).value = None


#: Taux de TVA français, pour une TVA dont le taux change d'une ligne à l'autre.
_TAUX_FRANCAIS = (0.2, 0.1, 0.055, 0.021)


def _tva_par_ligne(
    ws: Any, entete: int | None, lignes: list[int], valeurs: dict[int, list[Any]], cible: int
) -> list[str] | None:
    """Une formule par ligne pour une colonne « TVA » écrite en chiffres.

    Camille, sixième vague (Synthetic, essai 3) : 20 % et 10 % selon les
    lignes, `E4=12.48`, `E5=4.8` en nombres ; à taux unique le repli pose
    déjà `=D4*0.2`. Seulement quand c'est certain : en-tête « TVA » (sans
    « taux » ni « % ») ; une seule colonne « HT » à gauche où, sur chaque
    ligne, la valeur est au centime le HT fois un seul des taux 20, 10, 5,5
    ou 2,1 %. `ROUND(…,2)` quand le produit n'est pas déjà au centime, pour
    que le résultat recalculé reste celui du modèle. Sinon None.
    """
    if entete is None:
        return None

    def texte(colonne: int) -> str:
        return str(ws.cell(row=entete, column=colonne).value or "")

    titre = texte(cible)
    if not re.search(r"\bTVA\b", titre, re.IGNORECASE) or re.search(r"taux|%", titre, re.IGNORECASE):
        return None
    cibles = valeurs[cible]
    if not all(_est_nombre(v) and v > 0 and abs(v - round(v, 2)) < 1e-9 for v in cibles):
        return None
    trouvees: list[list[str]] = []
    for source in range(1, cible):
        if not re.search(r"\bHT\b", texte(source)):
            continue
        hts = valeurs[source]
        if not all(_est_nombre(x) and x > 0 for x in hts):
            continue
        lettre = get_column_letter(source)
        formules: list[str] = []
        for ligne, x, v in zip(lignes, hts, cibles, strict=True):
            taux = [t for t in _TAUX_FRANCAIS if round(x * t + 1e-9, 2) == round(v, 2)]
            if len(taux) != 1:
                break
            produit = f"{lettre}{ligne}*{taux[0]}"
            formules.append(f"={produit}" if abs(x * taux[0] - v) < 1e-9 else f"=ROUND({produit},2)")
        else:
            trouvees.append(formules)
    return trouvees[0] if len(trouvees) == 1 else None


def _relation_de_colonne(
    valeurs: dict[int, list[Any]], cible: int, aujourdhui: datetime.datetime
) -> str | None:
    """La formule (gabarit `{l}` pour la ligne) qui redonne chaque valeur
    de la colonne `cible` à partir des colonnes à sa gauche, ou None."""
    cibles = valeurs[cible]
    lettre = get_column_letter
    nombres = {c: v for c, v in valeurs.items() if c < cible and all(_est_nombre(x) for x in v)}
    dates = {c: v for c, v in valeurs.items() if c < cible and all(_est_date(x) for x in v)}

    if all(_est_date(v) for v in cibles):
        for a, va in sorted(dates.items()):
            ecarts = {(c - x).days for c, x in zip(cibles, va, strict=True)}
            if len(ecarts) == 1 and (k := ecarts.pop()):
                return f"={lettre(a)}{{l}}{'+' if k > 0 else '-'}{abs(k)}"
        return None
    if not all(_est_nombre(v) for v in cibles):
        return None

    def tient(calcul: Any, *colonnes: list[Any], marge: float | None = None) -> bool:
        for *xs, cible_lue in zip(*colonnes, cibles, strict=True):
            valeur = calcul(*xs)
            if marge is not None:
                if abs(valeur - cible_lue) > marge:
                    return False
            elif round(valeur, 2) != round(cible_lue, 2):
                return False
        return True

    cles = sorted(nombres)
    for i, a in enumerate(cles):
        for b in cles[i + 1:]:
            va, vb = nombres[a], nombres[b]
            A, B = lettre(a), lettre(b)
            somme_utile = any(va) and any(vb)
            produit_utile = any(x != 1 for x in va) and any(y != 1 for y in vb)
            essais = []
            if somme_utile:
                essais += [
                    (f"={A}{{l}}+{B}{{l}}", lambda x, y: x + y),
                    (f"={A}{{l}}-{B}{{l}}", lambda x, y: x - y),
                    (f"={B}{{l}}-{A}{{l}}", lambda x, y: y - x),
                ]
            if produit_utile:
                essais += [
                    (f"={A}{{l}}*{B}{{l}}", lambda x, y: x * y),
                    (f"={A}{{l}}*{B}{{l}}/100", lambda x, y: x * y / 100),
                ]
            for gabarit, calcul in essais:
                if tient(calcul, va, vb):
                    return gabarit
    for a in cles:
        if not any(nombres[a]):
            continue
        for taux in _TAUX_DE_TVA:
            if tient(lambda x, t=taux: x * t, nombres[a]):
                return f"={lettre(a)}{{l}}*{taux}"

    if all(isinstance(c, int) and c >= 0 for c in cibles):
        for a, va in sorted(dates.items()):
            if tient(lambda x: (aujourdhui - x).days, va, marge=1):
                return f"=TODAY()-{lettre(a)}{{l}}"
        cles_dates = sorted(dates)
        for i, a in enumerate(cles_dates):
            for b in cles_dates[i + 1:]:
                if tient(lambda x, y: (y - x).days, dates[a], dates[b], marge=0):
                    return f"={lettre(b)}{{l}}-{lettre(a)}{{l}}"
    return None


def _cellule_de(wb: Any, feuille: str, reference: str) -> Any:
    for nom, c1, l1, _c2, _l2 in references_de(reference, feuille):
        if nom in wb.sheetnames:
            return wb[nom].cell(row=l1, column=c1)
    return None


def _cellule_date(cell: Any) -> bool:
    if cell is None:
        return False
    if _est_date(cell.value):
        return True
    return bool(cell.data_type == "f" and cell.number_format == _FORMAT_DATE)


def _format_du_resultat(wb: Any, feuille: str, formule: str) -> str | None:
    """Le format qu'affiche le calcul d'une formule posée sans format."""
    ecart = _ECART_DE_DATES.match(formule)
    if ecart and _cellule_date(_cellule_de(wb, feuille, "=" + ecart.group(2))):
        return "0"
    if _FONCTION_DE_DATE.match(formule):
        return _FORMAT_DATE
    delai = _DATE_PLUS_DELAI.match(formule)
    if delai and _cellule_date(_cellule_de(wb, feuille, "=" + delai.group(1))):
        # Date + délai (=D4+30, =B4+C4) ou simple renvoi (=D4) ; une
        # date moins une date est un écart, traité plus haut.
        termes = re.findall(_REF, delai.group(2) or "", re.IGNORECASE)
        if not any(_cellule_date(_cellule_de(wb, feuille, "=" + t)) for t in termes):
            return _FORMAT_DATE
    references = [
        wb[nom].cell(row=l1, column=c1)
        for nom, c1, l1, _c2, _l2 in references_de(formule, feuille)
        if nom in wb.sheetnames
    ]
    if _MIN_MAX.match(formule):
        # 0.93 : `=MAX(0,Paramètres!$B$4-C4)`, les jours de retard d'un impayé, s'affichait « 04/02/1900 ».
        if any(_cellule_date(_cellule_de(wb, feuille, "=" + e[1])) for e in _ECART_DANS_LE_CALCUL.finditer(formule)):
            return "0"
        if references and all(_cellule_date(c) for c in references):
            return _FORMAT_DATE
    if "/" in formule or any(_cellule_date(c) for c in references):
        return None
    for cell in references:
        if "€" in cell.number_format:
            # « 48 €/h » multiplié par des heures donne des euros.
            return str(cell.number_format) if re.search(r'€"$', cell.number_format) else FORMAT_EUROS_CENTIMES
    return None


def _cellules_de_donnees(wb: Any, poses: list[_Pose]) -> set[tuple[str, int, int]]:
    """Cellules qui portent une donnée : non vides d'une ligne de données,
    ou nombres d'une ligne d'en-tête (« | TJM HT | 750 | »)."""
    donnees: set[tuple[str, int, int]] = set()
    for pose in poses:
        ws = wb[pose.feuille]
        for colonne in range(1, ws.max_column + 1):
            valeur = ws.cell(row=pose.ligne, column=colonne).value
            if valeur in (None, ""):
                continue
            if pose.genre == "donnee" or (
                isinstance(valeur, (int, float)) and not isinstance(valeur, bool)
            ):
                donnees.add((pose.feuille, pose.ligne, colonne))
    return donnees


def _echeances_et_total_une_ligne_trop_bas(formules: list[tuple[Any, Any]]) -> bool:
    """Inventaire de Bruno, les échéances visent la ligne suivante et le total se lit lui-même."""
    dates: list[int] = []
    plages: list[tuple[Any, re.Match[str]]] = []
    feuille = formules[0][0]
    for ws, cellule in formules:
        if ws is not feuille:
            return False
        formule = str(cellule.value).replace(" ", "").upper()
        if date := re.fullmatch(r"=EDATE\(([A-Z]{1,3})(\d{1,7}),\d+\)", formule):
            colonne = column_index_from_string(date[1])
            if (int(date[2]) != cellule.row + 1 or colonne > ws.max_column
                    or not _est_date(ws.cell(cellule.row, colonne).value)):
                return False
            dates.append(cellule.row)
        elif plage := re.fullmatch(r"=(SUM|COUNTA|AVERAGE)\(([A-Z]{1,3})(\d{1,7}):\2(\d{1,7})\)", formule):
            plages.append((cellule, plage))
        else:
            return False
    if len(dates) < 2 or dates != list(range(dates[0], dates[-1] + 1)):
        return False
    total = dates[-1] + 1
    if not _ligne_de_total(feuille, total):
        return False
    # Un indicateur déjà juste interdit de décaler toutes les formules.
    somme_circulaire = False
    for cellule, plage in plages:
        if int(plage[3]) != dates[0] + 1 or int(plage[4]) != total:
            return False
        if cellule.row == total and plage[1] == "SUM" and plage[2] == cellule.column_letter:
            if not all(_est_nombre(feuille.cell(i, cellule.column).value) for i in dates):
                return False
            somme_circulaire = True
    return somme_circulaire


def _lignes_du_modele(poses: list[_Pose], decalage: int, ecart: int | None) -> dict[str, dict[int, int]]:
    """Pour chaque onglet, la ligne que le modèle a comptée -> celle de la feuille. Vide quand le décalage est le même partout."""
    if ecart is None:
        return {}
    lignes: dict[str, dict[int, int]] = {}
    for feuille in {p.feuille for p in poses}:
        siennes = sorted((p for p in poses if p.feuille == feuille and p.markdown), key=lambda p: p.ligne)
        comptees: dict[int, int] = {}
        modele, precedente = 0, None
        for pose in siennes:
            if precedente is None:
                modele = pose.ligne - decalage
            elif pose.table == precedente.table:
                modele += pose.ligne - precedente.ligne
            elif pose.genre != "entete":
                continue  # le titre posé entre deux tableaux n'a pas de numéro dans le Markdown
            else:
                modele += 1 + (ecart if pose.ligne > precedente.ligne + 1 else 0)
            comptees[modele], precedente = pose.ligne, pose
        lignes[feuille] = comptees
    return lignes


def _renumeroter(formule: str, feuille: str, lignes: dict[str, dict[int, int]]) -> str:
    """Chaque ligne citée retrouve la sienne, sur l'onglet qu'elle nomme."""
    try:
        jetons = Tokenizer(formule).items
    except Exception:  # noqa: BLE001 - une formule illisible se dira au contrôle
        return formule

    def remplacer(texte: str) -> str:
        onglet, separe, plage = texte.rpartition("!")
        nom = onglet[1:-1].replace("''", "'") if onglet.startswith("'") else onglet or feuille
        comptees = lignes.get(nom)
        if not comptees:
            return texte

        def ligne(m: re.Match[str]) -> str:
            numero = int(m[2])
            proche = max((c for c in comptees if c <= numero), default=min(comptees))
            return f"{m[1]}{max(1, comptees[proche] + numero - proche)}"
        return onglet + separe + re.sub(r"(\$?[A-Za-z]{1,3}\$?)(\d+)", ligne, plage)

    return "=" + "".join(remplacer(j.value) if j.type == Token.OPERAND and j.subtype == Token.RANGE else j.value for j in jetons)


def _score_des_references(
    formule: str,
    feuille: str,
    ligne: int,
    colonne: int,
    donnees: set[tuple[str, int, int]],
    feuilles: list[str],
) -> float:
    score = 0.0
    for nom, c1, l1, c2, l2 in references_de(formule, feuille):
        if nom not in feuilles:
            continue
        cellules = [(nom, lig, col) for lig in range(l1, l2 + 1) for col in range(c1, c2 + 1)]
        if not cellules or len(cellules) > 2000:
            continue
        if (feuille, ligne, colonne) in cellules:
            continue  # 0.94 : un total qui s'additionne lui-même ne vise jamais juste
        score += sum(1 for c in cellules if c in donnees) / len(cellules)
        if nom == feuille and l1 == l2 == ligne:
            score += 1
    return score
