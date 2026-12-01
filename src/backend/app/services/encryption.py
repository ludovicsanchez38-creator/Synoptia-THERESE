"""
THERESE v2 - Service de Chiffrement

Chiffrement/dechiffrement des donnees sensibles (cles API, tokens).
Utilise Fernet (AES-128-CBC avec HMAC) via la librairie cryptography.

US-SEC-01: Chiffrement des cles API
Sprint 2 - PERF-2.10: Keychain support pour la cle de chiffrement
"""

import asyncio
import base64
import logging
import os
import tempfile
import threading
from concurrent.futures import Future
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

logger = logging.getLogger(__name__)

# Chemin de la cle de chiffrement (fallback) - suit le data dir effectif
# (THERESE_DATA_DIR compris : la clé vit avec les données qu'elle protège,
# et les tests n'écrivent plus dans le vrai ~/.therese)
from app.config import settings as _settings  # noqa: E402

THERESE_DIR = Path(str(_settings.data_dir))
# Sur Windows, os.open sans O_BINARY laisse le CRT en mode texte : tout octet
# 0x0A ecrit devient 0x0D 0x0A. Le jeton Fernet est du base64url, donc sans
# 0x0A, mais le SEL du chiffrement d'archive est de l'aleatoire brut : 6,07 %
# de chance qu'un de ses 16 octets vaille 0x0A. L'archive est alors relue avec
# un sel faux, donc une cle derivee fausse, donc InvalidSignature. C'est ce qui
# faisait tomber les tests de sauvegarde sur 2 runs Windows sur 8, jamais les
# memes. O_BINARY vaut zero la ou il n'existe pas : sans effet sur Unix.
_ECRITURE_BINAIRE = os.O_CREAT | os.O_WRONLY | os.O_TRUNC | getattr(os, "O_BINARY", 0)

KEY_FILE = THERESE_DIR / ".encryption_key"
SALT_FILE = THERESE_DIR / ".encryption_salt"

# Keychain identifiers
KEYCHAIN_SERVICE = "therese-app"
DELAI_TROUSSEAU = 15.0


def _compte_trousseau(data_dir: Path | None = None) -> str:
    """L'entrée Keychain de CE profil.

    Finding 9 (30/08) : `encryption-key` unique. Un second THERESE_DATA_DIR
    écrasait la clé du premier (BUG-050). Le profil par défaut (~/.therese)
    garde l'entrée historique pour ne pas verrouiller les installés.
    """
    cible = Path(data_dir if data_dir is not None else _settings.data_dir).expanduser().resolve()
    defaut = (Path.home() / ".therese").resolve()
    if cible == defaut:
        return "encryption-key"
    return f"encryption-key:{cible}"


KEYCHAIN_ACCOUNT = _compte_trousseau()


def _est_dossier_temporaire(data_dir: Path) -> bool:
    """Détecte les profils jetables qui ne doivent jamais toucher au trousseau.

    Les tests, démos et smokes isolent leurs données sous le dossier temporaire
    du système. Leur clé vit déjà avec ces données dans ``.encryption_key`` :
    créer en plus un compte Keychain par chemin laisse des centaines d'entrées
    orphelines après disparition du dossier.
    """
    try:
        cible = data_dir.expanduser().resolve()
        racines = {Path(tempfile.gettempdir()).expanduser().resolve()}
        # Sur macOS ``gettempdir()`` vise /private/var/folders/.../T alors que
        # les smokes explicites utilisent aussi /tmp (résolu en /private/tmp).
        if os.name != "nt":
            racines.add(Path("/tmp").resolve())
        return any(cible == racine or racine in cible.parents for racine in racines)
    except (OSError, RuntimeError):
        # Une cible impossible à résoudre n'est pas réputée jetable : ne pas
        # affaiblir silencieusement le stockage d'un vrai profil.
        return False


def _try_keyring_available() -> bool:
    """Check if keyring is available and functional."""
    try:
        import keyring
        # Test if backend is available
        backend = keyring.get_keyring()
        # Exclude fail backend
        return "fail" not in backend.__class__.__name__.lower()
    except Exception as e:
        logger.debug("Keyring non disponible: %s", e)
        return False


class CleMaitresseIntrouvableError(RuntimeError):
    """B-1340 : aucune clé lisible alors qu'une base chiffrée en dépend.

    En fabriquer une neuve rendrait la base illisible pour de bon : l'ancienne
    est peut-être encore au trousseau (lecture refusée, trousseau verrouillé),
    et l'écrire par-dessus l'effacerait.
    """


class DelaiTrousseauDepasseError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Autorise l’accès au trousseau de ton ordinateur, puis réessaie.")


_MESSAGE_CLE_INTROUVABLE = (
    "La clé qui chiffre tes données n'a pas pu être lue dans le trousseau "
    "(accès refusé ou trousseau verrouillé). THÉRÈSE n'en crée pas de nouvelle, "
    "pour ne pas rendre ta base illisible : relance l'application et autorise "
    "l'accès au trousseau."
)


def _bases_protegees() -> list[Path]:
    """Les bases que la clé de KEY_FILE protège : celles de son dossier.

    settings.db_path n'en fait partie que s'il relève du même profil (un
    chemin de base personnalisé reste couvert, un autre profil non).
    """
    dossier = KEY_FILE.parent
    chemins = [dossier / "therese.db"]
    try:
        if _settings.db_path and Path(str(_settings.data_dir)).resolve() == dossier.resolve():
            chemins.append(Path(str(_settings.db_path)))
    except (OSError, RuntimeError):
        pass
    return chemins


def _base_chiffree_presente() -> bool:
    """B-1340 : une therese.db non vide sans l'en-tête SQLite en clair.

    Lecture locale de l'en-tête (pas d'import de app.models.database, qui
    importe ce module) ; même règle que database.db_is_encrypted. Avec
    THERESE_DB_KEY (tests, headless), la clé de la base ne dérive pas de la
    clé maîtresse : la base n'en dépend pas.
    """
    if os.environ.get("THERESE_DB_KEY"):
        return False
    for chemin in _bases_protegees():
        try:
            if not chemin.exists() or chemin.stat().st_size == 0:
                continue
            with open(chemin, "rb") as f:
                if f.read(16) != b"SQLite format 3\x00":
                    return True
        except OSError:
            # Illisible : on la suppose chiffrée, refuser vaut mieux qu'écraser.
            return True
    return False


def _lire_cle_fichier() -> bytes | None:
    try:
        cle = KEY_FILE.read_bytes()
    except OSError as e:
        logger.warning("Lecture de %s impossible : %s", KEY_FILE, e)
        return None
    return cle or None


class EncryptionService:
    """Service de chiffrement pour les donnees sensibles.

    Thread-safe singleton: le verrou (_lock) protege la creation de l'instance
    pour eviter une double initialisation en contexte multi-thread (ex: uvicorn workers).
    """

    _instance: Optional["EncryptionService"] = None
    _fernet: Fernet | None = None
    _master_key: bytes | None = None
    _using_keychain: bool = False
    _lock: threading.Lock = threading.Lock()
    _preparation: Future[None] | None = None
    _verrou_preparation = threading.Lock()

    def __new__(cls) -> "EncryptionService":
        """Singleton pattern (thread-safe via double-checked locking).

        L'initialisation est lazy : le Keychain n'est contacté qu'au premier
        encrypt()/decrypt(), pas au démarrage. Ça évite de bloquer le lifespan
        (et donc le health endpoint) pendant que l'utilisateur tape son mot de
        passe Trousseau macOS.
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def _initialize(self) -> None:
        """Initialise le service de chiffrement."""
        THERESE_DIR.mkdir(parents=True, exist_ok=True)

        # Essayer d'abord le keychain, sinon fallback sur fichier
        key = self._get_or_create_key()
        self._master_key = key  # US-014 : sert aussi à dériver la clé SQLCipher
        self._fernet = Fernet(key)

        storage = "keychain" if self._using_keychain else "file"
        logger.info(f"Service de chiffrement initialise (storage: {storage})")

    def _get_or_create_key(self) -> bytes:
        """Recupere ou genere la cle de chiffrement.

        BUG-050: Si le Keychain retourne une cle mais que le fichier backup
        contient une cle differente, on prefere le fichier backup (la cle
        Keychain a pu etre re-generee suite a un changement de signature binaire).
        """
        # 1. Essayer le keychain (Sprint 2 - PERF-2.10), sauf pour un profil
        # jetable : il ne doit laisser aucune donnée hors de son dossier.
        if not _est_dossier_temporaire(THERESE_DIR) and _try_keyring_available():
            keychain_key = self._get_key_from_keychain()

            if keychain_key:
                # BUG-050: verifier coherence avec le fichier backup
                if KEY_FILE.exists():
                    try:
                        with open(KEY_FILE, "rb") as f:
                            file_key = f.read()
                        if file_key and file_key != keychain_key:
                            # Le Keychain a une cle differente du fichier backup.
                            # C'est le signe d'un changement de signature binaire :
                            # le nouveau binaire n'a pas pu lire l'ancienne cle Keychain
                            # et en a genere une nouvelle, perdant l'acces aux donnees.
                            # On restaure la cle du fichier dans le Keychain.
                            logger.warning(
                                "BUG-050: Cle Keychain differente du fichier backup. "
                                "Restauration de la cle fichier dans le Keychain."
                            )
                            try:
                                import keyring
                                keyring.set_password(
                                    KEYCHAIN_SERVICE,
                                    KEYCHAIN_ACCOUNT,
                                    file_key.decode("utf-8"),
                                )
                                self._using_keychain = True
                                return file_key
                            except Exception as e:
                                logger.warning(f"Restauration Keychain echouee: {e}")
                                # Utiliser quand meme la cle fichier
                                return file_key
                    except Exception as e:
                        logger.debug(f"Lecture fichier backup echouee: {e}")

                # Keychain OK, synchroniser le fichier backup
                self._write_key_backup(keychain_key)
                self._using_keychain = True
                return keychain_key

            # Pas de cle dans le Keychain - fallback sur fichier si existant
            if KEY_FILE.exists():
                key = self._migrate_key_to_keychain()
                if key:
                    self._using_keychain = True
                    return key
                # B-1340 : le trousseau refuse d'enregistrer la clé du
                # fichier. Elle reste LA clé : en générer une neuve écraserait
                # le fichier et rendrait la base illisible.
                cle_fichier = _lire_cle_fichier()
                if cle_fichier:
                    logger.warning(
                        "B-1340 : trousseau indisponible pour la migration, "
                        "la clé du fichier de secours est conservée."
                    )
                    return cle_fichier

            if _base_chiffree_presente():
                raise CleMaitresseIntrouvableError(_MESSAGE_CLE_INTROUVABLE)

            # Generer nouvelle cle dans keychain (+ fichier backup)
            key = self._create_key_in_keychain()
            if key:
                self._using_keychain = True
                return key

        # 2. Fallback: stockage fichier
        return self._get_or_create_key_file()

    def _get_key_from_keychain(self) -> bytes | None:
        """Recupere la cle depuis le keychain systeme."""
        try:
            import keyring
            key_str = keyring.get_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
            if key_str:
                logger.debug("Cle chargee depuis le keychain")
                return key_str.encode("utf-8")
        except Exception as e:
            logger.debug(f"Keychain non disponible: {e}")
        return None

    def _create_key_in_keychain(self) -> bytes | None:
        """Genere et stocke une nouvelle cle dans le keychain + fichier backup."""
        try:
            import keyring
            key = Fernet.generate_key()
            keyring.set_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT, key.decode("utf-8"))
            # BUG-050: toujours ecrire un backup fichier pour survivre aux
            # changements de signature binaire (ex: productName modifie)
            self._write_key_backup(key)
            logger.info("Nouvelle cle generee dans le keychain + fichier backup")
            return key
        except Exception as e:
            logger.warning(f"Impossible de stocker dans le keychain: {e}")
        return None

    def _write_key_backup(self, key: bytes) -> None:
        """Ecrit la cle dans le fichier backup (BUG-050).

        Ce fichier sert de filet de securite si le Keychain devient inaccessible
        (changement de signature binaire, corruption, reinstallation).
        """
        try:
            THERESE_DIR.mkdir(parents=True, exist_ok=True)
            self._copier_fichier_de_secours_different(key)
            fd = os.open(KEY_FILE, _ECRITURE_BINAIRE, 0o600)
            try:
                os.write(fd, key)
            finally:
                os.close(fd)
            logger.debug("Fichier backup cle ecrit: %s", KEY_FILE)
        except Exception as e:
            logger.warning(f"Impossible d'ecrire le fichier backup cle: {e}")

    @staticmethod
    def _copier_fichier_de_secours_different(nouvelle: bytes) -> None:
        """B-1340 : un .encryption_key différent n'est jamais écrasé sans copie."""
        if not KEY_FILE.exists():
            return
        ancienne = _lire_cle_fichier()
        if ancienne == nouvelle:
            return
        horodatage = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        copie = KEY_FILE.with_name(f"{KEY_FILE.name}.avant-{horodatage}")
        fd = os.open(copie, _ECRITURE_BINAIRE | os.O_EXCL, 0o600)
        try:
            os.write(fd, ancienne or KEY_FILE.read_bytes())
        finally:
            os.close(fd)
        logger.warning("B-1340 : ancien fichier de clé conservé dans %s", copie.name)

    def _migrate_key_to_keychain(self) -> bytes | None:
        """Migre la cle du fichier vers le keychain (garde le fichier comme backup)."""
        try:
            import keyring

            # Lire la cle du fichier
            with open(KEY_FILE, "rb") as f:
                key = f.read()

            # Stocker dans le keychain
            keyring.set_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT, key.decode("utf-8"))

            # BUG-050: NE PAS supprimer le fichier - il sert de backup
            # en cas de changement de signature binaire

            logger.info("Cle migree du fichier vers le keychain (fichier backup conserve)")
            return key
        except Exception as e:
            logger.warning(f"Migration vers keychain echouee: {e}")
        return None

    def _get_or_create_key_file(self) -> bytes:
        """Recupere ou genere la cle depuis un fichier (fallback)."""
        logger.warning(
            "SEC-004: Utilisation du stockage fichier pour la cle de chiffrement. "
            "Le Keychain systeme n'est pas disponible. La cle est stockee dans %s "
            "avec permissions 600. Pour une securite optimale, installez le package "
            "'keyring' et assurez-vous que le Keychain macOS est accessible.",
            KEY_FILE,
        )
        if KEY_FILE.exists():
            # Charger la cle existante
            with open(KEY_FILE, "rb") as f:
                return f.read()
        else:
            # B-1340 : un fichier neuf serait préféré, au lancement suivant, à
            # l'ancienne clé encore au trousseau (BUG-050) et l'écraserait.
            if _base_chiffree_presente():
                raise CleMaitresseIntrouvableError(_MESSAGE_CLE_INTROUVABLE)
            # Générer une nouvelle clé
            key = Fernet.generate_key()

            # Sauvegarder avec permissions restrictives (atomique)
            fd = os.open(KEY_FILE, _ECRITURE_BINAIRE & ~os.O_TRUNC, 0o600)
            try:
                os.write(fd, key)
            finally:
                os.close(fd)

            logger.info("Nouvelle cle de chiffrement generee (fichier)")
            return key

    def _derive_key_from_password(self, password: str) -> bytes:
        """Derive une cle depuis un mot de passe (pour futur usage)."""
        # Generer ou charger le salt
        if SALT_FILE.exists():
            with open(SALT_FILE, "rb") as f:
                salt = f.read()
        else:
            salt = os.urandom(16)
            with open(SALT_FILE, "wb") as f:
                f.write(salt)
            os.chmod(SALT_FILE, 0o600)

        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=480000,
        )

        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return key

    def _ensure_initialized(self) -> None:
        """Lazy init : déclenche le Keychain uniquement au premier usage."""
        if self._fernet is None:
            with self._lock:
                if self._fernet is None:
                    self._initialize()

    async def preparer(self) -> None:
        """Attend la clé hors de la boucle HTTP, avec une seule demande au système."""
        if self._fernet is not None:
            return
        with self._verrou_preparation:
            preparation = self._preparation
            if preparation is None or preparation.done():
                preparation = Future()
                self._preparation = preparation
                # L'annulation d'un appel HTTP ne doit pas annuler l'attente
                # commune. Le trousseau peut répondre après le délai HTTP.
                preparation.set_running_or_notify_cancel()
                try:
                    threading.Thread(
                        target=self._preparer_dans_un_fil, args=(preparation,),
                        name="therese-trousseau", daemon=True,
                    ).start()
                except RuntimeError as exc:
                    preparation.set_exception(exc)
        try:
            await asyncio.wait_for(asyncio.wrap_future(preparation), DELAI_TROUSSEAU)
        except TimeoutError as exc:
            raise DelaiTrousseauDepasseError() from exc

    def _preparer_dans_un_fil(self, preparation: Future[None]) -> None:
        try:
            self._ensure_initialized()
        except Exception as exc:
            preparation.set_exception(exc)
        else:
            preparation.set_result(None)

    def preparation_en_cours(self) -> bool:
        """La restauration doit attendre la fin d'une éventuelle écriture du secours."""
        preparation = self._preparation
        return preparation is not None and not preparation.done()

    def encrypt(self, plaintext: str) -> str:
        """
        Chiffre une chaine de caracteres.

        Args:
            plaintext: Texte en clair a chiffrer

        Returns:
            Texte chiffre en base64
        """
        if not plaintext:
            return ""

        self._ensure_initialized()

        encrypted = self._fernet.encrypt(plaintext.encode("utf-8"))
        return base64.urlsafe_b64encode(encrypted).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        """
        Dechiffre une chaine de caracteres.

        Args:
            ciphertext: Texte chiffre en base64

        Returns:
            Texte en clair

        Raises:
            InvalidToken: Si le dechiffrement echoue
        """
        if not ciphertext:
            return ""

        self._ensure_initialized()

        try:
            encrypted = base64.urlsafe_b64decode(ciphertext.encode("utf-8"))
            decrypted = self._fernet.decrypt(encrypted)
            return decrypted.decode("utf-8")
        except InvalidToken:
            logger.warning("Echec du dechiffrement - token invalide")
            raise
        except Exception as e:
            logger.error(f"Erreur de dechiffrement: {e}")
            raise

    def is_encrypted(self, value: str) -> bool:
        """
        Verifie si une valeur semble etre chiffree.

        Heuristique: les valeurs chiffrees Fernet sont toujours
        en base64 et commencent par 'gAAAAA'.
        """
        if not value:
            return False

        # Les tokens Fernet commencent par 'gAAAAA' en base64
        try:
            decoded = base64.urlsafe_b64decode(value.encode("utf-8"))
            return decoded.startswith(b"gAAAAA") or len(decoded) > 50
        except Exception as e:
            logger.debug("Valeur non dechiffrable (base64): %s", e)
            return False

    def rotate_key(self) -> bytes | None:
        """
        Rotation de la cle de chiffrement.

        Note: Necessite de re-chiffrer toutes les donnees existantes.
        A appeler avec precaution.

        Returns:
            Ancienne cle pour permettre le re-chiffrement
        """
        # Sauvegarder l'ancienne cle
        old_key = None

        if self._using_keychain:
            try:
                import keyring
                old_key_str = keyring.get_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
                if old_key_str:
                    old_key = old_key_str.encode("utf-8")

                # Generer nouvelle cle
                new_key = Fernet.generate_key()
                keyring.set_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT, new_key.decode("utf-8"))
                # B-591 : sans cela, la garde BUG-050 du démarrage suivant
                # préférait l'ancienne clé du fichier et annulait la rotation.
                self._write_key_backup(new_key)
                self._fernet = Fernet(new_key)
            except Exception as e:
                logger.error(f"Erreur rotation cle keychain: {e}")
                raise
        else:
            if KEY_FILE.exists():
                with open(KEY_FILE, "rb") as f:
                    old_key = f.read()

            # Generer nouvelle cle
            new_key = Fernet.generate_key()

            with open(KEY_FILE, "wb") as f:
                f.write(new_key)
            os.chmod(KEY_FILE, 0o600)

            self._fernet = Fernet(new_key)

        logger.warning("Cle de chiffrement rotee - re-chiffrement necessaire")
        return old_key

    @property
    def is_using_keychain(self) -> bool:
        """Indique si le keychain systeme est utilise."""
        return self._using_keychain


# Singleton global
_encryption_service: EncryptionService | None = None


def invalidate_encryption_service() -> None:
    """Oublie la clé en mémoire après remplacement du profil, sans aucun IO.

    À appeler sous maintenance, moteurs fermés, avant leur réouverture.
    L'instance est conservée pour invalider aussi ses références existantes.
    Le prochain usage relit la clé du profil restauré (ou du retour arrière).
    """
    with EncryptionService._lock:
        service = _encryption_service or EncryptionService._instance
        if service is not None:
            service._fernet = None
            service._master_key = None
            service._using_keychain = False


def get_db_key_hex() -> str:
    """US-014 : clé SQLCipher (64 hex) pour le chiffrement de therese.db.

    Dérivée par HKDF de la clé maîtresse du trousseau (même cycle de vie que
    la clé des API keys : Keychain avec backup fichier, cf. BUG-050). Perdre
    la clé maîtresse = perdre les clés API ET la base - rayon de souffle
    identique à l'existant, un seul secret à sauvegarder.

    Surcharge possible par THERESE_DB_KEY (64 hex) : environnements de test
    et headless sans trousseau.
    """
    import os

    override = os.environ.get("THERESE_DB_KEY")
    if override:
        if len(override) != 64 or any(c not in "0123456789abcdefABCDEF" for c in override):
            raise ValueError("THERESE_DB_KEY doit faire 64 caractères hexadécimaux")
        return override.lower()

    service = get_encryption_service()
    service._ensure_initialized()
    return derive_db_key_from_master(service._master_key)


def derive_db_key_from_master(master_key: bytes) -> str:
    """Dérive la clé SQLCipher (64 hex) d'une clé maîtresse donnée.

    Utilisé par get_db_key_hex (clé du trousseau) et par la vérification de
    restauration de backup (clé lue depuis le .encryption_key de l'archive).
    """
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    derived = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"therese-sqlcipher-db-v1",
    ).derive(master_key)
    return derived.hex()


def get_encryption_service() -> EncryptionService:
    """Recupere l'instance du service de chiffrement."""
    global _encryption_service
    if _encryption_service is None:
        _encryption_service = EncryptionService()
    return _encryption_service


def encrypt_value(plaintext: str) -> str:
    """Helper pour chiffrer une valeur."""
    return get_encryption_service().encrypt(plaintext)


def decrypt_value(ciphertext: str) -> str:
    """Helper pour dechiffrer une valeur."""
    return get_encryption_service().decrypt(ciphertext)


def is_value_encrypted(value: str) -> bool:
    """Helper pour verifier si une valeur est chiffree."""
    return get_encryption_service().is_encrypted(value)


# --- US-003 : chiffrement des archives de sauvegarde par passphrase ---
# L'archive .tar.gz contient la cle de chiffrement (.encryption_key) pour rester
# restaurable apres perte de la machine (le Keychain part avec l'ancienne
# machine, cf US-014) : sans chiffrement, l'archive equivaut donc a une base en
# clair. On chiffre TOUTE l'archive avec une cle derivee d'une passphrase
# utilisateur (PBKDF2-HMAC-SHA256, 480k iterations) + un sel FRAIS par sauvegarde
# stocke en tete du fichier (le sel ne peut pas vivre dans l'archive, sinon elle
# serait impossible a dechiffrer sur une nouvelle machine).

_BACKUP_MAGIC = b"THBK1"
_BACKUP_SALT_LEN = 16
# 480k iterations en production ; abaissable via env pour accelerer la suite de
# tests (la robustesse du KDF n'a pas d'objet sur des archives jetables de test).
_BACKUP_KDF_ITERATIONS = int(os.environ.get("THERESE_BACKUP_KDF_ITERATIONS", "480000"))


def _derive_backup_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_BACKUP_KDF_ITERATIONS,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def encrypt_backup_archive(plain_path, enc_path, password: str) -> None:
    """Chiffre une archive .tar.gz en .tar.gz.enc avec une passphrase (0600)."""
    from pathlib import Path

    if not password:
        raise ValueError("Une passphrase est requise pour chiffrer la sauvegarde")
    salt = os.urandom(_BACKUP_SALT_LEN)
    token = Fernet(_derive_backup_key(password, salt)).encrypt(Path(plain_path).read_bytes())
    fd = os.open(enc_path, _ECRITURE_BINAIRE, 0o600)
    try:
        os.write(fd, _BACKUP_MAGIC + salt + token)
    finally:
        os.close(fd)


def decrypt_backup_archive(enc_path, plain_path, password: str) -> None:
    """Dechiffre .tar.gz.enc -> .tar.gz. Leve ValueError si passphrase incorrecte
    ou archive corrompue."""
    from pathlib import Path

    if not password:
        raise ValueError("Passphrase requise pour restaurer une sauvegarde chiffree")
    raw = Path(enc_path).read_bytes()
    if raw[: len(_BACKUP_MAGIC)] != _BACKUP_MAGIC:
        raise ValueError("Format d'archive chiffree invalide")
    salt = raw[len(_BACKUP_MAGIC) : len(_BACKUP_MAGIC) + _BACKUP_SALT_LEN]
    token = raw[len(_BACKUP_MAGIC) + _BACKUP_SALT_LEN :]
    try:
        data = Fernet(_derive_backup_key(password, salt)).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Passphrase incorrecte ou archive corrompue") from exc
    Path(plain_path).write_bytes(data)
