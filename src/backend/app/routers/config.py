"""
THÉRÈSE v2 - Config Router

Endpoints for application configuration.
"""

import errno
import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Any, Literal

from app.config import settings
from app.models.database import get_session
from app.models.entities import Preference
from app.models.schemas import (
    ApiKeyUpdate,
    ConfigResponse,
    ImportClaudeMdRequest,
    LLMConfigResponse,
    LLMConfigUpdate,
    OllamaModelInfo,
    OllamaModelRecommendation,
    OllamaStatusResponse,
    SystemResourcesResponse,
    UserProfileResponse,
    UserProfileUpdate,
    WorkingDirectoryResponse,
    WorkingDirectoryUpdate,
)
from app.services.audit import AuditAction, log_activity
from app.services.encryption import decrypt_value, encrypt_value, is_value_encrypted
from app.services.http_client import get_http_client
from app.services.preference_security import est_cle_secrete_de_preference
from app.services.providers.base import LLMProvider
from app.services.reglages_bot import CLE_ETAT as CLE_DELEGATION_REGLAGES_BOT
from app.services.system_resources import OLLAMA_CONTEXT_MARGIN_BYTES, detect_system_memory
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from ..services.consignes import Consignes, ConsignesInaccessibles, verrou_consignes

logger = logging.getLogger(__name__)

# Cycle 6 : source unique des variables d'environnement et des clés de préférence
# par fournisseur ; la checklist du tableau de bord (dashboard.py) en dérive.
CLES_API_PAR_FOURNISSEUR: dict[LLMProvider, tuple[str, str]] = {
    LLMProvider.ANTHROPIC: ("ANTHROPIC_API_KEY", "anthropic_api_key"),
    LLMProvider.OPENAI: ("OPENAI_API_KEY", "openai_api_key"),
    LLMProvider.GEMINI: ("GEMINI_API_KEY", "gemini_api_key"),
    LLMProvider.MISTRAL: ("MISTRAL_API_KEY", "mistral_api_key"),
    LLMProvider.GROK: ("XAI_API_KEY", "grok_api_key"),
    LLMProvider.OPENROUTER: ("OPENROUTER_API_KEY", "openrouter_api_key"),
    LLMProvider.PERPLEXITY: ("PERPLEXITY_API_KEY", "perplexity_api_key"),
    LLMProvider.DEEPSEEK: ("DEEPSEEK_API_KEY", "deepseek_api_key"),
    LLMProvider.GLM: ("GLM_API_KEY", "glm_api_key"),
    LLMProvider.KIMI: ("KIMI_API_KEY", "kimi_api_key"),
    LLMProvider.QWEN: ("QWEN_API_KEY", "qwen_api_key"),
    LLMProvider.MINIMAX: ("MINIMAX_API_KEY", "minimax_api_key"),
    LLMProvider.SYNTHETIC: ("SYNTHETIC_API_KEY", "synthetic_api_key"),
    LLMProvider.INFOMANIAK: ("INFOMANIAK_API_KEY", "infomaniak_api_key"),
}

router = APIRouter()

from app.services.export_profile import ExportProfile as ExportProfileBody  # noqa: E402

# Track startup time
_startup_time = datetime.now(UTC)


async def _cles_dechiffrables(
    session: AsyncSession, pref_keys: list[str]
) -> dict[str, tuple[bool, bool]]:
    """Le même verdict que `_check_key_decryptable`, en UNE requête SQL.

    Seconde passe de revue dette 0.43.4 : la carte api_keys ajoutait 14
    vérifications unitaires aux 11 existantes (25 SELECT + déchiffrements par
    GET /api/config/, 7 clés vérifiées deux fois). Une clé absente du
    résultat n'existe pas en base : (False, False).
    """
    result = await session.execute(
        select(Preference).where(Preference.key.in_(pref_keys))
    )
    verdicts: dict[str, tuple[bool, bool]] = {k: (False, False) for k in pref_keys}
    for pref in result.scalars():
        try:
            if is_value_encrypted(pref.value):
                decrypt_value(pref.value)
            verdicts[pref.key] = (True, False)
        except Exception as e:
            logger.debug("Verification echouee (%s): %s", pref.key, e)
            verdicts[pref.key] = (False, True)
    return verdicts


async def _check_key_decryptable(session: AsyncSession, pref_key: str) -> tuple[bool, bool]:
    """Vérifie si une clé API en DB existe et est déchiffrable.

    Returns:
        (has_key, is_corrupted) : has_key=True si la ligne existe,
        is_corrupted=True si le blob Fernet est illisible.
    """
    result = await session.execute(
        select(Preference).where(Preference.key == pref_key)
    )
    pref = result.scalar_one_or_none()
    if pref is None:
        return False, False
    # La clé existe en DB - vérifier qu'elle est déchiffrable
    try:
        if is_value_encrypted(pref.value):
            decrypt_value(pref.value)
        return True, False
    except Exception as e:
        logger.debug("Verification echouee: %s", e)
        return False, True


@router.get("/", response_model=ConfigResponse)
async def get_config(session: AsyncSession = Depends(get_session)):
    """Get current application configuration."""
    # Check Ollama availability
    ollama_available = False
    try:
        client = await get_http_client()
        response = await client.get(f"{settings.ollama_base_url}/api/tags", timeout=2.0)
        ollama_available = response.status_code == 200
    except Exception as e:
        logger.debug("Service non disponible: %s", e)

    corrupted_keys: list[str] = []

    # Un fournisseur = une entrée, env d'abord puis clé chiffrée en base - la
    # même règle pour tous, plus jamais un fournisseur ajouté sans restitution
    # de sa clé (revue dette 0.43.4). Lecture GROUPÉE : une requête SQL pour
    # toutes les clés, là où l'ancien flux en faisait une par fournisseur.
    fournisseurs_llm = {
        "anthropic": "ANTHROPIC_API_KEY",
        "openai": "OPENAI_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "mistral": "MISTRAL_API_KEY",
        "groq": "GROQ_API_KEY",
        "grok": "XAI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "perplexity": "PERPLEXITY_API_KEY",
        "deepseek": "DEEPSEEK_API_KEY",
        "glm": "GLM_API_KEY",
        "kimi": "KIMI_API_KEY",
        "qwen": "QWEN_API_KEY",
        "minimax": "MINIMAX_API_KEY",
        "synthetic": "SYNTHETIC_API_KEY",
        "infomaniak": "INFOMANIAK_API_KEY",
    }
    autres_cles = ["openai_image", "gemini_image", "fal", "brave"]
    verdicts = await _cles_dechiffrables(
        session,
        [f"{p}_api_key" for p in fournisseurs_llm] + [f"{c}_api_key" for c in autres_cles],
    )

    api_keys_source: dict[str, str] = {}

    def _origine(nom: str, env_ok: bool) -> str:
        """D'où vient la clé que le runtime utilisera réellement (B-239).

        `llm.py` lit la base AVANT l'environnement (`_get_api_key_from_db(...)
        or os.getenv(...)`) : l'ordre ci-dessous est celui de la résolution
        réelle, pas l'inverse. Un booléen ne pouvait pas distinguer une clé
        confiée à l'application, chiffrée localement, d'une variable
        d'environnement que l'application n'a jamais vue passer — et l'écran
        affirmait le chiffrement dans les deux cas.
        """
        has_db, is_corrupted = verdicts[f"{nom}_api_key"]
        if has_db:
            return "coffre"
        if env_ok:
            return "environnement"
        if is_corrupted:
            return "corrompue"
        return "absente"

    def _statut(nom: str, env_ok: bool) -> bool:
        if env_ok:
            return True
        has_db, is_corrupted = verdicts[f"{nom}_api_key"]
        if is_corrupted and nom not in corrupted_keys:
            corrupted_keys.append(nom)
        return has_db and not is_corrupted

    api_keys: dict[str, bool] = {}
    for fournisseur, env_var in fournisseurs_llm.items():
        env_ok = bool(os.environ.get(env_var))
        if fournisseur == "anthropic":
            env_ok = env_ok or bool(settings.anthropic_api_key)
        elif fournisseur == "mistral":
            env_ok = env_ok or bool(settings.mistral_api_key)
        elif fournisseur == "gemini":
            env_ok = env_ok or bool(os.environ.get("GOOGLE_API_KEY"))
        api_keys[fournisseur] = _statut(fournisseur, env_ok)
        api_keys_source[fournisseur] = _origine(fournisseur, env_ok)

    # Clés hors LLM (images, recherche web) : même flux groupé.
    def _statut_hors_llm(nom: str, env_ok: bool) -> bool:
        api_keys_source[nom] = _origine(nom, env_ok)
        return _statut(nom, env_ok)

    has_openai_image = _statut_hors_llm(
        "openai_image", bool(os.environ.get("OPENAI_IMAGE_API_KEY"))
    )
    has_gemini_image = _statut_hors_llm(
        "gemini_image", bool(os.environ.get("GEMINI_IMAGE_API_KEY"))
    )
    has_fal = _statut_hors_llm("fal", bool(os.environ.get("FAL_API_KEY")))
    has_brave = _statut_hors_llm("brave", bool(os.environ.get("BRAVE_API_KEY")))

    # Champs historiques, servis depuis la carte (compatibilité).
    has_anthropic = api_keys["anthropic"]
    has_mistral = api_keys["mistral"]
    has_openai = api_keys["openai"]
    has_gemini = api_keys["gemini"]
    has_groq = api_keys["groq"]
    has_grok = api_keys["grok"]
    has_openrouter = api_keys["openrouter"]

    # Check web search preference (default: enabled)
    web_search_enabled = True
    result = await session.execute(
        select(Preference).where(Preference.key == "web_search_enabled")
    )
    pref = result.scalar_one_or_none()
    if pref:
        web_search_enabled = pref.value.lower() == "true"


    return ConfigResponse(
        app_name=settings.app_name,
        app_version=settings.app_version,
        llm_provider=settings.llm_provider,
        has_anthropic_key=has_anthropic,
        has_mistral_key=has_mistral,
        has_openai_key=has_openai,
        has_gemini_key=has_gemini,
        has_groq_key=has_groq,
        has_grok_key=has_grok,
        has_openrouter_key=has_openrouter,
        has_openai_image_key=has_openai_image,
        has_gemini_image_key=has_gemini_image,
        has_fal_key=has_fal,
        has_brave_key=has_brave,
        ollama_available=ollama_available,
        web_search_enabled=web_search_enabled,
        corrupted_keys=corrupted_keys,
        api_keys=api_keys,
        api_keys_source=api_keys_source,
    )


@router.post("/api-key")
async def set_api_key(
    request: ApiKeyUpdate,
    http_request: Request,
    session: AsyncSession = Depends(get_session),
):
    """
    Set an API key.

    Stores the key securely in the database with Fernet encryption (US-SEC-01).
    Validates the API key format before storing.
    """
    # Validate API key format
    key = request.api_key.strip()
    provider = request.provider.lower()

    # Validate API key format based on provider
    if provider == "anthropic" and not key.startswith("sk-ant-"):
        raise HTTPException(
            status_code=400,
            detail="La clé API Anthropic doit commencer par 'sk-ant-'"
        )
    elif provider == "openai" and not key.startswith("sk-"):
        raise HTTPException(
            status_code=400,
            detail="La clé API OpenAI doit commencer par 'sk-'"
        )
    elif provider == "openai_image" and not key.startswith("sk-"):
        raise HTTPException(
            status_code=400,
            detail="La clé API OpenAI (Image) doit commencer par 'sk-'"
        )
    elif provider == "gemini" and len(key) < 10:
        # BUG-099 : Google émet désormais des clés en 'AQ.' (avant 'AIza').
        # On ne valide plus le préfixe, juste une longueur minimale ; l'API tranche.
        raise HTTPException(
            status_code=400,
            detail="La clé API Gemini semble invalide (trop courte)"
        )
    elif provider == "gemini_image" and len(key) < 10:
        raise HTTPException(
            status_code=400,
            detail="La clé API Gemini (Image) semble invalide (trop courte)"
        )
    elif provider == "groq" and not key.startswith("gsk_"):
        raise HTTPException(
            status_code=400,
            detail="La clé API Groq doit commencer par 'gsk_'"
        )
    elif provider == "grok" and not key.startswith("xai-"):
        raise HTTPException(
            status_code=400,
            detail="La clé API Grok (xAI) doit commencer par 'xai-'"
        )
    elif provider == "openrouter" and not key.startswith("sk-or-"):
        raise HTTPException(
            status_code=400,
            detail="La clé API OpenRouter doit commencer par 'sk-or-'"
        )

    key_name = f"{request.provider}_api_key"

    # Encrypt the API key before storing (US-SEC-01)
    # B-510 : la clé VALIDÉE (nettoyée) est celle qu'on chiffre ; la brute
    # gardait espaces et retour chariot en base et dans le cache LLM.
    encrypted_key = encrypt_value(key)

    # Get or create preference
    result = await session.execute(
        select(Preference).where(Preference.key == key_name)
    )
    pref = result.scalar_one_or_none()

    is_update = pref is not None
    if pref:
        pref.value = encrypted_key
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(
            key=key_name,
            value=encrypted_key,
            category="llm",
        )
        session.add(pref)

    await session.commit()

    # Audit log (US-SEC-05)
    await log_activity(
        session,
        AuditAction.API_KEY_SET,
        resource_type="api_key",
        resource_id=request.provider,
        details=json.dumps({"is_update": is_update}),
    )

    # Invalider le cache des cles API pour forcer un rechargement (SEC-005)
    # Les cles sont lues depuis la DB, plus stockees dans os.environ
    from app.services.llm import invalidate_api_key_cache, load_api_key_cache
    invalidate_api_key_cache()
    await load_api_key_cache()

    # Reset LLM service to pick up new config
    import app.services.llm as _llm_mod
    _llm_mod._llm_service = None

    # Mettre à jour le cache Brave Search si la clé change
    if provider == "brave":
        from app.services.web_search import set_brave_api_key
        set_brave_api_key(key)

    return {"success": True, "provider": request.provider}


class VerificationCleRequest(BaseModel):
    provider: str


@router.post("/api-key/verifier")
async def verifier_api_key(request: VerificationCleRequest) -> dict[str, str]:
    """B-1348 (boucle DQ) : la clé enregistrée est-elle acceptée par son fournisseur ?

    Appelée juste après POST /api-key. Interroge la liste des modèles (aucune
    génération, aucune donnée de l'utilisateur) ; la clé et le corps des
    réponses ne reviennent jamais à l'écran.
    """
    import asyncio

    from app.services import verification_cle
    from app.services.llm import _cle_depuis_environnement, _get_api_key_from_db
    from app.services.providers.base import LLMProvider, nom_fournisseur

    try:
        provider = LLMProvider(request.provider)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Fournisseur inconnu : {request.provider}")
    cle = await asyncio.to_thread(_get_api_key_from_db, provider.value)
    cle = cle or _cle_depuis_environnement(provider.value)
    async with verification_cle.creer_client() as client:
        etat = await verification_cle.verifier_cle(provider.value, cle, client)
    return {
        "provider": provider.value,
        "etat": etat,
        "message": verification_cle.message_verification(etat, nom_fournisseur(provider)),
    }


@router.delete("/api-key/{provider}")
async def delete_api_key(
    provider: str,
    http_request: Request,
    session: AsyncSession = Depends(get_session),
):
    """
    Delete an API key.

    Removes the encrypted key from the database.
    """
    key_name = f"{provider}_api_key"

    result = await session.execute(
        select(Preference).where(Preference.key == key_name)
    )
    pref = result.scalar_one_or_none()

    if not pref:
        raise HTTPException(status_code=404, detail=f"API key for {provider} not found")

    await session.delete(pref)
    await session.commit()

    # Remove from environment
    env_mapping = {
        "anthropic": "ANTHROPIC_API_KEY",
        "mistral": "MISTRAL_API_KEY",
        "openai": "OPENAI_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "groq": "GROQ_API_KEY",
        "grok": "XAI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "openai_image": "OPENAI_IMAGE_API_KEY",
        "gemini_image": "GEMINI_IMAGE_API_KEY",
        "fal": "FAL_API_KEY",
        "synthetic": "SYNTHETIC_API_KEY",
    }
    if provider in env_mapping and env_mapping[provider] in os.environ:
        del os.environ[env_mapping[provider]]

    # Finding 5 (30/08) : sans ça, une clé « effacée » restait dans le cache
    # et dans le singleton, et servait encore de repli.
    from app.services.llm import invalidate_api_key_cache, load_api_key_cache
    invalidate_api_key_cache()
    await load_api_key_cache()
    import app.services.llm as _llm_mod
    _llm_mod._llm_service = None

    # B-052 : contrepartie de la pose (voir set_api_key). La clé Brave ne vit
    # pas dans le cache LLM : sans cet appel, le cache module de web_search la
    # gardait et get_web_search_service() rendait encore un BraveSearchService,
    # donc les recherches partaient toujours chez Brave avec la clé effacée.
    if provider == "brave":
        from app.services.web_search import set_brave_api_key
        set_brave_api_key(None)

    # Audit log (US-SEC-05)
    await log_activity(
        session,
        AuditAction.API_KEY_DELETED,
        resource_type="api_key",
        resource_id=provider,
    )

    return {"success": True, "provider": provider, "deleted": True}


@router.get("/export-profile")
async def get_export_profile() -> dict[str, object]:
    """Profil d'export DOCX (chantier 5) + avertissement si fichier illisible."""
    from app.services.export_profile import load_export_profile

    profile, warning = load_export_profile()
    return {"profile": profile.model_dump(), "warning": warning}


@router.put("/export-profile")
async def set_export_profile(profile: "ExportProfileBody") -> dict[str, object]:
    """Remplace le profil d'export (validation stricte Pydantic, 422 sinon).
    L'import de profil = ce même PUT avec le contenu JSON du fichier."""
    from app.services.export_profile import ExportProfile, save_export_profile

    validated = ExportProfile.model_validate(profile.model_dump(exclude_unset=True))
    save_export_profile(validated)
    return {"profile": validated.model_dump(), "warning": None}


@router.delete("/export-profile")
async def reset_export_profile_route() -> dict[str, bool]:
    """Réinitialise le profil d'export aux défauts (charte Synoptia)."""
    from app.services.export_profile import reset_export_profile

    reset_export_profile()
    return {"success": True}


# B-252 : les valeurs ecrites AVANT le correctif portent le `repr` Python
# produit par `str()`. Sans cette table, l'interrupteur d'une installation
# existante resterait casse apres la mise a jour.
_LITTERAUX_HERITES: dict[str, Any] = {"True": True, "False": False, "None": None}


def _valeur_de_preference(brut: str) -> Any:
    """La valeur d'une preference, dans le type ou elle a ete ecrite.

    B-252 : `set_preference` serialisait par `str(value)` hors liste et dict, et
    la relecture ne faisait `json.loads` que si la chaine commencait par `[` ou
    `{`. Une preference ecrite en booleen revenait donc en chaine « False », que
    l'ecran ne sait pas lire (`SettingsModal` n'accepte qu'un vrai booleen) et
    qui vaut VRAI en JavaScript.

    Deux reserves, tenues a dessein :

    - les chaines restent stockees telles quelles, sans guillemets JSON : le
      backend a des lecteurs DIRECTS de `pref.value` qui ne passent pas par
      cette route (`main.py` pour la recherche web et le mode cabinet,
      `rgpd.py`, `crm.py`, `voice.py`). Une chaine qui ressemble a un litteral
      JSON (« 42 », « true ») revient donc typee : c'est l'ambiguite que le
      stockage en texte a creee, pas une regression.
    - `True` / `False` / `None` sont relus comme des litteraux, pour les bases
      qui existent deja.
    """
    if brut in _LITTERAUX_HERITES:
        return _LITTERAUX_HERITES[brut]
    try:
        valeur = json.loads(brut)
    except (ValueError, TypeError):
        return brut
    # Une chaine JSON relue reste rendue telle qu'elle est stockee.
    return brut if isinstance(valeur, str) else valeur


@router.get("/preferences")
async def get_preferences(
    category: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    """Get all preferences, optionally filtered by category."""
    query = select(Preference)
    if category:
        query = query.where(Preference.category == category)

    result = await session.execute(query)
    preferences = result.scalars().all()

    return {
        pref.key: {
            "value": _valeur_de_preference(pref.value),
            "category": pref.category,
            "updated_at": pref.updated_at.isoformat(),
        }
        for pref in preferences
        # B-1564 : les jetons OAuth et secrets clients restent côté serveur.
        if pref.key != CLE_DELEGATION_REGLAGES_BOT and not est_cle_secrete_de_preference(pref.key)
    }


class EcriturePreference(BaseModel):
    """Corps de `POST /preferences` : la forme que le client envoie déjà
    (`setPreference(key, value, category)` dans services/api/config.ts).

    Pydantic lit ici un corps JSON, la clé comprise. La route PUT prend la même
    valeur dans un corps `{"value": ...}` (B-176) mais lit sa clé dans le
    chemin ; les deux portes délèguent au même corps de fonction.
    """

    # La clé est un nom de préférence, pas un texte libre : la porte PUT ne
    # pouvait produire ni la clé vide ni la clé de 100 ko (segment de chemin),
    # la nouvelle ne doit pas être plus lâche.
    key: str = Field(min_length=1, max_length=200)
    value: str | int | float | bool | list[Any] | dict[str, Any]
    category: str = "general"


@router.post("/preferences")
async def ecrire_preference(
    body: EcriturePreference,
    session: AsyncSession = Depends(get_session),
) -> Any:
    """Enregistre une préférence.

    B-175 : seul `GET` était monté sur ce chemin. La seule fonction d'écriture
    de préférence exposée au client (`setPreference`) rendait donc 405, et le
    réglage « extraction automatique » des Paramètres revenait toujours à sa
    position d'origine en affichant « La préférence n'a pas pu être
    enregistrée ». On délègue à `set_preference` plutôt que de recopier son
    corps : ses trois refus (clés d'API, mode cabinet, adresse de fournisseur
    invalide) restent posés à UN seul endroit.
    """
    return await set_preference(
        key=body.key,
        value=body.value,
        category=body.category,
        session=session,
    )


@router.put("/preferences/{key}")
async def set_preference(
    key: str,
    value: Annotated[str | int | float | bool | list | dict, Body(embed=True)],
    category: str = "general",
    session: AsyncSession = Depends(get_session),
):
    """Set a preference value.

    B-176 : `value` était déclaré en paramètre simple, sans annotation. Or
    `fastapi.dependencies.utils.is_uploadfile_sequence_annotation` rend VRAI
    sur `str | int | float | bool | list | dict` (mesuré : le `list` nu est lu
    comme une séquence pouvant porter des `UploadFile`). `analyze_param` en
    faisait donc un `params.File`, l'OpenAPI annonçait `multipart/form-data`,
    et la forme ainsi annoncée partait dans `_extract_form_body`, dont la
    branche `File` appelle `.read()` sur la valeur reçue : `'str' object has no
    attribute 'read'`, 500. Toutes les autres formes rendaient 422 « value :
    Field required ». Aucune porte n'était appelable.

    `Body(embed=True)` fixe le corps en JSON `{"value": ...}` : la clé reste
    dans le chemin, la catégorie dans l'URL, et `value` reste un paramètre
    nommé pour les appels directs de la fonction.

    Le corps NON embarqué a été écarté après mesure : une union qui contient
    `str` accepte en mode permissif les octets bruts d'un corps de formulaire,
    et la route rendait 200 en enregistrant « value=coucou » comme valeur.
    """
    if key.lower() == CLE_DELEGATION_REGLAGES_BOT:
        raise HTTPException(status_code=400, detail="Gère cet accès dans les réglages du Bot.")

    # Prevent setting API keys through this endpoint
    if "api_key" in key.lower():
        raise HTTPException(
            status_code=400, detail="Use /api-key endpoint for API keys"
        )

    # Revue de release 0.54.0 : le mode cabinet a sa propre porte, qui COMPTE
    # les fiches qui vont sortir du champ des reponses et refuse le premier
    # appel (409) pour montrer ce nombre. L'ecrire ici sauterait le comptage :
    # au redemarrage, main.py relit la preference et pose le mode, sans que
    # personne ait vu ce qu'il allait rendre invisible.
    if key.lower() == "mode_cabinet":
        raise HTTPException(
            status_code=400,
            detail=(
                "Le mode cabinet s'active par POST /api/config/mode-cabinet, "
                "qui compte d'abord les fiches concernees."
            ),
        )

    # B-1563 : le dossier de travail est une frontière de confiance.
    # Sa route dédiée vérifie le chemin et doit rester l'unique porte d'écriture.
    if key.lower() == "working_directory":
        raise HTTPException(
            status_code=400,
            detail="Choisis le dossier de travail par POST /api/config/working-directory.",
        )

    if key.lower() == "web_search_enabled":
        raise HTTPException(
            status_code=400,
            detail="Modifie la recherche web par POST /api/config/web-search.",
        )

    # Revue dette 0.43.4 : ce detour permettait d'ecrire une adresse de
    # fournisseur invalide, relue ensuite sans controle par POST /llm.
    if key.lower().endswith("_base_url"):
        if not isinstance(value, str) or not _base_url_valide(value.strip()):
            raise HTTPException(
                status_code=400,
                detail="Adresse invalide : http(s):// avec un hôte, sans espace",
            )

    # Serialize value
    # B-252 : `str(value)` rendait « True » pour un booleen et « 42 » pour un
    # entier, indistinguables d'une chaine a la relecture. Tout ce qui n'est pas
    # une chaine part en JSON ; les chaines restent stockees telles quelles,
    # pour les lecteurs directs de `pref.value` cites par `_valeur_de_preference`.
    value_str = value if isinstance(value, str) else json.dumps(value)

    # Get or create preference
    result = await session.execute(select(Preference).where(Preference.key == key))
    pref = result.scalar_one_or_none()

    if pref:
        pref.value = value_str
        pref.category = category
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(
            key=key,
            value=value_str,
            category=category,
        )
        session.add(pref)

    try:
        await session.commit()
    except IntegrityError:
        # B-273 : `preferences.key` est UNIQUE, et cette porte ne l'assumait
        # pas. Deux requetes qui s'entrelacent sur l'await du SELECT lisent
        # toutes deux « cle absente » et inserent toutes deux : la seconde
        # violait la contrainte, rendait 500, et l'exception TRAVERSAIT
        # l'application ASGI. Meme geste que `_mark_onboarding_completed`
        # (01/09/2026) : ce qui compte est l'etat final, pas d'avoir gagne la
        # course. La ligne existe maintenant, on y ecrit la valeur demandee.
        await session.rollback()
        result = await session.execute(
            select(Preference).where(Preference.key == key)
        )
        pref = result.scalar_one_or_none()
        if pref is None:
            raise
        pref.value = value_str
        pref.category = category
        pref.updated_at = datetime.now(UTC)
        await session.commit()

    return {"success": True, "key": key, "value": value}


# ============================================================
# Web Search Settings
# ============================================================


@router.get("/web-search")
async def get_web_search_status(session: AsyncSession = Depends(get_session)):
    """Get web search configuration status."""
    result = await session.execute(
        select(Preference).where(Preference.key == "web_search_enabled")
    )
    pref = result.scalar_one_or_none()
    enabled = pref.value.lower() == "true" if pref else True  # Default: enabled

    # Vérifier si Brave Search est configuré
    has_brave = bool(os.environ.get("BRAVE_API_KEY"))
    if not has_brave:
        has_brave, _ = await _check_key_decryptable(session, "brave_api_key")

    others_provider = "Brave Search API" if has_brave else "DuckDuckGo (tool calling)"
    description = (
        f"Gemini utilise le grounding Google Search natif. "
        f"Les autres LLMs (Claude, GPT, Mistral, Grok) utilisent {others_provider} via tool calling."
    )

    return {
        "enabled": enabled,
        "providers": {
            "gemini": "Google Search Grounding (natif)",
            "others": others_provider,
        },
        "has_brave_key": has_brave,
        "description": description,
    }


@router.get("/mode-cabinet")
async def get_mode_cabinet(
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    """Le carnet général est-il cloisonné par dossier ?

    Chantier C : pour une profession au secret, voir le carnet commun depuis un
    dossier client est éliminatoire. Pour un artisan, le cloisonner serait une
    punition. D'où un réglage, dont le défaut reste le carnet partagé.
    """
    resultat = await session.execute(
        select(Preference).where(Preference.key == "mode_cabinet")
    )
    preference = resultat.scalar_one_or_none()
    actif = preference is not None and preference.value.lower() == "true"
    return {"enabled": actif}


# response_model=None : la route rend soit un dict, soit une JSONResponse
# (le 409 structuré), et FastAPI ne sait pas dériver un modèle de cette union.
@router.post("/mode-cabinet", response_model=None)
async def set_mode_cabinet(
    enabled: bool,
    confirme: bool = False,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object] | JSONResponse:
    """Active ou coupe le cloisonnement du carnet par dossier.

    L'activation n'est JAMAIS silencieuse. Toute fiche créée depuis l'écran est
    générale : activer le cloisonnement les retire d'un coup des conversations
    rattachées à un dossier — y compris la fiche du client de ce dossier. Un
    avocat qui ouvre le dossier Rousset perdrait Valette, et Mme Rousset avec.

    Le premier appel compte les fiches concernées et refuse (409). Le second,
    avec `confirme=true`, applique. Couper le mode ne masque rien : aucune
    confirmation n'est demandée.
    """
    from app.models.entities import Contact
    from sqlalchemy import func, or_, select

    if enabled and not confirme:
        compte = await session.execute(
            select(func.count()).select_from(Contact).where(
                or_(Contact.scope == "global", Contact.scope.is_(None))
            )
        )
        fiches_generales = compte.scalar_one()
        # JSONResponse et non HTTPException : le gestionnaire global aplatit
        # toute HTTPException en `str(detail)` (`main.py:596`), ce qui rendrait
        # le compteur inexploitable par l'écran qui doit l'afficher.
        return JSONResponse(
            status_code=409,
            content={
                "code": "CLOISONNEMENT_A_CONFIRMER",
                "message": (
                    f"{fiches_generales} fiche(s) sont encore générales et "
                    "disparaîtront des conversations rattachées à un dossier, "
                    "y compris celles du dossier lui-même. Rattache-les à leur "
                    "dossier, ou confirme."
                ),
                "fiches_generales": fiches_generales,
            },
        )

    resultat = await session.execute(
        select(Preference).where(Preference.key == "mode_cabinet")
    )
    preference = resultat.scalar_one_or_none()

    if preference:
        preference.value = str(enabled).lower()
        preference.updated_at = datetime.now(UTC)
    else:
        preference = Preference(
            key="mode_cabinet",
            value=str(enabled).lower(),
            category="features",
        )
        session.add(preference)

    await session.commit()

    # La politique vit dans un cache, comme le garde de recherche web : sans
    # cette ligne, le réglage n'aurait effet qu'au prochain démarrage.
    from app.services.cloisonnement import poser_mode_cabinet

    poser_mode_cabinet(enabled)

    return {"success": True, "enabled": enabled}


@router.post("/web-search")
async def set_web_search_status(
    enabled: bool,
    session: AsyncSession = Depends(get_session),
):
    """Enable or disable web search for LLMs."""
    result = await session.execute(
        select(Preference).where(Preference.key == "web_search_enabled")
    )
    pref = result.scalar_one_or_none()

    if pref:
        pref.value = str(enabled).lower()
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(
            key="web_search_enabled",
            value=str(enabled).lower(),
            category="features",
        )
        session.add(pref)

    await session.commit()

    # Le garde vit dans le service de recherche : sans cette ligne,
    # l'interrupteur n'aurait effet qu'au prochain démarrage.
    from app.services.web_search import poser_autorisation_recherche

    poser_autorisation_recherche(enabled)

    return {"success": True, "enabled": enabled}


@router.delete("/preferences/{key}")
async def delete_preference(
    key: str,
    session: AsyncSession = Depends(get_session),
):
    """Delete a preference."""
    if key.lower() == CLE_DELEGATION_REGLAGES_BOT:
        raise HTTPException(status_code=400, detail="Gère cet accès dans les réglages du Bot.")
    # B-053 : le garde posé sur set_preference avait un jumeau resté ouvert.
    # Effacer la clé ici coupait le cloisonnement d'un cabinet sans comptage,
    # sans confirmation et sans trace, et laissait la base en désaccord avec
    # le cache du processus (poser_mode_cabinet n'était jamais appelé). Le
    # contrôle passe AVANT la recherche, sinon une clé en majuscules sortirait
    # en 404 au lieu d'être refusée.
    if key.lower() == "mode_cabinet":
        raise HTTPException(
            status_code=400,
            detail=(
                "Le mode cabinet se coupe par POST /api/config/mode-cabinet, "
                "qui applique la politique au processus en cours."
            ),
        )

    # B-1710 : effacer ce choix ferait reprendre au préréglage MCP son dossier
    # de repli, hors du chemin dédié que l'utilisatrice avait validé.
    if key.lower() == "working_directory":
        raise HTTPException(
            status_code=400,
            detail="Le dossier de travail se choisit par POST /api/config/working-directory.",
        )

    if key.lower() == "web_search_enabled":
        raise HTTPException(
            status_code=400,
            detail="Modifie la recherche web par POST /api/config/web-search.",
        )

    # B-1711 : la route dédiée vide aussi les caches LLM et fournisseur.
    # Ici, une suppression SQL seule laisse la clé utilisable en mémoire.
    if "api_key" in key.lower():
        raise HTTPException(
            status_code=400,
            detail="Supprime la clé par DELETE /api/config/api-key/{provider}.",
        )

    result = await session.execute(select(Preference).where(Preference.key == key))
    pref = result.scalar_one_or_none()

    if not pref:
        raise HTTPException(status_code=404, detail="Preference not found")

    await session.delete(pref)
    await session.commit()

    return {"deleted": True, "key": key}


@router.post("/export")
async def export_data(
    session: AsyncSession = Depends(get_session),
):
    """Exporte les données de portabilité, sans les secrets de connexion.

    Le JSON contient les métadonnées des fichiers, pas les fichiers eux-mêmes.
    """
    # Les deux routes utilisent le même assembleur et le même masquage.
    from app.routers.data import export_all_data

    return await export_all_data(session)



@router.get("/stats")
async def get_stats(
    session: AsyncSession = Depends(get_session),
):
    """Get usage statistics."""
    from app.models.entities import Contact, Conversation, FileMetadata, Message, Project
    from sqlmodel import func

    # Count entities
    contacts_count = (
        await session.execute(select(func.count()).select_from(Contact))
    ).scalar()
    projects_count = (
        await session.execute(select(func.count()).select_from(Project))
    ).scalar()
    conversations_count = (
        await session.execute(select(func.count()).select_from(Conversation))
    ).scalar()
    messages_count = (
        await session.execute(select(func.count()).select_from(Message))
    ).scalar()
    files_count = (
        await session.execute(select(func.count()).select_from(FileMetadata))
    ).scalar()

    # Uptime
    uptime = (datetime.now(UTC) - _startup_time).total_seconds()

    return {
        "entities": {
            "contacts": contacts_count,
            "projects": projects_count,
            "conversations": conversations_count,
            "messages": messages_count,
            "files": files_count,
        },
        "uptime_seconds": uptime,
        "data_dir": str(settings.data_dir),
        "db_path": str(settings.db_path),
    }


@router.get("/stats/qdrant")
async def get_qdrant_stats():
    """Get Qdrant vector store statistics."""
    from app.services.qdrant import get_qdrant_service

    try:
        service = get_qdrant_service()
        stats = service.get_stats()
        return {
            "status": "connected",
            "collection": settings.qdrant_collection,
            **stats,
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
        }


# ============================================================
# User Profile / Identity Endpoints
# ============================================================


async def _mark_onboarding_completed(session: AsyncSession) -> Preference:
    """Pose le marqueur d'onboarding de façon idempotente."""
    result = await session.execute(
        select(Preference).where(Preference.key == "onboarding_completed")
    )
    pref = result.scalar_one_or_none()
    now = datetime.now(UTC)
    if pref:
        pref.value = "true"
        pref.category = "system"
        pref.updated_at = now
    else:
        pref = Preference(
            key="onboarding_completed",
            value="true",
            category="system",
            updated_at=now,
        )
        session.add(pref)
    try:
        await session.commit()
    except IntegrityError:
        # 01/09/2026 : la docstring promet l'idempotence, et elle tient pour
        # deux appels SUCCESSIFS. Sous concurrence, deux requetes lisent
        # « marqueur absent » en meme temps, les deux inserent, et la seconde
        # violait la contrainte d'unicite : 500 rendu a l'appelant alors que
        # le marqueur EST pose. Ce qui compte est l'etat final, pas d'avoir
        # gagne la course.
        await session.rollback()
        result = await session.execute(
            select(Preference).where(Preference.key == "onboarding_completed")
        )
        pref = result.scalar_one_or_none()
        if pref is None:
            raise
    return pref


@router.get("/profile", response_model=UserProfileResponse | None)
async def get_profile(session: AsyncSession = Depends(get_session)):
    """
    Get user profile / identity.

    Returns the configured user profile or null if not set.
    """
    from app.services.user_profile import ProfilIllisible, get_user_profile

    try:
        profile = await get_user_profile(session, erreur_si_illisible=True)
    except ProfilIllisible as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    if not profile:
        return None

    return UserProfileResponse(
        name=profile.name,
        nickname=profile.nickname,
        company=profile.company,
        role=profile.role,
        context=profile.context,
        email=profile.email,
        location=profile.location,
        address=profile.address,
        siren=profile.siren,
        tva_intra=profile.tva_intra,
        siret=profile.siret,
        code_ape=profile.code_ape,
        nda=profile.nda,
        legal_form=profile.legal_form,
        share_capital=profile.share_capital,
        billing_address=profile.billing_address,
        regime_tva=profile.regime_tva,
        logo_png=profile.logo_png,
        iban=profile.iban,
        display_name=profile.display_name(),
    )


@router.post("/profile", response_model=UserProfileResponse)
async def set_profile(
    request: UserProfileUpdate,
    session: AsyncSession = Depends(get_session),
):
    """
    Set user profile / identity.

    This is used to personalize THÉRÈSE responses and fix the
    issue where the assistant might call the user by wrong names.
    """
    from app.services.iban import normaliser_iban
    from app.services.logo import preparer_logo
    from app.services.user_profile import (
        ProfilIllisible,
        UserProfile,
        set_cached_profile,
        set_user_profile,
    )

    try:
        iban = normaliser_iban(request.iban) if request.iban is not None else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    logo = request.logo
    if logo:
        try:
            logo = await run_in_threadpool(preparer_logo, logo)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    profile = UserProfile(
        logo_png=logo,
        iban=iban,
        name=request.name,
        nickname=request.nickname,
        company=request.company,
        role=request.role,
        context=request.context,
        email=request.email,
        location=request.location,
        address=request.address,
        siren=request.siren,
        tva_intra=request.tva_intra,
        siret=request.siret,
        code_ape=request.code_ape,
        nda=request.nda,
        legal_form=request.legal_form,
        share_capital=request.share_capital,
        billing_address=request.billing_address,
        regime_tva=request.regime_tva,
    )

    try:
        saved_profile = await set_user_profile(session, profile, proteger_profil_existant=True)
    except ProfilIllisible as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    # Update cache for LLM service
    set_cached_profile(saved_profile)

    # L'identité est le premier jalon durable de l'onboarding. Le marqueur est
    # posé côté backend dès que ce profil valide est enregistré, afin qu'un
    # arrêt pendant les étapes suivantes ne relance pas le wizard au démarrage.
    await _mark_onboarding_completed(session)

    return UserProfileResponse(
        name=saved_profile.name,
        nickname=saved_profile.nickname,
        company=saved_profile.company,
        role=saved_profile.role,
        context=saved_profile.context,
        email=saved_profile.email,
        location=saved_profile.location,
        address=saved_profile.address,
        siren=saved_profile.siren,
        tva_intra=saved_profile.tva_intra,
        siret=saved_profile.siret,
        code_ape=saved_profile.code_ape,
        nda=saved_profile.nda,
        legal_form=saved_profile.legal_form,
        share_capital=saved_profile.share_capital,
        billing_address=saved_profile.billing_address,
        regime_tva=saved_profile.regime_tva,
        logo_png=saved_profile.logo_png,
        iban=saved_profile.iban,
        display_name=saved_profile.display_name(),
    )


@router.delete("/profile")
async def delete_profile(session: AsyncSession = Depends(get_session)):
    """Delete user profile."""
    from app.services.user_profile import delete_user_profile

    deleted = await delete_user_profile(session)

    return {"deleted": deleted}


def _consignes_du_profil() -> Consignes:
    dossier = settings.data_dir
    if dossier is None:
        raise HTTPException(status_code=503, detail="Le dossier du profil est indisponible.")
    try:
        return Consignes.lire(dossier)
    except ConsignesInaccessibles as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Impossible de lire les consignes de ce profil.") from exc


@router.get("/therese-md")
async def get_therese_md() -> dict[str, str | bool | None]:
    return _consignes_du_profil().vue()


class ThereseMdRequest(BaseModel):
    """B-512 : le corps était un dict libre, sans type ni borne."""

    content: str = Field(max_length=200_000)
    revision: str | None = Field(default=None, max_length=64)


class AdoptionConsignesRequest(BaseModel):
    revision: str = Field(max_length=64)
    source: Literal["THERESE.md", "agent.md"]


class RetourConsignesRequest(BaseModel):
    revision: str = Field(max_length=64)
    remplacer: bool = False


@contextmanager
def _erreurs_consignes() -> Iterator[None]:
    try:
        yield
    except ConsignesInaccessibles as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Impossible d’écrire les consignes. Vérifie le dossier du profil.") from exc


@router.post("/therese-md")
async def save_therese_md(request: ThereseMdRequest) -> dict[str, str | bool | None]:
    async with verrou_consignes:
        with _erreurs_consignes():
            consignes = _consignes_du_profil()
            consignes.verifier_revision(request.revision)
            consignes.enregistrer(request.content)
            return {**_consignes_du_profil().vue(), "success": True}


@router.post("/therese-md/adopter")
async def adopter_consignes(request: AdoptionConsignesRequest) -> dict[str, str | bool | None]:
    async with verrou_consignes:
        with _erreurs_consignes():
            consignes = _consignes_du_profil()
            consignes.verifier_revision(request.revision)
            consignes.adopter(request.source)
            return _consignes_du_profil().vue()


@router.post("/therese-md/retour-088")
async def preparer_retour_consignes(request: RetourConsignesRequest) -> dict[str, str | bool | None]:
    async with verrou_consignes:
        with _erreurs_consignes():
            consignes = _consignes_du_profil()
            consignes.verifier_revision(request.revision)
            consignes.preparer_retour(request.remplacer)
            return _consignes_du_profil().vue()


@router.post("/profile/import-claude-md", response_model=UserProfileResponse)
async def import_claude_md(
    request: ImportClaudeMdRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Import user profile from a THERESE.md file.

    Parses the THERESE.md file to extract user identity information
    like name, nickname, company, role, etc.
    """
    from app.services.user_profile import (
        import_from_claude_md,
        set_cached_profile,
    )

    try:
        profile = await import_from_claude_md(session, request.file_path)
    except FileNotFoundError as e:
        # B-353 (05/09/2026) : un chemin absent remontait en 500 générique.
        raise HTTPException(
            status_code=404,
            detail="Fichier THERESE.md introuvable à ce chemin, vérifie-le.",
        ) from e
    except ValueError as e:
        # B-1330 : un fichier sans nom (ou un chemin qui n'est pas un fichier)
        # répondait 500 « réessaie ».
        raise HTTPException(status_code=422, detail=str(e)) from e

    # Update cache
    set_cached_profile(profile)

    # B-1323 : la facturation fait partie de la réponse ; omise, l'écran des
    # Paramètres l'affichait vide et « Enregistrer » l'effaçait en base.
    return UserProfileResponse(
        name=profile.name,
        nickname=profile.nickname,
        company=profile.company,
        role=profile.role,
        context=profile.context,
        email=profile.email,
        location=profile.location,
        address=profile.address,
        siren=profile.siren,
        tva_intra=profile.tva_intra,
        siret=profile.siret,
        code_ape=profile.code_ape,
        nda=profile.nda,
        legal_form=profile.legal_form,
        share_capital=profile.share_capital,
        billing_address=profile.billing_address,
        regime_tva=profile.regime_tva,
        logo_png=profile.logo_png,
        iban=profile.iban,
        display_name=profile.display_name(),
    )


# ============================================================
# Working Directory Endpoints
# ============================================================


@router.get(
    "/working-directory", response_model=WorkingDirectoryResponse, response_model_exclude_unset=True,
)
async def get_working_directory(session: AsyncSession = Depends(get_session)):
    """Get current working directory setting."""
    result = await session.execute(
        select(Preference).where(Preference.key == "working_directory")
    )
    pref = result.scalar_one_or_none()

    if not pref:
        return WorkingDirectoryResponse(path=None, exists=False)

    path = Path(pref.value)
    return WorkingDirectoryResponse(
        path=pref.value,
        exists=path.exists() and path.is_dir(),
    )


def _avertissement_facturation(dossier: Path) -> str | None:
    """Sonde le lien dans le dossier des PDF, ou son parent s'il reste à créer."""
    factures = dossier / "factures"
    try:
        if factures.resolve() != factures:
            return None
        cible = factures if factures.is_dir() else dossier
        with TemporaryDirectory(prefix=".therese-liens-", dir=cible) as temporaire:
            source = Path(temporaire) / "source"
            source.touch(exist_ok=False)
            try:
                os.link(source, source.with_name("lien"))
            except OSError as erreur:
                # Sur Linux, EPERM peut aussi indiquer une politique de montage.
                # Le message décrit le refus observé pour la tentative courante.
                refus_posix = erreur.errno in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS)
                # Win32 : ERROR_INVALID_FUNCTION et ERROR_NOT_SUPPORTED.
                refus_windows = getattr(erreur, "winerror", None) in (1, 50)
                if refus_posix or refus_windows:
                    return (
                        "THÉRÈSE n’a pas pu créer de lien physique dans ce dossier. "
                        "Les PDF de devis et de factures peuvent échouer. "
                        "Choisis un dossier dédié sur le disque interne, par exemple dans Documents."
                    )
    except (OSError, RuntimeError):
        # Une sonde impossible ne permet aucune conclusion sur les liens.
        return None
    return None


@router.post("/working-directory", response_model=WorkingDirectoryResponse)
async def set_working_directory(
    request: WorkingDirectoryUpdate,
    session: AsyncSession = Depends(get_session),
):
    """
    Set the working directory for file operations.

    Validates that the path exists and is a directory.
    """
    from app.services.path_security import dossier_de_cles, refuse_comme_dossier_de_travail

    if not (request.path or "").strip():
        raise HTTPException(status_code=400, detail="Indique un chemin de dossier.")

    path = Path(request.path).expanduser()

    # B-554 (05/09/2026) : un composant de chemin trop long fait lever une
    # OSError par os.stat, que pathlib ne convertit pas en False ; elle
    # traversait jusqu'au 500 générique.
    try:
        existe = path.exists()
    except OSError:
        raise HTTPException(
            status_code=400, detail="Ce chemin n'est pas utilisable (trop long ou mal formé)."
        )
    if not existe:
        raise HTTPException(status_code=400, detail="Ce chemin n'existe pas.")

    if not path.is_dir():
        raise HTTPException(status_code=400, detail="Ce chemin n'est pas un dossier.")

    # B-513 (05/09/2026, décision de Ludo) : le dossier de travail est une
    # FRONTIÈRE DE CONFIANCE (racine du préréglage MCP filesystem, périmètre
    # des outils fichiers). La racine du disque, un dossier système et le
    # dossier personnel entier sont refusés : il faut un dossier dédié.
    resolu = path.resolve()
    refus = "Choisis un dossier de travail dédié (par exemple un sous-dossier de ton dossier personnel) : ni la racine du disque, ni un dossier système, ni ton dossier personnel entier."
    if refuse_comme_dossier_de_travail(resolu):
        # 0.91 (lot cartes) : ~/.ssh refusé avec sa raison, en mots simples.
        if dossier_de_cles(resolu):
            from app.services.dossiers_du_chat import REFUS_DOSSIER_DE_CLES
            refus = REFUS_DOSSIER_DE_CLES
        raise HTTPException(status_code=400, detail=refus)

    avertissement = await run_in_threadpool(_avertissement_facturation, resolu)

    # Get or create preference
    result = await session.execute(
        select(Preference).where(Preference.key == "working_directory")
    )
    pref = result.scalar_one_or_none()

    if pref:
        pref.value = str(resolu)
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(
            key="working_directory",
            value=str(resolu),
            category="files",
        )
        session.add(pref)

    await session.commit()
    # 0.91 (point 17 quinquies) : le connecteur Fichiers suit le dossier de
    # travail. Figé à l'installation, il restait sur Documents (03/12, 06/12).
    from app.routers import mcp as routeur_mcp

    await routeur_mcp.recadrer_connecteur_fichiers(str(resolu))

    return WorkingDirectoryResponse(
        path=str(resolu),
        exists=True,
        avertissement_facturation=avertissement,
    )


# ============================================================
# LLM Configuration Endpoints
# ============================================================


async def _available_models_for(provider_value: str) -> list[str]:
    """
    Liste des modeles disponibles pour un provider donne.

    Source de verite unique utilisee par GET et POST /llm : sans ca, un POST
    de bascule de provider renvoyait une liste vide pour les providers cloud
    (le selecteur frontend tombait a 1 seul modele apres changement).
    """
    available_models: list[str] = []
    # 0.48 : les listes vivent dans le catalogue neutre
    # (services/modeles_catalogue.py), relevé aux sources à chaque release.
    # Le PREMIER de chaque liste est le frontier que l'interface
    # pré-sélectionne : l'ordre EST la recommandation.
    from app.services.modeles_catalogue import modeles_ordonnes
    if provider_value == "anthropic":
        available_models = modeles_ordonnes("anthropic")
    elif provider_value == "openai":
        available_models = modeles_ordonnes("openai")
    elif provider_value == "gemini":
        available_models = modeles_ordonnes("gemini")
    elif provider_value == "mistral":
        available_models = modeles_ordonnes("mistral")
    elif provider_value == "grok":
        available_models = modeles_ordonnes("grok")
    elif provider_value == "glm":
        available_models = modeles_ordonnes("glm")
    elif provider_value == "kimi":
        available_models = modeles_ordonnes("kimi")
    elif provider_value == "qwen":
        available_models = modeles_ordonnes("qwen")
    elif provider_value == "minimax":
        available_models = modeles_ordonnes("minimax")
    elif provider_value == "synthetic":
        # 0.91 : la lecture vit dans le fournisseur, partagée avec le Board.
        from app.services.providers.synthetic import modeles_synthetic_en_ligne

        en_ligne: list[str] = await modeles_synthetic_en_ligne(await get_http_client())
        return en_ligne
    elif provider_value == "deepseek":
        available_models = modeles_ordonnes("deepseek")
    elif provider_value == "openrouter":
        # OpenRouter : fetch dynamique des modèles disponibles ; le repli
        # dérive du catalogue (panel 0.48 : la copie en dur divergeait en
        # silence au relevé suivant).
        fallback_models = list(modeles_ordonnes("openrouter"))
        try:
            from app.services.llm import _get_api_key_from_db
            or_key = _get_api_key_from_db("openrouter") or os.environ.get("OPENROUTER_API_KEY", "")
            if or_key:
                client = await get_http_client()
                resp = await client.get(
                    "https://openrouter.ai/api/v1/models",
                    headers={"Authorization": f"Bearer {or_key}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    models = [m["id"] for m in data.get("data", []) if m.get("id")]
                    # Trier : providers connus en premier, puis alphabétique
                    priority_prefixes = ["anthropic/", "openai/", "google/", "meta-llama/", "mistralai/"]
                    def sort_key(m):
                        for i, p in enumerate(priority_prefixes):
                            if m.startswith(p):
                                return (i, m)
                        return (len(priority_prefixes), m)
                    available_models = sorted(dict.fromkeys(models), key=sort_key) or fallback_models
                else:
                    available_models = fallback_models
            else:
                available_models = fallback_models
        except Exception as e:
            logger.warning(f"Failed to fetch OpenRouter models: {e}")
            available_models = fallback_models
    elif provider_value == "ollama":
        # F-14 : lister les modèles Ollama installés localement
        try:
            client = await get_http_client()
            resp = await client.get(f"{settings.ollama_base_url}/api/tags", timeout=5.0)
            if resp.status_code == 200:
                from app.services.ollama_capabilites import gere_les_outils

                data = resp.json()
                # BUG-169 : un modèle incapable d'appeler des outils ne peut ni
                # créer un contact, ni poser un rendez-vous, ni produire un
                # document. Le proposer, c'est promettre ce qu'il ne fera pas —
                # un testeur a attendu 3 min 26 s avant une réponse dégradée.
                # Il reste visible plus bas, désactivé et motivé, plutôt que
                # masqué : disparaître sans explication est le défaut qu'on
                # corrige partout ailleurs dans cette version.
                available_models = [
                    m.get("name", "") for m in data.get("models", [])
                    if m.get("name")
                    and _categorize_ollama_model(m["name"]) == "chat"
                    and gere_les_outils(m["name"])
                ]
        except Exception:
            # Ollama non disponible - liste vide, pas d'erreur
            available_models = []
    return available_models


@router.get("/capacites")
async def get_capacites_manifeste() -> dict:
    """Schéma et empreinte du manifeste de capacités (0.44).

    La moitié backend du contrôle de génération : le frontend embarque le même
    fichier canonique dans son bundle et compare au démarrage. Une divergence
    signale un frontend et un sidecar packagés à des moments différents.
    """
    from app.services.capacites import capacites, charger_manifeste, empreinte_manifeste

    return {
        "schema": charger_manifeste().get("schema", 0),
        "empreinte": empreinte_manifeste(),
        "nombre_capacites": len(capacites()),
    }


# Un repère de lecture par profil, indépendant des autorisations de transfert.
_CHOIX_MISTRAL = "choix_preversion_mistral_1"


def _preversion_enregistree(etapes: dict[str, Preference]) -> str | None:
    from app.services.modeles_catalogue import PREVERSIONS_MISTRAL, frontier

    fournisseur = etapes.get("llm_provider")
    if fournisseur is None or fournisseur.value != "mistral":
        return None
    modele = etapes.get("llm_model")
    actif = (modele.value if modele else None) or frontier("mistral")
    return actif if actif in PREVERSIONS_MISTRAL else None


async def _choix_mistral_fait(session: AsyncSession) -> bool:
    resultat = await session.execute(select(Preference).where(Preference.key == _CHOIX_MISTRAL))
    choix = resultat.scalar_one_or_none()
    return choix is not None and choix.value == "true"


@router.get("/llm", response_model=LLMConfigResponse)
async def get_llm_config(session: AsyncSession = Depends(get_session), sans_catalogue: bool = False):
    """Get current LLM configuration."""
    from app.services.llm import LLMProvider as LLMProvider_module
    from app.services.llm import get_llm_service
    from app.services.memory_card_context import destination_cloud, libelle_destination

    service = get_llm_service()
    config = service.config

    if sans_catalogue:
        # Avant le premier envoi, lire seulement la destination locale.
        # Lister les modèles peut joindre un fournisseur.
        return LLMConfigResponse(
            provider=config.provider.value, model=config.model,
            choix_mistral_fait=await _choix_mistral_fait(session),
        )

    if config.provider.value == "chatgpt":
        from ..services import chatgpt

        try:
            modeles = chatgpt.modeles_disponibles(config.compte_chatgpt)
        except chatgpt.ErreurChatGPT:
            modeles = []
        return LLMConfigResponse(
            provider="chatgpt", model=config.model, compte_chatgpt=config.compte_chatgpt,
            consent_provider=destination_cloud(config), consent_label=libelle_destination(config),
            available_models=modeles, available=config.model in modeles,
        )

    # Get available models for the provider (source unique partagee avec POST)
    available_models = await _available_models_for(config.provider.value)
    config_available = (
        bool(available_models)
        if config.provider.value == "ollama"
        else bool(config.api_key and config.model)
    )

    # Inclure le modele actif dans la liste s il est custom
    if config.model and config.model not in available_models:
        available_models.append(config.model)

    return LLMConfigResponse(
        consent_provider=destination_cloud(config),
        consent_label=libelle_destination(config),
        provider=config.provider.value,
        model=config.model,
        choix_mistral_fait=config.provider == LLMProvider.MISTRAL and await _choix_mistral_fait(session),
        available_models=available_models,
        available=config_available,
        effort=config.effort,
        effort_resolu=config.effort_resolu,
        base_url=config.base_url if config.provider != LLMProvider_module.OLLAMA else None,
    )


def _base_url_valide(adresse: str) -> bool:
    """Délègue au module neutre : la même règle pour tout lecteur/écrivain."""
    from app.services.providers.base import adresse_fournisseur_valide

    return bool(adresse_fournisseur_valide(adresse))


@router.get("/llm/models/{provider_value}")
async def get_available_models(provider_value: str) -> dict[str, Any]:
    """Catalogue des modèles d'un fournisseur - LA source, servie au frontend.

    Dette 0.43.4 : quatre copies du catalogue vivaient dans le frontend et
    divergeaient déjà (l'onboarding proposait encore gpt-5.3-codex, retiré
    partout ailleurs). Le frontend interroge cette route ; les noms lisibles
    et les badges restent une décoration locale, la LISTE vient d'ici.
    """
    from app.services.llm import LLMProvider

    try:
        LLMProvider(provider_value)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=f"Fournisseur inconnu : {provider_value}"
        )
    return {
        "provider": provider_value,
        "models": await _available_models_for(provider_value),
    }


@router.post("/llm", response_model=LLMConfigResponse)
async def set_llm_config(
    request: LLMConfigUpdate,
    session: AsyncSession = Depends(get_session),
):
    """
    Set LLM provider and model.

    This updates the current LLM configuration for the session.
    """
    import app.services.llm as llm_module
    from app.services.llm import LLMConfig, LLMProvider, LLMService
    from app.services.modeles_catalogue import PREVERSIONS_MISTRAL

    montre = request.preversion_mistral
    if montre is not None:
        # À l’ouverture, même un profil dont la clé manque peut choisir.
        # Ne pas initialiser le service pour lire une préférence.
        service = llm_module._llm_service
        if service is None:
            prefs = await session.execute(select(Preference).where(
                (Preference.key == "llm_provider") | (Preference.key == "llm_model")
            ))
            actif = _preversion_enregistree({p.key: p for p in prefs.scalars()})
        else:
            actif = service.config.model if service.config.provider == LLMProvider.MISTRAL else None
        if (
            request.provider != "mistral" or montre not in PREVERSIONS_MISTRAL or actif != montre
            or request.model not in (montre, "mistral-large-4-0")
        ):
            raise HTTPException(409, "Le modèle a changé. Vérifie ton choix avant de réessayer.")

    if request.provider == "chatgpt":
        from ..services import chatgpt
        from ..services.providers.base import Abonnement

        compte = request.compte_chatgpt
        courant = llm_module._llm_service
        if compte is None and courant and courant.config.provider == Abonnement.CHATGPT:
            compte = courant.config.compte_chatgpt
        if not compte or request.base_url is not None:
            raise HTTPException(400, "Sélectionne un compte ChatGPT connecté, sans adresse personnalisée.")
        try:
            if request.model not in chatgpt.modeles_disponibles(compte):
                raise HTTPException(400, "Choisis un modèle disponible pour ce compte ChatGPT.")
        except chatgpt.ErreurChatGPT as exc:
            raise HTTPException(409, str(exc)) from None
        choix = LLMConfig(provider=Abonnement.CHATGPT, model=request.model, compte_chatgpt=compte)
        for cle, valeur in (("llm_provider", "chatgpt"), ("llm_model", request.model), ("llm_compte_chatgpt", compte)):
            ancienne = (await session.execute(select(Preference).where(Preference.key == cle))).scalar_one_or_none()
            if ancienne:
                ancienne.value = valeur
                ancienne.updated_at = datetime.now(UTC)
            else:
                session.add(Preference(key=cle, value=valeur, category="llm"))
        await session.commit()
        llm_module._llm_service = LLMService(choix)
        return await get_llm_config(session)

    # Validate provider
    try:
        provider = LLMProvider(request.provider)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid provider: {request.provider}",
        )

    # Un ancien profil ou une fenêtre déjà ouverte peut encore poster l’alias.
    if provider == LLMProvider.MISTRAL:
        from app.services.modeles_catalogue import modele_en_service

        request.model = modele_en_service(request.model, request.provider) or request.model

    # Get the API key for the provider
    api_key = None
    base_url = None

    # Helper: déchiffrer la clé API stockée en DB (chiffrée Fernet)
    def _decrypt_pref_value(pref_value: str) -> str | None:
        if not pref_value:
            return None
        if is_value_encrypted(pref_value):
            try:
                return decrypt_value(pref_value)
            except Exception:
                logger.warning("Échec déchiffrement clé API dans set_llm_config")
                return None
        return pref_value

    env_key_map = CLES_API_PAR_FOURNISSEUR

    if provider == LLMProvider.OLLAMA:
        base_url = settings.ollama_base_url
    elif provider in env_key_map:
        _env_var, pref_key = env_key_map[provider]
        result = await session.execute(
            select(Preference).where(Preference.key == pref_key)
        )
        pref = result.scalar_one_or_none()
        # B-1335 : la clé saisie dans Paramètres d'abord (B-530) ;
        # l'environnement ensuite, et seulement sous la garde de B-200 (jamais
        # à l'insu de l'utilisateur dans la version installée).
        api_key = _decrypt_pref_value(pref.value) if pref else None
        if not api_key:
            from app.services.llm import _cle_depuis_environnement

            api_key = _cle_depuis_environnement(provider.value)

    # Adresse personnalisée (dette 0.43.4). Portée par fournisseur - l'adresse
    # d'espace de travail Qwen n'a aucun sens pour OpenAI. None = conserver
    # l'existante, chaîne vide = effacer.
    if provider != LLMProvider.OLLAMA:
        cle_base_url = f"{provider.value}_base_url"
        result = await session.execute(
            select(Preference).where(Preference.key == cle_base_url)
        )
        pref_base = result.scalar_one_or_none()
        if request.base_url is None:
            base_url = pref_base.value or None if pref_base else None
            # Defense en profondeur : une adresse invalide arrivee par un autre
            # chemin d'ecriture ne doit jamais atteindre le fournisseur.
            if base_url and not _base_url_valide(base_url):
                logger.warning(
                    "Adresse %s stockee invalide (%r) : ignoree", cle_base_url, base_url
                )
                base_url = None
        else:
            demandee = request.base_url.strip()
            if demandee and not _base_url_valide(demandee):
                raise HTTPException(
                    status_code=400,
                    detail="Adresse invalide : http(s):// avec un hôte, sans espace",
                )
            base_url = demandee or None
            if pref_base:
                pref_base.value = demandee
                pref_base.updated_at = datetime.now(UTC)
            else:
                session.add(Preference(
                    key=cle_base_url, value=demandee, category="llm",
                ))

    # Effort de raisonnement (10/07/2026) : None = conserver le reglage
    # existant ; "auto" = defaut serveur (rien d'envoye, preference posee).
    if request.effort is None:
        result = await session.execute(
            select(Preference).where(Preference.key == "llm_effort")
        )
        pref_effort = result.scalar_one_or_none()
        stored_effort = pref_effort.value if pref_effort else "auto"
    else:
        stored_effort = request.effort
    effective_effort = None if stored_effort == "auto" else stored_effort

    # Create new config
    config = LLMConfig(
        provider=provider,
        model=request.model,
        api_key=api_key,
        base_url=base_url,
        effort=effective_effort,
    )

    nouveau_service = LLMService(config)
    choix_fait = provider == LLMProvider.MISTRAL and await _choix_mistral_fait(session)
    if montre is not None and not choix_fait:
        # Même transaction que le modèle. En cas d’échec, ni le choix ni
        # le service actif ne changent, et le texte reste dans le champ.
        session.add(Preference(key=_CHOIX_MISTRAL, value="true", category="onboarding"))
        choix_fait = True

    # Save to preferences
    result = await session.execute(
        select(Preference).where(Preference.key == "llm_provider")
    )
    pref = result.scalar_one_or_none()
    if pref:
        pref.value = request.provider
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(key="llm_provider", value=request.provider, category="llm")
        session.add(pref)

    result = await session.execute(
        select(Preference).where(Preference.key == "llm_model")
    )
    pref = result.scalar_one_or_none()
    if pref:
        pref.value = request.model
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(key="llm_model", value=request.model, category="llm")
        session.add(pref)

    result = await session.execute(
        select(Preference).where(Preference.key == "llm_effort")
    )
    pref = result.scalar_one_or_none()
    if pref:
        pref.value = stored_effort
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(key="llm_effort", value=stored_effort, category="llm")
        session.add(pref)

    await session.commit()
    llm_module._llm_service = nouveau_service

    # Liste des modèles disponibles : même source que le GET (symétrie GET/POST,
    # sinon le selecteur frontend tombait a 1 seul modele apres bascule cloud).
    post_available_models = await _available_models_for(provider.value)
    config_available = (
        bool(post_available_models)
        if provider == LLMProvider.OLLAMA
        else bool(api_key and request.model)
    )

    # Inclure le modele custom dans la reponse POST aussi
    if request.model and request.model not in post_available_models:
        post_available_models.append(request.model)

    from app.services.memory_card_context import destination_cloud, libelle_destination

    return LLMConfigResponse(
        consent_provider=destination_cloud(config),
        consent_label=libelle_destination(config),
        provider=request.provider,
        model=request.model,
        choix_mistral_fait=choix_fait,
        available_models=post_available_models,
        available=config_available,
        effort=effective_effort,
        effort_resolu=config.effort_resolu,
        base_url=base_url if provider != LLMProvider.OLLAMA else None,
    )


# ============================================================
# Ollama Endpoints
# ============================================================


@router.get("/system-resources", response_model=SystemResourcesResponse)
async def get_system_resources() -> SystemResourcesResponse:
    """Expose la RAM physique et le plafond prudent réservé aux modèles locaux."""
    memory = detect_system_memory()
    safe_limit = memory.total_bytes // 2 if memory.total_bytes is not None else None
    return SystemResourcesResponse(
        total_ram_bytes=memory.total_bytes,
        safe_local_model_ram_bytes=safe_limit,
        ollama_context_margin_bytes=OLLAMA_CONTEXT_MARGIN_BYTES,
        detection_method=memory.detection_method,
    )


def _categorize_ollama_model(model_name: str) -> str:
    """Catégorise un modèle Ollama par usage (BUG-075)."""
    name = model_name.lower().split(":")[0]
    # Embeddings
    if any(x in name for x in ["bge-", "nomic-embed", "all-minilm", "mxbai-embed", "jina-embed", "snowflake-arctic-embed", "stella", "gte-", "e5-", "llama-embed"]):
        return "embedding"
    # Vision
    if any(x in name for x in ["llava", "moondream", "minicpm-v", "cogvlm", "internvl", "bakllava"]):
        return "vision"
    # Transcription
    if "whisper" in name:
        return "transcription"
    return "chat"


def _recommend_ollama_models(model_names: list[str]) -> OllamaModelRecommendation:
    """Recommande le meilleur modèle Ollama installé selon la tâche."""
    # Priorité par catégorie (du meilleur au moins bon)
    general_prio = ["qwen3.5", "qwen3", "mistral-large", "gemma3:27b", "llama4", "mistral-nemo", "gemma3:12b", "mistral", "llama3", "gemma3", "phi3"]
    coding_prio = ["qwen3-coder", "codestral", "deepseek-coder", "starcoder", "qwen3.5", "mistral-large", "mistral-nemo"]
    writing_prio = ["qwen3.5", "mistral-large", "gemma3:27b", "llama4", "mistral-nemo", "gemma3:12b", "mistral"]
    fast_prio = ["phi3:mini", "gemma3:1b", "gemma3:4b", "qwen3:4b", "phi3", "mistral-nemo", "gemma3"]

    def find_best(priorities: list[str]) -> str | None:
        for prio in priorities:
            for name in model_names:
                if prio in name:
                    return name
        return model_names[0] if model_names else None

    return OllamaModelRecommendation(
        general=find_best(general_prio),
        coding=find_best(coding_prio),
        writing=find_best(writing_prio),
        fast=find_best(fast_prio),
    )


@router.get("/ollama/status", response_model=OllamaStatusResponse)
async def get_ollama_status():
    """Check Ollama availability and list installed models."""
    import httpx

    try:
        client = await get_http_client()
        response = await client.get(f"{settings.ollama_base_url}/api/tags", timeout=5.0)

        if response.status_code != 200:
            return OllamaStatusResponse(
                available=False,
                base_url=settings.ollama_base_url,
                error=f"Ollama returned status {response.status_code}",
            )

        from app.services.ollama_capabilites import gere_les_outils, motif_d_exclusion

        data = response.json()
        models = [
            OllamaModelInfo(
                gere_les_outils=gere_les_outils(m.get("name", "")),
                motif_indisponible=motif_d_exclusion(m.get("name", "")),
                name=m.get("name", ""),
                size=m.get("size"),
                modified_at=m.get("modified_at"),
                digest=m.get("digest"),
                usage_type=_categorize_ollama_model(m.get("name", "")),
            )
            for m in data.get("models", [])
        ]

        # Recommandations de modèles selon la tâche
        model_names = [m.name.lower() for m in models]
        recommendations = _recommend_ollama_models(model_names)

        return OllamaStatusResponse(
            available=True,
            base_url=settings.ollama_base_url,
            models=models,
            recommendations=recommendations,
        )

    except httpx.ConnectError:
        return OllamaStatusResponse(
            available=False,
            base_url=settings.ollama_base_url,
            error="Cannot connect to Ollama. Is it running?",
        )
    except Exception as e:
        return OllamaStatusResponse(
            available=False,
            base_url=settings.ollama_base_url,
            error=str(e),
        )


# ============================================================
# Onboarding Endpoints
# ============================================================


@router.get("/onboarding-complete")
async def get_onboarding_status(session: AsyncSession = Depends(get_session)):
    """
    Check if onboarding has been completed.

    Returns the onboarding completion status.
    Detects existing data in DB to avoid re-triggering onboarding after a restore.
    """
    from app.models.entities import Contact, Conversation
    from sqlalchemy import func
    from sqlmodel import col

    # Lire seulement les préférences enregistrées, sans lancer un service d’IA.
    cles = ("onboarding_completed", "accord_messages_4_lu", "llm_provider", "llm_model", _CHOIX_MISTRAL)
    result = await session.execute(select(Preference).where(col(Preference.key).in_(cles)))
    etapes = {p.key: p for p in result.scalars()}
    pref = etapes.get("onboarding_completed")
    lecture = etapes.get("accord_messages_4_lu")
    deja_lu = lecture is not None and lecture.value == "true"
    choix = etapes.get(_CHOIX_MISTRAL)
    preversion = None if choix and choix.value == "true" else _preversion_enregistree(etapes)

    if pref and pref.value == "true":
        return {
            "completed": True,
            "accord_messages_4_lu": deja_lu,
            "preversion_mistral": preversion,
            "completed_at": pref.updated_at.isoformat() if pref.updated_at else None,
        }

    # Si pas de flag mais un profil ou des données existent -> onboarding déjà
    # engagé. Cela répare aussi les installations arrêtées juste après l'étape
    # Profil avant l'introduction du marquage immédiat.
    profile_result = await session.execute(
        select(Preference).where(
            Preference.key == "user_profile",
            Preference.category == "identity",
        )
    )
    has_profile = profile_result.scalar_one_or_none() is not None

    conv_count = await session.execute(select(func.count()).select_from(Conversation))
    contact_count = await session.execute(select(func.count()).select_from(Contact))
    has_data = (conv_count.scalar_one() > 0) or (contact_count.scalar_one() > 0)

    if has_profile or has_data:
        repaired_pref = await _mark_onboarding_completed(session)
        return {
            "completed": True,
            "accord_messages_4_lu": deja_lu,
            "preversion_mistral": preversion,
            "completed_at": repaired_pref.updated_at.isoformat()
            if repaired_pref.updated_at
            else None,
        }

    return {"completed": False, "completed_at": None}


@router.post("/onboarding-complete")
async def set_onboarding_complete(session: AsyncSession = Depends(get_session)):
    """
    Mark onboarding as completed.

    This is called when the user finishes the onboarding wizard.
    """
    pref = await _mark_onboarding_completed(session)

    return {
        "completed": True,
        "completed_at": pref.updated_at.isoformat() if pref.updated_at else datetime.now(UTC).isoformat(),
    }



# ============================================================
# US-006 : Circuit breaker LLM - Endpoint statut
# ============================================================


@router.get("/llm/status")
async def get_llm_status():
    """Retourne l'état du circuit breaker pour chaque provider LLM.

    US-006 : Permet au frontend d'afficher un bandeau
    "Mode dégradé - modèle de secours actif" si un provider est down.

    Returns:
        - providers: dict des états par provider (closed/open/half-open)
        - degraded: bool indiquant si au moins un provider est en mode dégradé
        - degraded_message: message localisé pour le frontend (ou null)
    """
    from app.services.circuit_breaker import get_circuit_breaker

    cb = get_circuit_breaker()
    statuses = cb.get_all_statuses()
    degraded_msg = cb.get_degraded_message()

    return {
        "providers": statuses,
        "degraded": degraded_msg is not None,
        "degraded_message": degraded_msg,
    }


@router.delete("/llm")
async def clear_llm_config(session: AsyncSession = Depends(get_session)) -> dict[str, bool]:
    """Efface le choix de service d'IA (B-607, persona Jean).

    « Configurer plus tard » dans la mise en route laissait en base le
    fournisseur enregistré un écran plus tôt : le récapitulatif disait « à
    configurer » alors que le moteur avait un fournisseur. Les trois
    préférences tombent et le service est reconstruit au prochain appel.
    """
    from app.services import llm as llm_module

    resultat = await session.execute(
        select(Preference).where(Preference.key.in_(["llm_provider", "llm_model", "llm_effort", "llm_compte_chatgpt"]))
    )
    for pref in resultat.scalars().all():
        await session.delete(pref)
    await session.commit()
    llm_module._llm_service = None
    return {"cleared": True}


@router.post("/llm/circuit-breaker/reset")
async def reset_circuit_breaker(provider: str | None = None):
    """Reset le circuit breaker pour un provider (ou tous).

    US-006 : Permet a l'utilisateur de forcer la reconnexion
    a un provider marqué comme down.

    Args:
        provider: Nom du provider a reset (ou None pour tous).
    """
    from app.services.circuit_breaker import get_circuit_breaker

    cb = get_circuit_breaker()
    cb.reset(provider)

    return {
        "reset": provider or "all",
        "statuses": cb.get_all_statuses(),
    }


# D10. Le navigateur système ne reçoit qu’une URL d’autorisation, sans jeton.
class ChoixChatGPT(BaseModel):
    compte: str | None = None


@router.get("/chatgpt")
async def comptes_chatgpt() -> dict[str, list[dict[str, Any]]]:
    from ..services import chatgpt

    try:
        return {"comptes": chatgpt.comptes()}
    except chatgpt.ErreurChatGPT as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/chatgpt/connexion")
async def connexion_chatgpt(choix: ChoixChatGPT) -> dict[str, str]:
    from ..services import chatgpt

    try:
        return await chatgpt.demarrer(choix.compte)
    except chatgpt.ErreurChatGPT as exc:
        raise HTTPException(409, str(exc)) from None
    except OSError:
        raise HTTPException(503, "Le retour local de ChatGPT est indisponible. Réessaie.") from None


@router.get("/chatgpt/connexion/{identifiant}")
async def etat_chatgpt(identifiant: str) -> dict[str, Any]:
    from ..services import chatgpt

    return chatgpt.resultat(identifiant)


@router.delete("/chatgpt/connexion/{identifiant}")
async def annuler_chatgpt(identifiant: str) -> dict[str, Any]:
    from ..services import chatgpt

    return chatgpt.resultat(identifiant, annuler=True)


@router.post("/chatgpt/deconnexion")
async def deconnexion_chatgpt(choix: ChoixChatGPT) -> dict[str, bool]:
    from ..services import chatgpt

    try:
        return {"revoque": await chatgpt.deconnexion(choix.compte or "")}
    except chatgpt.ErreurChatGPT as exc:
        raise HTTPException(409, str(exc)) from None
