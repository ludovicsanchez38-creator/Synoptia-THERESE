"""Fichiers de consignes propres à un profil THÉRÈSE."""

import asyncio
import os
from pathlib import Path

HISTORIQUE = "THERESE.md"
NOUVEAU = "agent.md"
ETAT = ".consignes.json"
SANS_REPLI = ".consignes-sans-repli"
TEMPORAIRE = ".consignes-ecriture.tmp"
FICHIERS_CONSIGNES = (HISTORIQUE, NOUVEAU, ETAT)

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
