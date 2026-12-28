"""Demandes simples exécutées sur le poste, sans appel au modèle."""

import re

from app.services.demandes_programmees import note_du_rappel

_RAPPEL_HORAIRE = re.compile(
    r"^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)"
    r"(?:\s+(?:demain|aujourd[’']hui|ce soir|le \d{1,2} [a-zéû]+(?: \d{4})?))?"
    r"\s+[àa]\s+(?P<heure>(?:[01]?\d|2[0-3])(?:\s*h(?:\s*[0-5]\d)?|:[0-5]\d))\b"
    r"(?:[ .?!,;].*)?$",
    re.IGNORECASE,
)

REPONSE_RAPPEL = (
    "Ce rappel s’affichera dans THÉRÈSE à l’heure dite, ou à la prochaine ouverture si elle est fermée. "
    "Le texte et l’heure se vérifient ci-dessous."
)


#: « … de sortir la Clio, et réponds à M. Untel que c'est bon » : un ordre donné à THÉRÈSE, pas la suite du rappel.
#: « Rappelle-moi de préparer le devis et d'appeler Yvan » ne donne aucun ordre : ses verbes sont à l'infinitif.
_AUTRE_ORDRE = re.compile(
    r"(?:[,;.!?]\s*(?:(?:et|puis|ensuite|aussi|après|au passage)\s+)*|\s(?:et|puis|ensuite)\s+(?:(?:puis|ensuite|aussi|au passage)\s+)*)"
    r"(?:réponds?|repond|écri[st]|ecris|envoi(?:e|es)|dis|préviens|previens|prépare|prepare|crée|cree|fais|ajoute|note|relance|transfère|transfere|"
    r"cherche|résume|resume|bloque|déplace|deplace|annule|supprime|mets|rappelle)[- ]"
    r"(?!de frais\b)",
    re.IGNORECASE,
)
#: « … d'appeler Karim et jeudi à 9 h d'appeler Paul » : une seconde heure, un second rappel que le premier avalait.
_AUTRE_HEURE = re.compile(r"(?<!\w)[àa]\s+\d{1,2}\s*(?:h|:)", re.IGNORECASE)
_HEURE_DU_RDV = re.compile(r"\bque\s+j['’]ai\s+(?:un\s+)?(?:rendez[- ]vous|rdv)\s+[àa]\s+\d{1,2}\s*(?:h|:)", re.IGNORECASE)


def demande_de_rappel_horaire(message: str) -> bool:
    """La phrase entière est un rappel. Avec un second ordre, elle part au modèle, qui a l'outil du rappel et ceux du reste."""
    if _RAPPEL_HORAIRE.fullmatch(message.strip()) is None or (note := note_du_rappel(message)) is None:
        return False
    # « À 9 h que j'ai rendez-vous à 10 h » ne demande qu'un rappel, celui de 9 h.
    if _AUTRE_HEURE.search(_HEURE_DU_RDV.sub("", note, count=1)):
        return False
    # « Rappelle-moi à 9 h : appelle Yvan, envoie le devis » : la note elle-même est à l'impératif.
    return re.match(r"\s*,?\s*(?:de\s|d[’']|que\s)", note) is None or _AUTRE_ORDRE.search(note) is None


_BRIEFING_RECURRENCE = re.compile(
    r"^(?:(?:peux[- ]tu|tu peux)\s+)?(?:programm\w*|planifi\w*|automatis\w*)"
    r"\s+(?:ce|mon|un|le)\s+briefing\s+"
    r"(?:tous les (?:matins|soirs|jours)|chaque (?:matin|soir|jour|semaine)|"
    r"quotidiennement|hebdomadairement)\b"
    # « Sauf le week-end », « du lundi au vendredi » : lu par le point ou par le modèle, jamais avalé.
    r"(?:\s+(?:[àa]|vers)\s+(?:[01]?\d|2[0-3])(?:\s*(?:heures?|h)(?:\s*[0-5]\d)?|:[0-5]\d))?"
    r"(?:\s*,?\s*(?:stp|svp|s['’]il\s+te\s+pla[iî]t|merci))?\s*[.!?]?$",
    re.IGNORECASE,
)

def demande_de_briefing_recurrent(message: str) -> bool:
    return _BRIEFING_RECURRENCE.fullmatch(message.strip()) is not None


_SAUVEGARDE_CONSIGNES_PROJET = re.compile(
    r"(?:Souhaites-tu les enregistrer[ \t]*\?[ \t]*:?[ \t]*)?"
    r"(?:oui,[ \t]*)?(?:"
    r"enregistre-les dans la mémoire du projet"
    r"|enregistre (?:ces|les) consignes dans (?:la mémoire du projet|(?:ce|le) projet"
    r'(?: existant)?(?: [«“"][^«»“”"\r\n]+[»”"])?)'
    r")"
    r"[.!]?(?:[ \t]+ne crée pas de nouveau projet[.!]?)?"
    r"(?:\nQuel projet[ \t]*\?[ \t]*:?[ \t]*Rattacher à «[^«»\r\n]+»[.!]?)?",
    re.IGNORECASE,
)

REPONSE_CONSIGNES_PROJET = (
    "Je ne peux pas enregistrer de consignes dans la fiche d’un projet. "
    "Les consignes restent dans cette conversation."
)


def demande_de_sauvegarde_des_consignes(message: str) -> bool:
    return _SAUVEGARDE_CONSIGNES_PROJET.fullmatch(message.strip()) is not None


# Les trois questions doivent tenir dans le message entier. Avec un autre objet,
# un fichier ou un second ordre, la conversation garde tous ses outils.
_SAUVEGARDE = re.compile(
    r"(?:(?:comment (?:je |puis-je )?|peux-tu |tu peux )?(?:fais|faire|créer|crée|lancer|lance) "
    r"(?:une|la) sauvegarde(?: complète| de tout| de (?:mes données|thérèse))?"
    r"|comment (?:je )?sauvegarder (?:mes données|thérèse|tout))", re.IGNORECASE,
)
_RETRAIT_ACCORD = re.compile(
    r"(?:où|comment) (?:je |puis-je )?(?:retirer?|révoquer?|annuler?) (?:l'|mon )(?:accord|consentement)"
    r"(?: donné| que j'ai donné)? à (?P<fournisseur>[\w-]+(?: ai)?)", re.IGNORECASE,
)
_BILAN = re.compile(
    r"(?:qu'est-ce que tu as fait|qu'as-tu fait|tu as fait quoi|(?:où|comment) "
    r"(?:je vois|voir|retrouver|je retrouve) ce que tu as fait)"
    r"(?: pour moi)?(?: aujourd'hui| hier| cette semaine| ce mois-ci)", re.IGNORECASE,
)


def chemin_du_reglage(message: str) -> str | None:
    """Répondre sur le poste, sans ouvrir de réglage, consulter de données ou lancer d’action."""
    question = " ".join(message.replace("’", "'").split()).rstrip(" .?!")
    if _SAUVEGARDE.fullmatch(question):
        return (
            "Ouvre **Paramètres**, puis **Sécurité et confidentialité**. Dans **Export et sauvegardes**, "
            "saisis une phrase secrète dans **Passphrase de chiffrement** et clique sur **Créer une sauvegarde**. "
            "Garde cette phrase pour restaurer tes données, ne l’écris pas ici. "
            "La copie se fait sur ton appareil, sans choix d’emplacement. Je ne l’ai pas lancée."
        )
    if accord := _RETRAIT_ACCORD.fullmatch(question):
        return (
            "Ouvre **Paramètres**, puis **Sécurité et confidentialité**. Sous **Consentements cloud**, "
            f"repère la ligne de {accord['fournisseur']} pour l’usage concerné et clique sur **Révoquer**. "
            "Chaque usage a son propre accord. Je n’ai changé aucun réglage."
        )
    if _BILAN.fullmatch(question):
        return (
            "Ce fil ne suffit pas pour dresser le bilan. Ouvre **Travaux** en bas à gauche pour les traitements récents. "
            "Pour les actions et leur résultat, ouvre **Mémoire**, puis **Journal des actions confirmées et envois**. "
            "Regarde les dates pour retrouver la période qui t’intéresse."
        )
    return None
