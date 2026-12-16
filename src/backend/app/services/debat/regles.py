"""Règles de parole du Board du Bureau (12/12/2026), sans accès aux modèles."""

import re
import unicodedata
from dataclasses import dataclass

TYPES_PRIORITAIRES = ("contredit", "neuf", "repond_ludo")

EMOJI = re.compile(
    "[\U0001f000-\U0001faff\U00002700-\U000027bf\U00002600-\U000026ff\U0000fe0f\U0000200d]"
)


def destinataire(personnage: str) -> str:
    """Introduire un nom de place après « en réponse » ou « la parole est »."""
    if personnage.startswith("Le "):
        return "au " + personnage[3:]
    if personnage.startswith(("L'", "L’")):
        personnage = "l" + personnage[1:]
    return "à " + personnage


def nettoyer(texte: str, maximum: int, personnage: str = "") -> str:
    """Texte brut lisible : sans Markdown, sans emoji, sans tiret long, au plus `maximum` caractères (coupé proprement)."""
    t = unicodedata.normalize("NFC", str(texte or "")).replace("\r\n", "\n").replace("\r", "\n")
    t = EMOJI.sub("", t)
    # Dans « 10**3 » ou « (1 + 2) ** 3 », retirer le gras changerait le calcul.
    puissance = r"(?<=[\d)])(?:\*\*|[ \t]+\*\*[ \t]+)(?=[+-]?[\d(])"
    t = re.sub(rf"({puissance})|\*\*|__|`+", r"\1", t)
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", t)
    # En tête de ligne, « - 400 € » peut exprimer une perte.
    t = re.sub(r"(?m)^\s*(?:[*•]|-(?![^\S\n]+\d))\s+", "", t)
    t = t.replace(" \u2014 ", ", ").replace("\u2014", "-")
    # Le fil affiche déjà le nom du personnage.
    if personnage:
        t = re.sub(r"^\s*\[?" + re.escape(personnage) + r"\]?\s*:\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return tronquer(t, maximum)


def tronquer(t: str, maximum: int) -> str:
    if len(t) <= maximum:
        return t
    coupe = t[: maximum - 1]
    fins = [m.end() for m in re.finditer(r"[.!?»](?=\s)", coupe)]
    if fins and fins[-1] >= maximum * 0.6:
        return coupe[: fins[-1]].rstrip()
    espace = coupe.rfind(" ")
    return (coupe[:espace] if espace > maximum * 0.6 else coupe).rstrip(" ,;:") + "…"


def donnee(t: str) -> str:
    """Un texte cité dans un prompt ne peut pas fermer son bloc."""
    return str(t).replace("<<<", "«").replace(">>>", "»")


@dataclass
class Main:
    levee: bool
    type: str = "aucun"
    cible: str | None = None
    raison: str = ""


def analyser_main(texte: str, ids: set[str]) -> Main:
    """Lecture tolérante des quatre lignes MAIN / TYPE / CIBLE / RAISON. Illisible : main baissée."""
    champs: dict[str, str] = {}
    for ligne in str(texte or "").splitlines():
        m = re.match(
            r"^\s*\**\s*(MAIN|TYPE|CIBLE|RAISON)\s*\**\s*[:：]\s*(.*)$", ligne, flags=re.IGNORECASE
        )
        if m and m.group(1).upper() not in champs:
            champs[m.group(1).upper()] = m.group(2).strip().strip("*").strip()
    levee = champs.get("MAIN", "").lower().startswith("oui")
    type_ = champs.get("TYPE", "aucun").lower().split()[0] if champs.get("TYPE") else "aucun"
    type_ = (
        type_.strip(".,;")
        if type_.strip(".,;") in ("contredit", "neuf", "repond_ludo", "aucun")
        else "aucun"
    )
    cible: str | None = champs.get("CIBLE", "").lower().strip(" .«»\"'")
    cible = cible if cible in ids else None
    raison = nettoyer(champs.get("RAISON", ""), 200) if levee else ""
    if not levee:
        return Main(False)
    return Main(True, type_, cible, raison)


def analyser_parole(texte: str, ids: set[str]) -> tuple[str, str | None]:
    """Retire la première adresse « A: <id> » et rend (réplique, id visé ou None)."""
    lignes = str(texte or "").strip().splitlines()
    for i, ligne in enumerate(lignes[:3]):
        m = re.match(
            r"^\s*\**\s*[AÀ]\s*\**\s*[:：]\**\s*([\w-]+)", ligne, flags=re.IGNORECASE
        )
        if not m:
            continue
        cible = m.group(1).lower()
        # L’adresse peut être suivie de la réponse sur la même ligne.
        suite = ligne[m.end() :].lstrip("* \t.,:：")
        # « A : 11 400 € » et « A : aucun frais fixe » comparent des options.
        if cible not in ids and (cible != "aucun" or suite):
            continue
        lignes[i : i + 1] = [suite] if suite else []
        return "\n".join(lignes).strip(), (cible if cible in ids else None)
    return "\n".join(lignes).strip(), None


def analyser_choix(texte: str, ids: set[str]) -> tuple[list[str], str]:
    """Réponse de Thérèse : PAROLE: id, id / ANNONCE: texte."""
    parole: list[str] = []
    annonce = ""
    lignes = str(texte or "").splitlines()
    for i, ligne in enumerate(lignes):
        m = re.match(
            r"^\s*\**\s*(PAROLE|ANNONCE)\s*\**\s*[:：]\s*(.*)$", ligne, flags=re.IGNORECASE
        )
        if not m:
            continue
        if m.group(1).upper() == "PAROLE" and not parole:
            parole = [x for x in re.findall(r"[a-zà-ÿ]+", m.group(2).lower()) if x in ids]
        elif m.group(1).upper() == "ANNONCE" and not annonce:
            annonce = " ".join(
                [m.group(2)]
                + [x for x in lignes[i + 1 :] if not re.match(r"^\s*PAROLE\s*:", x, re.I)]
            ).strip()
    return parole, annonce


def choisir_orateurs(
    proposition: list[str],
    mains: dict[str, Main],
    adresses: list[str],
    dernier: str | None,
    maximum: int,
    actifs: set[str],
    ordre_table: list[str] | tuple[str, ...] = (),
) -> list[str]:
    """Donner priorité aux destinataires, puis aux mains choisies par Thérèse.

    Compléter par les contradictions et apports nouveaux. Le dernier orateur
    ne reprend jamais la parole en premier au tour suivant.
    """
    eligibles = {a for a in actifs if a in mains and mains[a].levee} | {
        a for a in adresses if a in actifs
    }
    rang = {t: i for i, t in enumerate(TYPES_PRIORITAIRES)}
    ordre: list[str] = []
    for a in [
        *[x for x in adresses if x in actifs],
        *proposition,
        *sorted(
            eligibles,
            key=lambda x: (
                rang.get(mains[x].type, 9) if x in mains else 9,
                ordre_table.index(x) if x in ordre_table else 9,
            ),
        ),
    ]:
        if a in eligibles and a not in ordre:
            ordre.append(a)
    ordre = ordre[:maximum]
    if ordre and ordre[0] == dernier:
        if len(ordre) > 1:
            ordre[0], ordre[1] = ordre[1], ordre[0]
        else:
            ordre = []
    return ordre
