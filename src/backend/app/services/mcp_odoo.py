"""Lot odoo3 : ce que THÉRÈSE sait du serveur `mcp-server-odoo`.

Trois choses, lues dans le README de la 0.9.0 et vérifiées sur un Odoo 18
d'essai (07/12/2026) :

- reconnaître ce serveur, qu'il vienne du préréglage ou d'un ajout manuel ;
- traduire ses refus connus en phrases pour un dirigeant (la trace reste
  dans `error`, affichée repliée sous « Détail technique ») ;
- lire, après le démarrage, l'utilisateur sous lequel THÉRÈSE est
  connectée, par l'outil `get_current_context` (« the connected user, their
  timezone, the active company », aucune donnée métier). Un serveur 0.9.0
  dont l'adresse ne répond pas démarre quand même (« serving anyway ») :
  sans ce contrôle, l'écran disait « Actif · 16 outils ».
"""

from __future__ import annotations

import json
import re
from typing import Any

PAQUET_ODOO = "mcp-server-odoo"
OUTIL_DE_CONTROLE = "get_current_context"

AIDE_ADRESSE = (
    "THÉRÈSE n'arrive pas à joindre ton Odoo à cette adresse. Vérifie l'adresse "
    "(elle commence par http:// ou https://) et que ton Odoo est bien en ligne."
)
AIDE_IDENTIFIANTS = (
    "Ton Odoo a refusé la connexion : la clé API, l'identifiant de connexion ou "
    "le nom de la base n'est pas accepté. Vérifie-les avec ton administrateur Odoo."
)
AIDE_IDENTIFIANTS_MODULE = (
    "Ton Odoo a refusé la connexion : la clé API ou le nom de la base n'est pas "
    "accepté, ou l'utilisateur de la clé n'est pas dans le groupe « MCP User » "
    "(sur Odoo 20, la clé doit aussi avoir la portée « rpc »). Vérifie-les avec "
    "ton administrateur Odoo."
)
# Mode standard : un Odoo sans module répond 404 à `/mcp/xmlrpc/common`, et
# une mauvaise clé ou une mauvaise base sur ce même Odoo donnent le même 404
# (essai du 07/12/2026). On dit les deux causes, sans trancher.
AIDE_MODULE_ABSENT = (
    "Ton Odoo ne répond pas comme un Odoo équipé du module « MCP Server ». "
    "Deux causes possibles, que THÉRÈSE ne peut pas départager : le module n'est "
    "pas installé dans ton Odoo, ou l'adresse, la base ou la clé ne sont pas les "
    "bonnes. Si ton Odoo n'a pas ce module, supprime ce connecteur et réinstalle "
    "Odoo en choisissant « Mon Odoo n'a pas ce module » (lecture seule)."
)
AIDE_IDENTIFIANT_MANQUANT = (
    "Sans le module « MCP Server », ton Odoo demande aussi l'identifiant de "
    "connexion de l'utilisateur de la clé. Réinstalle Odoo en le renseignant."
)
AIDE_GENERIQUE = "THÉRÈSE n'a pas pu ouvrir ton Odoo."
AIDE_REDIRECTION = (
    "Odoo renvoie THÉRÈSE vers une autre page. Garde ta clé et demande à ton "
    "administrateur de vérifier l’adresse de connexion à Odoo. "
    "N’ajoute rien à la fin de l’adresse."
)
# 0.90.2 (B1) : c'est le programme du connecteur qui n'a pas pu être
# téléchargé (uv ou npm), pas Odoo qui a refusé.
AIDE_TELECHARGEMENT = (
    "THÉRÈSE n'a pas pu télécharger le connecteur Odoo. Vérifie ta connexion à "
    "Internet ; au bureau, demande à ton informaticien si un proxy bloque les "
    "téléchargements."
)
AIDE_TELECHARGEMENT_GENERIQUE = (
    "THÉRÈSE n'a pas pu télécharger ce connecteur. Vérifie ta connexion à "
    "Internet ; au bureau, demande à ton informaticien si un proxy bloque les "
    "téléchargements."
)

# Signatures de uv (client Rust : « Caused by: », reqwest) et de npm quand le
# dépôt de paquets ne répond pas. Le serveur Odoo, lui, est en Python : il
# n'écrit ni « Caused by: » ni « error sending request for url ». Formes uv
# relevées dans le journal du moteur (campagne Bruno, 08/12/2026) ; formes npm
# lues dans le code d'erreur réseau de npm, non rejouées ici.
_DEPOTS_DE_PAQUETS = ("pypi.org", "files.pythonhosted.org", "registry.npmjs.org")
_SIGNATURES_TELECHARGEMENT = (
    "error sending request for url",
    "caused by: client error (connect)",
    "caused by: dns error",
    "caused by: invalid peer certificate",
    "failed to fetch: `http",
)
_CODES_RESEAU_NPM = (
    "enotfound", "etimedout", "econnrefused", "econnreset", "eai_again",
    "self_signed_cert_in_chain", "unable_to_get_issuer_cert_locally",
)


def est_echec_de_telechargement(trace: str | None) -> bool:
    """Le programme du connecteur (uvx, npx) n'a pas pu être téléchargé."""
    texte = (trace or "").lower()
    if any(signature in texte for signature in _SIGNATURES_TELECHARGEMENT):
        return True
    npm = "npm err" in texte or "npm error" in texte
    return npm and (
        any(code in texte for code in _CODES_RESEAU_NPM)
        or ("network" in texte and any(depot in texte for depot in _DEPOTS_DE_PAQUETS))
    )


def est_serveur_odoo(args: list[str] | None) -> bool:
    """Le serveur lancé est `mcp-server-odoo` (épinglé ou non)."""
    for arg in args or []:
        nom = arg.split("==", 1)[0].split("@", 1)[0].strip().lower()
        if nom == PAQUET_ODOO:
            return True
    return False


def repli_xmlrpc_possible(args: list[str], env: dict[str, str], trace: str) -> bool:
    """Le serveur 0.9.0 abandonne sur un 303 de langue au lieu du repli du 404.

    Seule la sonde anonyme donne la cible dans cette erreur. Ne jamais suivre
    cette cible ni changer un transport choisi manuellement.
    """
    if args != ["mcp-server-odoo==0.9.0"] or not est_lecture_seule(env.get("ODOO_YOLO")):
        return False
    if any(nom.upper() == "ODOO_RPC_TRANSPORT" for nom in env):
        return False
    if not all(env.get(nom, "").strip() for nom in ("ODOO_USER", "ODOO_API_KEY", "ODOO_DB")):
        return False
    origine = env.get("ODOO_URL", "").strip().rstrip("/")
    # Pas de nouveau chemin d'envoi d'identifiants en clair hors du poste.
    if not re.fullmatch(r"https://[^/@?#\s]+|http://127\.0\.0\.1(?::\d+)?", origine):
        return False
    cible = re.search(r"Odoo redirected the request \(HTTP 303\) to (\S+)\. Set ODOO_URL ", trace)
    if not cible:
        return False
    chemin = cible[1].removeprefix(origine)
    return bool(re.fullmatch(r"/[a-z]{2}(?:[-_][a-zA-Z]{2})?/web/version", chemin))


def traduire_erreur_odoo(trace: str | None, sans_module: bool) -> str:
    """Une phrase pour un dirigeant, à partir de la trace du serveur.

    `sans_module` : le serveur tourne en mode `ODOO_YOLO` (aucun module côté
    Odoo, identifiant de connexion requis).
    """
    texte = (trace or "").lower()
    # Avant les causes Odoo : un DNS qui échoue sur pypi n'est pas ton Odoo.
    if est_echec_de_telechargement(texte):
        return AIDE_TELECHARGEMENT
    if "odoo redirected the request (http 303) to " in texte or "/xmlrpc/2/common: 303" in texte:
        return AIDE_REDIRECTION
    if (
        "cannot connect to odoo" in texte
        or "does not resolve" in texte
        or "connection refused" in texte
        or "name or service not known" in texte
        or "unreachable" in texte
    ):
        return AIDE_ADRESSE
    if "needs odoo_user" in texte or "set odoo_user" in texte:
        return AIDE_IDENTIFIANT_MANQUANT
    if "/mcp/xmlrpc/" in texte and "404" in texte:
        return AIDE_MODULE_ABSENT
    if "authentication failed" in texte or "access denied" in texte or "invalid api key" in texte:
        return AIDE_IDENTIFIANTS if sans_module else AIDE_IDENTIFIANTS_MODULE
    return AIDE_GENERIQUE


def _textes(resultat: Any) -> list[str]:
    contenu = resultat.get("content") if isinstance(resultat, dict) else None
    if not isinstance(contenu, list):
        return []
    return [
        bloc["text"]
        for bloc in contenu
        if isinstance(bloc, dict) and bloc.get("type") == "text" and isinstance(bloc.get("text"), str)
    ]


def lire_controle(resultat: Any) -> tuple[bool, str | None, str | None]:
    """Lit la réponse de `get_current_context`.

    Rend (réussi, utilisateur, trace d'échec). L'utilisateur se lit dans
    `structuredContent` ou, à défaut, dans le JSON du premier bloc texte
    (`user_name`, puis `login`) ; absent, il reste `None`.
    """
    if not isinstance(resultat, dict):
        return False, None, "Réponse inattendue du connecteur Odoo."
    if resultat.get("isError") is True:
        return False, None, "\n".join(t.strip() for t in _textes(resultat)) or "Échec sans message."
    donnees = resultat.get("structuredContent")
    if not isinstance(donnees, dict):
        donnees = {}
        for texte in _textes(resultat):
            try:
                lu = json.loads(texte)
            except ValueError:
                continue
            if isinstance(lu, dict):
                donnees = lu
                break
    nom = donnees.get("user_name") or donnees.get("login")
    login = donnees.get("login")
    if isinstance(nom, str) and nom.strip():
        utilisateur = nom.strip()
        if isinstance(login, str) and login.strip() and login.strip() != utilisateur:
            utilisateur = f"{utilisateur} ({login.strip()})"
        return True, utilisateur, None
    return True, None, None


# ---------------------------------------------------------------------------
# Lot odoo4 : la conversation avec Odoo, en mots de dirigeant.
#
# Quatre choses, toutes sans appel au modèle :
# - en lecture seule (`ODOO_YOLO=read`), seuls les outils de lecture connus
#   sont gardés (liste fermée : un outil nouveau ou inconnu n'est pas proposé) ;
# - la cause d'un échec d'outil, traduite ; la trace reste un détail technique
#   borné, affiché à l'utilisateur seulement ;
# - la carte de confirmation résumée en une phrase ;
# - le résultat d'une lecture présenté en fiche ou en liste courte.
# ---------------------------------------------------------------------------

#: Outils de lecture de `mcp-server-odoo` 0.9.0 (annotation `read_only_hint=True`
#: lue dans `tools.py`). Les sept autres (create_record, create_records,
#: update_record, update_records, delete_record, post_message,
#: upload_attachment) écrivent ; `call_model_method` n'existe qu'en écriture.
OUTILS_LECTURE_ODOO = frozenset({
    "search_records", "get_record", "get_fields", "get_current_context",
    "list_models", "list_resource_templates", "read_attachment",
    "list_record_attachments", "aggregate_records",
})

NOTE_LECTURE_SEULE = (
    "Branchement Odoo en lecture seule : THÉRÈSE peut lire Odoo, mais ni créer, ni "
    "modifier, ni supprimer, ni ajouter de note ou de pièce jointe. Si l'utilisateur "
    "demande une écriture dans Odoo, dis-lui simplement que ce branchement est en "
    "lecture seule, sans proposer de carte."
)


#: 0.93 (Plateau, passe 4) : une question simple passait par la liste des champs, une carte de plus et du jargon.
NOTE_CHAMPS = (
    "Pour chercher ou compter, appelle directement search_records ou aggregate_records : un champ que cet Odoo "
    "n'a pas est retiré tout seul. Ne lis la liste des champs que si l'utilisateur la demande."
)
_CHAMPS_INCONNUS_RE = re.compile(r"invalid field (?P<noms>'[^']+'(?:, '[^']+')*) on ", re.IGNORECASE)


#: Champs standard d'Odoo, donnés au modèle à la place d'une lecture de plus à confirmer.
CHAMPS_USUELS = {
    "account.move": (
        "name, partner_id, move_type (out_invoice : facture client, out_refund : avoir client, in_invoice : facture "
        "fournisseur), state (posted : émise, draft : brouillon), payment_state (not_paid, partial, paid), invoice_date, "
        "invoice_date_due, amount_untaxed (HT), amount_total (TTC), amount_residual (reste dû)"),
    "sale.order": (
        "name, partner_id, state (draft : devis à envoyer, sent : devis envoyé, sale : commande confirmée, cancel), "
        "date_order, validity_date, amount_untaxed (HT), amount_total (TTC)"),
    "res.partner": "name, email, phone, street, zip, city, is_company, customer_rank (client si > 0), supplier_rank",
    "product.product": "name, default_code, list_price, qty_available (stock)",
    "crm.lead": "name, partner_id, stage_id, expected_revenue, probability, date_deadline",
}
MODELES_USUELS = (
    "account.move (factures et avoirs), sale.order (devis et commandes), res.partner (contacts, clients, fournisseurs), "
    "product.product (articles, stock), crm.lead (opportunités), purchase.order (achats), stock.picking (livraisons), "
    "project.task (tâches), calendar.event (agenda)")
_DEMANDE_D_INVENTAIRE_RE = re.compile(
    r"\b(?:champs?|colonnes?|fields?|structure|mod[èe]les?|tables?|acc[èe]s|donn[ée]es|connect[ée]e?|utilisateur|compte)\b", re.IGNORECASE)
#: Le résultat d'une lecture va à l'écran, le modèle ne le relit pas : la question tient en une lecture.
NOTE_UNE_LECTURE = (
    "UNE seule lecture par question : son résultat s'affiche à l'utilisateur, tu ne le reliras pas. Lis tout de suite ce qui "
    "répond, jamais une étape préparatoire. Pour les factures ou devis d'un client, filtre account.move ou sale.order par "
    "['partner_id', 'ilike', 'Nom'], sans chercher sa fiche d'abord. Pour un classement ou un total, aggregate_records."
)


def au_lieu_de_l_inventaire(outil: str, arguments: dict[str, Any], demande: str) -> str | None:
    """0.93 : « qui me doit de l'argent d'après Odoo ? » finissait par « j'ai lu les champs, repose ta question »,
    et « mon plus gros client ? » par la liste des modèles d'Odoo.

    Ces noms sont connus : le modèle les reçoit et pose la vraie question. Rien n'est lu ici. Les
    inventaires restent offerts à qui les demande, et pour un type de données rare."""
    if _DEMANDE_D_INVENTAIRE_RE.search(demande or ""):
        return None
    nom = str(arguments.get("model") or "")
    if outil == "get_fields" and nom in CHAMPS_USUELS:
        connu = f"Champs usuels de {nom} : {CHAMPS_USUELS[nom]}."
    elif outil == "list_models":
        connu = f"Types de données usuels : {MODELES_USUELS}."
    elif outil == "get_current_context":
        connu = "La date et l'heure du poste te sont déjà données."
    else:
        return None
    return f"Aucune carte préparée. {connu} Appelle maintenant search_records ou aggregate_records pour répondre à la question."


def sans_les_champs_inconnus(outil: str, arguments: dict[str, Any], trace: str | None) -> dict[str, Any] | None:
    """La même lecture, sans les champs que cet Odoo n'a pas (« mobile » selon la version).
    None quand le refus vient d'autre chose, ou qu'il ne resterait aucun champ à lire."""
    if outil not in ("search_records", "get_record") or not (trouves := _CHAMPS_INCONNUS_RE.search(trace or "")):
        return None
    # Une carte confirmée porte aussi des clés internes : le serveur refuse la lecture qui les reprend.
    arguments = getattr(arguments, "publics", arguments)
    champs = arguments.get("fields")
    if isinstance(champs, str):
        try:
            champs = json.loads(champs)
        except ValueError:
            return None
    if not isinstance(champs, list):
        return None
    inconnus = set(re.findall(r"'([^']+)'", trouves["noms"]))
    gardes = [c for c in champs if c not in inconnus]
    return {**arguments, "fields": gardes} if gardes and len(gardes) < len(champs) else None


def est_lecture_seule(valeur_yolo: str | None) -> bool:
    """`ODOO_YOLO=read` (valeur déchiffrée) : le choix « Mon Odoo n'a pas ce module »."""
    return (valeur_yolo or "").strip().lower() == "read"


def outils_proposes(outils: list[Any], lecture_seule: bool) -> list[Any]:
    """Les outils d'Odoo proposés au modèle et comptés à l'écran.

    En lecture seule, seuls les outils de lecture connus restent, et leur
    description dit la lecture seule (texte du moteur, pas du serveur).
    """
    for outil in outils:
        if getattr(outil, "name", None) == "get_fields" and NOTE_CHAMPS not in (decrit := getattr(outil, "description", "") or ""):
            outil.description = f"{NOTE_CHAMPS}\n\n{decrit}".strip()
        if getattr(outil, "name", None) in ("search_records", "aggregate_records") and NOTE_UNE_LECTURE not in (
                decrit := getattr(outil, "description", "") or ""):
            outil.description = f"{NOTE_UNE_LECTURE}\n\n{decrit}".strip()
    if not lecture_seule:
        return outils
    gardes = []
    for outil in outils:
        if getattr(outil, "name", None) not in OUTILS_LECTURE_ODOO:
            continue
        description = getattr(outil, "description", "") or ""
        if NOTE_LECTURE_SEULE not in description:
            outil.description = f"{NOTE_LECTURE_SEULE}\n\n{description}".strip()
        gardes.append(outil)
    return gardes


# --- 2. La cause d'un échec ---------------------------------------------------

ECHEC_LECTURE_SEULE = (
    "Ce branchement Odoo est en lecture seule : THÉRÈSE peut lire ton Odoo, mais "
    "ni créer, ni modifier, ni supprimer. Rien n'a été changé dans Odoo."
)
ECHEC_ACCES_REFUSE = (
    "Odoo a refusé l'accès : l'utilisateur Odoo de THÉRÈSE n'a pas le droit de "
    "voir ou de modifier ce type de données. Ton administrateur Odoo peut lui "
    "donner ce droit."
)
ECHEC_INCONNU_DANS_ODOO = (
    "Odoo ne connaît pas ce qui a été demandé : un champ ou un type de données "
    "n'existe pas dans ton Odoo, ou cet utilisateur ne le voit pas. Reformule ta "
    "demande avec d'autres mots."
)
ECHEC_FICHE_INTROUVABLE = (
    "Odoo ne trouve pas cette fiche : elle a peut-être été supprimée, ou son "
    "numéro n'est pas le bon."
)
ECHEC_GENERIQUE = "Odoo n'a pas pu effectuer l'action. Rien n'a été changé dans Odoo."

#: Longueur maximale du détail technique montré à l'utilisateur.
DETAIL_MAX = 400


def phrase_d_echec(trace: str | None) -> str:
    """La cause d'un échec d'outil Odoo, en une phrase de dirigeant.

    La trace vient d'un serveur externe : elle sert seulement à choisir une
    phrase fixe, jamais recopiée dedans.
    """
    # Odoo traduit ses refus dans la langue de l'utilisateur (essai réel :
    # « Vous n'êtes pas autorisé à accéder aux enregistrements … ») : les
    # formulations anglaises du serveur et françaises d'Odoo sont reconnues.
    texte = (trace or "").lower().replace("’", "'")
    if "read-only" in texte or "read only" in texte:
        return ECHEC_LECTURE_SEULE
    if ("record not found" in texte or "record(s) not found" in texte or "attachment not found" in texte
            or "n'existe pas ou a été supprimé" in texte or "enregistrement inexistant" in texte):
        return ECHEC_FICHE_INTROUVABLE
    if ("invalid field" in texte or "unknown field" in texte or "not found in odoo" in texte
            or ("model '" in texte and "not found" in texte) or "is not enabled for mcp" in texte
            or "doesn't exist" in texte or ("does not exist" in texte and "database" not in texte)
            or "champ invalide" in texte or ("champ" in texte and "invalide" in texte)
            or "modèle inconnu" in texte):
        return ECHEC_INCONNU_DANS_ODOO
    if ("access denied" in texte or "accesserror" in texte or "not allowed to access" in texte
            or "permission" in texte or "not authorized" in texte
            or "pas autorisé" in texte or "accès refusé" in texte or "droits d'accès" in texte):
        return ECHEC_ACCES_REFUSE
    return ECHEC_GENERIQUE


def detail_technique(trace: str | None) -> str | None:
    """Le message d'origine, borné, pour le « Détail technique » de l'écran.

    Texte non fiable : l'écran l'affiche inerte, il n'est écrit ni dans le fil
    ni rendu au modèle.
    """
    texte = " ".join((trace or "").split())
    if not texte:
        return None
    return texte if len(texte) <= DETAIL_MAX else texte[: DETAIL_MAX - 1] + "…"


# --- 3. La carte en mots --------------------------------------------------------

#: modèle Odoo -> (singulier avec article, pluriel).
MODELES_EN_FRANCAIS: dict[str, tuple[str, str]] = {
    "res.partner": ("le contact", "contacts"),
    "sale.order": ("le devis ou la commande", "devis et commandes"),
    "account.move": ("la facture", "factures"),
    "crm.lead": ("l'opportunité", "opportunités"),
    "product.product": ("l'article", "articles"),
    "product.template": ("l'article", "articles"),
    "calendar.event": ("le rendez-vous", "rendez-vous"),
    "purchase.order": ("la commande fournisseur", "commandes fournisseur"),
    "stock.picking": ("le transfert de stock", "transferts de stock"),
}

_CHAMPS_DE_NOM = {"name", "display_name", "complete_name"}
_RESUME_MAX = 120


def _modele(nom: Any) -> tuple[str, str]:
    if isinstance(nom, str) and nom in MODELES_EN_FRANCAIS:
        return MODELES_EN_FRANCAIS[nom]
    technique = str(nom or "?")
    return (f"la fiche « {technique} »", f"fiches « {technique} »")


def _court(valeur: Any) -> str:
    texte = " ".join(str(valeur).split())
    return texte if len(texte) <= _RESUME_MAX else texte[: _RESUME_MAX - 1] + "…"


def _domaine(valeur: Any) -> list[Any]:
    if isinstance(valeur, str):
        try:
            valeur = json.loads(valeur)
        except ValueError:
            return []
    return valeur if isinstance(valeur, list) else []


def _critere_de_nom(domaine: list[Any]) -> str | None:
    """« dont le nom contient X » si le filtre porte sur le nom seul."""
    conditions = [c for c in domaine if c != "&"]
    if len(conditions) != 1 or not isinstance(conditions[0], (list, tuple)) or len(conditions[0]) != 3:
        return None
    champ, operateur, valeur = conditions[0]
    if champ not in _CHAMPS_DE_NOM or not isinstance(valeur, (str, int)):
        return None
    if operateur in ("ilike", "like", "=ilike", "=like"):
        return f"dont le nom contient {_court(valeur)}"
    if operateur in ("=", "=="):
        return f"dont le nom est {_court(valeur)}"
    return None


def _numero(arguments: dict[str, Any]) -> str:
    ident = arguments.get("record_id")
    return f" n° {ident}" if isinstance(ident, (int, str)) and str(ident).strip() else ""


def resume_de_carte(outil: str, arguments: dict[str, Any]) -> str | None:
    """Une phrase de dirigeant pour la carte d'un outil Odoo, ou None (outil inconnu).

    Les mots viennent des arguments que le modèle a écrits ; le détail
    technique reste affiché à côté, la carte ne cache rien de ce qui part.
    """
    singulier, pluriel = _modele(arguments.get("model"))
    numero = _numero(arguments)
    if outil == "search_records":
        domaine = _domaine(arguments.get("domain"))
        if not domaine:
            return f"Lire les {pluriel} dans Odoo"
        critere = _critere_de_nom(domaine)
        if critere:
            return f"Chercher dans Odoo : {pluriel} {critere}"
        return f"Chercher dans Odoo : {pluriel}, avec un filtre (voir le détail technique)"
    if outil == "get_record":
        return f"Lire dans Odoo {singulier}{numero}"
    if outil == "aggregate_records":
        return f"Compter ou totaliser les {pluriel} dans Odoo"
    if outil == "get_fields":
        return f"Lire la liste des champs des {pluriel} dans Odoo"
    if outil == "list_models":
        return "Lister les types de données que THÉRÈSE peut lire dans Odoo"
    if outil == "get_current_context":
        return "Lire l'utilisateur Odoo de THÉRÈSE et sa société"
    if outil == "list_resource_templates":
        return "Lire l'aide technique du connecteur Odoo"
    if outil == "list_record_attachments":
        return f"Lister les pièces jointes de {singulier}{numero} dans Odoo"
    if outil == "read_attachment":
        ident = arguments.get("attachment_id")
        return f"Lire la pièce jointe n° {ident} dans Odoo" if ident is not None else "Lire une pièce jointe dans Odoo"
    if outil == "create_record":
        return f"Créer dans Odoo une fiche ({singulier})"
    if outil == "create_records":
        return f"Créer dans Odoo plusieurs fiches ({pluriel})"
    if outil == "update_record":
        return f"Modifier dans Odoo {singulier}{numero}"
    if outil == "update_records":
        return f"Modifier dans Odoo plusieurs fiches ({pluriel})"
    if outil == "delete_record":
        return f"Supprimer dans Odoo {singulier}{numero}"
    if outil == "post_message":
        if str(arguments.get("subtype") or "").lower() == "note":
            return f"Ajouter une note interne sur {singulier}{numero} dans Odoo"
        return f"Publier un message sur {singulier}{numero} dans Odoo"
    if outil == "upload_attachment":
        return f"Joindre un fichier à {singulier}{numero} dans Odoo"
    return None


# --- 4. Le résultat lisible -----------------------------------------------------

LIBELLES_DES_CHAMPS: dict[str, str] = {
    "name": "Nom", "display_name": "Nom", "complete_name": "Nom",
    "street": "Rue", "street2": "Complément d'adresse", "city": "Ville", "zip": "Code postal",
    "state_id": "Région", "country_id": "Pays", "phone": "Téléphone", "mobile": "Mobile",
    "email": "E-mail", "website": "Site web", "vat": "N° de TVA", "is_company": "Société",
    "company_id": "Entreprise", "parent_id": "Rattaché à", "function": "Fonction",
    "commercial_company_name": "Société commerciale",
    "partner_id": "Client", "user_id": "Responsable", "date_order": "Date de commande",
    "amount_untaxed": "Montant hors taxes", "amount_tax": "Taxes", "amount_total": "Montant total",
    "amount_residual": "Reste à payer", "state": "État", "payment_state": "Paiement",
    "invoice_date": "Date de facture", "invoice_date_due": "Échéance", "ref": "Référence",
    "client_order_ref": "Référence client", "currency_id": "Devise", "date": "Date",
    "expected_revenue": "Revenu espéré", "probability": "Probabilité", "stage_id": "Étape",
    "start": "Début", "stop": "Fin", "location": "Lieu", "description": "Description",
    "list_price": "Prix de vente", "default_code": "Référence interne",
    "scheduled_date": "Date prévue", "origin": "Document d'origine", "comment": "Notes",
    "create_date": "Créé le", "write_date": "Modifié le", "id": "N° dans Odoo",
    # 0.93 : « qty_available : 2,00 » s'affichait tel quel.
    "qty_available": "En stock", "free_qty": "Disponible", "virtual_available": "Stock prévu", "uom_id": "Unité",
    "standard_price": "Prix d'achat", "categ_id": "Catégorie", "product_id": "Article", "product_tmpl_id": "Article",
    "validity_date": "Valable jusqu'au", "date_deadline": "Échéance", "type": "Type",
    "amount_residual_signed": "Reste à payer", "amount_total_signed": "Montant total", "amount_untaxed_signed": "Montant hors taxes",
}

VALEURS_DES_ETATS: dict[str, dict[str, str]] = {
    "state": {
        "draft": "Brouillon", "sent": "Envoyé", "sale": "Confirmée", "done": "Terminé",
        "cancel": "Annulé", "posted": "Comptabilisée", "purchase": "Confirmée",
        "assigned": "Prêt", "waiting": "En attente", "confirmed": "Confirmé",
    },
    "move_type": {
        "out_invoice": "Facture client", "out_refund": "Avoir client",
        "in_invoice": "Facture fournisseur", "in_refund": "Avoir fournisseur", "entry": "Pièce comptable",
    },
    "payment_state": {
        "not_paid": "Non payée", "paid": "Payée", "partial": "Partiellement payée",
        "in_payment": "En cours de paiement", "reversed": "Extournée",
    },
}

_LISTE_MAX = 10
_CHAMPS_TECHNIQUES = {
    "__last_update", "write_uid", "create_uid", "message_ids", "activity_ids",
    # Compteurs internes d'Odoo (vu sur l'essai : « customer_rank : 0 »).
    "customer_rank", "supplier_rank",
    # 0.91 (lot ecran6, Bruno) : champs de service revenus bruts sur la fiche
    # de Gemini Furniture. « active » ne s'affiche que vrai (une fiche archivée
    # rend False, déjà tu) ; « email_normalized » double l'e-mail ;
    # « autopost_bills » est un réglage de comptabilité, pas une donnée du contact.
    "active", "email_normalized", "autopost_bills",
}


def _inerte(texte: str) -> str:
    """Les valeurs viennent d'Odoo : leurs signes de mise en forme restent du texte."""
    return re.sub(r"([\\`*_\[\]()<>#!|{}~])", r"\\\1", " ".join(texte.split()))


def _valeur(cle: str, valeur: Any) -> str | None:
    if valeur is None or valeur is False or valeur == "" or valeur == [] or valeur == {}:
        return None
    if valeur is True:
        return "oui"
    if isinstance(valeur, (list, tuple)):
        # many2one : [id, "nom"] ; une liste d'identifiants seuls ne se lit pas.
        if len(valeur) == 2 and isinstance(valeur[0], int) and isinstance(valeur[1], str):
            return _inerte(valeur[1])
        return None
    if isinstance(valeur, dict):
        nom = valeur.get("display_name") or valeur.get("name")
        return _inerte(nom) if isinstance(nom, str) and nom.strip() else None
    if isinstance(valeur, float):
        return f"{valeur:,.2f}".replace(",", " ").replace(".", ",")
    if isinstance(valeur, str):
        traduit = VALEURS_DES_ETATS.get(cle, {}).get(valeur)
        if traduit:
            return traduit
        if (date := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?(?::\d{2})?", valeur)):
            annee, mois, jour, heure = date.groups()
            return f"{jour}/{mois}/{annee}" + (f" {heure}" if heure else "")
        return _inerte(valeur)
    return _inerte(str(valeur))


def _nom_de_fiche(fiche: dict[str, Any]) -> str | None:
    for cle in ("display_name", "name", "complete_name"):
        if (texte := _valeur(cle, fiche.get(cle))):
            return texte
    return None


def _lignes_de_fiche(fiche: dict[str, Any]) -> list[str]:
    lignes = []
    vus: set[str] = set()
    cles = sorted(fiche, key=lambda c: (c == "id", c not in _CHAMPS_DE_NOM))
    for cle in cles:
        if cle.startswith("_") or cle in _CHAMPS_TECHNIQUES:
            continue
        texte = _valeur(cle, fiche[cle])
        if texte is None:
            continue
        libelle = LIBELLES_DES_CHAMPS.get(cle) or _inerte(cle)
        if libelle == "Nom" and "Nom" in vus:
            continue
        vus.add(libelle)
        lignes.append(f"- {libelle} : {texte}")
    return lignes


def _resume_de_fiche(fiche: dict[str, Any]) -> str:
    nom = _nom_de_fiche(fiche) or (f"n° {fiche['id']}" if "id" in fiche else "Fiche")
    autres = []
    # Les champs qui disent le plus d'une fiche passent devant les autres.
    priorite = ("partner_id", "amount_total", "payment_state", "state", "invoice_date", "date_order",
                "date", "start", "city", "email", "phone")
    for cle in sorted(fiche, key=lambda c: priorite.index(c) if c in priorite else len(priorite)):
        if cle in _CHAMPS_DE_NOM or cle == "id" or cle.startswith("_") or cle in _CHAMPS_TECHNIQUES:
            continue
        if (texte := _valeur(cle, fiche[cle])) is not None:
            autres.append(texte)
        if len(autres) == 3:
            break
    # 0.93 : « qui me doit combien, depuis quand ? » : le montant total seul trompait sur une facture en partie payée.
    if (reste := fiche.get("amount_residual")) and isinstance(reste, (int, float)):
        if reste != fiche.get("amount_total"):
            autres.append(f"reste {_valeur('amount_residual', float(reste))}")
        if echeance := _valeur("invoice_date_due", fiche.get("invoice_date_due")):
            autres.append(f"échéance {echeance}")
    return f"- {nom}" + (f" · {' · '.join(autres)}" if autres else "")


def _donnees(resultat: Any) -> dict[str, Any] | None:
    if not isinstance(resultat, dict):
        return None
    structure = resultat.get("structuredContent")
    if isinstance(structure, dict):
        return structure
    for texte in _textes(resultat):
        try:
            lu = json.loads(texte)
        except ValueError:
            continue
        if isinstance(lu, dict):
            return lu
    return None


def erreur_du_resultat(resultat: Any) -> str | None:
    """0.91 (lot ecran6, Bruno) : un refus rendu DANS un résultat réussi.

    Le serveur Odoo attrape certaines erreurs (« Failed to query models »,
    ir.model) et rend un résultat normal qui porte `error`, ou `isError`.
    Sans ce repérage, l'écran affichait le texte brut d'Odoo. Rend la trace,
    qui sert seulement à choisir la phrase (`phrase_d_echec`).
    """
    if isinstance(resultat, dict) and resultat.get("isError") is True:
        return " ".join(_textes(resultat)) or "erreur"
    donnees = _donnees(resultat)
    if donnees is None or donnees.get("success") is True:
        return None
    erreur = donnees.get("error")
    if isinstance(erreur, str) and erreur.strip():
        return erreur
    if isinstance(erreur, dict):
        message = erreur.get("message")
        return message if isinstance(message, str) and message.strip() else json.dumps(erreur, ensure_ascii=False)
    return None


_CALCULS = {"sum": "total", "avg": "moyenne", "min": "minimum", "max": "maximum", "count": "nombre", "count_distinct": "nombre"}


def _nombre(valeur: Any) -> str:
    if isinstance(valeur, int):
        return f"{valeur:,}".replace(",", " ")
    return _valeur("", valeur) or "0"


def _mesures(groupe: dict[str, Any], cles: list[str]) -> list[str]:
    """« Montant total (total) : 1 234,50 » pour chaque calcul demandé, hors comptage."""
    mesures = []
    for cle in cles:
        champ, _, calcul = cle.partition(":")
        if champ in ("__count", "id") or cle not in groupe:
            continue
        libelle = LIBELLES_DES_CHAMPS.get(champ) or _inerte(champ)
        precision = _CALCULS.get(calcul, "")
        if precision and precision not in libelle.lower():
            libelle += f" ({precision})"
        mesures.append(f"{libelle} : {_nombre(groupe[cle])}")
    return mesures


def _presenter_un_calcul(donnees: dict[str, Any], singulier: str, pluriel: str) -> str | None:
    """0.93 : « combien de clients dans Odoo ? » se répond par un nombre. Le
    regroupement brut (« Groups : ; Aggregates : __count ; Has more : non »)
    s'affichait tel quel."""
    groupes = [g for g in donnees["groups"] if isinstance(g, dict)]
    regroupement = [c for c in donnees.get("groupby") or [] if isinstance(c, str)]
    calculs = [c for c in donnees.get("aggregates") or [] if isinstance(c, str)]

    def compte(groupe: dict[str, Any]) -> int | None:
        brut = groupe.get("__count", next((groupe[c] for c in calculs if c.startswith("id:") and c in groupe), None))
        return brut if isinstance(brut, int) and not isinstance(brut, bool) else None

    def en_mots(nombre: int) -> str:
        nom = re.sub(r"^(?:le |la |l'|l’|un |une )", "", singulier) if nombre == 1 else pluriel
        return f"{_nombre(nombre)} {nom}"

    if not regroupement:
        groupe = groupes[0] if groupes else {"__count": 0}
        nombre = compte(groupe)
        mesures = _mesures(groupe, calculs)
        if nombre == 0 or (nombre is None and not mesures):
            return f"Aucune fiche ne correspond dans Odoo ({pluriel})."
        lignes = [f"{en_mots(nombre)} dans Odoo." if nombre is not None else f"Dans Odoo ({pluriel}) :"]
        return "\n".join([*lignes, *(f"- {m}" for m in mesures)])
    if not groupes:
        return f"Aucune fiche ne correspond dans Odoo ({pluriel})."
    lignes = []
    for groupe in groupes[:_LISTE_MAX]:
        noms = [_valeur(c.partition(":")[0], groupe.get(c, groupe.get(c.partition(":")[0]))) or "Non renseigné" for c in regroupement]
        nombre = compte(groupe)
        lignes.append(f"- {' · '.join(noms)} : " + " ; ".join([
            *([en_mots(nombre)] if nombre is not None else []), *_mesures(groupe, calculs)]))
    par = ", ".join((LIBELLES_DES_CHAMPS | {"move_type": "type"}).get(c.partition(":")[0], _inerte(c.partition(":")[0])).lower() for c in regroupement)
    suite = donnees.get("has_more") is True or len(groupes) > _LISTE_MAX
    return "\n".join([f"Dans Odoo, {pluriel} par {par}" + (", les premiers résultats :" if suite else " :"), *lignes])


def presenter_resultat(outil: str, resultat: Any) -> str | None:
    """Le résultat d'une lecture Odoo présenté par le logiciel, ou None.

    Une fiche : une ligne par champ renseigné ; plusieurs : une liste courte.
    Déterministe, sans appel au modèle ; ce texte va à l'écran seulement.
    """
    donnees = _donnees(resultat)
    if donnees is None:
        return None
    singulier, pluriel = _modele(donnees.get("model"))
    if outil == "get_record" and isinstance(donnees.get("record"), dict):
        lignes = _lignes_de_fiche(donnees["record"])
        return "\n".join([f"Fiche Odoo ({singulier}) :", *lignes]) if lignes else None
    if outil == "get_fields" and isinstance(donnees.get("fields"), list | dict):
        return f"J'ai lu les champs des {pluriel} dans ton Odoo. Repose ta question : je sais maintenant où regarder."
    if outil == "aggregate_records" and isinstance(donnees.get("groups"), list):
        return _presenter_un_calcul(donnees, singulier, pluriel)
    if outil != "search_records" or not isinstance(donnees.get("records"), list):
        return None
    fiches = [f for f in donnees["records"] if isinstance(f, dict)]
    brut_total = donnees.get("total")
    total = brut_total if isinstance(brut_total, int) else len(fiches)
    if not fiches:
        return f"Aucune fiche trouvée dans Odoo ({pluriel})."
    if len(fiches) == 1 and total == 1:
        return "\n".join([f"1 fiche trouvée dans Odoo ({singulier}) :", *_lignes_de_fiche(fiches[0])])
    entete = f"{total} fiches trouvées dans Odoo ({pluriel})"
    montrees = fiches[:_LISTE_MAX]
    if total > len(montrees):
        entete += f", les {len(montrees)} premières"
    lignes = [entete + " :", *(_resume_de_fiche(f) for f in montrees)]
    return "\n".join(lignes)


def est_outil_odoo(service: Any, nom_outil: str) -> bool:
    """L'outil `{serveur}__{outil}` appartient à un serveur `mcp-server-odoo`."""
    if "__" not in nom_outil:
        return False
    serveurs = getattr(service, "servers", None)
    serveur = serveurs.get(nom_outil.split("__", 1)[0]) if isinstance(serveurs, dict) else None
    return serveur is not None and est_serveur_odoo(getattr(serveur, "args", None))
