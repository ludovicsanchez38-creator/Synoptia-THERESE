"""Ce que le modèle a compris de la demande, dit dans des champs (0.93, Plateau, passe 9).

Le moteur relisait les mots de la personne pour savoir s'il fallait une affiche, rendre les
couleurs d'origine ou refaire un bon pour un autre client. « Idem pour l'hôtel », « remé comme
au debu », « un A4 à scotcher à l'entrée » ne ressemblent à aucune de ces tournures, et le
modèle, lui, les avait comprises. Il le dit maintenant ici ; les tournures restent pour les
modèles qui laissent ces champs vides. Rien n'échappe à la personne : la carte montre les
couleurs, les ajouts et les retraits avant l'accord."""

from __future__ import annotations

from typing import Any

#: Clé posée par le moteur, à la place des champs de l'outil.
CLE_COMPRISE = "_demande_comprise"

#: Ce que porte le fichier d'une affiche, dans sa propriété « Catégorie ».
AFFICHE = "Affiche"

#: Le retour en arrière, dans les mots que le moteur lit.
RETOURS = {"origine": "Remets les couleurs d'origine", "avant": "Remets les couleurs d'avant"}

AUTRE_DESTINATAIRE = "autre_destinataire"
REPRISES = ("corriger", AUTRE_DESTINATAIRE, "reecrire", "raccourcir", "traduire", "vider")

CHAMPS_DU_DOCUMENT: dict[str, dict[str, Any]] = {
    "affiche": {"type": "boolean", "description": "true si le document se lit debout, de loin : affiche, panneau, mot sur une porte."},
    "texte_plus_grand": {"type": "boolean", "description": "true s'il veut des lettres plus grandes."},
    "couleur_generale": {
        "type": "string",
        "description": ("S'il veut une autre couleur pour tout le document : « vert », « vert plus foncé ». S'il n'en veut plus et "
                        "revient en arrière : « origine » (comme au début) ou « avant » (la version précédente)."),
    },
    "reprise": {
        "type": "string", "enum": list(REPRISES),
        "description": ("Quand content reprend un fichier du fil. corriger : seuls les changements demandés. autre_destinataire : "
                        "le même pour quelqu'un d'autre ou une autre fois. vider : le même, à remplir."),
    },
    "a_retirer": {
        "type": "array", "items": {"type": "string"},
        "description": "Passages de ce fichier à faire disparaître, recopiés mot pour mot. Un passage oublié et non cité ici y reste.",
    },
}


def prendre(arguments: dict[str, Any]) -> dict[str, Any]:
    """Retire ces champs des arguments et rend ceux qui se lisent. Un champ mal rempli ne compte pas."""
    bruts = {cle: arguments.pop(cle, None) for cle in CHAMPS_DU_DOCUMENT}
    lus: dict[str, Any] = {}
    for cle in ("affiche", "texte_plus_grand"):
        if str(bruts[cle]).strip().lower() == "true":
            lus[cle] = True
    couleur = bruts["couleur_generale"]
    if isinstance(couleur, str) and 2 < len(couleur.strip()) <= 60:
        lus["couleur"] = " ".join(couleur.split())
    if bruts["reprise"] in REPRISES:
        lus["reprise"] = bruts["reprise"]
    if isinstance(bruts["a_retirer"], list):
        passages = [" ".join(str(p).split()) for p in bruts["a_retirer"] if isinstance(p, str)]
        if passages := [p for p in passages if len(p) >= 2][:30]:
            lus["a_retirer"] = passages
    return lus


def retour_demande(comprise: dict[str, Any] | None) -> str | None:
    """« origine » ou « avant », quand la personne ne veut plus de la couleur mise."""
    dit = str((comprise or {}).get("couleur") or "").casefold().strip(" .«»\"'")
    return {"origine": "origine", "d'origine": "origine", "d’origine": "origine", "original": "origine", "avant": "avant", "d'avant": "avant", "d’avant": "avant",
            "précédente": "avant"}.get(dit)


def couleur_demandee(comprise: dict[str, Any] | None) -> str:
    """La couleur voulue pour tout le document, ou rien."""
    return "" if retour_demande(comprise) else str((comprise or {}).get("couleur") or "")


def sans_ces_champs(outils: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """L'analyse d'un dossier crée un document neuf, dans une fenêtre déjà pleine : elle se passe des champs qui servent à reprendre un fichier."""
    rendus = []
    for outil in outils:
        fonction = outil.get("function") or {}
        if fonction.get("name") == "generate_document":
            parametres = fonction.get("parameters") or {}
            gardes = {cle: valeur for cle, valeur in (parametres.get("properties") or {}).items() if cle not in CHAMPS_DU_DOCUMENT}
            outil = {**outil, "function": {**fonction, "parameters": {**parametres, "properties": gardes}}}
        rendus.append(outil)
    return rendus
