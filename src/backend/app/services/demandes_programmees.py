"""Reconnaître sur le poste « un point tous les matins à 8 h », un rappel horaire, un suivi de réponse.

THÉRÈSE règle les points et les rappels sur le poste. Avec une boîte branchée
et le modèle disponible, l'outil programmer cherche le mail à surveiller.
Le choix manuel reste disponible en local. Seul l'accord programme le suivi.

L'écran a son jumeau, `src/frontend/src/lib/demandesProgrammees.ts` : il ne doit
jamais reconnaître plus que le moteur (une demande locale refusée finit en 422).
Les deux lisent la même table d'essais, `tests/donnees/demandes_programmees.json`.
Un ajout dans la phrase (« un point sur les ventes ») la rend au modèle.
"""

import re
from datetime import date, datetime, timedelta
from typing import Any

_JOURS = {"lundi": 1, "mardi": 2, "mercredi": 3, "jeudi": 4, "vendredi": 5, "samedi": 6, "dimanche": 7}
_MOIS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
}
_NOM_DE_JOUR = "|".join(_JOURS)
_HEURE = r"(?:[àa]|vers)\s+(?P<h>[01]?\d|2[0-3])(?:\s*(?:heures?|h)(?:\s*(?P<m>[0-5]\d))?|:(?P<m2>[0-5]\d))"
_FREQUENCE = (
    r"(?P<frequence>tous\s+les\s+(?:matins|soirs|jours(?:\s+(?:ouvr[ée]s|ouvrables|de\s+la\s+semaine))?|"
    rf"(?:{_NOM_DE_JOUR})s)"
    rf"|chaque\s+(?:matin|soir|jour|{_NOM_DE_JOUR})|du\s+lundi\s+au\s+vendredi|quotidiennement)"
)
_POLITESSE = r"(?:\s*,?\s*(?:stp|svp|s['’]il\s+te\s+pla[iî]t|merci))?"
_OBJET = (
    r"(?:un(?:\s+autre)?|le|mon)\s+(?:petit\s+)?(?:point|briefing|brief|r[ée]cap(?:itulatif)?)"
    r"(?:\s+(?:du\s+matin|du\s+soir|du\s+jour|quotidien|de\s+(?:la|ma)\s+journ[ée]e))?"
)
_VERBE = (
    r"(?:(?:pr[ée]pare|fais|donne|envoie|programme|ajoute)(?:[- ]moi)?|(?:peux[- ]tu|tu\s+peux|pourrais[- ]tu)\s+me\s+"
    r"(?:pr[ée]parer|faire|donner|envoyer|programmer)|je\s+(?:veux|voudrais|souhaite|souhaiterais))"
)
_FIN = r"\s*[.!?]*$"
# Un intervalle au moins vient de la fréquence, ou de « quotidien » dans l'objet.
_POINT_APRES = re.compile(
    rf"^{_VERBE}\s+(?P<objet>{_OBJET})(?:\s+{_FREQUENCE})?(?:\s+{_HEURE})?{_POLITESSE}{_FIN}", re.IGNORECASE)
_POINT_AVANT = re.compile(
    rf"^{_FREQUENCE}(?:\s+{_HEURE})?\s*,?\s+{_VERBE}\s+(?P<objet>{_OBJET}){_POLITESSE}{_FIN}", re.IGNORECASE)
_POINT_AVANT_HEURE_APRES = re.compile(
    rf"^{_FREQUENCE}\s*,?\s+{_VERBE}\s+(?P<objet>{_OBJET})\s+{_HEURE}{_POLITESSE}{_FIN}", re.IGNORECASE)

_DATE = (
    rf"(?:(?:d['’]ici|avant|pour|le|au\s+plus\s+tard)\s+)*(?P<date>demain|apr[èe]s[- ]demain|(?:{_NOM_DE_JOUR})(?:\s+prochain)?"
    rf"|dans\s+(?:une|deux|\d{{1,2}})\s+(?:jours?|semaines?)|\d{{1,2}}(?:er)?\s+(?:{'|'.join(_MOIS)})(?:\s+\d{{4}})?)"
)
_QUI = r"(?:(?:M\.|Mme|Mlle|Monsieur|Madame)\s+)?[A-ZÀ-Ý][\w'’-]*(?:\s+[A-ZÀ-Ý][\w'’-]*){0,2}|[^\s@]+@[^\s@]+\.[^\s@]+"
_SUIVI = re.compile(
    r"^(?i:(?:pr[ée]viens|alerte|avertis|dis)[- ]moi|(?:peux[- ]tu|tu\s+peux|pourrais[- ]tu)\s+(?:me\s+pr[ée]venir|m['’]alerter|m['’]avertir))"
    r"\s+(?i:si)\s+(?:"
    rf"(?i:je\s+n['’]ai\s+(?:toujours\s+)?pas\s+(?:eu\s+|re[çc]u\s+)?(?:de\s+)?r[ée]ponse)(?:\s+(?i:de)\s+(?P<qui1>{_QUI}))?"
    r"|(?i:personne\s+(?:ne\s+(?:me\s+)?r[ée]pond|ne\s+m['’]a\s+r[ée]pondu|n['’]a\s+r[ée]pondu))"
    rf"|(?P<qui2>{_QUI})\s+(?i:ne\s+(?:me\s+)?r[ée]pond\s+(?:toujours\s+)?pas|(?:ne\s+m['’]|n['’])a\s+(?:toujours\s+)?pas\s+r[ée]pondu)"
    rf")(?:\s+(?i:{_DATE}))?(?i:{_POLITESSE}){_FIN}"
)
_RAPPEL = re.compile(
    r"^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)"
    r"(?:\s+(?P<jour>demain|aujourd[’']hui|ce soir|le (?P<q>\d{1,2}) (?P<mois>[a-zéû]+)(?: (?P<annee>\d{4}))?))?"
    r"\s+[àa]\s+(?P<h>[01]?\d|2[0-3])(?:\s*h(?:\s*(?P<m>[0-5]\d))?|:(?P<m2>[0-5]\d))\b(?P<reste>[ .?!,;].*)?$",
    re.IGNORECASE | re.DOTALL,
)
#: « Rappelle-moi à 10 h vendredi d'appeler Karim » : le jour dit après l'heure reste le jour.
_JOUR_APRES = re.compile(
    rf"^[\s,]*(?:(?P<meme>aujourd[’']hui|ce\s+(?:soir|matin|midi)|cet\s+apr[èe]s[- ]midi)"
    rf"|(?:le\s+)?(?P<date>demain|apr[èe]s[- ]demain|(?:(?:{_NOM_DE_JOUR})\s+)?\d{{1,2}}(?:er)?\s+(?:{'|'.join(_MOIS)})(?:\s+\d{{4}})?"
    rf"|(?:{_NOM_DE_JOUR})(?:\s+prochain)?|dans\s+(?:une|deux|\d{{1,2}})\s+(?:jours?|semaines?))"
    rf"(?:\s+(?P<moment>matin|midi|soir|apr[èe]s[- ]midi))?)(?![\w-])",
    re.IGNORECASE,
)
#: « À 8 h du matin », « à 3 h de l'après-midi ».
_MOMENT_APRES = re.compile(r"^\s*(?:du\s+(?:matin|soir)|de\s+l['’]\s*apr[èe]s[- ]midi)(?![\w-])", re.IGNORECASE)
#: Ce qui introduit la note. Tout autre mot après l'heure (« en huit », « tous les jours », « le premier lundi de mars ») dit
#: encore quand : le poste ne le devine pas, le modèle lit la phrase.
_DEBUT_DE_NOTE = re.compile(r"^\s*(?:$|[.?!;:]|,?\s*(?:(?:de|que|pour)\s|(?:d|qu)['’]))", re.IGNORECASE)


#: Ces demandes tiennent en une phrase. Au-delà, le modèle lit le message.
LONGUEUR_MAXIMALE = 300
REPONSE_POINT = (
    "Voici ce que contiendra ce point : rendez-vous, tâches, relances, factures en retard et, si une boîte est branchée, "
    "mails sans réponse. Il s’écrit sur l’ordinateur, sans service d’IA. L’heure et les jours se règlent ci-dessous."
)
REPONSE_SUIVI = (
    "D’accord pour surveiller cette réponse. Il reste à choisir le mail concerné : à la date choisie, "
    "THÉRÈSE regardera la boîte et préviendra si rien n’est arrivé, avec une relance à relire."
)


def _propre(message: str) -> str:
    return " ".join(message.replace("\u00a0", " ").replace("\u202f", " ").split())


def _heure(trouve: re.Match[str], defaut: str) -> str:
    if trouve["h"] is None:
        return defaut
    return f"{int(trouve['h']):02d}:{trouve['m'] or trouve['m2'] or '00'}"


def _jours(frequence: str) -> str:
    mots = frequence.lower()
    for nom, numero in _JOURS.items():
        if re.search(rf"\b{nom}s?$", mots) and "au" not in mots.split():
            return str(numero)
    if "lundi au vendredi" in mots or "ouvr" in mots or "semaine" in mots:
        return "12345"
    return "1234567"


def _date(texte: str | None, aujourdhui: date) -> str | None:
    if not texte:
        return None
    mots = texte.lower().replace("-", " ").split()
    if mots[0] == "demain":
        return (aujourdhui + timedelta(days=1)).isoformat()
    if mots[0] in ("après", "apres"):
        return (aujourdhui + timedelta(days=2)).isoformat()
    if mots[0] in _JOURS and len(mots) > 2:
        lue = _date(" ".join(mots[1:]), aujourdhui)
        return lue if lue and date.fromisoformat(lue).isoweekday() == _JOURS[mots[0]] else None
    if mots[0] in _JOURS:
        # Toujours à venir : « vendredi » dit un vendredi parle du suivant.
        ecart = (_JOURS[mots[0]] - aujourdhui.isoweekday() - 1) % 7 + 1
        return (aujourdhui + timedelta(days=ecart)).isoformat()
    if mots[0] == "dans":
        nombre = {"une": 1, "deux": 2}.get(mots[1]) or int(mots[1])
        return (aujourdhui + timedelta(days=nombre * (7 if mots[2].startswith("semaine") else 1))).isoformat()
    return _jour_du_mois(int(re.sub(r"\D", "", mots[0])), mots[1], int(mots[2]) if len(mots) > 2 else None, aujourdhui)


def _jour_du_mois(quantieme: int, mois: str, annee: int | None, aujourdhui: date) -> str | None:
    numero = _MOIS.get(mois.lower())
    if numero is None:
        return None
    # « Le 29 février », dit en septembre 2027 : celui de 2028, 2027 n'en a pas.
    for an in (annee,) if annee else (aujourdhui.year, aujourdhui.year + 1):
        try:
            jour = date(an, numero, quantieme)
        except ValueError:
            continue
        if annee or jour >= aujourdhui:
            return jour.isoformat()
    return None


def lire_un_point(message: str) -> dict[str, Any] | None:
    texte = _propre(message)
    trouve = _POINT_APRES.match(texte) or _POINT_AVANT.match(texte) or _POINT_AVANT_HEURE_APRES.match(texte)
    if trouve is None:
        return None
    frequence = trouve["frequence"] or ("quotidiennement" if "quotidien" in trouve["objet"].lower() else None)
    if frequence is None:
        return None
    soir = "soir" in frequence.lower() or "du soir" in trouve["objet"].lower()
    return {"type": "point", "heure": _heure(trouve, "18:00" if soir else "08:00"), "jours": _jours(frequence)}


def lire_un_suivi(message: str, aujourdhui: date) -> dict[str, Any] | None:
    trouve = _SUIVI.match(_propre(message))
    if trouve is None:
        return None
    echeance = _date(trouve["date"], aujourdhui)
    if echeance is not None and echeance <= aujourdhui.isoformat():
        echeance = None
    return {"type": "suivi", "destinataire": trouve["qui1"] or trouve["qui2"], "echeance": echeance}


def _decouper_un_rappel(message: str) -> tuple[re.Match[str], str, str | None, str] | None:
    """(la phrase lue, les mots du jour même ou du moment, la date dite, la note), ou None si un mot reste sans explication."""
    trouve = _RAPPEL.match(_propre(message))
    if trouve is None:
        return None
    mots, jour, note = (trouve["jour"] or "").lower(), None, trouve["reste"] or ""
    # Dans les deux ordres : « à 8 h du matin demain », « à 8 h demain matin ».
    for _ in range(2):
        if moment := _MOMENT_APRES.match(note):
            mots, note = f"{mots} {moment.group().lower()}", note[moment.end():]
        if not trouve["jour"] and jour is None and (apres := _JOUR_APRES.match(note)):
            jour, note = apres["date"], note[apres.end():]
            mots = f"{mots} {(apres['meme'] or apres['moment'] or '').lower()}"
    return (trouve, mots.strip(), jour, note) if _DEBUT_DE_NOTE.match(note) else None


def note_du_rappel(message: str) -> str | None:
    """Ce qu'il faut rappeler, tel que dit. None quand la phrase dit le moment autrement que le poste ne le lit."""
    lu = _decouper_un_rappel(message)
    return None if lu is None else lu[3]


def lire_un_rappel(message: str, maintenant: datetime) -> dict[str, Any] | None:
    """La carte d'un rappel horaire ; `demande_de_rappel_horaire` a déjà reconnu la phrase."""
    lu = _decouper_un_rappel(message)
    if lu is None:
        return None
    trouve, mots, date_dite, reste = lu
    heure = _heure(trouve, "")
    # « Ce soir à 8 h », c'est 20 h ; « à 3 h de l'après-midi », 15 h.
    if re.search(r"soir|apr[èe]s[- ]midi", mots) and heure < "12:00":
        heure = f"{int(heure[:2]) + 12:02d}{heure[2:]}"
    jour: str | None = maintenant.date().isoformat()
    if date_dite:
        jour = _date(date_dite, maintenant.date())
    elif mots.startswith("demain"):
        jour = (maintenant.date() + timedelta(days=1)).isoformat()
    elif mots.startswith("le "):
        jour = _jour_du_mois(int(trouve["q"]), trouve["mois"], int(trouve["annee"]) if trouve["annee"] else None,
                             maintenant.date())
    elif heure <= maintenant.strftime("%H:%M"):
        # « à 10 h » dit à 22 h : demain matin. « Ce soir à 8 h » dit à 21 h : la carte demande le jour.
        jour = None if re.search(r"aujourd|\bce(?:t)?\b", mots) else (maintenant.date() + timedelta(days=1)).isoformat()
    reste = re.sub(r"^[\s,;:.]+|[\s.?!]+$", "", reste)
    reste = re.sub(r"^(?:de\s+|d['’]\s*|que\s+)", "", reste, flags=re.IGNORECASE)
    return {"type": "rappel", "heure": heure, "le": jour, "texte": reste[:1].upper() + reste[1:500]}


def carte_du_briefing(message: str) -> dict[str, Any]:
    """« Programme ce briefing tous les matins » : la carte du point, avec ce que la phrase en dit."""
    texte = _propre(message).lower()
    trouve = re.search(_HEURE, texte, re.IGNORECASE)
    soir = "soir" in texte
    hebdomadaire = "hebdomadaire" in texte or "chaque semaine" in texte
    return {
        "type": "point", "heure": _heure(trouve, "") if trouve else "18:00" if soir else "08:00",
        "jours": "1" if hebdomadaire else "1234567",
    }


def carte_locale(message: str, maintenant: datetime, *, suivi_local: bool = False) -> tuple[str, dict[str, Any]] | None:
    """La réponse et la carte d'une demande reconnue sur le poste, ou None."""
    if len(message) > LONGUEUR_MAXIMALE:
        return None
    point = lire_un_point(message)
    if point is not None:
        return REPONSE_POINT, point
    if not suivi_local:
        return None
    suivi = lire_un_suivi(message, maintenant.date())
    return (REPONSE_SUIVI, suivi) if suivi is not None else None
