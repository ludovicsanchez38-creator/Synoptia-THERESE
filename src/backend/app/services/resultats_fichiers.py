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
