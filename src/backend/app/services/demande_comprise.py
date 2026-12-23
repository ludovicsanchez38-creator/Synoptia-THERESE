"""Ce que le modèle a compris de la demande, dit dans des champs (0.93, Plateau, passe 9).

Le moteur relisait les mots de la personne pour savoir s'il fallait une affiche, rendre les
couleurs d'origine ou refaire un bon pour un autre client. « Idem pour l'hôtel », « remé comme
au debu », « un A4 à scotcher à l'entrée » ne ressemblent à aucune de ces tournures, et le
modèle, lui, les avait comprises. Il le dit maintenant ici ; les tournures restent pour les
modèles qui laissent ces champs vides. Rien n'échappe à la personne : la carte montre les
couleurs, les ajouts et les retraits avant l'accord."""

from __future__ import annotations

import json
from typing import Any

#: Clé posée par le moteur, à la place des champs de l'outil.
CLE_COMPRISE = "_demande_comprise"

#: Ce que porte le fichier d'une affiche, dans sa propriété « Catégorie ».
AFFICHE = "Affiche"

#: Le retour en arrière, dans les mots que le moteur lit.
RETOURS = {"origine": "Remets les couleurs d'origine", "avant": "Remets les couleurs d'avant"}

AUTRE_DESTINATAIRE = "autre_destinataire"
#: « Il est moche, arrange-moi ça », « modernise », « c'est illisible » : un autre habillage, le même contenu.
REFAIRE = "refaire_la_presentation"
#: « Fé un onglé avec le total », « un récap sur une page séparée du classeur ».
UN_ONGLET = "ajouter_un_onglet"
REPRISES = ("corriger", AUTRE_DESTINATAIRE, UN_ONGLET, REFAIRE, "reecrire", "raccourcir", "traduire", "vider")

CHAMPS_DU_DOCUMENT: dict[str, dict[str, Any]] = {
    "affiche": {"type": "boolean", "description": "true si le document se lit debout, de loin : affiche, panneau, mot sur une porte."},
    "texte_plus_grand": {"type": "boolean", "description": "true s'il veut des lettres plus grandes."},
    "une_page": {"type": "boolean", "description": ("true s'il veut que ça tienne sur une page, ou qu'un Excel s'imprime sans être coupé. "
                                                    "THÉRÈSE resserre elle-même : recopie content sans l'abréger.")},
    "couleur_generale": {
        "type": "string",
        "description": ("S'il veut une autre couleur pour tout le document : « vert », « vert plus foncé ». S'il n'en veut plus et "
                        "revient en arrière : « origine » (comme au début) ou « avant » (la version précédente)."),
    },
    "a_colorer": {
        "type": "array",
        "items": {"type": "object", "properties": {"texte": {"type": "string"}, "colonne": {"type": "string"}, "valeur": {"type": "string"},
                                                   "couleur": {"type": "string"}, "surligner": {"type": "boolean"}, "plus_grand": {"type": "boolean"}}},
        "description": ("Ce qu'il veut en couleur ou en plus grand, sans changer tout le document. Lignes d'un Excel : colonne et valeur, « Payé » et « non » "
                        "(valeur vide pour les cases vides), et THÉRÈSE les trouve toutes. Sinon texte, tel qu'écrit dans content. "
                        "surligner : le fond, pas les lettres."),
    },
    "reprise": {
        "type": "string", "enum": list(REPRISES),
        "description": ("Quand content reprend un fichier du fil. corriger : seuls les changements demandés. autre_destinataire : "
                        "le même pour quelqu'un d'autre ou une autre fois. ajouter_un_onglet : une feuille de plus dans ce classeur. "
                        "refaire_la_presentation : il le veut plus beau, plus propre, plus lisible ou plus professionnel ; même contenu, avec ses titres ## et ses tableaux. vider : le même, à remplir."),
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
    for cle in ("affiche", "texte_plus_grand", "une_page"):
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
    if colores := _a_colorer(bruts["a_colorer"]):
        lus["a_colorer"] = colores
    return lus


def _a_colorer(brut: Any) -> list[dict[str, Any]]:
    """Chaque passage ou groupe de lignes à colorer. Un modèle écrit parfois la liste en texte, ou un seul objet."""
    if isinstance(brut, str):
        try:
            brut = json.loads(brut)
        except ValueError:
            return []
    lus = []
    for element in (brut if isinstance(brut, list) else [brut])[:200]:
        if not isinstance(element, dict):
            continue
        dit = {c: " ".join(str(v).split()) for c in ("texte", "colonne", "valeur", "couleur") if (v := element.get(c)) is not None and not isinstance(v, (dict, list))}
        coches = {c: True for c in ("surligner", "plus_grand") if str(element.get(c)).strip().lower() == "true"}
        if (dit.get("couleur") or "plus_grand" in coches) and (dit.get("colonne") or dit.get("texte")):
            lus.append({**dit, **coches})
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
