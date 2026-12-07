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


def est_serveur_odoo(args: list[str] | None) -> bool:
    """Le serveur lancé est `mcp-server-odoo` (épinglé ou non)."""
    for arg in args or []:
        nom = arg.split("==", 1)[0].split("@", 1)[0].strip().lower()
        if nom == PAQUET_ODOO:
            return True
    return False


def traduire_erreur_odoo(trace: str | None, sans_module: bool) -> str:
    """Une phrase pour un dirigeant, à partir de la trace du serveur.

    `sans_module` : le serveur tourne en mode `ODOO_YOLO` (aucun module côté
    Odoo, identifiant de connexion requis).
    """
    texte = (trace or "").lower()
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
