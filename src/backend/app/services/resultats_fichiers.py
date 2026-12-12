"""Présenter les résultats de Fichiers dans le fil, sans les rejouer au modèle."""

import re
from typing import Any


def _litteral(valeur: str) -> str:
    """Garder les étoiles d'un motif et les noms de fichier tels quels en Markdown."""
    texte = valeur.replace("\r", r"\r").replace("\n", r"\n")
    bord = "`" * (1 + max((len(bloc) for bloc in re.findall(r"`+", texte)), default=0))
    if texte.startswith("`") or texte.endswith("`"):
        texte = f" {texte} "
    return f"{bord}{texte}{bord}"


# Le préréglage Fichiers ajoute cet avertissement même quand il a trouvé
# des correspondances. Ne pas compter les chemins ignorés parmi les résultats.
_INCOMPLET = re.compile(
    r"\n\nThe search is incomplete: \d+ director(?:y|ies) could not be read, "
    r"and any matches inside are missing:\n"
)


def recherche_du_connecteur(arguments: dict[str, Any], texte: str) -> str:
    """Le connecteur cherche par nom. Seul le moteur interne consulte l'index."""
    chemin = arguments.get("path")
    motif = arguments.get("pattern")
    if not isinstance(chemin, str) or not isinstance(motif, str) or not texte:
        return "Je n’ai pas pu vérifier le résultat de la recherche. Vérifie le dossier dans Fichiers."

    resultats, *ignores = _INCOMPLET.split(texte, maxsplit=1)
    critere = f"pour {_litteral(motif)} dans {_litteral(chemin)}"
    if resultats == "No matches found" or resultats.startswith("No matches found for pattern "):
        bilan = f"Aucun nom trouvé {critere}."
    else:
        noms = "\n".join(f"- {_litteral(nom)}" for nom in resultats.splitlines())
        bilan = f"Résultats {critere}\n\n{noms}"
    if ignores:
        dossiers = "\n".join(f"- {_litteral(nom)}" for nom in ignores[0].splitlines())
        bilan += f"\n\nRecherche incomplète. Je n’ai pas pu consulter ces dossiers.\n\n{dossiers}"
    return (
        bilan + "\n\nLa recherche porte sur les noms et distingue les majuscules des minuscules. "
        "Le contenu des fichiers n’a pas été lu."
    )


def _bloc(texte: str) -> str:
    """Afficher un extrait tel quel, y compris ses propres blocs de code."""
    bord = "`" * max(3, 1 + max((len(bloc) for bloc in re.findall(r"`+", texte)), default=0))
    return f"{bord}\n{texte}\n{bord}"


_SUITE_LECTURE = (
    "Pour poursuivre, joins le ou les fichiers utiles à ta demande. "
    "Toute écriture demande un accord séparé."
)


def lecture_du_connecteur(outil: str, arguments: dict[str, Any], texte: str) -> str:
    """Cet accord porte sur une lecture locale. Le modèle ne reçoit pas le résultat."""
    cible = _litteral(str(arguments["path"]))
    if outil == "list_directory":
        if not texte:
            return f"Le dossier {cible} est vide. Cette liste ne crée aucun fichier. Toute écriture reste à confirmer."
        lignes = []
        for entree in texte.splitlines():
            genre, _, nom = entree.partition(" ")
            libelle = {"[FILE]": "Fichier", "[DIR]": "Dossier"}.get(genre)
            if not libelle or not nom:
                return f"Je n’ai pas pu distinguer les noms dans {cible}. Consulte ce dossier dans Fichiers."
            lignes.append(f"- {libelle} {_litteral(nom)}")
        liste = "\n".join(lignes)
        bilan = f"Dans {cible}\n\n{liste}\n\nCette liste n’a ouvert ni créé aucun fichier."
    else:
        titre = "Extrait de" if "head" in arguments or "tail" in arguments else "Lecture de"
        contenu = _bloc(texte) if texte else "Aucun texte renvoyé."
        bilan = f"{titre} {cible}\n\n{contenu}\n\nCette lecture n’a créé aucun fichier."
    return f"{bilan} {_SUITE_LECTURE}"
