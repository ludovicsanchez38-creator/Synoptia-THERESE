"""
THÉRÈSE v2 - Quels modèles écrivent le code d'un document, et pour quel format.

0.93 : cette table est le seul endroit qui le dit. Elle vient d'une mesure,
pas du nom du modèle (« large » ouvrait la voie code, « Flash » la fermait).
Banc `documents` du 21/12/2026 : douze demandes, quatre par format, code
exécuté dans un bac à sable sans réseau, fichier contrôlé (chiffres, texte,
compte, graphiques, débordements) puis regardé à côté de celui du gabarit.
Un modèle est admis sur un format quand au moins trois documents sur quatre
passent le contrôle et que le résultat se montre plus volontiers que celui du
gabarit, puisqu'il coûte une à deux minutes d'attente.

Résultat : le code gagne en PowerPoint (compositions plus variées). En Word et
en Excel, les mêmes modèles passent le contrôle mais rendent moins bien que le
gabarit (lignes grises illisibles, colonnes coupées, étiquettes empilées,
classeurs qui ne s'ouvrent pas) : ces formats restent au gabarit.
"""

from app.services.providers.base import LLMProvider

#: (fournisseur, modèle) -> formats réussis au banc. Un modèle mesuré qui a
#: échoué partout y figure avec un ensemble vide : il ne retombe pas sur la
#: règle d'avant.
MESURES: dict[tuple[LLMProvider, str], frozenset[str]] = {
    (LLMProvider.MISTRAL, "mistral-5-0-flash"): frozenset({"pptx"}),  # 4 sur 4 (Word 4 sur 4, Excel 3 sur 4, moins beaux)
    (LLMProvider.MISTRAL, "mistral-large-4-0"): frozenset({"pptx"}),  # 4 sur 4 (Word 4 sur 4, Excel 2 sur 4)
    (LLMProvider.SYNTHETIC, "hf:moonshotai/Kimi-K3.1-Pro"): frozenset({"pptx"}),  # 4 sur 4
}

#: Admis avant la 0.93 dans l'établi (Accueil > Produire), jamais mesurés au
#: banc faute de clé. Ils y gardent la voie code ; ils ne l'ouvrent pas dans
#: une conversation. "*" = tous les modèles du fournisseur.
RECONDUITS: dict[LLMProvider, frozenset[str]] = {
    LLMProvider.ANTHROPIC: frozenset({"*"}),
    LLMProvider.OPENAI: frozenset({"*"}),
    LLMProvider.GEMINI: frozenset({"pro"}),
    LLMProvider.MISTRAL: frozenset({"large", "codestral"}),
    LLMProvider.GROK: frozenset({"*"}),
}


def admis_en_conversation(provider: LLMProvider, model: str, fmt: str) -> bool:
    """La voie code s'ouvre dans une conversation pour ce modèle et ce format."""
    return fmt in MESURES.get((provider, model), frozenset())


def get_model_capability(provider: LLMProvider, model: str, fmt: str | None = None) -> str:
    """
    "code" si le modèle peut écrire le code du document, "markdown" sinon.

    Args:
        provider: Fournisseur (anthropic, openai, gemini, etc.)
        model: Identifiant du modèle (ex: "gemini-3.5-flash")
        fmt: Format du document ; sans lui, un seul format réussi suffit.
    """
    mesure = MESURES.get((provider, model))
    if mesure is not None:
        return "code" if (fmt in mesure if fmt else bool(mesure)) else "markdown"
    motifs = RECONDUITS.get(provider, frozenset())
    if "*" in motifs or any(motif in model.lower() for motif in motifs):
        return "code"
    return "markdown"
