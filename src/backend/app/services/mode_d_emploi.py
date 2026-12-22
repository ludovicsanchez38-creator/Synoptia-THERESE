"""« Comment je branche mon agenda Google ? », « où je change mon adresse ? » (0.93).

Le modèle ne connaît pas les écrans de THÉRÈSE : il proposait une recherche sur le web, ou
devinait des menus qui n'existent pas. Quand la question porte sur l'application, il reçoit
les emplacements exacts, relevés à l'écran. Un libellé qui change ici change aussi là-bas :
`tests/test_093_mode_d_emploi.py` relit les libellés dans les sources de l'interface.
"""

import re

_QUESTION_RE = re.compile(
    r"\b(?:o[uù] (?:est[- ]ce|se|je|on|puis|peut|sont|est|dois|trouve|faut)|comment (?:je|on|faire|puis|est[- ]ce|se|brancher|connecter|changer|"
    r"ajouter|modifier|r[ée]gler|activer|d[ée]sactiver|supprimer|installer|mettre|configurer|cr[ée]er|sauvegarder|exporter|passer|voir|retrouver|annuler|arr[êe]ter|importer|utiliser|dicter)|"
    r"(?:dans )?quel(?:le)? (?:menu|[ée]cran|rubrique|r[ée]glage|bouton)|je (?:ne )?(?:trouve|vois) (?:pas|plus)|"
    r"(?:peux|peut|est[- ]ce que (?:tu peux|je peux|on peut)) .{0,40}\b(?:brancher|connecter|r[ée]glages?|param[èe]tres?))\b", re.IGNORECASE)
_SUJET_RE = re.compile(
    r"\b(?:th[ée]r[èe]se|r[ée]glages?|param[èe]tres?|appli(?:cation)?|logo|adresse|siret|tva|mentions?|agenda|calendrier|google|gmail|outlook|"
    r"icloud|orange|bo[iî]te|mails?|messagerie|e-?mails?|odoo|connecteurs?|cl[ée]|mod[èe]le|mistral|claude|chatgpt|ollama|service d.ia|d[ée]pense|"
    r"plafond|limite|rappels?|point du (?:matin|jour|soir)|t[âa]ches?|projets?|devis|factures?|m[ée]moire|fiches?|contacts?|clients?|consignes?|"
    r"tutoie\w*|vouvoie\w*|th[èe]me|sombre|clair|police|taille|raccourcis?|dict[ée]e|micro|voix|images?|recherche web|sauvegarde\w*|exporte\w*|"
    r"donn[ée]es|confidentialit[ée]|mises? [àa] jour|version|bug|discord|relances?|documents?)\b", re.IGNORECASE)

#: (ce que la personne cherche, l'emplacement). Les libellés entre « » sont ceux de l'écran.
EMPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("Nom, entreprise, adresse, SIRET, forme juridique, régime de TVA (imprimés sur les devis et factures)",
     "« Paramètres », rubrique « Profil ». Les devis et factures ne portent pas de logo : THÉRÈSE ne sait pas encore en mettre"),
    ("Consignes permanentes (tutoiement, ton, façon de répondre)", "« Paramètres », « Profil », bouton « Consignes de Thérèse »"),
    ("Messagerie : la brancher", "bouton « Mail » en haut à droite, ou « Paramètres », « Connecteurs », « Comptes email »"),
    ("Agenda Google, Outlook, iCloud ou autre : le brancher",
     "« Agenda » en haut à droite, puis « Brancher un agenda ». La page propose « Connecter Google Agenda », « Connecter Outlook » et « Calendrier CalDAV » (iCloud, Nextcloud)"),
    ("Odoo et les autres logiciels", "« Paramètres », « Connecteurs », « Catalogue des connecteurs »"),
    ("Service d'IA, clé, modèle, plafonds de dépense", "« Paramètres », rubrique « Service d’IA »"),
    ("Recherche web, dictée, génération d'images", "« Paramètres », rubrique « Services »"),
    ("Thème clair ou sombre, taille du texte, modules affichés", "« Paramètres », « Accessibilité et affichage »"),
    ("Sauvegarde, export, effacement des données", "« Paramètres », « Sécurité et confidentialité »"),
    ("Version, mise à jour, signaler un bug", "« Paramètres », « À propos et mise à jour »"),
    ("Point du matin et rappels : les régler ou les annuler", "« Accueil », carte « Ta journée », bouton « Régler »"),
    ("Mails sans réponse et relances suivies", "« Mail », bouton « En attente »"),
    ("Projets, Tâches, Devis et factures, Documents, Mémoire, Compétences", "barre de gauche, « Rubriques »"),
    ("Clients et prospects", "bouton « Clients » en haut à droite"),
)


def question_sur_l_application(message: str) -> bool:
    return bool(_QUESTION_RE.search(message or "") and _SUJET_RE.search(message))


def note_du_mode_d_emploi(messages: list[str]) -> str:
    """Les emplacements, seulement quand la dernière question (en tête de liste) porte sur l'application."""
    if not messages or not question_sur_l_application(messages[0]):
        return ""
    lignes = "\n".join(f"- {quoi} : {ou}." for quoi, ou in EMPLACEMENTS)
    return ("\n\n## Où se trouve quoi dans THÉRÈSE\nSi la question porte sur l'application que l'utilisateur a devant lui, réponds avec ces "
            "emplacements exacts, sans recherche sur le web et sans inventer un menu. Ce qui n'y figure pas : dis que tu n'en es pas sûre et "
            f"propose « Rechercher » (la loupe en haut à droite, ou Ctrl+K), qui ouvre n'importe quel écran.\n{lignes}\n")
