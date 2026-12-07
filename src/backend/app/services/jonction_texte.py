"""0.91 (Camille, Nadia, Karim) : le texte d'avant un outil et celui d'après.

Le modèle écrit « … je préparerai le PowerPoint. », appelle un outil, puis
reprend « J'ai lancé… ». Les deux morceaux étaient mis bout à bout :
« PowerPoint.J'ai lancé ». Quand le texte d'avant se termine par la clôture
d'un bloc (```), la phrase suivante collée sur la même ligne empêchait le
bloc de se fermer et toute la réponse s'affichait en code (Kimi K3.1 Pro).

Le séparateur est ajouté au texte de la reprise lui-même : l'écran pendant le
flux et le message enregistré reçoivent la même chose.
"""
import re

_PUCE = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")


def separateur_de_reprise(avant: str, apres: str) -> str:
    """Ce qu'il faut placer entre `avant` et `apres` pour qu'ils ne se collent pas."""
    if not avant.strip() or not apres or avant.endswith("\n") or apres.startswith("\n"):
        return ""
    lignes = avant.split("\n")
    derniere = lignes[-1].lstrip()
    if sum(1 for ligne in lignes if ligne.lstrip().startswith("```")) % 2:
        # Bloc de code encore ouvert : on reste dedans, une ligne suffit.
        return "\n"
    if derniere.startswith("```"):
        # Clôture d'un bloc : la phrase suivante doit commencer une ligne.
        return "\n\n"
    if (derniere.startswith("|") and apres.lstrip().startswith("|")) or (
        _PUCE.match(derniere) and _PUCE.match(apres)
    ):
        # Tableau ou liste qui continue : une ligne, sans casser la structure.
        return "\n"
    if avant[-1] in " \t" or apres[0] in " \t":
        return ""
    return "\n\n"
