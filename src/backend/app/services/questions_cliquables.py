"""17 octies (0.91) : questions de Thérèse en bloc ```questions (JSON).

L'interface en fait une carte à boutons (src/frontend/src/lib/questionsTherese.ts).
Hors de l'interface (export Markdown ou Word d'une conversation), le bloc se
rend en texte lisible, jamais en JSON brut. Mêmes règles de lecture que
l'interface : au moindre écart, le contenu est rendu tel quel.
"""
import json
import re

_BLOC = re.compile(r"```questions[^\S\n]*\n([\s\S]*?)\n?```[^\S\n]*")
_MAX_QUESTIONS = 6
_MAX_CHOIX = 12
_MAX_LONGUEUR = 300


def _lire_question(brute: object) -> tuple[str, list[str]] | None:
    if not isinstance(brute, dict):
        return None
    intitule = brute.get("intitule")
    intitule = intitule.strip() if isinstance(intitule, str) else ""
    if not intitule or len(intitule) > _MAX_LONGUEUR:
        return None
    bruts = brute.get("choix")
    choix: list[str] = []
    for c in bruts if isinstance(bruts, list) else []:
        if not isinstance(c, str):
            continue
        propre = c.strip()
        if propre and len(propre) <= _MAX_LONGUEUR and propre not in choix:
            choix.append(propre)
        if len(choix) >= _MAX_CHOIX:
            break
    return intitule, choix


def questions_en_texte(contenu: str) -> str:
    """Le bloc ```questions en liste lisible ; contenu inchangé sinon."""
    if not contenu or "```questions" not in contenu:
        return contenu
    trouve = _BLOC.search(contenu)
    if not trouve:
        return contenu
    try:
        donnees = json.loads(trouve.group(1))
    except ValueError:
        return contenu
    liste = donnees if isinstance(donnees, list) else (donnees.get("questions") if isinstance(donnees, dict) else None)
    # 0.91 (Karim) : une liste vide retire le bloc, comme à l'écran.
    if not isinstance(liste, list) or len(liste) > _MAX_QUESTIONS:
        return contenu
    lignes = []
    for brute in liste:
        question = _lire_question(brute)
        if question is None:
            return contenu
        intitule, choix = question
        lignes.append(f"- {intitule} ({', '.join(choix)})" if choix else f"- {intitule}")
    texte = re.sub(r"\n{3,}", "\n\n", contenu[: trouve.start()] + contenu[trouve.end():]).strip()
    return "\n\n".join(part for part in (texte, "\n".join(lignes)) if part)
