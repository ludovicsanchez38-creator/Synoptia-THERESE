"""Lire un vrai fichier de clients (0.93).

Export d'un logiciel de devis, d'Outlook ou tableur tenu à la main : « Raison sociale », « Code postal », « Ville »,
« Portable », « Adresse mail », un titre au-dessus du tableau, un code postal devenu 4200. Seuls le nom et le prénom
passaient, un classeur titré était refusé en entier, et réimporter le même fichier doublait les fiches. Une fiche sans
adresse complète ne donne pas de PDF : le devis se bloquait deux semaines plus tard.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from app.services.civilite_contact import retirer_civilite

#: L'en-tête replié (sans accent, ponctuation ni casse) et le champ qu'il remplit. La première règle qui convient gagne.
_REGLES: tuple[tuple[str, str], ...] = (
    ("email", r"\b(?:e ?mails?|mails?|courriels?|messagerie)\b"),
    ("", r"\b(?:livraison|site|web|internet|fax|telecopie|chantier)\b"),
    ("phone", r"\b(?:tel|tels|telephone|telephones|portable|mobile|gsm)\b"),
    ("code_postal", r"^(?:code postal|cp|c p|zip)\b"),
    ("ville", r"^(?:ville|commune|localite)\b"),
    ("complement", r"^(?:complement|suite)\b|^adresse (?:ligne )?2\b|\bcomplementaire\b"),
    ("address", r"^(?:adresse|rue|voie|numero et rue|n et rue)\b"),
    ("pays", r"^pays\b"),
    ("company", r"^(?:raison sociale|denomination(?: sociale)?|enseigne|organisation|organisme|etablissement|nom commercial|"
                r"nom (?:de l |de la |d )?(?:entreprise|societe|structure))$"),
    ("first_name", r"^prenoms?(?: (?:du |de la )?(?:contact|client|personne))?$"),
    ("last_name", r"^(?:nom de famille|nom d usage|nom (?:du )?contact)$"),
    ("client", r"^(?:clients?|nom (?:du |des )?clients?|destinataire)$"),
    ("personne", r"^(?:contacts?|interlocuteur|nom complet|nom (?:et )?prenom|prenom (?:et )?nom|responsable|a l attention de)$"),
    ("notes", r"^(?:observations?|commentaires?|divers|memo|informations?|infos?)$"),
)
#: Ce que l'aperçu montre à la place de ces champs de passage.
_VERS_LA_FICHE = {"code_postal": "address", "ville": "address", "complement": "address", "pays": "address", "client": "company", "personne": "last_name"}


def _replier(entete: Any) -> str:
    plat = unicodedata.normalize("NFKD", str(entete or "").casefold())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in plat if not unicodedata.combining(c))).split())


def champ_de_passage(entete: Any) -> str | None:
    replie = _replier(entete)
    return next((champ for champ, motif in _REGLES if re.search(motif, replie)), None) or None


def champ_de_la_fiche(entete: Any) -> str | None:
    champ = champ_de_passage(entete)
    return _VERS_LA_FICHE.get(champ, champ) if champ else None


def rang_de_l_entete(lignes: Sequence[Sequence[Any]], connue: Callable[[Any], bool]) -> int:
    """La ligne des titres de colonnes : la première des dix qui en reconnaît au moins deux, sinon la première."""
    for rang, ligne in enumerate(lignes[:10]):
        if sum(1 for case in ligne if isinstance(case, str) and case.strip() and (connue(case) or champ_de_passage(case))) >= 2:
            return rang
    return 0


def _texte(valeur: Any) -> str:
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return " ".join(str(valeur).split()) if valeur is not None else ""


def code_postal(valeur: Any) -> str:
    """Un tableur lit 04200 comme le nombre 4200."""
    texte = _texte(valeur)
    return texte.zfill(5) if texte.isdigit() and len(texte) == 4 else texte


def telephone(valeur: Any) -> str:
    texte = _texte(valeur)
    if re.fullmatch(r"[1-9]\d{8}", texte):
        texte = "0" + texte
        return " ".join(texte[i:i + 2] for i in range(0, 10, 2))
    return texte


def completer(fiche: dict[str, Any], passages: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    """Pose les cases dont l'en-tête n'est pas celui de THÉRÈSE, sans jamais remplacer une valeur déjà lue."""
    lus: dict[str, list[str]] = {}
    for champ, valeur in passages:
        texte = {"code_postal": code_postal, "phone": telephone}.get(champ, _texte)(valeur)
        if texte:
            lus.setdefault(champ, []).append(texte)
    for client in lus.get("client", []):
        nu = retirer_civilite(client)
        lus.setdefault("last_name" if nu != client else "company", []).append(nu or client)
    for personne in lus.get("personne", []):
        lus.setdefault("last_name", []).append(retirer_civilite(personne) or personne)
    if fiche.get("phone"):
        fiche["phone"] = telephone(fiche["phone"])
    restes = []
    for champ in ("company", "first_name", "last_name", "email", "phone"):
        valeurs = [v for v in dict.fromkeys(lus.get(champ, [])) if v != fiche.get(champ)]
        if valeurs and not fiche.get(champ):
            fiche[champ] = valeurs.pop(0)
        restes += [f"{'Autre téléphone' if champ == 'phone' else 'Autre e-mail'} : {v}" for v in valeurs if champ in ("phone", "email")]
    rue = [t for t in (_texte(fiche.get("address")), *lus.get("address", []), *lus.get("complement", [])) if t]
    ville = " ".join([*lus.get("code_postal", [])[:1], *lus.get("ville", [])[:1]])
    pays = [p for p in lus.get("pays", [])[:1] if _replier(p) not in ("france", "fr")]
    morceaux = list(dict.fromkeys(rue))
    if ville and not any(_replier(ville) in _replier(m) for m in morceaux):
        morceaux.append(ville)
    if adresse := ", ".join([*morceaux, *pays]):
        fiche["address"] = adresse
    if notes := [n for n in (_texte(fiche.get("notes")) and fiche["notes"], *lus.get("notes", []), *restes) if n]:
        fiche["notes"] = "\n".join(notes)
    return fiche


def meme_client(fiche: dict[str, Any], contacts: Sequence[Any]) -> list[Any]:
    """Les fiches déjà là pour cette ligne : même e-mail, sinon mêmes prénom et nom, sinon même entreprise sans personne."""
    if courriel := str(fiche.get("email") or "").strip().casefold():
        trouvees = [c for c in contacts if (c.email or "").strip().casefold() == courriel]
        if trouvees:
            return trouvees
    prenom, nom, societe = (_replier(fiche.get(champ)) for champ in ("first_name", "last_name", "company"))

    def memes(contact: Any) -> bool:
        la = tuple(_replier(getattr(contact, champ)) for champ in ("first_name", "last_name", "company"))
        if nom and (prenom or societe):
            return la[:2] == (prenom, nom) and (not societe or not la[2] or la[2] == societe)
        return bool(societe) and not nom and not prenom and la[2] == societe

    return [c for c in contacts if memes(c) and not (courriel and (c.email or "").strip())]
