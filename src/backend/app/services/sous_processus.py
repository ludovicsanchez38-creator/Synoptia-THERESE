"""Environnement des outils du poste lancés par le moteur (B-949, 23/09/2026).

Sous Linux, le moteur livré est un bundle PyInstaller onedir. Son bootloader
préfixe `LD_LIBRARY_PATH` avec le dossier `_internal` du bundle et conserve
l'ancienne valeur dans `LD_LIBRARY_PATH_ORIG`. Un outil du poste (grep, git,
pytest, npm...) qui hérite tel quel de cet environnement charge la libstdc++,
l'OpenSSL ou la zlib du bundle au lieu de celles du système : versions plus
anciennes, voire refus de démarrer (« GLIBCXX_3.4.32 not found »).

La documentation de PyInstaller recommande de rendre la valeur d'origine aux
programmes externes ; c'est ce que fait ce module. Hors bundle (développement,
tests), l'environnement n'est pas modifié.

Le module porte aussi la liste fermée des variables système de Windows qu'un
programme lancé avec un environnement réduit doit recevoir.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, MutableMapping

# Variables système de Windows transmises à un programme lancé avec
# un environnement réduit (connecteurs MCP, SEC-005). Liste fermée, reprise
# des listes d'héritage par défaut des SDK MCP officiels sous win32
# (`DEFAULT_INHERITED_ENV_VARS`, Python `mcp/client/stdio.py` et TypeScript
# `packages/client/src/client/stdio.ts`, identiques), plus TMP, que
# GetTempPath lit avant TEMP.
#
# - SYSTEMROOT, WINDIR, SYSTEMDRIVE : les chemins des fournisseurs Winsock et
#   de la base des noms (HOSTS) s'écrivent `%SystemRoot%\...` dans le
#   registre. Sans SYSTEMROOT, la résolution de noms échoue (WSANO_RECOVERY, 11003,
#   « database files [...] could not be found »). La documentation de
#   `subprocess` exige aussi `%SystemRoot%` dans un `env` fourni.
# - COMSPEC, PATHEXT : lancer `npx.cmd` et trouver un exécutable sans son
#   extension.
# - TEMP, TMP : dossier temporaire.
# - USERPROFILE, HOMEDRIVE, HOMEPATH, USERNAME : dossier et nom de
#   l'utilisateur (`%USERPROFILE%\.local\bin` est le dossier des
#   exécutables de uv).
# - APPDATA, LOCALAPPDATA, PROGRAMDATA : données et cache (uv : cache dans
#   `%LOCALAPPDATA%\uv\cache`, outils et Python dans `%APPDATA%\uv\data`,
#   sinon `.\.uv` dans le dossier courant).
# - PROGRAMFILES, PROGRAMFILES(X86), PROGRAMW6432, PROCESSOR_ARCHITECTURE :
#   emplacement des programmes installés (Node.js) et architecture.
VARIABLES_SYSTEME_WINDOWS = (
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE",
    "COMSPEC", "PATHEXT",
    "TEMP", "TMP",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "USERNAME",
    "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "PROCESSOR_ARCHITECTURE",
)


def ajouter_variables_systeme_windows(
    env: MutableMapping[str, str], environ: Mapping[str, str], *, windows: bool | None = None
) -> None:
    """Sous Windows, ajoute à `env` les variables système présentes dans `environ`.

    Hors Windows, ne fait rien. Seuls les noms de `VARIABLES_SYSTEME_WINDOWS`
    passent, et seulement s'ils existent : rien n'est inventé. Une variable
    déjà présente dans `env`, dans n'importe quelle casse (Windows ne la
    distingue pas), n'est pas remplacée. Le réglage propre d'un connecteur
    s'applique après et garde la priorité.
    """
    if windows is None:
        windows = os.name == "nt"
    if not windows:
        return
    deja = {nom.upper() for nom in env}
    for nom in VARIABLES_SYSTEME_WINDOWS:
        if nom in deja or nom not in environ:
            continue
        valeur = environ[nom]
        # Comme les SDK MCP : une valeur en forme de fonction shell ne passe pas.
        if valeur.startswith("()"):
            continue
        env[nom] = valeur
        deja.add(nom)


def environnement_outils_systeme(**ajouts: str) -> dict[str, str]:
    """Copie de `os.environ` à passer à un outil du poste, plus `ajouts`."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        origine = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if origine is not None:
            env["LD_LIBRARY_PATH"] = origine
        else:
            env.pop("LD_LIBRARY_PATH", None)
    env.update(ajouts)
    return env
