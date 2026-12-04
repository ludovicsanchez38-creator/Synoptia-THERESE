"""Fichiers de consignes propres à un profil THÉRÈSE."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

HISTORIQUE = "THERESE.md"
NOUVEAU = "agent.md"
ETAT = ".consignes.json"
SANS_REPLI = ".consignes-sans-repli"
TEMPORAIRE = ".consignes-ecriture.tmp"
FICHIERS_CONSIGNES = (HISTORIQUE, NOUVEAU, ETAT)
DOSSIER_HISTORIQUE = ".consignes-historique"
NOM_COPIE = re.compile(r"[a-f0-9]{64}\.md")

# La restauration prend le verrou de maintenance et attend les requêtes admises.
# La purge, la sauvegarde et l'éditeur partagent ce verrou entre eux.
verrou_consignes = asyncio.Lock()


def ecrire_atomiquement(cible: Path, contenu: bytes) -> None:
    cible.parent.mkdir(parents=True, exist_ok=True)
    temporaire = cible.parent / TEMPORAIRE
    temporaire.unlink(missing_ok=True)
    try:
        # x refuse un fichier ou un lien qui apparaîtrait entre-temps.
        with open(temporaire, "xb", opener=_ouvrir_prive) as flux:
            flux.write(contenu)
            flux.flush()
            os.fsync(flux.fileno())
        temporaire.replace(cible)
    finally:
        temporaire.unlink(missing_ok=True)


def _ouvrir_prive(chemin: str, options: int) -> int:
    return os.open(chemin, options, 0o600)


def repli_autorise(dossier: Path) -> bool:
    try:
        (dossier / SANS_REPLI).lstat()
    except FileNotFoundError:
        return True
    except OSError:
        pass
    return False


def purger_consignes(dossier: Path) -> None:
    # Fermer le repli avant de retirer la source locale, même si la purge
    # s'interrompt. Le marqueur ne contient aucune donnée personnelle.
    ecrire_atomiquement(dossier / SANS_REPLI, b"")
    for nom in FICHIERS_CONSIGNES:
        (dossier / nom).unlink(missing_ok=True)
    historique = dossier / DOSSIER_HISTORIQUE
    if dossier_historique_present(historique):
        shutil.rmtree(historique)
    else:
        historique.unlink(missing_ok=True)


class ConsignesInaccessibles(ValueError):
    """Un geste serait ambigu ou risquerait de perdre une version."""


def _est_fichier_simple(infos: os.stat_result) -> bool:
    return (
        stat.S_ISREG(infos.st_mode)
        and infos.st_nlink == 1
        and not getattr(infos, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def lire_octets(chemin: Path) -> bytes | None:
    try:
        avant = chemin.lstat()
    except FileNotFoundError:
        return None
    if not _est_fichier_simple(avant):
        raise ConsignesInaccessibles("Ce fichier de consignes est un lien ou un fichier non ordinaire.")
    options = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    options |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(chemin, options), "rb") as flux:
        apres = os.fstat(flux.fileno())
        if not _est_fichier_simple(apres) or not os.path.samestat(avant, apres):
            raise ConsignesInaccessibles("Le fichier de consignes a changé pendant sa lecture.")
        return flux.read()


def _empreinte(octets: bytes | None) -> str | None:
    return hashlib.sha256(octets).hexdigest() if octets is not None else None


@dataclass(frozen=True)
class Version:
    chemin: Path
    octets: bytes | None = None
    inaccessible: bool = False

    @classmethod
    def lire(cls, chemin: Path) -> Version:
        try:
            return cls(chemin, lire_octets(chemin))
        except (OSError, ConsignesInaccessibles):
            return cls(chemin, inaccessible=True)

    @property
    def existe(self) -> bool:
        return self.octets is not None or self.inaccessible

    @property
    def empreinte(self) -> str | None:
        return "illisible" if self.inaccessible else _empreinte(self.octets)

    @property
    def texte(self) -> str | None:
        try:
            return self.octets.decode("utf-8") if self.octets is not None else None
        except UnicodeDecodeError:
            return None

    @property
    def invalide(self) -> bool:
        return self.existe and self.texte is None


def _etat_actif(dossier: Path) -> tuple[bool, str | None]:
    octets = lire_octets(dossier / ETAT)
    if octets is None:
        return False, None
    try:
        etat = json.loads(octets)
        if etat["active"] != NOUVEAU:
            raise ValueError
        empreinte = etat.get("empreinte_historique")
        if empreinte is not None and not (
            isinstance(empreinte, str) and re.fullmatch(r"[a-f0-9]{64}", empreinte)
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise ConsignesInaccessibles("La source active des consignes est illisible.") from exc
    return True, empreinte


def chemins_consignes(dossier: Path) -> list[Path]:
    try:
        actif, _ = _etat_actif(dossier)
    except (ConsignesInaccessibles, OSError):
        return []
    if actif:
        return [dossier / NOUVEAU]
    chemins = [dossier / HISTORIQUE]
    if repli_autorise(dossier):
        chemins.append(Path.home() / HISTORIQUE)
    return chemins


@dataclass(frozen=True)
class Consignes:
    dossier: Path
    historique: Version
    nouveau: Version
    mode: Literal["neuf", "historique", "a_choisir", "nouveau"]
    empreinte_historique: str | None

    @classmethod
    def lire(cls, dossier: Path) -> Consignes:
        actif, empreinte = _etat_actif(dossier)
        historique = Version.lire(dossier / HISTORIQUE)
        if not actif and not historique.existe and repli_autorise(dossier):
            historique = Version.lire(Path.home() / HISTORIQUE)
        nouveau = Version.lire(dossier / NOUVEAU)
        mode: Literal["neuf", "historique", "a_choisir", "nouveau"]
        if actif:
            mode = "nouveau"
        elif historique.existe:
            mode = "historique"
        elif nouveau.existe:
            mode = "a_choisir"
        else:
            mode = "neuf"
        return cls(dossier, historique, nouveau, mode, empreinte)

    @property
    def source(self) -> Version:
        if self.mode == "historique":
            return self.historique
        if self.mode == "nouveau":
            return self.nouveau
        return Version(self.nouveau.chemin)

    @property
    def revision(self) -> str:
        # Deux éditeurs comparent aussi le choix de source et les versions
        # concurrentes, même si le texte actuellement affiché est identique.
        etat = (
            self.mode, repli_autorise(self.dossier), self.empreinte_historique,
            str(self.historique.chemin), self.historique.empreinte, self.nouveau.empreinte,
        )
        return hashlib.sha256(json.dumps(etat).encode()).hexdigest()

    @property
    def conflit(self) -> bool:
        return (
            self.mode == "historique" and self.nouveau.existe
            and self.historique.empreinte != self.nouveau.empreinte
        )

    @property
    def cible_retour_modifiee(self) -> bool:
        return (
            self.historique.existe
            and self.historique.empreinte not in {self.empreinte_historique, self.nouveau.empreinte}
        )

    def vue(self) -> dict[str, str | bool | None]:
        source = self.source
        return {
            "content": source.octets.decode("utf-8", errors="replace") if source.octets is not None else "",
            "path": str(source.chemin),
            "exists": source.existe,
            "invalide": source.invalide,
            "mode": self.mode,
            "revision": self.revision,
            "conflit": self.conflit,
            "historique_disponible": self.historique.texte is not None,
            "agent_disponible": self.nouveau.texte is not None,
            "apercu_agent": self.nouveau.texte if self.conflit or self.mode == "a_choisir" else None,
            "cible_retour_modifiee": self.cible_retour_modifiee,
        }

    def verifier_revision(self, revision: str | None) -> None:
        if revision is not None and revision != self.revision:
            raise ConsignesInaccessibles("Les consignes ont changé. Copie ton brouillon et rouvre l’éditeur pour relire la version enregistrée.")

    def _activer(self, empreinte_historique: str | None) -> None:
        contenu = json.dumps({"active": NOUVEAU, "empreinte_historique": empreinte_historique})
        ecrire_atomiquement(self.dossier / ETAT, contenu.encode())

    def enregistrer(self, contenu: str) -> None:
        if self.source.invalide or self.mode == "a_choisir":
            raise ConsignesInaccessibles("Ouvre les détails pour vérifier la source avant d’enregistrer.")
        chemin = self.dossier / self.source.chemin.name
        ecrire_atomiquement(chemin, contenu.encode("utf-8"))
        if self.mode == "neuf":
            self._activer(None)

    def adopter(self, nom_source: str) -> None:
        if self.mode not in {"historique", "a_choisir"}:
            raise ConsignesInaccessibles("Le nouveau nom est déjà utilisé par ce profil.")
        source = self.historique if nom_source == HISTORIQUE else self.nouveau
        if source.texte is None or source.octets is None:
            raise ConsignesInaccessibles("Cette version ne peut pas être ouverte en UTF-8. Vérifie le fichier.")
        if self.historique.inaccessible or self.nouveau.inaccessible:
            raise ConsignesInaccessibles("Un lien ou un fichier illisible occupe l’emplacement des consignes.")
        if self.historique.octets is not None:
            _conserver(self.dossier, self.historique.octets)
            if self.historique.chemin.parent != self.dossier:
                ecrire_atomiquement(self.dossier / HISTORIQUE, self.historique.octets)
        if self.nouveau.octets is not None and self.nouveau.octets != source.octets:
            _conserver(self.dossier, self.nouveau.octets)
        if self.nouveau.octets != source.octets:
            ecrire_atomiquement(self.nouveau.chemin, source.octets)
        if lire_octets(self.nouveau.chemin) != source.octets:
            raise ConsignesInaccessibles("La copie des consignes n’a pas pu être vérifiée.")
        self._activer(self.historique.empreinte)

    def preparer_retour(self, remplacer: bool) -> None:
        if self.mode != "nouveau" or self.nouveau.texte is None or self.nouveau.octets is None:
            raise ConsignesInaccessibles("Aucune version active ne peut être préparée pour THÉRÈSE 0.88.")
        if self.historique.inaccessible:
            raise ConsignesInaccessibles("Vérifie le fichier historique avant de préparer le retour.")
        if self.historique.octets == self.nouveau.octets:
            return
        if self.cible_retour_modifiee and not remplacer:
            raise ConsignesInaccessibles("Le fichier pour la 0.88 a changé. Confirme pour conserver sa copie et préparer la version actuelle.")
        if self.historique.octets is not None:
            _conserver(self.dossier, self.historique.octets)
        ecrire_atomiquement(self.dossier / HISTORIQUE, self.nouveau.octets)


def _conserver(dossier: Path, octets: bytes) -> None:
    historique = dossier / DOSSIER_HISTORIQUE
    historique.mkdir(exist_ok=True)
    if not dossier_historique_present(historique):
        raise ConsignesInaccessibles("Le dossier des copies de consignes est indisponible.")
    copie = historique / f"{_empreinte(octets)}.md"
    if lire_octets(copie) != octets:
        ecrire_atomiquement(copie, octets)


def dossier_historique_present(chemin: Path) -> bool:
    try:
        infos = chemin.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISDIR(infos.st_mode) and not (
        getattr(infos, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def entrees_sauvegardees(dossier: Path, *, inclure_repli: bool) -> Iterator[tuple[str, bytes]]:
    for nom in FICHIERS_CONSIGNES:
        contenu = lire_octets(dossier / nom)
        if inclure_repli and nom == HISTORIQUE and contenu is None:
            exterieur = Path.home() / HISTORIQUE
            if chemins_consignes(dossier)[-1:] != [exterieur]:
                continue
            # L'archive reprend les consignes utilisées par ce profil. Elle ne
            # modifie pas le fichier personnel qui a fourni le texte.
            contenu = Version.lire(exterieur).octets
        if contenu is not None:
            yield nom, contenu
    historique = dossier / DOSSIER_HISTORIQUE
    if dossier_historique_present(historique):
        for copie in sorted(historique.iterdir()):
            if NOM_COPIE.fullmatch(copie.name):
                contenu = lire_octets(copie)
                if contenu is not None:
                    yield f"{DOSSIER_HISTORIQUE}/{copie.name}", contenu
