"""
THÉRÈSE v2 - User Profile Service

Manages user identity and profile for personalized interactions.
Fixes the bug where THÉRÈSE calls the user "Pierre" instead of their real name.
"""

import asyncio
import json
import logging
import re
import unicodedata
from collections.abc import Coroutine
from dataclasses import asdict, dataclass, field, fields
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.models.entities import Preference
from app.services.encryption import decrypt_value, encrypt_value, is_value_encrypted
from app.services.qdrant import get_qdrant_service
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)



# 0.92 (vague de personas du 16/12, D-12) : « 5 000 € », saisi dans le profil,
# était refusé au moment du PDF, sans dire comment l'écrire.
_UNITES_DU_CAPITAL = re.compile(r"(€|\beuros?\b|\beur\b)", re.IGNORECASE)


def montant_du_capital(texte: str | None) -> Decimal | None:
    """Le capital social en nombre, symbole ou mot de l'euro et espaces tolérés ; None s'il n'en est pas un."""
    brut = _UNITES_DU_CAPITAL.sub("", texte or "")
    brut = re.sub(r"[\s\u00a0\u202f]", "", brut).replace(",", ".")
    try:
        montant = Decimal(brut)
    except InvalidOperation:
        return None
    if not montant.is_finite() or not 0 <= montant < Decimal("1e15"):
        return None
    return montant

_ENTREPRENEUR_INDIVIDUEL_RE = re.compile(
    r"\s*(?:e\.?i\.?|micro[\s-]*(?:entreprise|entrepreneur|entrepreneuse)?|auto[\s-]*(?:entreprise|entrepreneur|entrepreneuse)|"
    r"entrepreneu(?:r|se) individuel(?:le)?|entreprise individuelle)\s*", re.IGNORECASE)


def forme_juridique(saisie: str | None) -> str:
    """La forme à imprimer : une micro-entreprise est un régime, sa forme est EI."""
    texte = (saisie or "").strip()
    return "EI" if _ENTREPRENEUR_INDIVIDUEL_RE.fullmatch(texte) else texte


@dataclass
class UserProfile:
    """User profile data structure."""

    name: str                      # "Marie Exemple"
    nickname: str = ""             # "Marie"
    company: str = ""              # "Exemple SARL"
    role: str = ""                 # "Entrepreneur IA"
    context: str = ""              # Extended context from THERESE.md
    email: str = ""                # Contact email
    location: str = ""             # "Manosque, France"
    address: str = ""              # "12 rue de l'Exemple, 04100 Manosque"
    siren: str = ""                # "123 456 789"
    tva_intra: str = ""            # "FR 00 123 456 789"
    siret: str = ""                # "123 456 789 00010" (identite emetteur facture)
    code_ape: str = ""             # "0000Z" (code NAF)
    nda: str = ""                  # Numero declaration activite (organisme de formation)
    legal_form: str = ""           # EI, SAS, SARL, association...
    share_capital: str = ""        # Montant déclaré en euros, sans symbole
    billing_address: str = ""      # Adresse de facturation si différente
    # P-119 : "normal" (assujetti), "franchise" (art. 293 B du CGI) ou
    # "exoneration_formation" (art. 261, 4, 4° a du CGI). Choisit la mention
    # légale du PDF quand aucune TVA n'est facturée.
    regime_tva: str = "normal"
    logo_png: str | None = field(default=None, repr=False)
    iban: str | None = field(default=None, repr=False)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "UserProfile":
        """Create from dictionary."""
        return cls(
            name=data.get("name", ""),
            nickname=data.get("nickname", ""),
            company=data.get("company", ""),
            role=data.get("role", ""),
            context=data.get("context", ""),
            email=data.get("email", ""),
            location=data.get("location", ""),
            address=data.get("address", ""),
            siren=data.get("siren", ""),
            tva_intra=data.get("tva_intra", ""),
            siret=data.get("siret", ""),
            code_ape=data.get("code_ape", ""),
            nda=data.get("nda", ""),
            legal_form=data.get("legal_form", ""),
            share_capital=data.get("share_capital", ""),
            billing_address=data.get("billing_address", ""),
            regime_tva=data.get("regime_tva") or "normal",
            logo_png=data.get("logo_png"),
            iban=data.get("iban"),
        )

    def is_billing_complete(self) -> bool:
        """Profil émetteur minimal pour émettre une facture conforme (P0-PROD-2)."""
        return not self.missing_billing_fields()

    def missing_billing_fields(self) -> list[str]:
        """Champs manquants pour une facture conforme."""
        # B-1325 : un champ fait d'espaces est absent, pas complet.
        missing: list[str] = []
        if not ((self.company or "").strip() or (self.name or "").strip()):
            missing.append("raison sociale ou nom")
        if not (self.siret or "").strip():
            missing.append("SIRET")
        if not (self.address or "").strip():
            missing.append("adresse")
        return missing

    def display_name(self) -> str:
        """Get display name (nickname or full name)."""
        # B-1304 : un nom fait seulement d'espaces n'a pas de premier mot.
        mots = (self.name or "").split()
        # B-1333 : un surnom fait d'espaces n'est pas un surnom.
        return (self.nickname or "").strip() or (mots[0] if mots else "Utilisateur")

    def missing_invoice_identity_fields(self) -> list[str]:
        """Mentions d'identité requises pour produire une pièce de facturation."""
        missing = self.missing_billing_fields()
        forme = forme_juridique(self.legal_form).upper()
        if not forme:
            missing.append('forme juridique : EI pour un entrepreneur individuel')
        if forme == 'EI' and not (self.name or '').strip():
            missing.append('nom et prénom de l’entrepreneur individuel')
        if forme in {'SAS', 'SASU', 'SARL', 'EURL', 'SA', 'SNC', 'SCA', 'SCI', 'SCOP'}:
            if not (self.company or '').strip():
                missing.append('dénomination sociale')
            if montant_du_capital(self.share_capital) is None:
                missing.append('capital social')
        return missing

    def sans_tva(self) -> bool:
        """La personne a déclaré ne pas facturer de TVA."""
        return self.regime_tva in ("franchise", "exoneration_formation")

    def format_for_llm(self) -> str:
        """Format profile for injection into LLM system prompt."""
        parts = []

        # Main identity
        if self.name:
            parts.append(f"Tu assistes **{self.name}**")
            if self.nickname:
                parts.append(f" (appelle-le **{self.nickname}**)")
            parts.append(".")

        # Role and company
        if self.role or self.company:
            role_parts = []
            if self.role:
                role_parts.append(self.role)
            if self.company:
                role_parts.append(f"chez {self.company}")
            parts.append(f" {' '.join(role_parts)}.")

        # Location
        if self.location:
            parts.append(f" Basé à {self.location}.")

        # Identité légale / facturation : injectée pour que l'assistant ne l'INVENTE
        # JAMAIS dans les documents (P0-PROD-2, constat C7 : SIRET/NDA hallucinés).
        legal = []
        # 0.92, troisième vague (N-08) : l'adresse saisie restait « à compléter »
        # dans les propositions rédigées par le modèle, qui ne la voyait pas.
        if (forme := (self.legal_form or "").strip()):
            legal.append(f"forme juridique {forme}")
        if (capital := (self.share_capital or "").strip()):
            legal.append(f"capital social {capital}" + ("" if _UNITES_DU_CAPITAL.search(capital) else " €"))
        if (adresse := (self.address or "").strip()):
            legal.append(f"adresse {adresse}")
        if (facturation := (self.billing_address or "").strip()) and facturation != adresse:
            legal.append(f"adresse de facturation {facturation}")
        # 0.93 (Plateau, passe 9) : « mets mon mail » sur une affiche sortait en « ........ », et le contrat laissait vide la ligne E-mail
        # du prêteur : le modèle ne connaissait cette adresse que si la recherche en mémoire la retrouvait.
        if (mail := (self.email or "").strip()):
            legal.append(f"e-mail {mail}")
        if self.siret:
            legal.append(f"SIRET {self.siret}")
        if self.tva_intra:
            legal.append(f"TVA intra {self.tva_intra}")
        if self.nda:
            legal.append(f"déclaration d'activité (OF) {self.nda}")
        # 0.93 (Plateau, passe 2) : le régime déclaré n'arrivait pas au modèle, qui
        # redemandait à chaque devis « HT ou TTC ? quel taux de TVA ? ».
        if self.sans_tva():
            regime = "franchise en base" if self.regime_tva == "franchise" else "formation exonérée"
            legal.append(f"aucune TVA ({regime} : prix donnés = prix à payer, tva_applicable=false, ne demande ni HT/TTC ni taux ; THÉRÈSE imprime seule la mention légale de ce régime : dis-le simplement, sans nom de réglage)")
        if legal:
            parts.append(
                f" Identité légale exacte (à reprendre telle quelle, ne jamais inventer) : "
                f"{', '.join(legal)}."
            )

        # Le bornage du payload décide si le contexte entier tient.
        if self.context:
            parts.append(f"\n\n### Contexte utilisateur:\n{self.context}")

        return "".join(parts) if parts else ""

    def format_brief(self) -> str:
        """
        Variante allegee pour les conseillers du Board de decision.

        On y met qui est l'utilisateur, son metier et son contexte, mais PAS
        l'identite legale de facturation (SIRET/TVA/NDA) : elle est utile au
        chat et aux documents (anti-hallu) mais c'est du bruit pour une
        deliberation strategique (constat test global : profil emetteur trop
        verbeux injecte dans le Board).
        """
        parts = []
        if self.name:
            parts.append(f"Tu conseilles **{self.name}**")
            if self.nickname:
                parts.append(f" (appelle-le **{self.nickname}**)")
            parts.append(".")
        if self.role or self.company:
            role_parts = []
            if self.role:
                role_parts.append(self.role)
            if self.company:
                role_parts.append(f"chez {self.company}")
            parts.append(f" {' '.join(role_parts)}.")
        if self.location:
            parts.append(f" Basé à {self.location}.")
        if self.context:
            context_text = self.context[:2000]
            if len(self.context) > 2000:
                context_text += "..."
            parts.append(f"\n\n### Contexte utilisateur:\n{context_text}")
        return "".join(parts) if parts else ""


# Preference keys
PROFILE_KEY = "user_profile"
PROFILE_CATEGORY = "identity"


class ProfilIllisible(RuntimeError):
    """La lecture a échoué ou la valeur enregistrée est illisible."""

    def __init__(self) -> None:
        super().__init__("Le profil n’a pas pu être lu. Réessaie.")


def _lire_valeur_profil(valeur: str, *, allow_decrypt: bool = True) -> UserProfile | None:
    if is_value_encrypted(valeur):
        if not allow_decrypt:
            # Le préchargement ne doit pas ouvrir le trousseau.
            logger.info("User profile preload skipped: encrypted profile requires keychain access")
            return None
        valeur = decrypt_value(valeur)
    return UserProfile.from_dict(json.loads(valeur))


async def get_user_profile(
    session: AsyncSession,
    *,
    allow_decrypt: bool = True,
    erreur_si_illisible: bool = False,
) -> UserProfile | None:
    """
    Retrieve user profile from database.

    Le profil est déchiffré à la demande. L’édition distingue l’absence
    d’un profil d’une lecture échouée avec erreur_si_illisible.
    """
    try:
        result = await session.execute(
            select(Preference).where(
                Preference.key == PROFILE_KEY,
                Preference.category == PROFILE_CATEGORY,
            )
        )
        pref = result.scalar_one_or_none()

        if pref is None:
            return None

        profile = _lire_valeur_profil(pref.value, allow_decrypt=allow_decrypt)
        # Auto-réparation du cache process : le préchargement au démarrage ne
        # déchiffre pas (allow_decrypt=False pour ne pas bloquer sur le
        # trousseau), donc un profil chiffré laissait le cache vide jusqu'à la
        # prochaine sauvegarde et les statuts de facturation mentaient.
        if profile is not None:
            set_cached_profile(profile)
        return profile

    except Exception as e:
        logger.error(f"Failed to load user profile: {e}")
        if erreur_si_illisible:
            raise ProfilIllisible from e
        return None


async def set_user_profile(
    session: AsyncSession,
    profile: UserProfile,
    embed_in_qdrant: bool = True,
    *,
    proteger_profil_existant: bool = False,
) -> UserProfile:
    """
    Save user profile to database and optionally embed in Qdrant.

    Args:
        session: Database session
        profile: UserProfile to save
        embed_in_qdrant: Whether to create a searchable embedding
        proteger_profil_existant: Refuser de remplacer une fiche illisible.

    Returns:
        The saved profile
    """
    from datetime import UTC, datetime

    try:
        # Get or create preference (BUG-026 : aligner sur key + category)
        result = await session.execute(
            select(Preference).where(
                Preference.key == PROFILE_KEY,
                Preference.category == PROFILE_CATEGORY,
            )
        )
        pref = result.scalar_one_or_none()
        if pref is not None and proteger_profil_existant:
            try:
                ancien = _lire_valeur_profil(pref.value)
                if ancien and profile.logo_png is None:
                    profile.logo_png = ancien.logo_png
                if ancien and profile.iban is None:
                    profile.iban = ancien.iban
            except Exception as e:
                raise ProfilIllisible from e

        # Chiffrer le profil avant stockage (RGPD - données personnelles)
        value_json = json.dumps(profile.to_dict(), ensure_ascii=False)
        encrypted_value = encrypt_value(value_json)

        if pref:
            pref.value = encrypted_value
            pref.category = PROFILE_CATEGORY
            pref.updated_at = datetime.now(UTC)
        else:
            pref = Preference(
                key=PROFILE_KEY,
                value=encrypted_value,
                category=PROFILE_CATEGORY,
            )
            session.add(pref)

        await session.commit()

        # BUG-172. Le profil est ecrit : le travail durable est fait. Calculer
        # son vecteur semantique prend 19 secondes sur une machine modeste, et
        # attendre ce calcul pour repondre faisait voir a l'utilisateur
        # « Delai de 30 000 ms depasse » sur le tout premier ecran du logiciel,
        # alors que son profil etait bien enregistre.
        #
        # Allonger le delai cote client aurait deplace le seuil sans supprimer
        # l'attente : une machine plus lente l'aurait franchi a nouveau.
        # L'indexation part donc en tache de fond, et son echec eventuel ne
        # remet pas en cause une sauvegarde deja acquise.
        if embed_in_qdrant:
            global _GENERATION_PROFIL
            _GENERATION_PROFIL += 1
            tache = asyncio.create_task(
                _indexer_en_arriere_plan(profile, _GENERATION_PROFIL)
            )
            _INDEXATIONS_EN_COURS.add(tache)
            tache.add_done_callback(_INDEXATIONS_EN_COURS.discard)

        logger.info(f"User profile saved: {profile.name}")
        return profile

    except Exception as e:
        logger.error(f"Failed to save user profile: {e}")
        await session.rollback()
        raise


# Les taches asyncio ne sont retenues que par une reference forte : sans cet
# ensemble, le ramasse-miettes peut annuler une indexation en cours de route.
_INDEXATIONS_EN_COURS: set[asyncio.Task[None]] = set()

# Revue : deux sauvegardes rapprochees lancaient deux indexations CONCURRENTES
# sur la meme entite, et chacune commence par supprimer l'ancienne. Entre la
# suppression de la seconde et son ecriture, le profil n'existait plus dans
# l'index : « qui suis-je ? » restait sans reponse, sans que rien ne le signale.
#
# C'est exactement le scenario du testeur : « j'ai refait Continuer et c'est
# passe ».
#
# Un simple verrou ne suffit PAS : il serialise, mais ne garantit pas l'ordre de
# DEMARRAGE. L'ordonnanceur peut lancer la seconde tache avant la premiere, et
# l'index garderait alors l'ANCIEN nom - le testeur corrige son prenom, la
# correction est perdue.
#
# Annuler la tache perimee ne marche pas non plus, et c'est PIRE : les
# operations Qdrant passent par `asyncio.to_thread`, qui n'est pas annulable.
# Annuler libere le verrou, mais le travail deja lance dans le thread continue.
# Reproduit en revue : une ancienne suppression se terminait APRES le nouvel
# ajout, et l'etat final ne contenait plus aucun profil.
#
# D'ou le NUMERO DE GENERATION. Chaque sauvegarde en prend un ; une tache
# renonce AVANT d'entrer dans la section critique si sa generation est deja
# depassee, et une tache deja entree va au bout - la suivante repassera derriere
# elle. Rien n'est interrompu en vol, et le dernier enregistre gagne quand meme.
_VERROU_INDEXATION = asyncio.Lock()
_GENERATION_PROFIL = 0


async def _indexer_en_arriere_plan(profile: UserProfile, generation: int) -> None:
    """Indexe le profil sans jamais faire echouer sa sauvegarde.

    Une indexation qui echoue prive la recherche semantique de son proprietaire,
    ce qui merite un journal ; elle ne justifie pas de perdre un profil que
    l'utilisateur vient de saisir.
    """
    try:
        async with _VERROU_INDEXATION:
            # Sa generation a-t-elle ete depassee pendant l'attente du verrou ?
            # Si oui, indexer un profil perime effacerait le plus recent : on
            # renonce ici, AVANT toute ecriture, et non en pleine operation.
            if generation != _GENERATION_PROFIL:
                logger.debug(
                    "Indexation du profil abandonnee : generation %s depassee par %s",
                    generation, _GENERATION_PROFIL,
                )
                return
            await _embed_profile(profile)
            # B-1292 : même relecture que les fiches (B-1222). Effacé pendant
            # le calcul (purge, suppression du profil), le vecteur du profil
            # (nom, courriel, entreprise) restait dans l'index sans sa ligne.
            if not await _profil_encore_enregistre():
                qdrant = get_qdrant_service()
                await asyncio.to_thread(qdrant.delete_by_entity, "owner_profile")
    except Exception:
        logger.warning(
            "Profil enregistre mais non indexe : la question « qui suis-je ? » "
            "restera sans reponse jusqu'a la prochaine sauvegarde",
            exc_info=True,
        )


async def arreter_l_indexation_du_profil() -> None:
    """B-1251 : garantit qu'aucune indexation du profil n'écrira après l'appel.

    Prendre le verrou attend celle qui est en vol (son fil n'est pas
    annulable) et celles déjà en file, qui passent avant (verrou FIFO) ;
    avancer la génération fait renoncer les suivantes. La purge et la
    restauration l'appellent avant de toucher à l'index.

    B-1282 : la génération n'avance qu'une fois le verrou TENU. Avancée avant,
    une attente plafonnée ou annulée (503 « rien n'a été modifié ») faisait
    renoncer pour de bon l'indexation du dernier profil enregistré.
    """
    global _GENERATION_PROFIL
    async with _VERROU_INDEXATION:
        _GENERATION_PROFIL += 1


async def _profil_encore_enregistre() -> bool:
    from app.models.database import get_session_context

    async with get_session_context() as session:
        result = await session.execute(
            select(Preference.id).where(
                Preference.key == PROFILE_KEY,
                Preference.category == PROFILE_CATEGORY,
            )
        )
        return result.first() is not None


_TITRE_PROFIL = "Personne qui utilise THÉRÈSE : "


def texte_du_profil_indexe(texte: str) -> str:
    """Lire aussi les profils d’avant la 0.91, sans réindexation ni nouvelle saisie."""
    titre = "Propriétaire de THÉRÈSE: "
    fin = (
        "\nL'utilisateur principal de cette application."
        "\nLa personne qui utilise THÉRÈSE."
        "\nLe propriétaire du compte."
    )
    if texte.startswith(titre) and texte.endswith(fin):
        return _TITRE_PROFIL + texte.removeprefix(titre).removesuffix(fin)
    return texte


async def _embed_profile(profile: UserProfile) -> None:
    """
    Embed user profile in Qdrant for semantic search.

    This allows the memory system to find the owner's identity
    when questions like "Qui suis-je?" are asked.
    """
    try:
        qdrant = get_qdrant_service()

        # Create a rich text representation for embedding
        text_parts = [_TITRE_PROFIL + profile.name]

        if profile.nickname:
            text_parts.append(f"Surnom: {profile.nickname}")
        if profile.company:
            text_parts.append(f"Entreprise: {profile.company}")
        if profile.role:
            text_parts.append(f"Rôle: {profile.role}")
        if profile.email:
            text_parts.append(f"Email: {profile.email}")
        if profile.location:
            text_parts.append(f"Localisation: {profile.location}")

        text = "\n".join(text_parts)

        # Use special ID for owner profile
        # Supprimer l'ancien embedding si existant
        try:
            # Meme piege que l'ajout : `delete_by_entity` est SYNCHRONE et
            # gelerait la boucle d'evenements pendant tout l'appel.
            await asyncio.to_thread(qdrant.delete_by_entity, "owner_profile")
        except Exception as e:
            logger.debug("Qdrant operation non critique echouee: %s", e)

        # Revue : `add_memory` est SYNCHRONE. Appelee telle quelle depuis une
        # tache asyncio, elle gelerait la boucle d'evenements pendant tout le
        # calcul — le serveur n'a qu'un processus, donc une requete d'un autre
        # ecran attendrait ces 19 secondes sans raison. La version asynchrone
        # deporte le travail hors de la boucle.
        await qdrant.async_add_memory(
            text=text,
            memory_type="owner",
            entity_id="owner_profile",
            metadata={
                "name": profile.name,
                "nickname": profile.nickname,
                "company": profile.company,
                "role": profile.role,
                "is_owner": True,
            },
        )

        logger.debug("User profile embedded in Qdrant")

    except Exception as e:
        logger.warning(f"Failed to embed profile in Qdrant: {e}")
        # Non-critical error, don't raise


async def delete_user_profile(session: AsyncSession) -> bool:
    """
    Delete user profile from database and Qdrant.

    Returns True if deleted, False if not found.
    """
    async def terminer_meme_si_annule(operation: Coroutine[Any, Any, Any]) -> bool:
        """Attend l'opération sous le verrou, puis indique une annulation reçue."""
        tache = asyncio.create_task(operation)
        annule = False
        while True:
            try:
                await asyncio.shield(tache)
                return annule
            except asyncio.CancelledError:
                if tache.cancelled():
                    raise
                annule = True

    try:
        global _GENERATION_PROFIL
        # Aucune modification avant la prise du verrou : une attente annulée
        # laisse le profil et les indexations en attente intacts.
        async with _VERROU_INDEXATION:
            generation_initiale = _GENERATION_PROFIL
            result = await session.execute(
                select(Preference).where(
                    Preference.key == PROFILE_KEY,
                    Preference.category == PROFILE_CATEGORY,
                )
            )
            pref = result.scalar_one_or_none()
            sauvegarde = pref.model_dump() if pref else None
            annule = False
            if pref:
                async def supprimer_sql() -> None:
                    await session.delete(pref)
                    await session.commit()

                # Une annulation pendant le commit attend son résultat : si la
                # ligne est supprimée, le retrait du vecteur doit suivre.
                annule = await terminer_meme_si_annule(supprimer_sql())

            try:
                qdrant = get_qdrant_service()
                annule_qdrant = await terminer_meme_si_annule(
                    asyncio.to_thread(qdrant.delete_by_entity, "owner_profile")
                )
                annule = annule or annule_qdrant
            except Exception:
                if sauvegarde:
                    async def restaurer_sql() -> None:
                        # Une nouvelle fiche a pu être enregistrée entre-temps :
                        # ne jamais l'écraser avec l'ancienne.
                        actuel = await session.execute(
                            select(Preference).where(Preference.key == PROFILE_KEY)
                        )
                        if actuel.scalar_one_or_none() is None:
                            session.add(Preference(**sauvegarde))
                            await session.commit()

                    await terminer_meme_si_annule(restaurer_sql())
                raise

            # Une fiche enregistrée pendant le retrait a sa propre génération :
            # laisser son indexation en attente la réécrire après ce verrou.
            if generation_initiale == _GENERATION_PROFIL:
                _GENERATION_PROFIL += 1
                # Le cache peut être obsolète même sans ligne en base.
                set_cached_profile(None)
            if annule:
                raise asyncio.CancelledError

            if pref:
                logger.info("User profile deleted")
            return pref is not None

    except Exception as e:
        logger.error(f"Failed to delete user profile: {e}")
        await session.rollback()
        raise


def parse_claude_md(content: str) -> UserProfile:
    """
    Parse a THERESE.md file and extract user profile information.

    Looks for common patterns like:
    - **Owner** : Name
    - **Marque** : Company
    - **Tagline** or **Positionnement** : Role
    - **Localisation** : Location

    Args:
        content: Raw THERESE.md file content

    Returns:
        UserProfile with extracted information
    """
    profile = UserProfile(name="")

    # Extract Owner name
    owner_match = re.search(r'\*\*Owner\*\*\s*:\s*(.+?)(?:\n|$)', content)
    if owner_match:
        # Format: "Marie "Mimi" Exemple"
        owner_text = owner_match.group(1).strip()

        # Check for nickname in quotes
        nickname_match = re.search(r'"([^"]+)"', owner_text)
        if nickname_match:
            profile.nickname = nickname_match.group(1)
            # Remove nickname from full name
            profile.name = re.sub(r'\s*"[^"]+"\s*', ' ', owner_text).strip()
        else:
            profile.name = owner_text

    # Extract Company/Marque
    company_match = re.search(r'\*\*Marque\*\*\s*:\s*(.+?)(?:\s*\(|$|\n)', content)
    if company_match:
        profile.company = company_match.group(1).strip()

    # Extract Role from Positionnement
    role_match = re.search(r'\*\*Positionnement\*\*\s*:\s*(.+?)(?:\n|$)', content)
    if role_match:
        profile.role = role_match.group(1).strip()

    # Extract Location
    location_match = re.search(r'\*\*Localisation\*\*\s*:\s*(.+?)(?:\n|$)', content)
    if location_match:
        profile.location = location_match.group(1).strip()

    # Extract Email
    email_match = re.search(r'\*\*Contact pro\*\*\s*:\s*(\S+@\S+)', content)
    if email_match:
        profile.email = email_match.group(1).strip()

    # Extract condensed context
    # Focus on Identité and Phase actuelle sections
    context_parts = []

    # Get Identité section
    identite_match = re.search(
        r'## Identité\n(.*?)(?=\n## |\Z)',
        content,
        re.DOTALL
    )
    if identite_match:
        context_parts.append(identite_match.group(1).strip()[:500])

    # Get Infos personnelles
    infos_match = re.search(
        r'## Infos personnelles\n(.*?)(?=\n## |\Z)',
        content,
        re.DOTALL
    )
    if infos_match:
        context_parts.append(infos_match.group(1).strip()[:300])

    # Get Phase actuelle
    phase_match = re.search(
        r'## Phase actuelle\n(.*?)(?=\n## |\Z)',
        content,
        re.DOTALL
    )
    if phase_match:
        context_parts.append(phase_match.group(1).strip()[:300])

    profile.context = "\n\n".join(context_parts)

    return profile


# B-1328 : la raison sociale va avec le SIRET sur la facture ; perdue seule,
# la facture sortait au nom de la personne avec le SIRET de la société.
_CHAMPS_DE_FACTURATION = frozenset({"company", "address", "siren", "tva_intra", "siret", "code_ape", "nda", "regime_tva", "logo_png", "iban"})


def _meme_personne(a: str, b: str) -> bool:
    def _forme(nom: str) -> str:
        decompose = unicodedata.normalize("NFKD", nom or "")
        return " ".join("".join(c for c in decompose if not unicodedata.combining(c)).casefold().split())

    return bool(_forme(a)) and _forme(a) == _forme(b)


async def import_from_claude_md(
    session: AsyncSession,
    file_path: str,
) -> UserProfile:
    """
    Import user profile from a THERESE.md file.

    Args:
        session: Database session
        file_path: Path to THERESE.md file

    Returns:
        Imported and saved UserProfile
    """
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    if not path.is_file():
        raise ValueError("Ce chemin ne désigne pas un fichier THERESE.md.")

    content = path.read_text(encoding="utf-8")
    profile = parse_claude_md(content)

    if not profile.name:
        raise ValueError("Aucun nom trouvé dans ce THERESE.md : ajoute une ligne « **Owner** : ton nom ».")

    # B-1299 : le fichier fait foi pour ce qu'il dit, pas pour ce qu'il tait
    # (règle de B-1108, B-1125). Il ne porte ni adresse, ni SIREN, ni TVA, ni
    # SIRET, ni APE, ni NDA : l'import écrasait la facturation.
    existant = await get_user_profile(session)
    if existant is None and await _profil_encore_enregistre():
        # B-1334 : un profil enregistré mais illisible (trousseau verrouillé)
        # serait écrasé, facturation comprise, sans rien reprendre.
        raise ValueError(
            "Ton profil actuel ne peut pas être lu (trousseau verrouillé ?) : "
            "l'import l'écraserait. Déverrouille le trousseau puis réessaie."
        )
    if existant is not None:
        meme_personne = _meme_personne(existant.name, profile.name)
        for champ in fields(UserProfile):
            # B-1319 : la facturation n'est jamais effacée par un fichier qui
            # ne la porte pas (un critère strict de « même personne » la
            # perdait pour un tiret ou un second prénom). B-1317 : le reste
            # (surnom, rôle, lieu, courriel, contexte) n'est repris que pour
            # la même personne.
            if champ.name not in _CHAMPS_DE_FACTURATION and not meme_personne:
                continue
            # P-119 : un fichier ne dit jamais le régime de TVA ; sa valeur par
            # défaut (« normal ») ne vaut pas déclaration.
            tait = not getattr(profile, champ.name) or (champ.name == "regime_tva" and profile.regime_tva == "normal")
            if tait and getattr(existant, champ.name):
                setattr(profile, champ.name, getattr(existant, champ.name))

    # Save the profile
    return await set_user_profile(session, profile)


# Cached profile for performance (refreshed on update)
_cached_profile: UserProfile | None = None


def get_cached_profile() -> UserProfile | None:
    """Get cached profile without async call."""
    return _cached_profile


def set_cached_profile(profile: UserProfile | None) -> None:
    """Update cached profile."""
    global _cached_profile
    _cached_profile = profile


async def recharger_le_profil_en_cache() -> UserProfile | None:
    """Relit le profil en base et le met en cache (None s'il n'y en a pas).

    Démarrage, et B-1540 après une restauration : le profil d'avant restait
    servi au prompt et aux PDF de facture jusqu'au redémarrage. Aucun accès
    au trousseau ici : le déchiffrement se fait à la demande."""
    from app.models.database import get_session_context

    async with get_session_context() as session:
        profile = await get_user_profile(session, allow_decrypt=False)
    set_cached_profile(profile)
    return profile
