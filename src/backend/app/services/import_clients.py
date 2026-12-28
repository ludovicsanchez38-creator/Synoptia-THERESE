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


def _lu(porteur: Any, champ: str) -> str:
    return _replier(porteur.get(champ) if isinstance(porteur, dict) else getattr(porteur, champ, None))


def _courriel(porteur: Any) -> str:
    return str((porteur.get("email") if isinstance(porteur, dict) else porteur.email) or "").strip().casefold()


def _identite(porteur: Any) -> tuple[frozenset[str], str]:
    """Les mots du nom, dans n'importe quel ordre, et l'entreprise."""
    return frozenset(f"{_lu(porteur, 'first_name')} {_lu(porteur, 'last_name')}".split()), _lu(porteur, "company")


def autre_personne(fiche: Any, contact: Any) -> bool:
    """Le nom contredit-il l'adresse commune ? « Paul Martin » n'est pas « Anne Martin » ; « Martin » peut l'être,
    et « Anne Dupont » aussi : même prénom et même adresse, c'est un mariage ou une faute corrigée.

    Sans personne des deux côtés, l'entreprise décide : un syndic écrit pour deux immeubles depuis la même boîte."""
    (ici, societe), (la, autre_societe) = _identite(fiche), _identite(contact)
    if ici and la:
        prenoms = set((_lu(fiche, "first_name") or _lu(contact, "first_name")).split())
        return not (ici <= la or la <= ici or (prenoms and prenoms <= ici & la))
    return not ici and not la and bool(societe and autre_societe) and societe != autre_societe


def _homonyme(fiche: dict[str, Any], contact: Any) -> bool:
    """Même nom, mais ni le téléphone ni l'adresse : deux Jean Martin. Un seul des deux change quand on déménage."""
    def chiffres(texte: Any) -> str:
        return re.sub(r"\D", "", str(texte or ""))

    ici, la = chiffres(fiche.get("phone"))[-9:], chiffres(contact.phone)
    rue, autre_rue = _lu(fiche, "address"), _lu(contact, "address")
    if not (ici and la and rue and autre_rue):
        return False
    return ici not in la and ici not in chiffres(contact.notes) and rue not in autre_rue and autre_rue not in rue


def meme_client(fiche: dict[str, Any], contacts: Sequence[Any]) -> list[Any]:
    """Les fiches déjà là pour cette ligne : même e-mail si le nom ne dit pas le contraire, sinon mêmes prénom et nom,
    sinon même entreprise sans personne."""
    if courriel := _courriel(fiche):
        trouvees = [c for c in contacts if _courriel(c) == courriel and not autre_personne(fiche, c)]
        if trouvees:
            return [c for c in trouvees if _identite(c) == _identite(fiche)] or trouvees
    prenom, nom, societe = (_lu(fiche, champ) for champ in ("first_name", "last_name", "company"))

    def memes(contact: Any) -> bool:
        la = tuple(_lu(contact, champ) for champ in ("first_name", "last_name", "company"))
        if nom and (prenom or societe):
            return la[:2] == (prenom, nom) and (not societe or not la[2] or la[2] == societe)
        return bool(societe) and not nom and not prenom and la[2] == societe

    return [c for c in contacts if memes(c) and not (courriel and _courriel(c)) and not _homonyme(fiche, c)]


def _telephone(porteur: Any) -> str:
    return re.sub(r"\D", "", str((porteur.get("phone") if isinstance(porteur, dict) else porteur.phone) or ""))[-9:]


def rapprocher(fiches: Sequence[dict[str, Any]], contacts: Sequence[Any]) -> list[tuple[list[Any], str]]:
    """Pour chaque ligne du fichier, les fiches déjà là, et ce qu'il faut dire quand elle en ouvre une à côté d'une autre.

    Une fiche que nomme exactement une ligne n'est pas à prendre par une autre : Paul, qui partage l'adresse d'Anne,
    remplaçait Anne, et ses factures passaient à son nom."""
    par_identite: dict[tuple[frozenset[str], str], list[Any]] = {}
    for contact in contacts:
        par_identite.setdefault(_identite(contact), []).append(contact)
    prises: dict[str, tuple[tuple[frozenset[str], str], str]] = {}

    def libre(contact: Any, fiche: dict[str, Any]) -> bool:
        """Deux lignes pour la même personne complètent la même fiche ; deux personnes, jamais."""
        identite, courriel = prises.get(contact.id, (_identite(fiche), ""))
        return identite == _identite(fiche) and (not courriel or _courriel(fiche) in ("", courriel))

    def prendre(contact: Any, fiche: dict[str, Any]) -> list[Any]:
        prises[contact.id] = (_identite(fiche), _courriel(fiche) or prises.get(contact.id, ((), ""))[1])
        return [contact]

    def memes_noms(fiche: dict[str, Any]) -> list[Any]:
        """Même nom et même entreprise. À plusieurs, l'adresse mail puis le téléphone départagent."""
        justes = [c for c in par_identite.get(_identite(fiche), []) if any(_identite(fiche)) and libre(c, fiche)
                  and (_courriel(fiche) in ("", _courriel(c)) or not _courriel(c)) and not _homonyme(fiche, c)]
        for cle in (_courriel, _telephone):
            if (voulu := cle(fiche)) and len(seule := [c for c in justes if cle(c) == voulu]) == 1:
                return seule
        return justes

    rendu: list[tuple[list[Any], str]] = [([], "")] * len(fiches)
    # D'abord les lignes qui portent la même adresse que leur fiche, puis celles qui n'ont que le nom.
    for avec_courriel in (True, False):
        for rang, fiche in enumerate(fiches):
            if not rendu[rang][0] and len(justes := memes_noms(fiche)) == 1 and (not avec_courriel or (_courriel(fiche) and _courriel(fiche) == _courriel(justes[0]))):
                rendu[rang] = (prendre(justes[0], fiche), "")
    for rang, fiche in enumerate(fiches):
        if rendu[rang][0]:
            continue
        trouvees = [c for c in meme_client(fiche, contacts) if libre(c, fiche)] or memes_noms(fiche)
        if len(trouvees) == 1:
            prendre(trouvees[0], fiche)
        note = ""
        nom = " ".join(str(fiche.get(c) or "") for c in ("first_name", "last_name")).strip() or str(fiche.get("company") or "")
        if len(trouvees) == 1 and (ici := _identite(fiche)[0]) and (la := _identite(trouvees[0])[0]) and not (ici <= la or la <= ici):
            note = f"{trouvees[0].display_name} s’appelle maintenant {nom} : même prénom, même adresse e-mail."
        if not trouvees:
            if partage := next((c for c in contacts if _courriel(fiche) and _courriel(c) == _courriel(fiche)), None):
                note = f"{nom} a sa propre fiche : {fiche['email']} est aussi l’adresse de {partage.display_name}."
            elif homonyme := next((c for c in par_identite.get(_identite(fiche), []) if _homonyme(fiche, c)), None):
                note = (f"{nom} a sa propre fiche : un autre {homonyme.display_name} est déjà là, avec un autre téléphone et une autre adresse. "
                        "Si c’est la même personne, garde une seule des deux.")
        rendu[rang] = (trouvees, note)
    return rendu
