"""
THERESE v2 - Excel Generator Skill

Génère des fichiers Excel (.xlsx) avec le style Synoptia.
Approche code-execution avec fallback parser legacy.
"""

import datetime
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.skills.base import FileFormat, SkillParams, SkillResult
from app.services.skills.code_executor import (
    CodeGenSkill,
    LivrableInexploitable,
)
from app.services.skills.formules_tableur import (
    decaler_lignes,
    formule_dangereuse,
    lire_nombre,
    references_de,
    reparer_classeur,
    traduire_formule,
    verifier_classeur,
)
from openpyxl import Workbook
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.utils import get_column_letter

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
        """Instructions pour le LLM : générer du code Python openpyxl."""
        return """
## Instructions pour génération de fichier Excel

Tu dois générer un **bloc de code Python** complet utilisant la bibliothèque `openpyxl`.
Le code sera exécuté dans un environnement sandboxé avec les variables suivantes pré-injectées :
- `output_path` (str) : chemin où sauvegarder le fichier .xlsx
- `title` (str) : sujet demandé par l'utilisateur (utilise-le comme inspiration, mais génère un titre professionnel et pertinent, PAS le prompt brut)
- `SYNOPTIA_COLORS` (dict) : palette de couleurs Synoptia

### Imports disponibles
openpyxl (Workbook, Font, PatternFill, Alignment, Border, Side, BarChart, LineChart, PieChart, Reference, get_column_letter), datetime, json, re, math, Decimal

### Règles impératives
1. **Formules Excel** : utilise des formules Excel natives (=SUM, =AVERAGE, =IF, =VLOOKUP), en anglais et avec des virgules (=SUM(B2:B5), jamais =SOMME(B2;B5)). Ne JAMAIS calculer en Python et écrire le résultat. Excel doit pouvoir recalculer.
2. **Multi-onglets** : crée plusieurs feuilles si le contenu le justifie (ex: Données, Résumé, Graphiques)
3. **Graphiques** : utilise openpyxl.chart (BarChart, LineChart, PieChart) pour visualiser les données quand c'est pertinent
4. **Formatage nombres** :
   - Monétaire : `cell.number_format = '#,##0.00 €'`
   - Pourcentages : `cell.number_format = '0.0%'`
   - Négatifs entre parenthèses : `cell.number_format = '#,##0.00;(#,##0.00)'`
5. **Couleurs financières** :
   - Bleu (inputs utilisateur) : `Font(color="3B82F6")`
   - Noir (formules calculées) : `Font(color="1A1A2E")`
   - Vert (liens entre feuilles) : `Font(color="22C55E")`
6. **Style header** : fond `PatternFill(start_color="0F1E6D", fill_type="solid")`, texte `Font(bold=True, color="E6EDF7")`
7. **Alternance lignes** : une ligne sur deux avec fond `PatternFill(start_color="F5F7FA", fill_type="solid")`
8. **Auto-fit colonnes** : ajuster la largeur des colonnes au contenu
9. **Footer** : dernière ligne = "Rédigé avec l’IA de THÉRÈSE" en italique gris
10. **Finir par** : `wb.save(output_path)`

**RÈGLE ABSOLUE** : Si les données demandées ne sont pas présentes dans le contexte fourni (contacts, projets, fichiers joints), NE PAS inventer de données. Générer à la place un modèle de tableau avec des en-têtes appropriés et des exemples de lignes clairement marquées comme "[Exemple - à remplacer]". Mentionner dans une cellule colorée : "Données non disponibles - modèle vierge fourni".

**INTERDIT** : Ne pas ajouter de bloc récapitulatif (Sujet / Action / Date) après le fichier. Le code se termine par `wb.save(output_path)`.

### Structure du code

```python
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import get_column_letter

wb = Workbook()
ws = wb.active
ws.title = "Données"

# ... construction du tableur ...

wb.save(output_path)
```

Génère UNIQUEMENT le bloc ```python``` avec le code complet. Pas d'explication avant ou après.
"""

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
- Une formule s'écrit en anglais avec des virgules : =SUM(B2:B5), =IF(C2>0,B2/C2,0), jamais =SOMME(B2;B5)
- Dans une formule, la ligne d'en-tête du tableau est la ligne 1 et la première ligne de données la ligne 2 ; une ligne vide entre deux tableaux d'un même onglet compte aussi pour une ligne

NE génère PAS de code Python. Écris directement les tableaux de données.
"""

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
        tables = self._parse_markdown_tables(params.content)
        if not tables:
            # Revue 30/08 : sans tableau compris, le repli inventait les
            # colonnes A/B/C et livrait un classeur vide. Échec franc.
            raise LivrableInexploitable(
                "le contenu produit n'est pas exploitable (aucun tableau de données)"
            )

        wb = Workbook()
        noms_pris: set[str] = set()
        feuilles: list[list[dict[str, Any]]] = []
        for data in tables:
            if data.get("_suite") and feuilles:
                feuilles[-1].append(data)
            else:
                feuilles.append([data])
        poses: list[_Pose] = []
        for index, groupe in enumerate(feuilles):
            nom = self._nom_onglet(str(groupe[0].get("title") or "Données"), noms_pris)
            if index == 0:
                ws = wb.active
                assert ws is not None
                ws.title = nom
            else:
                ws = wb.create_sheet(nom)
            poses.extend(self._ecrire_feuille(ws, groupe, params.title))

        self._recaler_formules(wb, poses)
        self._formules_pour_les_totaux(wb, poses)
        for ws in wb.worksheets:
            self._auto_fit_columns(ws)
        # Sans valeur en cache, demander au tableur de tout recalculer.
        wb.calculation.fullCalcOnLoad = True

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
        brut = brut[:31]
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

        Un `## Titre` ouvre un onglet (contrat du prompt ; Soso finding 1).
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

        lignes = [ligne.strip() for ligne in content.strip().split("\n")]
        de_tableau = [self._ligne_de_tableau(lignes, i) for i in range(len(lignes))]

        tables: list[dict[str, Any]] = []
        titre = "Données"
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
                "_styles_entete": styles,
                "_styles": [],
            }
            tables.append(table)
            return table

        for i, ligne in enumerate(lignes):
            if ligne.startswith("## "):
                titre = ligne[3:].strip() or "Données"
                onglet_ouvert = False
                dans_tableau = False
                ecart = False
                courant = None
                continue
            if self._ligne_de_separation(ligne):
                # La ligne d'au-dessus était l'en-tête d'un tableau collé au
                # précédent : elle quitte les données de celui-ci.
                if dans_tableau and courant is not None and courant["rows"]:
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
            cellules = _decouper_ligne(ligne)
            if not cellules or not any(cellules):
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
        return tables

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
        self, ws: Any, tables: list[dict[str, Any]], title: str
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
        """
        # Styles
        header_fill = PatternFill(start_color=SYNOPTIA_COLORS["header_bg"],
                                  end_color=SYNOPTIA_COLORS["header_bg"],
                                  fill_type="solid")
        header_font = Font(name="Outfit", size=11, bold=True,
                          color=SYNOPTIA_COLORS["header_text"])
        data_font = Font(name="Inter", size=10)
        data_font_bold = Font(name="Inter", size=10, bold=True)
        formula_font = Font(name="Inter", size=10, color=SYNOPTIA_COLORS["formula_black"])
        formula_font_bold = Font(name="Inter", size=10, bold=True,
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
        title_cell.value = tables[0].get("title", title) if tables else title
        title_cell.font = Font(name="Outfit", size=16, bold=True,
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
                            right_align if isinstance(value, (int, float)) else left_align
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
        ws.cell(row=footer_row, column=1).font = Font(name="Inter", size=8, italic=True,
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
        """Choisit le décalage des formules Markdown : 0 ou +2 lignes.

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
        scores = {}
        for decalage in (2, 0):
            score = 0.0
            for ws, cell in formules:
                score += _score_des_references(
                    decaler_lignes(cell.value, decalage), ws.title, cell.row,
                    donnees, wb.sheetnames,
                )
            scores[decalage] = score
        choisi = 0 if scores[0] > scores[2] else 2
        logger.info("[xlsx-pro] repli : formules recalées de %d ligne(s) (%s)", choisi, scores)
        if choisi:
            for _ws, cell in formules:
                cell.value = decaler_lignes(cell.value, choisi)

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

    def controler_livrable(self, chemin: Path, *, du_code: bool) -> list[str]:
        """Répare (chemin code) puis vérifie le classeur avant l'annonce."""
        erreurs: list[str] = []
        if du_code:
            erreurs.extend(reparer_classeur(chemin))
        erreurs.extend(verifier_classeur(chemin))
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


@dataclass
class _Pose:
    """Une ligne posée par le repli : feuille, numéro, genre, tableau."""

    feuille: str
    ligne: int
    genre: str  # "entete" ou "donnee"
    table: int
    markdown: bool


def _decouper_ligne(ligne: str) -> list[str]:
    """Cellules d'une ligne de tableau : tolère l'absence de `|` au début
    comme à la fin, respecte `\\|` dans une cellule."""
    ligne = ligne.strip()
    if ligne.startswith("|"):
        ligne = ligne[1:]
    if ligne.endswith("|") and not ligne.endswith("\\|"):
        ligne = ligne[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", ligne)]


def _date_a_la_francaise(texte: str) -> datetime.datetime | None:
    """« 07/10/2026 » -> 7 octobre 2026 (relance 0.91 : restait un texte,
    impossible à trier ni à soustraire). Date impossible ou sans année :
    texte, inchangé."""
    trouve = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", texte)
    if not trouve:
        return None
    jour, mois, annee = (int(g) for g in trouve.groups())
    try:
        return datetime.datetime(annee, mois, jour)
    except ValueError:
        return None


def _valeur_de_cellule(texte: str) -> tuple[Any, dict[str, Any]]:
    """Valeur et style d'une cellule Markdown.

    `**Total**` -> « Total » en gras ; « 1 500 € », « 50 % », « 0,2 » ->
    nombres avec leur format ; « 04100 » reste un texte (B-797) ; une
    formule est gardée telle quelle (traduite et recalée à la pose).
    """
    style: dict[str, Any] = {}
    brut = texte.strip()
    gras = re.fullmatch(r"(\*\*|__)(.+?)\1", brut)
    if gras:
        brut = gras.group(2).strip()
        style["gras"] = True
    brut = re.sub(r"\*\*(.+?)\*\*", r"\1", brut)
    if brut.startswith("=") and len(brut) > 1:
        return brut, style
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


def _score_des_references(
    formule: str,
    feuille: str,
    ligne: int,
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
        score += sum(1 for c in cellules if c in donnees) / len(cellules)
        if nom == feuille and l1 == l2 == ligne:
            score += 1
    return score
