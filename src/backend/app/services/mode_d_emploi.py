"""« Comment je branche mon agenda Google ? », « où je change mon adresse ? » (0.93).

Le modèle ne connaît pas les écrans de THÉRÈSE : il proposait une recherche sur le web, ou
devinait des menus qui n'existent pas. Quand la question porte sur l'application, il reçoit
les emplacements exacts, relevés à l'écran. Un libellé qui change ici change aussi là-bas :
`tests/test_093_mode_d_emploi.py` relit les libellés dans les sources de l'interface.
"""

import re
from typing import Any

_QUESTION_RE = re.compile(
    r"\b(?:(?:comment|o[uù]) changer|o[uù] (?:est[- ]ce|se|je|on|puis|peut|sont|est|dois|trouve|faut)|"
    r"comment (?:je|on|faire|puis|est[- ]ce|se|brancher|connecter|"
    r"rouvrir(?=.{0,30}\bt[âa]ches?\b)|d[ée](?:placer|caler)(?=.{0,30}\brendez[- ]vous\b)|choisir(?=.{0,30}\bnum[ée]ro de facture\b)|"
    r"ajouter|modifier|r[ée]gler|activer|d[ée]sactiver|supprimer|installer|mettre|configurer|cr[ée]er|programmer|enregistrer|sauvegarder|exporter|passer|voir|retrouver|annuler|arr[êe]ter|importer|utiliser|dicter)|"
    r"(?:dans )?quel(?:le)? (?:menu|[ée]cran|rubrique|r[ée]glage|bouton)|je (?:ne )?(?:trouve|vois) (?:pas|plus)|"
    r"(?:peux|peut|est[- ]ce que (?:tu peux|je peux|on peut)) .{0,40}\b(?:brancher|connecter|r[ée]glages?|param[èe]tres?))\b", re.IGNORECASE)
_SUJET_RE = re.compile(
    r"\b(?:th[ée]r[èe]se|r[ée]glages?|param[èe]tres?|appli(?:cation)?|logo|iban|adresse|siret|tva|mentions?|agenda|calendrier|google|gmail|outlook|"
    r"s[ée]rie de rendez[- ]vous|rendez[- ]vous (?:qui se r[ée]p[èe]te(?:nt)?|r[ée]currents?|p[ée]riodiques?)|"
    r"icloud|orange|bo[iî]te|mails?|messagerie|e-?mails?|odoo|connecteurs?|cl[ée]|mod[èe]le|mistral|claude|chatgpt|ollama|service d.ia|d[ée]pense|"
    r"plafond|limite|rappels?|point du (?:matin|jour|soir|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)|"
    r"(?:(?:deuxi[èe]me|autre|second) point|(?:plusieurs|deux) points)(?=[ ?.!]*$)|t[âa]ches?|projets?|devis|factures?|paiements?|m[ée]moire|fiches?|contacts?|clients?|consignes?|"
    r"tutoie\w*|vouvoie\w*|th[èe]me|sombre|clair|police|taille|raccourcis?|dict[ée]e|micro|voix|images?|recherche web|sauvegarde\w*|exporte\w*|"
    r"donn[ée]es|confidentialit[ée]|mises? [àa] jour|version|bug|discord|relances?|documents?)\b", re.IGNORECASE)

#: (ce que la personne cherche, l'emplacement). Les libellés entre « » sont ceux de l'écran.
EMPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("Nom, entreprise, adresse, SIRET, forme juridique, régime de TVA (imprimés sur les devis et factures)",
     "« Paramètres », rubrique « Profil »"),
    ("IBAN des prochaines factures",
     "« Paramètres », « Profil », « IBAN pour les virements (facultatif) », puis « Enregistrer ». Pour le retirer, vider le champ et enregistrer. Aucun changement sur les factures déjà émises. Aucun IBAN sur les devis ni sur les avoirs"),
    ("Logo des devis, factures et nouveaux fichiers Word, Excel et PowerPoint",
     "« Paramètres », « Profil », « Choisir un logo » (PNG ou JPEG), puis « Enregistrer ». Pour le remplacer ou l’enlever, « Changer le logo » ou « Retirer le logo », puis « Enregistrer »"),
    ("Consignes permanentes (tutoiement, ton, façon de répondre)", "« Paramètres », « Profil », bouton « Consignes de Thérèse »"),
    ("Messagerie : la brancher", "bouton « Mail » en haut à droite, ou « Paramètres », « Connecteurs », « Comptes email »"),
    ("Agenda Google, Outlook, iCloud ou autre : le brancher",
     "« Agenda » en haut à droite, puis « Brancher un agenda ». La page propose « Connecter Google Agenda », « Connecter Outlook » et « Calendrier CalDAV » (iCloud, Nextcloud)"),
    ("Choisir parmi plusieurs agendas pour les rendez-vous du fil",
     "« Agenda », sélectionner l’agenda et cocher « Par défaut pour les rendez-vous du fil ». Pour un seul rendez-vous, nommer l’autre agenda dans la demande. Vérifier la destination sur la carte"),
    ("Déplacer ou annuler un rendez-vous d’une série",
     "Sur la carte « Quels rendez-vous modifier ? », choisir « Ce jour seulement » ou, si la carte le propose, toute la série, dates passées comprises. Vérifier le choix avant de confirmer. "
     "Annuler une séance de l’agenda local retire ce jour seulement. Pour un agenda connecté, l’annuler là-bas. THÉRÈSE ne crée pas de rendez-vous qui se répète"),
    ("Rouvrir une tâche terminée",
     "Demander de remettre la tâche à faire, puis vérifier la carte avant de confirmer. La tâche garde son échéance"),
    ("Odoo et les autres logiciels", "« Paramètres », « Connecteurs », « Catalogue des connecteurs »"),
    ("Service d'IA, clé, modèle, plafonds de dépense", "« Paramètres », rubrique « Service d’IA »"),
    ("Recherche web, dictée, génération d'images", "« Paramètres », rubrique « Services »"),
    ("Thème clair ou sombre, taille du texte, modules affichés", "« Paramètres », « Accessibilité et affichage »"),
    ("Sauvegarde, export, effacement des données", "« Paramètres », « Sécurité et confidentialité »"),
    ("Version, mise à jour, signaler un bug", "« Paramètres », « À propos et mise à jour »"),
    ("Points réguliers et rappels",
     "« Accueil », carte « Ta journée », « Recevoir le point du matin » ou « Régler » si un point ou un rappel existe. Pour garder les deux horaires, « Ajouter un point ». Sur la ligne voulue, « Changer l’heure ou les jours » ou « Arrêter »"),
    ("Choisir le premier numéro de facture avant la première émission de chaque année",
     "« Rubriques », « Devis et factures », « Premier numéro de facture », puis « Vérifier le numéro ». Relire l’année de la carte avant de cliquer sur « Confirmer ce numéro ». Le choix est définitif pour cette année et ne crée aucune facture"),
    ("Solde après un acompte émis",
     "« Rubriques », « Devis et factures », ouvrir le devis puis « Facturer le solde ». Vérifier le numéro et les déductions par taux. Le montant facturé est déduit. Le reste à encaisser sur l’acompte est indiqué à part"),
    ("Versements sur une facture émise",
     "« Rubriques », « Devis et factures ». Ouvrir la facture, remplir « Montant reçu » et « Payée le ». Avec le filtre « Partiellement payée », ouvrir la facture pour voir « Paiements reçus » et « Reste dû ». Montant noté par erreur ou chèque revenu impayé : « Retirer », à côté du dernier paiement. Un avoir émis est déjà déduit de « Reste dû »"),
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


_DONNEES_RE = re.compile(
    r"\b(?:donn[ée]es|informations?|infos?|fichiers|clients?|conversations?|messages?)\b.{0,60}\b(?:restent?|partent?|vont|sont (?:envoy|stock|h[ée]berg|gard)\w*|"
    r"sort(?:ent)?|chez (?:moi|vous|toi)|en s[ée]curit[ée]|prot[ée]g\w+|quelque part|voir|lire)\b|\bo[uù] (?:vont|sont|partent) (?:mes|les|nos) (?:donn[ée]es|infos?|informations)|"
    r"\bc['’ ]?est (?:bien )?(?:s[ée]curis[ée]|confidentiel|s[uû]r|priv[ée])\b|\brgpd\b", re.IGNORECASE)


def note_des_donnees(messages: list[str], config: Any) -> str:
    """0.93 : « mes données restent chez moi ou pas ? » recevait SQLCipher, Qdrant, puis « je ne connais pas ta
    configuration ». Le service actif est connu : la réponse le nomme d'abord, en mots simples."""
    if not messages or not _DONNEES_RE.search(messages[0]) or config is None:
        return ""
    from app.services.providers.base import nom_fournisseur

    modele = str(getattr(config, "model", "") or "")
    fournisseur = getattr(config, "provider", None)
    local = str(getattr(fournisseur, "value", fournisseur)) == "ollama" and not modele.endswith((":cloud", "-cloud"))
    ou = (f"un modèle installé sur cet ordinateur ({modele}) : le message y est traité"
          if local else f"{nom_fournisseur(fournisseur)} ({modele}), un service en ligne : ce message et ce que tu lis pour y répondre lui sont envoyés")
    return ("\n\n## Où vont les données en ce moment\nSi la question porte sur les données de l'utilisateur, commence par la réponse, en trois phrases simples "
            f"au plus : elles sont rangées sur son ordinateur ; tu réponds en ce moment avec {ou} ; « Contrôle des données », en bas de la barre "
            "de gauche, le montre. Les noms techniques et le détail du chiffrement ne viennent que s'il les demande. N'affirme rien de plus absolu "
            "que ce qui est écrit plus haut.\n")
