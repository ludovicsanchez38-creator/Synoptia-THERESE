"""Présenter les résultats de Fichiers dans le fil, sans les rejouer au modèle."""

import json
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


def arborescence_du_connecteur(arguments: dict[str, Any], texte: str) -> str:
    """Conserver les chemins relatifs du serveur, sans explorer de dossier supplémentaire."""
    cible = _litteral(str(arguments["path"]))
    profondeur = arguments.get("depth")
    lignes: list[str] = []

    def decrire(entrees: Any, parent: str = "", niveau: int = 1) -> None:
        if not isinstance(entrees, list):
            raise ValueError
        for entree in entrees:
            if not isinstance(entree, dict):
                raise ValueError
            nom = entree.get("name")
            if not isinstance(nom, str) or nom in {"", ".", ".."} or "/" in nom or "\\" in nom:
                raise ValueError
            chemin = parent + nom
            if entree.get("type") == "file" and "children" not in entree:
                lignes.append(f"- Fichier {_litteral(chemin)}")
            elif entree.get("type") == "directory":
                lignes.append(f"- Dossier {_litteral(chemin)}")
                if niveau != profondeur or "children" in entree:
                    decrire(entree.get("children"), chemin + "/", niveau + 1)
            else:
                raise ValueError

    try:
        decrire(json.loads(texte))
    except (ValueError, RecursionError):
        return f"Impossible de vérifier l’arborescence de {cible}. Consulter ce dossier dans Fichiers."
    limite = ""
    if isinstance(profondeur, int):
        limite = f" La profondeur de consultation est limitée à {profondeur}."
    if arguments.get("excludePatterns"):
        limite += " Les exclusions demandées sont appliquées."
    liste = "\n".join(lignes) or ("Aucune entrée affichée." if limite else "Le dossier est vide.")
    return (
        f"Dans {cible}.{limite}\n\n{liste}\n\n"
        "Cette liste n’a ouvert ni créé aucun fichier. Toute écriture demande un accord séparé."
    )


def lecture_du_connecteur(outil: str, arguments: dict[str, Any], texte: str, *, ton_neutre: bool = False) -> str:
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
                return f"Je n’ai pas pu distinguer les noms dans {cible}. Consulter ce dossier dans Fichiers."
            lignes.append(f"- {libelle} {_litteral(nom)}")
        liste = "\n".join(lignes)
        bilan = f"Dans {cible}\n\n{liste}\n\nCette liste n’a ouvert ni créé aucun fichier."
    else:
        titre = "Extrait de" if "head" in arguments or "tail" in arguments else "Lecture de"
        contenu = _bloc(texte) if texte else "Aucun texte renvoyé."
        bilan = f"{titre} {cible}\n\n{contenu}\n\nCette lecture n’a créé aucun fichier."
    suite = "joindre" if ton_neutre else "joins"
    return (
        f"{bilan} Le service d’IA n’a pas reçu ce résultat. Aucune carte ne s’ouvrira automatiquement. "
        f"Pour poursuivre, {suite} les fichiers utiles à une nouvelle demande. "
        "Toute écriture demande un accord séparé."
    )


_ILLISIBLE = "Je n’ai pas pu présenter le résultat de la consultation. Tu peux réessayer."
_SANS_REPONSE = "Je n’ai pas pu rédiger la réponse demandée."


def _refus_de_lecture(message: str) -> str:
    """Les explications du moteur peuvent aussi donner des instructions au modèle."""
    if "non autorisée" in message:
        return (
            "La lecture n’est pas autorisée pour ce service d’IA. "
            "Pour l’autoriser, joins le fichier et choisis « Autoriser et envoyer »."
        )
    if "introuvable sur le disque" in message:
        return "Le fichier est introuvable sur le disque. Vérifie son emplacement dans Fichiers."
    if "trop volumineux pour être lu ici" in message:
        return "Le fichier est trop volumineux pour être lu ici. Tu peux joindre un extrait."
    if "format non pris en charge" in message:
        return "Je n’ai pas pu lire ce fichier. Vérifie son format, sa taille et son contenu."
    if "pages : la page" in message or "n'est pas découpé en pages" in message:
        return "Je n’ai pas pu lire cette page. Indique les mots à retrouver dans le fichier."
    return (
        "Je n’ai pas pu consulter ce fichier. Vérifie son nom et, s’il appartient à un projet, "
        "sélectionne ce projet en haut de la conversation."
    )


def repli_du_fil(outil: str, texte: str) -> str:
    """Quand le modèle reste muet, ne montrer que les données utiles du dernier outil natif."""
    if texte.startswith("[Source: fichier]"):
        if not texte.endswith("[End fichier]"):
            return _ILLISIBLE
        texte = texte.removeprefix("[Source: fichier]").removesuffix("[End fichier]")
    try:
        resultat = json.loads(texte)
    except ValueError:
        return _ILLISIBLE
    if not isinstance(resultat, dict):
        return _ILLISIBLE
    if resultat.get("found") is False:
        if outil == "search_files" and resultat.get("error"):
            return "Pour chercher dans les fichiers du projet, sélectionne ce projet en haut de la conversation."
        return _refus_de_lecture(str(resultat.get("message", "")))
    if resultat.get("found") is not True:
        return _ILLISIBLE

    if outil == "search_files":
        documents = resultat.get("documents")
        if not isinstance(documents, list):
            return _ILLISIBLE
        noms = [
            _litteral(nom) for document in documents if isinstance(document, dict)
            and isinstance(nom := document.get("chemin") or document.get("nom"), str) and nom
        ]
        if not noms:
            return _ILLISIBLE
        total = resultat.get("total")
        portion = f" ({len(noms)} sur {total})" if isinstance(total, int) and total > len(noms) else ""
        liste = "\n".join(f"- {nom}" for nom in noms)
        return (
            f"{_SANS_REPONSE} Voici les fichiers repérés{portion}.\n\n{liste}\n\n"
            "Reprends ta demande avec le nom du fichier à lire."
        )

    chemin = resultat.get("chemin") or resultat.get("nom")
    contenu = resultat.get("contenu")
    if not isinstance(chemin, str) or not chemin or not isinstance(contenu, str) or not contenu:
        return _ILLISIBLE
    pages = resultat.get("pages")
    repere = f" (pages {pages})" if isinstance(pages, str) and pages else ""
    suite = ("Il reste une partie à lire. Tu peux me demander la suite du fichier."
             if resultat.get("tronque") else "Tu peux reprendre ta demande en précisant le passage utile.")
    return f"{_SANS_REPONSE} Passage lu dans {_litteral(chemin)}{repere}\n\n{_bloc(contenu)}\n\n{suite}"
