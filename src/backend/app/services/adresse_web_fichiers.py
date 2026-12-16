"""0.92, défauts du 14/12, point 3 : un outil de fichiers locaux appelé pour une adresse web.

Le modèle a choisi l'outil de lecture du connecteur Filesystem
(`<serveur>__read_text_file`) pour récupérer un CSV en ligne. La personne a
validé la carte, l'appel a échoué, et l'écran a dit « Le connecteur n'a pas
pu effectuer l'action. Vérifie son accès », comme si son poste était en cause.

Un outil de fichiers locaux ne lit jamais une adresse web : l'appel est
écarté avant toute carte, et le modèle reçoit de quoi ne pas recommencer. Si
une carte de ce genre arrive quand même jusqu'à l'accord (carte posée avant
la mise à jour), elle est écartée avant l'appel au connecteur, avec une
phrase qui dit ce qui s'est passé. La détection porte sur la forme de
l'argument (un schéma d'adresse « https:// », « ftp:// », « www. »), pas sur
les mots de la réponse.
"""

from __future__ import annotations

import re
from typing import Any

#: Outils du connecteur Filesystem (et lecture native) dont les arguments sont
#: des chemins de l'ordinateur.
OUTILS_DE_FICHIERS_LOCAUX = frozenset({
    "read_file", "read_text_file", "read_media_file", "read_multiple_files",
    "list_directory", "list_directory_with_sizes", "directory_tree", "get_file_info",
    "search_files", "write_file", "edit_file", "create_directory", "move_file",
})

#: Arguments qui portent un chemin dans ces outils.
_CLES_DE_CHEMIN = ("path", "paths", "source", "destination")

#: Une adresse web : un schéma réseau ou « www. » en tête. `file://` reste un chemin local.
_ADRESSE_WEB = re.compile(r"^\s*(?:(?!file:)[a-z][a-z0-9+.-]*://|www\.)", re.IGNORECASE)


def _nom_de_base(nom_outil: str) -> str:
    return nom_outil.split("__", 1)[1] if "__" in nom_outil else nom_outil


def adresse_web_donnee_a_un_outil_de_fichiers(nom_outil: str, arguments: Any) -> str | None:
    """L'adresse web passée comme chemin à un outil de fichiers locaux, sinon None."""
    if _nom_de_base(nom_outil) not in OUTILS_DE_FICHIERS_LOCAUX or not isinstance(arguments, dict):
        return None
    for cle in _CLES_DE_CHEMIN:
        valeur = arguments.get(cle)
        for chemin in (valeur if isinstance(valeur, list) else [valeur]):
            if isinstance(chemin, str) and _ADRESSE_WEB.match(chemin):
                return chemin.strip()
    return None


def consigne_pour_le_modele(nom_outil: str, adresse: str, *, navigation_offerte: bool) -> str:
    """Le résultat d'outil rendu au modèle : rien n'est lu, et pourquoi."""
    suite = (
        "Pour lire une page web, l'outil browser_navigate est proposé à ce tour."
        if navigation_offerte else
        "Aucun outil de ce tour n'ouvre une adresse web : dis-le simplement à l'utilisateur, "
        "sans accuser son poste ni son accès, et propose ce qui reste possible."
    )
    return (
        f"Rien n'a été lu et aucune carte n'a été préparée : {_nom_de_base(nom_outil)} lit des fichiers "
        f"de l'ordinateur, il ne peut pas ouvrir une adresse web ({adresse}). N'appelle plus un outil de "
        f"fichiers pour une adresse web. {suite}"
    )


#: Ce que lit la personne si une telle carte arrive jusqu'à son accord.
PHRASE_APRES_ACCORD = (
    "Tu as confirmé la carte, mais l’outil choisi lit des fichiers de l’ordinateur : il ne peut pas "
    "ouvrir une adresse web. Rien n’a été lu, et ton accès n’est pas en cause."
)
