"""17 octies (0.91) : questions de Thérèse en bloc ```questions (JSON).

L'interface en fait une carte à boutons (src/frontend/src/lib/questionsTherese.ts).
Hors de l'interface (export Markdown ou Word d'une conversation), le bloc se
rend en texte lisible, jamais en JSON brut. Mêmes règles de lecture que
l'interface, y compris la reprise ciblée de j-tour-102.
"""
import json
import re

_BLOC = re.compile(r"```questions[^\S\n]*\n([\s\S]*?)\n?```[^\S\n]*")
# j-lite-107 : seul un questionnaire final après une liste de fichiers
# sources peut emprunter la balise json, comme dans questionsTherese.ts.
_FIN_BILAN = re.compile(r"(?:^|\n)[*+-] [^\r\n]*\[[^\[\]\r\n]+\.[a-zA-Z0-9]{1,10}\]$")
_JSON_FINAL = re.compile(r"\n```json[ \t]*\r?\n([^`]*)```\s*$")
_MAX_QUESTIONS = 7
_MAX_CHOIX = 12
_MAX_LONGUEUR = 300
# Mistral ferme parfois le dernier choix par "}]} au lieu de "]}.
# Ne retirer qu'une accolade hors des libellés, comme dans questionsTherese.ts.
_ACCOLADE_EN_TROP = re.compile(
    r'("choix"\s*:\s*\[\s*"(?:[^"\\]|\\.)*"(?:\s*,\s*"(?:[^"\\]|\\.)*")*\s*)\}(?=\s*\]\s*\})'
)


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
    if not contenu or "```" not in contenu:
        return contenu
    explicite = _BLOC.search(contenu)
    trouve = explicite or _JSON_FINAL.search(contenu)
    if not trouve:
        return contenu
    if not explicite and (
        contenu.index("```") != trouve.start() + 1
        or not _FIN_BILAN.search(contenu[:trouve.start()].rstrip())
    ):
        return contenu
    correction = None
    try:
        donnees = json.loads(trouve.group(1))
    except ValueError:
        if not explicite:
            return contenu
        # j-parite-055 : retirer uniquement la virgule finale de la liste de
        # questions de Qwen, jamais une virgule dans le texte d'un choix.
        corrige, nombre = re.subn(r"\}\s*,(?=\s*\]\s*\}\s*\Z)", "}", trouve.group(1), count=1)
        correction = "virgule" if nombre else "accolade"
        if not nombre:
            corrige, nombre = _ACCOLADE_EN_TROP.subn(r"\1", trouve.group(1), count=1)
            if not nombre:
                return contenu
        try:
            donnees = json.loads(corrige)
        except ValueError:
            return contenu
    liste = donnees if isinstance(donnees, list) else (donnees.get("questions") if isinstance(donnees, dict) else None)
    # 0.91 (Karim) : une liste vide retire le bloc, comme à l'écran.
    if not isinstance(liste, list) or len(liste) > _MAX_QUESTIONS:
        return contenu
    # j-tour-155 : même septième question complète que sur la carte de Camille.
    au_plafond = len(liste) == _MAX_QUESTIONS
    if au_plafond and not (
        explicite and not correction and isinstance(donnees, dict) and len(donnees) == 1
        and all(isinstance(q, dict) and set(q) in ({"intitule"}, {"intitule", "choix"}) for q in liste)
    ):
        return contenu
    lecture_stricte = not explicite or correction == "virgule"
    if lecture_stricte and (not liste or not isinstance(donnees, dict) or len(donnees) != 1):
        return contenu
    # j-tour-134 : même variante homogène de Camille que dans questionsTherese.ts.
    intitules_sans_l = (
        explicite and not correction and isinstance(donnees, dict)
        and len(donnees) == 1 and len(liste) > 0
        and all(isinstance(q, dict) and set(q) in ({"intitue"}, {"intitue", "choix"}) for q in liste)
    )
    # j-parite-020 et 048 : mêmes variantes de Qwen que sur la carte.
    # La seconde question de Jeanne est une précision libre sans choix.
    avec_precision = (
        len(liste) == 2 and isinstance(donnees, dict) and len(donnees) == 1
        and isinstance(liste[1], dict) and set(liste[1]) == {"intitute"}
        and isinstance(liste[1]["intitute"], str)
        and re.fullmatch(r"Si .+, précisez(?: quoi)?\.", liste[1]["intitute"].strip(), re.IGNORECASE)
    )
    champ_corrige = (
        explicite and not correction and (len(liste) == 1 or avec_precision)
        and isinstance(liste[0], dict) and set(liste[0]) == {"intitute", "choix"}
    )
    if champ_corrige:
        for question_brute in liste:
            question_brute["intitule"] = question_brute.pop("intitute")
    # j-parite-003 : même reprise que la carte, sans cumuler deux corrections.
    if explicite and not correction and len(liste) > 1 and liste[-1] == {}:
        liste.pop()
    lignes = []
    for brute in liste:
        if intitules_sans_l:
            brute["intitule"] = brute.pop("intitue")
        question = _lire_question(brute)
        if question is None:
            return contenu
        intitule, choix = question
        if intitules_sans_l or au_plafond:
            if not re.search(r"\?(?:\s*\([^()\n]+\))?$", intitule):
                return contenu
            if "choix" in brute and (not choix or len(choix) != len(brute["choix"])):
                return contenu
        if (lecture_stricte or (champ_corrige and brute is liste[0])) and (
            len(brute) != 2 or not intitule.endswith("?") or not choix or len(choix) != len(brute["choix"])
        ):
            return contenu
        lignes.append(f"- {intitule} ({', '.join(choix)})" if choix else f"- {intitule}")
    texte = re.sub(r"\n{3,}", "\n\n", contenu[: trouve.start()] + contenu[trouve.end():]).strip()
    return "\n\n".join(part for part in (texte, "\n".join(lignes)) if part)
