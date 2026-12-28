"""
THERESE v2 - CRM Import Service

Multi-format import for CRM data (CSV, Excel, JSON).
Part of the "Local First" architecture.
"""

import csv
import io
import json
import logging
import math
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Literal

from app.models.entities import Contact, Deliverable, Project, generate_uuid
from app.models.schemas import adresse_unique_valide, perimetre_normalise
from app.services.crm_utils import (
    DELIVERABLE_STATUS_MAP,
    PROJECT_STATUS_MAP,
    cle_de_statut,
    etape_depuis_cellule,
    etiquettes_ecartees,
    etiquettes_lues,
)
from app.services.formules_tableur import neutraliser_formule
from app.services.import_clients import (
    champ_de_la_fiche,
    champ_de_passage,
    completer,
    rang_de_l_entete,
    rapprocher,
    sans_appauvrir,
)
from app.services.scoring import calculate_base_score
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)


ImportFormat = Literal["csv", "xlsx", "json"]


@dataclass
class ImportError:
    """Error encountered during import."""
    row: int
    column: str | None
    message: str
    data: dict | None = None


@dataclass
class ImportResult:
    """Result of an import operation."""
    success: bool
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[ImportError] = field(default_factory=list)
    total_rows: int = 0

    @property
    def message(self) -> str:
        """Human-readable summary."""
        # B-1278 : un signalement (cellule écartée) ne fait pas oublier ce qui
        # a été enregistré ; le message compte toujours les lignes.
        bilan = f"{self.created} créés, {self.updated} mis à jour, {self.skipped} ignorés"
        # B-1289 : rien lu (fichier illisible) n'est pas un import terminé.
        if not self.success and self.total_rows == 0 and self.errors:
            return f"Import impossible : {self.errors[0].message}"
        if self.success:
            return f"Import terminé : {bilan}"
        return f"Import terminé avec {len(self.errors)} signalement(s) : {bilan}, sur {self.total_rows} lignes"


@dataclass
class ImportPreview:
    """Preview of import before execution."""
    total_rows: int
    sample_rows: list[dict]
    detected_columns: list[str]
    column_mapping: dict[str, str]
    validation_errors: list[ImportError]
    can_import: bool


# ============================================================
# Column Mappings
# ============================================================

# Flexible column name mappings (source -> internal)
CONTACT_COLUMN_MAPPING = {
    # ID
    "id": "id",
    "ID": "id",
    "identifiant": "id",
    # First name
    "first_name": "first_name",
    "prenom": "first_name",
    "Prenom": "first_name",
    "prénom": "first_name",
    "Prénom": "first_name",
    "firstname": "first_name",
    "FirstName": "first_name",
    # Last name
    "last_name": "last_name",
    "nom": "last_name",
    "Nom": "last_name",
    "lastname": "last_name",
    "LastName": "last_name",
    # Company
    "company": "company",
    "entreprise": "company",
    "Entreprise": "company",
    "societe": "company",
    "Societe": "company",
    "société": "company",
    "Société": "company",
    # Email
    "email": "email",
    "Email": "email",
    "e-mail": "email",
    "E-mail": "email",
    "courriel": "email",
    # Phone
    "phone": "phone",
    "telephone": "phone",
    "Telephone": "phone",
    "téléphone": "phone",
    "Téléphone": "phone",
    "tel": "phone",
    "Tel": "phone",
    # Address
    "address": "address",
    "adresse": "address",
    "Adresse": "address",
    # Stage
    "stage": "stage",
    "Stage": "stage",
    "etape": "stage",
    "Etape": "stage",
    # Score
    "score": "score",
    "Score": "score",
    # Source
    "source": "source",
    "Source": "source",
    "origine": "source",
    # Tags
    "tags": "tags",
    "Tags": "tags",
    "etiquettes": "tags",
    # Notes
    "notes": "notes",
    "Notes": "notes",
    "commentaires": "notes",
    "remarques": "notes",
    # Long-term state exported by THERESE
    "extra_data": "extra_data",
    "Donnees supplementaires": "extra_data",
    "last_interaction": "last_interaction",
    "Derniere interaction": "last_interaction",
    "next_follow_up": "next_follow_up",
    "Prochaine relance": "next_follow_up",
    "rgpd_base_legale": "rgpd_base_legale",
    "Base legale RGPD": "rgpd_base_legale",
    "rgpd_date_collecte": "rgpd_date_collecte",
    "Date collecte RGPD": "rgpd_date_collecte",
    "rgpd_date_expiration": "rgpd_date_expiration",
    "Date expiration RGPD": "rgpd_date_expiration",
    "rgpd_consentement": "rgpd_consentement",
    "Consentement RGPD": "rgpd_consentement",
    "purge_excluded": "purge_excluded",
    "Exclu purge RGPD": "purge_excluded",
    "scope": "scope",
    "Perimetre": "scope",
    "scope_id": "scope_id",
    "ID perimetre": "scope_id",
    "created_at": "created_at",
    "Date creation": "created_at",
    "updated_at": "updated_at",
    "Date modification": "updated_at",
}

PROJECT_COLUMN_MAPPING = {
    # ID
    "id": "id",
    "ID": "id",
    # Name
    "name": "name",
    "Name": "name",
    "nom": "name",
    "Nom": "name",
    "titre": "name",
    "Titre": "name",
    # Description
    "description": "description",
    "Description": "description",
    # Contact ID
    "contact_id": "contact_id",
    "ContactID": "contact_id",
    "ClientID": "contact_id",
    "client_id": "contact_id",
    "ID Contact": "contact_id",
    # Status
    "status": "status",
    "Status": "status",
    "statut": "status",
    "Statut": "status",
    # Budget
    "budget": "budget",
    "Budget": "budget",
    # Notes
    "notes": "notes",
    "Notes": "notes",
    # Tags
    "tags": "tags",
    "Tags": "tags",
}

DELIVERABLE_COLUMN_MAPPING = {
    # ID
    "id": "id",
    "ID": "id",
    # Project ID
    "project_id": "project_id",
    "ProjectID": "project_id",
    "ID Projet": "project_id",
    # Title
    "title": "title",
    "Title": "title",
    "titre": "title",
    "Titre": "title",
    "nom": "title",
    "Nom": "title",
    # Description
    "description": "description",
    "Description": "description",
    # Status
    "status": "status",
    "Status": "status",
    "statut": "status",
    "Statut": "status",
    # Due date
    "due_date": "due_date",
    "DueDate": "due_date",
    "Date echeance": "due_date",
    "echeance": "due_date",
}


# ============================================================
# Parsing Helpers
# ============================================================


def _detect_format(content: bytes, filename: str | None = None) -> ImportFormat:
    """Detect file format from content or filename."""
    if filename:
        if filename.endswith(".csv"):
            return "csv"
        elif filename.endswith(".xlsx") or filename.endswith(".xls"):
            return "xlsx"
        elif filename.endswith(".json"):
            return "json"

    # Try to detect from content
    try:
        content.decode("utf-8")
        # Check if JSON
        stripped = content.strip()
        if stripped.startswith(b"[") or stripped.startswith(b"{"):
            return "json"
        return "csv"
    except UnicodeDecodeError:
        return "xlsx"


def _rang_de_l_entete(lignes: list[Any]) -> int:
    """0.93 : « MES CLIENTS 2026 » au-dessus du tableau faisait refuser tout le classeur."""
    connues = {**DELIVERABLE_COLUMN_MAPPING, **PROJECT_COLUMN_MAPPING, **CONTACT_COLUMN_MAPPING}
    rang: int = rang_de_l_entete(lignes, lambda case: _colonne_interne(case.strip(), connues) is not None)
    return rang


def _titres_clients(titres: list[str], mapping: dict[str, str]) -> list[str]:
    """Deux colonnes « Véhicule » doivent rester distinctes avant de construire les dictionnaires."""
    pris = set(titres)
    rang: dict[str, int] = {}
    resultat = []
    for titre in titres:
        if titre.strip() and titre in rang and not (_colonne_interne(titre, mapping) or champ_de_la_fiche(titre)):
            while True:
                rang[titre] += 1
                nom = f"{titre} ({rang[titre]})"
                if nom not in pris:
                    break
            pris.add(nom)
            resultat.append(nom)
        else:
            rang[titre] = 1
            resultat.append(titre)
    return resultat


def _parse_csv(content: bytes, *, contacts: dict[str, str] | None = None) -> list[dict]:
    """Parse CSV content to list of dicts."""
    text = ""
    # B-1149 : latin-1 accepte tous les octets et masquerait Windows-1252.
    for encoding in ["utf-8-sig", "utf-8", "cp1252", "latin-1"]:
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Impossible de décoder le fichier CSV")

    # B-1336 : Excel en français sépare par des points-virgules ; le
    # séparateur le plus fréquent de la ligne d'en-tête est retenu.
    entete = text.lstrip("\ufeff").splitlines()[0] if text.strip() else ""
    separateur = max((",", ";", "\t"), key=entete.count) if entete else ","
    lignes = text.lstrip("\ufeff").splitlines(keepends=True)
    if (rang := _rang_de_l_entete(list(csv.reader(lignes[:10], delimiter=separateur)))):
        # 0.93 : un titre au-dessus du tableau ne tient pas lieu d'en-tête.
        separateur = max((",", ";", "\t"), key=lignes[rang].count)
        text = "".join(lignes[rang:])
    reader = csv.DictReader(io.StringIO(text), delimiter=separateur)
    if contacts is not None and reader.fieldnames:
        reader.fieldnames = _titres_clients(list(reader.fieldnames), contacts)
    # B-551 (05/09/2026) : une ligne plus longue que l'en-tête range ses
    # valeurs excédentaires sous la clé None (comportement de DictReader).
    # Cette clé cassait l'aperçu d'import (detected_columns exige des chaînes)
    # alors que l'import réel l'ignorait : les deux digèrent le même fichier.
    return [
        {cle: valeur for cle, valeur in ligne.items() if cle is not None}
        for ligne in reader
    ]


def _parse_xlsx(content: bytes, sheet_name: str | None = None, *, contacts: dict[str, str] | None = None) -> list[dict]:
    """Parse Excel content to list of dicts."""
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)

    if sheet_name and sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
    else:
        ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    rang = _rang_de_l_entete(rows)
    if contacts is None:
        headers = [str(h).strip() if h else f"col_{i}" for i, h in enumerate(rows[rang])]
    else:
        headers = _titres_clients([str(h).strip() if h is not None else "" for h in rows[rang]], contacts)
    data = []

    for row in rows[rang + 1:]:
        if all(cell is None for cell in row):
            continue
        row_dict = {}
        for i, cell in enumerate(row):
            if i < len(headers):
                row_dict[headers[i]] = cell
        data.append(row_dict)

    return data


def _parse_json(content: bytes) -> list[dict]:
    """Parse JSON content to list of dicts."""
    # B-1326 : pas de message technique anglais à l'écran.
    try:
        # B-1339 : « utf-8-sig » accepte le BOM qu'ajoutent des outils Windows.
        data = json.loads(content.decode("utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise ValueError("Fichier JSON illisible : encodage UTF-8 attendu.") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Fichier JSON illisible (ligne {exc.lineno}, colonne {exc.colno}).") from exc
    if isinstance(data, dict):
        # Check for nested structure
        if "contacts" in data:
            data = data["contacts"]
        elif "projects" in data:
            data = data["projects"]
        elif "deliverables" in data:
            data = data["deliverables"]
        else:
            return [data]
    # B-1301 : un nombre, un texte ou null tombait plus loin en TypeError (500).
    if not isinstance(data, list):
        raise ValueError("Le fichier JSON doit contenir une liste de fiches (ou un objet).")
    # B-1312 : [1, 2] passait, et l'aperçu tombait sur `raw_data[0].keys()`.
    if any(not isinstance(fiche, dict) for fiche in data):
        raise ValueError("Chaque fiche du fichier JSON doit être un objet.")
    return data


# Field length limits (SEC-017)
FIELD_MAX_LENGTHS: dict[str, int] = {
    "first_name": 200,
    "last_name": 200,
    "company": 300,
    "email": 320,
    "phone": 50,
    "address": 1000,
    "stage": 50,
    "source": 200,
    "tags": 1000,
    "notes": 5000,
    "extra_data": 10000,
    "rgpd_base_legale": 100,
    "scope": 50,
    "scope_id": 200,
    "name": 500,
    "title": 500,
    "description": 5000,
    "status": 50,
}



def _sanitize_field(value: Any, field_name: str | None = None) -> Any:
    """
    Sanitize a field value for safe storage (SEC-017).

    - Strip whitespace
    - Enforce length limits
    - Neutralize formula injection prefixes (CSV injection defense)
    - Remove null bytes
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    # Strip and remove null bytes
    value = value.strip().replace("\x00", "")
    if not value:
        return None
    # SEC-017, B-1120 : même règle qu'à l'export ; un téléphone « +33… » ou un
    # budget « -500 » restent intacts, « +1+cmd|… » est désamorcé.
    value = neutraliser_formule(value)
    # Enforce length limit
    if field_name and field_name in FIELD_MAX_LENGTHS:
        max_len = FIELD_MAX_LENGTHS[field_name]
        if len(value) > max_len:
            value = value[:max_len]
    return value


def _perimetre_ou_none(valeur: Any) -> str | None:
    """B-1087, B-1165 : périmètre normalisé, ou None s'il est vide ou inconnu
    (un import ne tombe pas pour une valeur de périmètre)."""
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    try:
        # Variable annotée : mypy lit les imports `app.*` comme Any.
        perimetre: str | None = perimetre_normalise(valeur)
    except ValueError:
        return None
    return perimetre


@lru_cache(maxsize=4096)
def _replier_entete(nom: str) -> str:
    """B-1418 : « Étape », « ETAPE » et « etape » désignent la même colonne."""
    sans_accents = unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode("ascii")
    return " ".join(sans_accents.split()).lower()


def _colonne_interne(source_col: Any, mapping: dict[str, str]) -> str | None:
    """Le champ interne d'un en-tête : forme exacte d'abord, puis sans accents
    ni casse (B-1418), puis le nom interne lui-même ; sinon, rien."""
    if source_col in mapping:
        return mapping[source_col]
    if isinstance(source_col, str):
        replie = _replier_entete(source_col)
        for cle, interne in mapping.items():
            if _replier_entete(cle) == replie:
                return interne
    if source_col in mapping.values():
        return str(source_col)
    return None


def _map_columns(row: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    """Map source columns to internal column names and sanitize values (SEC-017)."""
    result: dict[str, Any] = {}
    for source_col, value in row.items():
        internal_col = _colonne_interne(source_col, mapping)
        if internal_col is not None:
            valeur = _sanitize_field(value, internal_col)
            if internal_col == "notes" and _replier_entete(source_col) == "remarques":
                # Un tableur qui fournit déjà « Notes » garde cette colonne.
                result.setdefault("notes", valeur)
            else:
                result[internal_col] = valeur
    return result


def _lire_un_client(row: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    """La ligne d'un fichier de clients : nos colonnes d'abord, puis celles des autres logiciels (0.93)."""
    passages = [
        (champ, _sanitize_field(valeur)) for colonne, valeur in row.items()
        if _colonne_interne(colonne, mapping) is None and (champ := champ_de_passage(colonne)) is not None
    ]
    fiche = _map_columns(row, mapping)
    if not passages:
        return fiche
    return {champ: _sanitize_field(valeur, champ) for champ, valeur in completer(fiche, passages).items()}


def _ligne_a_rapprocher(row: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    """La ligne telle qu'elle sera enregistrée. Illisible, elle se dit à son tour, sans arrêter les autres."""
    try:
        fiche = _lire_un_client(row, mapping)
        _ecarter_adresse_douteuse(fiche)
    except Exception:  # noqa: BLE001 - la même ligne échoue et se signale dans la boucle d'import
        return {}
    return fiche


def _champs_clients(lignes: list[dict[str, Any]], mapping: dict[str, str]) -> dict[str, str | None]:
    """Conserver l’ordre du tableau. Une valeur None désigne une colonne de métier."""
    colonnes = dict.fromkeys(nom for ligne in lignes for nom in ligne if nom.strip())
    return {nom: _colonne_interne(nom, mapping) or champ_de_la_fiche(nom) for nom in colonnes}


def _completer_les_notes(
    fiche: dict[str, Any], ligne: dict[str, Any], colonnes: set[str], numero: int,
    ecarts: list[ImportError], existante: Contact | None = None,
) -> None:
    """Conserver les cases renseignées avec leur titre, sans couper une valeur ni doubler une ligne."""
    ajouts = []
    for nom, valeur in ligne.items():
        if nom not in colonnes or valeur is None:
            continue
        titre = _sanitize_field(" ".join(nom.split()))
        texte = _sanitize_field(" ".join(str(valeur).split()))
        if titre and texte:
            ajouts.append((nom, f"{titre} : {texte}"))
    # Sa colonne « Observations » s'ajoute à la note écrite dans THÉRÈSE, sans la remplacer.
    garder = bool(existante and existante.notes and fiche.get("notes") and not fiche.get("id"))
    if not ajouts and not garder:
        return

    # L’export de THÉRÈSE porte son identifiant et sa propre colonne Notes, même vide.
    # Dans les autres tableaux, l’ajout d’un véhicule ne remplace pas une note manuscrite.
    notes = str(fiche.get("notes") or "")
    if existante and existante.notes and not (fiche.get("id") and "notes" in fiche):
        if notes and notes != existante.notes:
            ajouts.insert(0, ("Notes", notes))
        notes = existante.notes
    for nom, ajout in ajouts:
        if f"\n{ajout}\n" in f"\n{notes}\n":
            continue
        suite = f"{notes}\n{ajout}" if notes else ajout
        if len(suite) > FIELD_MAX_LENGTHS["notes"]:
            ecarts.append(ImportError(
                row=numero, column=nom, message=f"La case « {nom} » ne tient pas dans les Notes. Elle est écartée.",
            ))
            continue
        notes = suite
    if notes:
        fiche["notes"] = notes


def _lire_instant_crm(value: Any) -> datetime | None:
    instant = _parse_value(value, "datetime")
    if not isinstance(instant, datetime):
        return None
    # SQLite conserve l'heure en base sans son décalage. Le convertir d'abord
    # préserve l'instant des exports locaux et accepte les anciens exports UTC.
    if instant.tzinfo is not None:
        return instant.astimezone(UTC).replace(tzinfo=None)
    return instant


def _parse_value(value: Any, field_type: str) -> Any:
    """Parse and validate a value based on field type."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None

    if field_type == "int":
        try:
            return int(float(str(value).strip()))
        except (ValueError, TypeError, OverflowError):
            # B-1238 : « inf » levait OverflowError.
            return None

    if field_type == "float":
        try:
            nombre = float(str(value).strip().replace(",", "."))
        except (ValueError, TypeError):
            return None
        # B-1238 : un budget infini ou NaN n'est pas un nombre (B-1219).
        return nombre if math.isfinite(nombre) else None

    if field_type == "datetime":
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError:
                pass
            for fmt in [
                "%Y-%m-%dT%H:%M:%S.%fZ",
                "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d",
                "%d/%m/%Y",
                "%d-%m-%Y",
            ]:
                try:
                    return datetime.strptime(value.strip(), fmt)
                except ValueError:
                    continue
        return None

    if field_type == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        normalized = str(value).strip().lower()
        if normalized in {"1", "true", "oui", "yes", "vrai"}:
            return True
        if normalized in {"0", "false", "non", "no", "faux"}:
            return False
        return None

    if field_type == "json":
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        return str(value).strip()

    if field_type == "tags":
        # B-1272 : même règle que l'import JSON des sauvegardes.
        tags = etiquettes_lues(value)
        return json.dumps(tags) if tags else None

    # String
    return str(value).strip() if value else None


def _lire_les_etiquettes(valeur: Any, ligne: int, mapped: dict[str, Any]) -> tuple[str | None, "ImportError | None"]:
    """B-1286 : étiquettes retenues (JSON) et signalement de celles écartées."""
    lues = etiquettes_lues(valeur)
    ecartees = etiquettes_ecartees(valeur)
    signalement = (
        ImportError(
            row=ligne,
            column="tags",
            message=f"{ecartees} étiquette(s) illisible(s), non enregistrée(s)",
            data=mapped,
        )
        if ecartees
        else None
    )
    return (json.dumps(lues) if lues else None), signalement


def _validate_contact(data: dict) -> list[str]:
    """Validate contact data, return list of errors."""
    errors = []
    if not data.get("first_name") and not data.get("last_name") and not data.get("company"):
        errors.append("Au moins un nom ou une entreprise est requis")
    # B-1148 : une adresse double ou douteuse n'écarte plus la fiche ; elle est
    # retirée par _ecarter_adresse_douteuse, comme aux autres portes (B-1074).
    return errors


def _ecarter_adresse_douteuse(data: dict[str, Any]) -> str | None:
    """B-1074, B-1148 : une fiche porte une seule adresse de la forme nom@domaine.

    Une valeur douteuse (« jean@a.fr, compta@a.fr ») est retirée de la ligne,
    qui s'importe sans adresse ; sur une fiche existante, l'adresse valide déjà
    enregistrée n'est donc pas effacée (motif de B-1107). Rend la note à
    montrer, ou None."""
    valeur = data.get("email")
    if not valeur or adresse_unique_valide(str(valeur)):
        return None
    data.pop("email", None)
    return (
        f"Adresse e-mail ignorée (« {str(valeur)[:80]} ») : une seule adresse par fiche. "
        "La fiche est importée sans cette adresse."
    )


def _validate_project(data: dict) -> list[str]:
    """Validate project data, return list of errors."""
    errors = []
    if not data.get("name"):
        errors.append("Le nom du projet est requis")
    return errors


def _validate_deliverable(data: dict) -> list[str]:
    """Validate deliverable data, return list of errors."""
    errors = []
    if not data.get("title"):
        errors.append("Le titre du livrable est requis")
    if not data.get("project_id"):
        errors.append("L'ID du projet est requis")
    return errors


# ============================================================
# Import Service
# ============================================================


class CRMImportService:
    """
    Service for importing CRM data from multiple formats.

    Supports CSV, Excel (XLSX), and JSON imports for:
    - Contacts
    - Projects
    - Deliverables
    """

    def __init__(self, session: AsyncSession):
        """
        Initialize import service.

        Args:
            session: AsyncSession for database access
        """
        self.session = session

    async def preview_contacts(
        self,
        content: bytes,
        filename: str | None = None,
        custom_mapping: dict[str, str] | None = None,
    ) -> ImportPreview:
        """
        Preview contact import without executing.

        Args:
            content: File content as bytes
            filename: Original filename for format detection
            custom_mapping: Custom column mapping to override defaults

        Returns:
            ImportPreview with sample data and validation results
        """
        format_type = _detect_format(content, filename)
        mapping = {**CONTACT_COLUMN_MAPPING, **(custom_mapping or {})}

        try:
            if format_type == "csv":
                raw_data = _parse_csv(content, contacts=mapping)
            elif format_type == "xlsx":
                raw_data = _parse_xlsx(content, contacts=mapping)
            else:
                raw_data = _parse_json(content)
        except Exception as e:
            return ImportPreview(
                total_rows=0,
                sample_rows=[],
                detected_columns=[],
                column_mapping={},
                validation_errors=[ImportError(row=0, column=None, message=str(e))],
                can_import=False,
            )

        if not raw_data:
            return ImportPreview(
                total_rows=0,
                sample_rows=[],
                detected_columns=[],
                column_mapping={},
                validation_errors=[ImportError(row=0, column=None, message="Aucune donnée trouvée")],
                can_import=False,
            )

        champs = _champs_clients(raw_data, mapping)
        libres = {nom for nom, champ in champs.items() if champ is None}
        used_mapping = {nom: champ or "notes" for nom, champ in champs.items()}
        validation_errors: list[ImportError] = []
        # _map_columns privilégie Notes sur tout le tableau, même à vide.
        colonnes_notes = {_replier_entete(col) for col, champ in used_mapping.items() if champ == "notes"}
        if {"notes", "remarques"} <= colonnes_notes:
            validation_errors.append(ImportError(
                row=0, column="notes",
                message="La colonne Remarques sera ignorée. La colonne Notes a priorité, même si une case est vide.",
            ))
        sample_rows = []

        bloquantes = []
        for idx, row in enumerate(raw_data[:5]):
            mapped = _lire_un_client(row, mapping)
            _completer_les_notes(mapped, row, libres, idx + 1, validation_errors)
            note = _ecarter_adresse_douteuse(mapped)
            sample_rows.append(mapped)
            if note:
                # B-1148 : prévenue, pas bloquante.
                validation_errors.append(ImportError(row=idx + 1, column="email", message=note, data=mapped))

            errors = _validate_contact(mapped)
            for error in errors:
                erreur = ImportError(row=idx + 1, column=None, message=error, data=mapped)
                validation_errors.append(erreur)
                bloquantes.append(erreur)

        # P-130 : l'aperçu dit aussi les étapes qui seront écartées (règle de
        # B-1262), sur toutes les lignes ; un signalement, pas un blocage.
        for idx, row in enumerate(raw_data):
            ligne = sample_rows[idx] if idx < len(sample_rows) else _lire_un_client(row, mapping)
            if idx >= len(sample_rows):
                _completer_les_notes(ligne, row, libres, idx + 1, validation_errors)
            cellule_etape = str(ligne.get("stage") or "").strip()
            if cellule_etape and etape_depuis_cellule(cellule_etape) is None:
                validation_errors.append(ImportError(
                    row=idx + 1,
                    column="stage",
                    message=f"Étape « {cellule_etape} » inconnue du pipeline, ne sera pas enregistrée",
                ))

        can_import = len(bloquantes) == 0 or all(
            err.row > 5 for err in bloquantes
        )

        return ImportPreview(
            total_rows=len(raw_data),
            sample_rows=sample_rows,
            detected_columns=list(champs),
            column_mapping=used_mapping,
            validation_errors=validation_errors[:10],
            can_import=can_import,
        )

    async def import_contacts(
        self,
        content: bytes,
        filename: str | None = None,
        custom_mapping: dict[str, str] | None = None,
        update_existing: bool = True,
    ) -> ImportResult:
        """
        Import contacts from file.

        Args:
            content: File content as bytes
            filename: Original filename for format detection
            custom_mapping: Custom column mapping to override defaults
            update_existing: Whether to update existing contacts by ID

        Returns:
            ImportResult with counts and errors
        """
        format_type = _detect_format(content, filename)
        mapping = {**CONTACT_COLUMN_MAPPING, **(custom_mapping or {})}

        try:
            if format_type == "csv":
                raw_data = _parse_csv(content, contacts=mapping)
            elif format_type == "xlsx":
                raw_data = _parse_xlsx(content, contacts=mapping)
            else:
                raw_data = _parse_json(content)
        except Exception as e:
            return ImportResult(
                success=False,
                errors=[ImportError(row=0, column=None, message=str(e))],
            )

        result = ImportResult(success=True, total_rows=len(raw_data))
        libres = {nom for nom, champ in _champs_clients(raw_data, mapping).items() if champ is None}
        # 0.93 : les fiches d'avant l'import ; deux homonymes du même fichier restent deux clients.
        deja_la = list((await self.session.execute(select(Contact))).scalars().all())
        # Toutes les lignes d'abord : une fiche revient à celle qui la nomme, pas à la première qui partage son adresse.
        rapproches = rapprocher([_ligne_a_rapprocher(row, mapping) for row in raw_data], deja_la)

        for idx, row in enumerate(raw_data):
            try:
                mapped = _lire_un_client(row, mapping)
                note = _ecarter_adresse_douteuse(mapped)
                if note:
                    result.errors.append(ImportError(row=idx + 1, column="email", message=note, data=mapped))

                # Validate
                errors = _validate_contact(mapped)
                if errors:
                    result.errors.append(ImportError(
                        row=idx + 1,
                        column=None,
                        message="; ".join(errors),
                        data=mapped,
                    ))
                    result.skipped += 1
                    continue

                # Check for existing contact
                contact_id = mapped.get("id")
                existing = None

                if contact_id:
                    stmt = select(Contact).where(Contact.id == contact_id)
                    db_result = await self.session.execute(stmt)
                    existing = db_result.scalar_one_or_none()

                elif trouvees := rapproches[idx][0]:
                    if len(trouvees) > 1:
                        result.errors.append(ImportError(
                            row=idx + 1, column=None, data=mapped,
                            message="Plusieurs fiches portent déjà ce nom : ligne laissée de côté, complète la bonne fiche à la main.",
                        ))
                        result.skipped += 1
                        continue
                    existing = trouvees[0]
                    # Sans identifiant, la ligne ne vient pas d'un export de THÉRÈSE : une case vide n'efface rien.
                    mapped = sans_appauvrir({champ: valeur for champ, valeur in mapped.items() if valeur not in (None, "")}, existing)

                if not existing or update_existing:
                    _completer_les_notes(mapped, row, libres, idx + 1, result.errors, existing)

                # B-1262 : même règle que le tableur (B-1187) : seule une étape
                # du pipeline est retenue ; une autre rendait la fiche
                # invisible des colonnes. Elle ne remplace rien et figure au
                # rapport.
                cellule_etape = str(mapped.get("stage") or "").strip()
                # B-1416 : l'export écrit le libellé (« Découverte ») ; l'identifiant reste accepté.
                etape = etape_depuis_cellule(cellule_etape) if cellule_etape else None
                etape_ecartee = (
                    ImportError(
                        row=idx + 1,
                        column="stage",
                        message=f"Étape « {cellule_etape} » inconnue du pipeline, non enregistrée",
                        data=mapped,
                    )
                    if cellule_etape and etape is None
                    else None
                )

                if existing and update_existing:
                    if not contact_id and rapproches[idx][1]:
                        result.errors.append(ImportError(row=idx + 1, column=None, message=rapproches[idx][1], data=mapped))
                    # Un champ présent dans l'export fait foi, y compris une
                    # valeur vide ou un score nul : sinon l'aller-retour
                    # invente silencieusement un autre état.
                    for field_name in (
                        "first_name",
                        "last_name",
                        "company",
                        "email",
                        "phone",
                        "address",
                        "source",
                        "notes",
                        "rgpd_base_legale",
                    ):
                        if field_name in mapped:
                            setattr(existing, field_name, mapped[field_name])
                    # B-1087 : étape et périmètre sont NOT NULL ; une cellule
                    # vide écrivait None et le commit unique faisait échouer
                    # tout l'import. Vide ou inconnu ne remplace rien ; le
                    # périmètre suit la règle de B-1165.
                    if etape:
                        existing.stage = etape
                    if etape_ecartee:
                        result.errors.append(etape_ecartee)
                    perimetre = _perimetre_ou_none(mapped.get("scope"))
                    # B-1127 : changer de type sans nouvelle cible réinterpréterait
                    # l'ancien identifiant. Conserver alors le couple entier.
                    if perimetre and (perimetre == "global" or mapped.get("scope_id")):
                        existing.scope = perimetre
                    # B-1127 : une cellule vide ne détache pas une fiche
                    # cloisonnée ; le général ne porte aucun identifiant.
                    if existing.scope == "global":
                        existing.scope_id = None
                    elif mapped.get("scope_id"):
                        existing.scope_id = mapped["scope_id"]
                    if "score" in mapped:
                        score = _parse_value(mapped["score"], "int")
                        if score is not None:
                            existing.score = score
                    if "tags" in mapped:
                        # B-1286 : toutes écartées, elles ne remplacent rien ;
                        # une cellule vide garde son sens de miroir.
                        tags_lues, signalement_tags = _lire_les_etiquettes(mapped["tags"], idx + 1, mapped)
                        if tags_lues is not None or signalement_tags is None:
                            existing.tags = tags_lues
                        if signalement_tags:
                            result.errors.append(signalement_tags)
                    if "extra_data" in mapped:
                        existing.extra_data = _parse_value(mapped["extra_data"], "json")
                    for field_name in (
                        "last_interaction",
                        "next_follow_up",
                        "rgpd_date_collecte",
                        "rgpd_date_expiration",
                    ):
                        if field_name in mapped:
                            # B-1302 : vide = miroir (efface) ; illisible = ne
                            # remplace rien, et se dit (rgpd_date_expiration
                            # est la date de purge RGPD de la fiche).
                            cellule_date = str(mapped[field_name] or "").strip()
                            date_lue = (
                                _lire_instant_crm(mapped[field_name]) if field_name == "last_interaction"
                                else _parse_value(mapped[field_name], "datetime")
                            )
                            if date_lue is None and cellule_date:
                                result.errors.append(ImportError(
                                    row=idx + 1,
                                    column=field_name,
                                    message=f"Date « {cellule_date} » illisible, non enregistrée",
                                    data=mapped,
                                ))
                            else:
                                setattr(existing, field_name, date_lue)
                    # B-1121 : date de création NOT NULL ; vide ou illisible,
                    # elle ne remplace pas celle de la fiche.
                    cree_le = _lire_instant_crm(mapped.get("created_at"))
                    if cree_le is not None:
                        existing.created_at = cree_le
                    for field_name in ("rgpd_consentement", "purge_excluded"):
                        if field_name in mapped:
                            parsed_bool = _parse_value(mapped[field_name], "bool")
                            if parsed_bool is not None:
                                setattr(existing, field_name, parsed_bool)

                    existing.updated_at = (
                        _lire_instant_crm(mapped.get("updated_at")) or datetime.now(UTC)
                    )
                    self.session.add(existing)
                    result.updated += 1

                elif existing and not update_existing:
                    result.skipped += 1

                else:
                    # Create new
                    score = _parse_value(mapped.get("score"), "int")
                    tags_de_la_ligne, signalement_tags = _lire_les_etiquettes(mapped.get("tags"), idx + 1, mapped)
                    # B-1313 : à la création aussi, une date illisible se dit.
                    dates_ecartees = [
                        ImportError(
                            row=idx + 1,
                            column=champ_date,
                            message=f"Date « {str(mapped[champ_date]).strip()} » illisible, non enregistrée",
                            data=mapped,
                        )
                        for champ_date in ("last_interaction", "next_follow_up", "rgpd_date_collecte", "rgpd_date_expiration")
                        if str(mapped.get(champ_date) or "").strip()
                        and _parse_value(mapped[champ_date], "datetime") is None
                    ]
                    created_at = _lire_instant_crm(mapped.get("created_at"))
                    updated_at = _lire_instant_crm(mapped.get("updated_at"))
                    perimetre = _perimetre_ou_none(mapped.get("scope")) or "global"
                    contact = Contact(
                        id=contact_id or generate_uuid(),
                        first_name=mapped.get("first_name"),
                        last_name=mapped.get("last_name"),
                        company=mapped.get("company"),
                        email=mapped.get("email"),
                        phone=mapped.get("phone"),
                        address=mapped.get("address"),
                        stage=etape or "contact",
                        score=score if score is not None else 50,
                        source=mapped.get("source"),
                        tags=tags_de_la_ligne,
                        notes=mapped.get("notes"),
                        extra_data=_parse_value(mapped.get("extra_data"), "json"),
                        last_interaction=_lire_instant_crm(mapped.get("last_interaction")),
                        next_follow_up=_parse_value(
                            mapped.get("next_follow_up"), "datetime"
                        ),
                        rgpd_base_legale=mapped.get("rgpd_base_legale"),
                        rgpd_date_collecte=_parse_value(
                            mapped.get("rgpd_date_collecte"), "datetime"
                        ),
                        rgpd_date_expiration=_parse_value(
                            mapped.get("rgpd_date_expiration"), "datetime"
                        ),
                        rgpd_consentement=(
                            _parse_value(mapped.get("rgpd_consentement"), "bool")
                            or False
                        ),
                        purge_excluded=(
                            _parse_value(mapped.get("purge_excluded"), "bool")
                            or False
                        ),
                        scope=perimetre,
                        scope_id=mapped.get("scope_id") if perimetre != "global" else None,
                        created_at=created_at or datetime.now(UTC),
                        updated_at=updated_at or datetime.now(UTC),
                    )
                    if score is None:
                        # B-1382 : sans score dans le fichier, celui de la règle, pas 50.
                        contact.score = calculate_base_score(contact)
                    self.session.add(contact)
                    result.created += 1
                    if not contact_id and rapproches[idx][1]:
                        result.errors.append(ImportError(row=idx + 1, column=None, message=rapproches[idx][1], data=mapped))
                    if etape_ecartee:
                        result.errors.append(etape_ecartee)
                    if signalement_tags:
                        result.errors.append(signalement_tags)
                    result.errors.extend(dates_ecartees)

            except Exception as e:
                logger.error(f"Error importing contact row {idx + 1}: {e}")
                result.errors.append(ImportError(row=idx + 1, column=None, message=str(e)))
                result.skipped += 1

        await self.session.commit()

        result.success = len(result.errors) == 0
        logger.info(f"Contact import: {result.message}")

        return result

    async def import_projects(
        self,
        content: bytes,
        filename: str | None = None,
        custom_mapping: dict[str, str] | None = None,
        update_existing: bool = True,
    ) -> ImportResult:
        """
        Import projects from file.

        Args:
            content: File content as bytes
            filename: Original filename for format detection
            custom_mapping: Custom column mapping to override defaults
            update_existing: Whether to update existing projects by ID

        Returns:
            ImportResult with counts and errors
        """
        format_type = _detect_format(content, filename)
        mapping = {**PROJECT_COLUMN_MAPPING, **(custom_mapping or {})}

        try:
            if format_type == "csv":
                raw_data = _parse_csv(content)
            elif format_type == "xlsx":
                raw_data = _parse_xlsx(content, sheet_name="Projets")
            else:
                raw_data = _parse_json(content)
        except Exception as e:
            return ImportResult(
                success=False,
                errors=[ImportError(row=0, column=None, message=str(e))],
            )

        result = ImportResult(success=True, total_rows=len(raw_data))

        # Status mapping

        for idx, row in enumerate(raw_data):
            try:
                mapped = _map_columns(row, mapping)

                errors = _validate_project(mapped)
                if errors:
                    result.errors.append(ImportError(
                        row=idx + 1,
                        column=None,
                        message="; ".join(errors),
                        data=mapped,
                    ))
                    result.skipped += 1
                    continue

                project_id = mapped.get("id")
                existing = None

                if project_id:
                    stmt = select(Project).where(Project.id == project_id)
                    db_result = await self.session.execute(stmt)
                    existing = db_result.scalar_one_or_none()

                # Validate contact_id exists
                contact_id = mapped.get("contact_id")
                if contact_id:
                    stmt = select(Contact).where(Contact.id == contact_id)
                    db_result = await self.session.execute(stmt)
                    if not db_result.scalar_one_or_none():
                        contact_id = None  # Don't link to non-existent contact

                # Parse status
                raw_status = str(mapped.get("status") or "").lower().strip()
                # B-1315 : même table et même clé que la synchro tableur.
                statut_reconnu = PROJECT_STATUS_MAP.get(cle_de_statut(raw_status))
                status = statut_reconnu or "active"
                # B-1307 : inconnu, le statut ne remplace rien (B-1083, B-1106)
                # et prend le défaut à la création ; il se dit au rapport.
                if raw_status and not statut_reconnu and not (existing and not update_existing):
                    result.errors.append(ImportError(
                        row=idx + 1,
                        column="status",
                        message=f"Statut « {mapped.get('status')} » inconnu, non enregistré",
                        data=mapped,
                    ))

                # B-1256 : une cellule de budget illisible (« inf », « NaN »,
                # texte) ne remplace rien et figure au rapport ; elle effaçait
                # en silence le budget existant.
                # B-1274 : `or ""` faisait d'un 0 numérique une cellule vide.
                brut_budget = mapped.get("budget")
                cellule_budget = "" if brut_budget is None else str(brut_budget).strip()
                budget_lu = _parse_value(cellule_budget, "float") if cellule_budget else None

                budget_ecarte = (
                    ImportError(
                        row=idx + 1,
                        column="budget",
                        message=f"Budget « {cellule_budget} » illisible, non enregistré",
                        data=mapped,
                    )
                    if cellule_budget and budget_lu is None
                    else None
                )

                if existing and update_existing:
                    existing.name = mapped.get("name") or existing.name
                    if mapped.get("description"):
                        existing.description = mapped["description"]
                    # B-1083 : une colonne absente, vide ou inconnue déliait le
                    # projet de son client et le repassait en « active ».
                    if contact_id:
                        existing.contact_id = contact_id
                    if statut_reconnu:
                        existing.status = statut_reconnu
                    if budget_lu is not None:
                        existing.budget = budget_lu
                    if budget_ecarte:
                        result.errors.append(budget_ecarte)
                    if mapped.get("notes"):
                        existing.notes = mapped["notes"]
                    if mapped.get("tags"):
                        tags_lues, signalement_tags = _lire_les_etiquettes(mapped["tags"], idx + 1, mapped)
                        if tags_lues is not None:
                            existing.tags = tags_lues
                        if signalement_tags:
                            result.errors.append(signalement_tags)

                    existing.updated_at = datetime.now(UTC)
                    self.session.add(existing)
                    result.updated += 1

                elif existing and not update_existing:
                    result.skipped += 1

                else:
                    tags_de_la_ligne, signalement_tags = _lire_les_etiquettes(mapped.get("tags"), idx + 1, mapped)
                    project = Project(
                        id=project_id or generate_uuid(),
                        name=mapped.get("name", "Sans nom"),
                        description=mapped.get("description"),
                        contact_id=contact_id,
                        status=status,
                        budget=budget_lu,
                        notes=mapped.get("notes"),
                        tags=tags_de_la_ligne,
                        scope="global",
                    )
                    self.session.add(project)
                    result.created += 1
                    if signalement_tags:
                        result.errors.append(signalement_tags)
                    if budget_ecarte:
                        result.errors.append(budget_ecarte)

            except Exception as e:
                logger.error(f"Error importing project row {idx + 1}: {e}")
                result.errors.append(ImportError(row=idx + 1, column=None, message=str(e)))
                result.skipped += 1

        await self.session.commit()

        result.success = len(result.errors) == 0
        logger.info(f"Project import: {result.message}")

        return result

    async def import_deliverables(
        self,
        content: bytes,
        filename: str | None = None,
        custom_mapping: dict[str, str] | None = None,
        update_existing: bool = True,
    ) -> ImportResult:
        """
        Import deliverables from file.

        Args:
            content: File content as bytes
            filename: Original filename for format detection
            custom_mapping: Custom column mapping to override defaults
            update_existing: Whether to update existing deliverables by ID

        Returns:
            ImportResult with counts and errors
        """
        format_type = _detect_format(content, filename)
        mapping = {**DELIVERABLE_COLUMN_MAPPING, **(custom_mapping or {})}

        try:
            if format_type == "csv":
                raw_data = _parse_csv(content)
            elif format_type == "xlsx":
                raw_data = _parse_xlsx(content, sheet_name="Livrables")
            else:
                raw_data = _parse_json(content)
        except Exception as e:
            return ImportResult(
                success=False,
                errors=[ImportError(row=0, column=None, message=str(e))],
            )

        result = ImportResult(success=True, total_rows=len(raw_data))

        for idx, row in enumerate(raw_data):
            try:
                mapped = _map_columns(row, mapping)

                errors = _validate_deliverable(mapped)
                if errors:
                    result.errors.append(ImportError(
                        row=idx + 1,
                        column=None,
                        message="; ".join(errors),
                        data=mapped,
                    ))
                    result.skipped += 1
                    continue

                deliverable_id = mapped.get("id")
                existing = None

                if deliverable_id:
                    stmt = select(Deliverable).where(Deliverable.id == deliverable_id)
                    db_result = await self.session.execute(stmt)
                    existing = db_result.scalar_one_or_none()

                # Validate project_id exists
                project_id = mapped.get("project_id")
                if project_id:
                    stmt = select(Project).where(Project.id == project_id)
                    db_result = await self.session.execute(stmt)
                    if not db_result.scalar_one_or_none():
                        result.errors.append(ImportError(
                            row=idx + 1,
                            column="project_id",
                            message=f"Projet {project_id} non trouve",
                            data=mapped,
                        ))
                        result.skipped += 1
                        continue

                raw_status = str(mapped.get("status") or "").lower().strip()
                # B-1320 : même table et même clé que la synchro tableur.
                statut_reconnu = DELIVERABLE_STATUS_MAP.get(cle_de_statut(raw_status))
                status = statut_reconnu or "a_faire"
                # B-1307 : inconnu, le statut ne remplace rien (B-1083, B-1106)
                # et prend le défaut à la création ; il se dit au rapport.
                if raw_status and not statut_reconnu and not (existing and not update_existing):
                    result.errors.append(ImportError(
                        row=idx + 1,
                        column="status",
                        message=f"Statut « {mapped.get('status')} » inconnu, non enregistré",
                        data=mapped,
                    ))

                if existing and update_existing:
                    existing.title = mapped.get("title") or existing.title
                    if mapped.get("description"):
                        existing.description = mapped["description"]
                    existing.project_id = project_id
                    # B-1106 : jumeau de B-1083, un statut absent, vide ou
                    # inconnu repassait le livrable en « a_faire ».
                    if statut_reconnu:
                        existing.status = statut_reconnu
                    if mapped.get("due_date"):
                        # B-1302 : illisible, elle ne remplace pas l'échéance et se dit.
                        echeance = _parse_value(mapped["due_date"], "datetime")
                        if echeance is None:
                            result.errors.append(ImportError(
                                row=idx + 1,
                                column="due_date",
                                message=f"Date « {mapped['due_date']} » illisible, non enregistrée",
                                data=mapped,
                            ))
                        else:
                            existing.due_date = echeance

                    existing.updated_at = datetime.now(UTC)
                    self.session.add(existing)
                    result.updated += 1

                elif existing and not update_existing:
                    result.skipped += 1

                else:
                    echeance_lue = _parse_value(mapped.get("due_date"), "datetime")
                    deliverable = Deliverable(
                        id=deliverable_id or generate_uuid(),
                        title=mapped.get("title", "Sans titre"),
                        description=mapped.get("description"),
                        project_id=project_id,
                        status=status,
                        due_date=echeance_lue,
                    )
                    self.session.add(deliverable)
                    result.created += 1
                    # B-1321 : à la création aussi, une échéance illisible se dit.
                    if echeance_lue is None and str(mapped.get("due_date") or "").strip():
                        result.errors.append(ImportError(
                            row=idx + 1,
                            column="due_date",
                            message=f"Date « {str(mapped['due_date']).strip()} » illisible, non enregistrée",
                            data=mapped,
                        ))

            except Exception as e:
                logger.error(f"Error importing deliverable row {idx + 1}: {e}")
                result.errors.append(ImportError(row=idx + 1, column=None, message=str(e)))
                result.skipped += 1

        await self.session.commit()

        result.success = len(result.errors) == 0
        logger.info(f"Deliverable import: {result.message}")

        return result
