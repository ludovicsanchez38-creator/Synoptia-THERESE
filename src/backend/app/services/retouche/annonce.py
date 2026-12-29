"""Un montant annoncé dans la réponse et absent du classeur retouché se voit avant l'accord (0.93).

« La TVA du repas devient 6,42 € », et dans le fichier `=ROUND(E6*20%/120,2)`, soit 0,06 €. La formule est
juste pour Excel, fausse pour la personne, et rien ne le disait. Ici, le moteur compare ce que la réponse
annonce à ce que le classeur calcule vraiment."""

import re
from collections.abc import Iterable

from app.services.retouche.commun import Bilan

_MONTANT_RE = re.compile(
    r"(?<![\w.,/:-])(?P<n>\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\d.,/:]*\d)(?:\*\*)?"
    r"(?P<unite>[ \u00a0\u202f]*(?:€|euros?\b|EUR\b))?", re.IGNORECASE)


def montants(texte: str) -> dict[str, float]:
    """« 6,42 € », « 1 240 € », « 38,50 » : ce qui se lit comme un montant, tel qu'il est écrit. Ni date, ni taux, ni quantité."""
    trouves: dict[str, float] = {}
    for trouve in _MONTANT_RE.finditer(texte):
        ecrit = re.sub(r"[\u00a0\u202f]", " ", trouve["n"])
        suite = texte[trouve.end():trouve.end() + 3].lstrip(" \u00a0\u202f*")
        if suite.startswith("%") or not (trouve["unite"] or re.search(r"[.,]\d{2}$", ecrit)):
            continue
        trouves.setdefault(f"{ecrit} €" if trouve["unite"] else ecrit, float(ecrit.replace(" ", "").replace(",", ".")))
    return trouves


def _present(montant: float, ecrit: str, valeurs: Iterable[float]) -> bool:
    marge = 0.0051 if re.search(r"[.,]\d", ecrit) else 0.51
    return any(abs(abs(v) - montant) < marge for v in valeurs)


def montants_absents(annonce: str, message: str, bilan: Bilan) -> list[str]:
    """Les montants que la réponse annonce, que la personne n'a pas donnés, et que le classeur ne contient pas."""
    if not bilan.valeurs or not bilan.change():
        return []
    connus = [*bilan.valeurs, *bilan.valeurs_avant, *montants(message).values()]
    # « Soit 120 € de plus » se lit sur la différence entre avant et après, pas dans une case.
    for avant, apres in bilan.modifies:
        connus += [abs(a - b) for a in montants(avant).values() for b in montants(apres).values()]
    return [ecrit for ecrit, montant in montants(annonce).items() if not _present(montant, ecrit, connus)]


def avis_des_montants(absents: list[str], bilan: Bilan) -> str:
    """Ce que la personne lit sur la carte, avant de confirmer."""
    if bilan.erreurs_de_calcul:
        return "À vérifier avant d'accepter : " + " ; ".join(bilan.erreurs_de_calcul[:3]) + "."
    if not absents:
        return ""
    dits = " et ".join([", ".join(absents[:3][:-1]), absents[:3][-1]]) if len(absents) > 1 else absents[0]
    calcules = " ; ".join(f"{nom}, {resultat}" for nom, _, resultat in bilan.calcules[:3])
    return (f"À vérifier avant d'accepter : la réponse annonce {dits}, que le fichier ne contient pas."
            + (f" Il calcule : {calcules}." if calcules else " C'est le fichier qui fait foi."))


def _formules_a_ecrire(bilan: Bilan) -> str:
    """Un nombre posé sur une formule du fichier ne la remplace pas : elle se corrige en formule."""
    return " ".join(
        f"Dans le fichier, {nom} se calcule par {formule} : le nombre {ecrit} ne remplace pas une formule. Écris à sa place la formule corrigée."
        for nom, ecrit, formule in bilan.formules_gardees[:3])


def a_revoir(absents: list[str], bilan: Bilan, nom: str) -> str:
    """Rendu une fois au modèle, sans carte : sa formule contredit sa réponse, ou ce qu'il a écrit ne change rien."""
    if bilan.erreurs_de_calcul:
        return (f"{MARQUE_A_REVOIR} : dans la copie de « {nom} », {' ; '.join(bilan.erreurs_de_calcul[:3])}. "
                "Vérifie les montants et rappelle generate_document avec tout le contenu. Ne change pas un montant imposé par l'utilisateur.")
    if bilan.change() and not (absents and (bilan.calcules or bilan.formules_gardees)):
        return ""
    if not bilan.change():
        motif = _formules_a_ecrire(bilan) or f"ce contenu est identique à « {nom} », la modification demandée n'y est pas."
    else:
        formules = " ; ".join(f"{ligne} : {formule} donne {resultat}" for ligne, formule, resultat in bilan.calcules[:4])
        motif = " ".join(x for x in (
            f"ta réponse annonce {', '.join(absents[:3])}, mais le classeur calcule autre chose.", f"{formules}." if formules else "", _formules_a_ecrire(bilan),
            "Vérifie le calcul (une TVA comprise dans un TTC à 20 % vaut TTC*20/120), corrige la formule ou le chiffre annoncé.") if x)
    return (f"{MARQUE_A_REVOIR} : {motif} Aucune carte n'est posée. Rappelle generate_document avec tout le contenu et le changement écrit à sa place. "
            "Dis le bon chiffre en une phrase, sans parler de cette vérification.")


MARQUE_A_REVOIR = "DOCUMENT À REVOIR"
