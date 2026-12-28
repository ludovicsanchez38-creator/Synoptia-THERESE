"""Une carte de règlement. Ni émission, ni mouvement bancaire."""

from __future__ import annotations

import re
from collections.abc import Collection
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from app.models.entities import Invoice
from app.services import changements_factures, reglements
from app.services.civil_time import jour_en_clair
from app.services.memory_cards import normaliser
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.services.changements import _Carte

PROPRIETES = {
    "montant": {"type": "number", "description": (
        "Paiement effectivement reçu sur une facture émise. Montant TTC de ce seul versement, jamais le total ou le reste promis. "
        "Date du paiement dans date, par défaut aujourd’hui.")},
    "extrait_versement": {"type": "string", "description": (
        "Si plusieurs sommes se complètent ou si plusieurs dates sont indiquées, cite mot pour mot la proposition entière "
        "qui indique la somme reçue, avec son contexte, sa date et ce seul montant. Ne cite pas le reste.")},
    "reglement_integral": {"type": "boolean", "description": (
        "Vrai seulement si la personne confirme le règlement de tout le solde sans en chiffrer le montant. "
        "Ne jamais enregistrer une promesse de paiement.")},
}


_MOIS = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre")
_MOIS_ECRITS = "|".join((*_MOIS, "janv", "jan", "fevr", "fev", "avr", "juil", "sept", "oct", "nov", "dec"))
_JOUR = re.compile(
    r"\b(?:avant[- ]hier|hier|aujourd.hui|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/(?:\d{4}|\d{2}))?(?!/)|"
    rf"\d{{1,2}}(?:er)? (?:{_MOIS_ECRITS})(?: \d{{4}})?)\b"
)
_REFERENCE = re.compile(r"\bfact-\d{4}-\d+\b")
_SEMAINE = "lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche"
# Sans devise, un nombre n'est une somme que suivi de rien ou d'un petit mot (« 400 sur les 1 008 », « 400 hier »).
# Un nom derrière dit un compte (« 2 chauffe-eau », « 12 rue », « 14 h »), un repère devant dit une référence.
_APRES_UNE_SOMME = re.compile(
    r"\s*(?:$|[^\w\s]|(?:sur|de|des|du|d|et|ou|a|au|aux|en|par|pour|hier|avant|aujourd|ce|cet|cette|ces|il|elle|on|ils|elles|qui|que|"
    r"le|la|les|l|mais|puis|donc|est|sont|reste|restent|recus?|recues?|net|ttc|ht|avec|dont|via|soit|sans|apres|deja|enfin|aussi|chez|car|comme)\b)")
_AVANT_UN_REPERE = re.compile(
    r"(?:\b(?:factures?|devis|avoirs?|numero|no\.?|ref\.?|reference|commande|bon|dossier|lot|rue|en)\s*:?\s*|n°\s*|(?<=\d)-)$")


def _mois_lu(mot: str) -> int:
    return int(mot) if mot.isdigit() else next(rang for rang, nom in enumerate(_MOIS, 1) if nom.startswith(mot))


def _jour_lu(expression: str, annee: int) -> date:
    if "hier" in expression:
        return date.today() - timedelta(days=2 if expression.startswith("avant") else 1)
    if expression.startswith("aujourd"):
        return date.today()
    if "-" in expression:
        return date.fromisoformat(expression)
    jour, mois, *annees = expression.replace("/", " ").split()
    if annees:
        annee = int(annees[0]) + (2000 if len(annees[0]) == 2 else 0)
    return date(annee, _mois_lu(mois), int(jour.removesuffix("er")))


def _jour_le_plus_proche(expression: str) -> date:
    """« Le 15 janvier », dit fin décembre, est le mois prochain."""
    auj = date.today()
    return min((_jour_lu(expression, annee) for annee in (auj.year - 1, auj.year, auj.year + 1)), key=lambda j: abs((j - auj).days))


def _reste_chiffre(avant: str, apres: str) -> bool:
    """Lire le libellé du montant et son complément, sans consulter les autres propositions."""
    # Un solde est un reste dû, quelle que soit sa place par rapport au nombre.
    avant = re.sub(r"\bsolde\b", "reste", avant)
    apres = re.sub(r"\bsolde\b", "reste", apres)
    return bool(
        re.search(r"\breste(?: du)?(?: a \w+)?(?: de)?\s*:?\s*$", avant)
        or re.search(r"\bdoit(?: [a-z]+){0,3}\s*:?\s*$", avant)
        or re.match(r"\s*(?:de reste|restent a \w+|ne \w+ pas)\b", apres)
    )


def _au_centime(nombre: str) -> int | None:
    try:
        return int(reglements.centimes(nombre.replace(" ", "")))
    except HTTPException:
        return None  # Trois décimales, un signe : ce n'est pas une somme.


def _montants_du_message(texte: str, retenu: int | None = None) -> tuple[list[tuple[str, str]], set[int]]:
    """Les sommes dites et les restes. `retenu` : la somme que le modèle a lue compte, même suivie d'un nom (« 400 balles »)."""
    from app.services.changements import Refus
    from app.services.sommes_dictees import chiffres_dans_les_sommes

    # Les dates et les références ne sont pas des sommes, même en l’absence du symbole €.
    texte = _JOUR.sub(" ", _REFERENCE.sub(" ", texte))
    # « 1.200 € » : personne n'écrit trois décimales, ce point sépare les milliers.
    texte = re.sub(r"(?<![\w.,])[1-9]\d{0,2}(?:\.\d{3})+(?!\d)", lambda m: m[0].replace(".", ""), texte)
    try:
        texte = chiffres_dans_les_sommes(texte)
    except (ValueError, KeyError) as erreur:
        raise Refus("Vérifie le montant dicté avant de préparer la carte.") from erreur
    texte = re.sub(r"(?<=\d) dollars?\b", " $", texte)
    sommes = list(reglements.MONTANTS.finditer(texte))
    if not sommes and re.search(r"\d\s*%|\bpour cent\b", texte):
        raise Refus("Indique le montant du versement, un pourcentage ne suffit pas.")
    # « 400 sur les 1 008 € » ne signifie pas que 1 008 € ont été encaissés.
    # Garder les positions pour distinguer le paiement du reste, quel que soit leur ordre.
    def masquer(m: re.Match[str]) -> str:
        return " " * len(m[0])

    sans_devise = reglements.MONTANTS.sub(masquer, texte)
    sans_devise = re.sub(rf"\b(?:le|{_SEMAINE}) \d{{1,2}}\b|\d+(?:[.,]\d+)? *%", masquer, sans_devise)
    nombres = re.finditer(r"(?<![\w.,])([-+]?\d+(?: \d{3})*(?:[.,]\d+)?)\b", sans_devise)
    montants = [(m[1], m[2]) for m in sommes]
    seuls = [m for m in nombres if not _AVANT_UN_REPERE.search(sans_devise[:m.start()]) and (
        _APRES_UNE_SOMME.match(sans_devise, m.end()) or _au_centime(m[1]) == retenu is not None)]
    montants.extend((m[1], "") for m in seuls)
    restes = {
        reglements.centimes(m[1].replace(" ", "")) for m in (*sommes, *seuls)
        if _reste_chiffre(texte[max(0, m.start() - 48):m.start()], texte[m.end():m.end() + 32])
    }
    return montants, restes


def _propositions(message: str) -> list[str]:
    """Ne pas couper « Hier, 400 € » ni une virgule décimale.

    Dans une même phrase, la ponctuation ou la coordination peut séparer
    deux couples somme et date. Aucun verbe ne décide lequel a été reçu.
    """
    resultat = []
    for phrase in re.split(r"[;!?\n]|\.(?!\d)", message):
        texte = " ".join(normaliser(phrase).split())
        dates = _JOUR.findall(texte)
        if dates:
            montants, _ = _montants_du_message(texte)
            if len(montants) == len(dates) == 1:
                resultat.append(phrase.strip())
                continue
            if len(montants) == len(dates) == 2:
                # Chaque citation exploitable tient dans les 320 signes de l’outil.
                for limite in re.finditer(r",(?!\d)|\s+et\s+", phrase, re.IGNORECASE):
                    if limite.start() > 320 or len(phrase) - limite.end() > 320:
                        continue
                    parties = [phrase[:limite.start()].strip(), phrase[limite.end():].strip()]
                    extraits = [" ".join(normaliser(p).split()) for p in parties]
                    if all(len(_JOUR.findall(t)) == len(_montants_du_message(t)[0]) == 1 for t in extraits):
                        resultat.extend(parties)
                        break
                else:
                    # Deux dates et deux sommes sans séparation sûre ne justifient aucun choix.
                    resultat.append(phrase.strip())
                continue
        resultat.extend(p.strip() for p in re.split(r",(?!\d)", phrase) if p.strip())
    return resultat


def _sommes_datees(message: str) -> list[tuple[int, str, str]]:
    """Chaque date reste dans sa proposition. L'ordre est celui de la personne."""
    resultat = []
    for extrait in _propositions(message):
        texte = " ".join(normaliser(extrait).split())
        jours = {_jour_le_plus_proche(d) for d in _JOUR.findall(texte)}
        if len(jours) != 1:
            continue
        jour = jours.pop()
        if jour > date.today():
            continue
        montants, restes = _montants_du_message(texte)
        if len(montants) == 1 and not restes:
            montant = reglements.centimes(montants[0][0].replace(" ", ""))
            resultat.append((montant, jour.isoformat(), extrait))
    return resultat


def _source_du_versement(message: str, extrait: Any, montant: int, jour: date, *, plusieurs_jours: bool) -> str:
    """L'extrait doit être une proposition entière, pas un nombre isolé ou réécrit par le modèle."""
    from app.services.changements import Refus

    def comparer(texte: str) -> str:
        return " ".join(normaliser(texte).replace("’", "'").split()).strip(" .;,:!?")

    # À défaut de citation, retrouver la proposition datée sans mélanger deux jours.
    chercher = extrait is None and plusieurs_jours
    if chercher or (isinstance(extrait, str) and 0 < len(extrait) <= 320):
        morceaux = _propositions(message)
        for morceau in morceaux:
            texte = comparer(morceau)
            if not texte or len(morceau.strip()) > 320 or (not chercher and texte != comparer(extrait)):
                continue
            jours = {_jour_lu(d, jour.year) for d in _JOUR.findall(texte)}
            if (jours or plusieurs_jours) and jours != {jour}:
                if chercher:
                    continue
                raise Refus("La date de l’extrait ne correspond pas au versement. Vérifie la date et la somme ensemble.")
            montants, restes = _montants_du_message(texte)
            if len(montants) != 1 or restes:
                continue
            from app.services.sommes_dictees import chiffres_dans_les_sommes

            contexte = reglements.MONTANTS.sub("", chiffres_dans_les_sommes(texte))
            if re.search(r"[a-z]", contexte) and reglements.centimes(montants[0][0].replace(" ", "")) == montant:
                if not jours:
                    # Une date isolée peut valoir pour le message. Une date donnée
                    # avec une autre somme ne peut pas être empruntée par la citation.
                    for autre in morceaux:
                        partie = comparer(autre)
                        if jour not in {_jour_lu(d, jour.year) for d in _JOUR.findall(partie)}:
                            continue
                        sommes, _ = _montants_du_message(partie)
                        if any(reglements.centimes(n.replace(" ", "")) != montant for n, _ in sommes):
                            raise Refus("La date accompagne une autre somme. Vérifie la date et le montant reçus ensemble.")
                return morceau.strip()
    raise Refus(
        "Le montant ne correspond pas à sa source. Recopie dans extrait_versement la proposition entière "
        "qui précise ce qui a été reçu, avec le montant et sans le solde."
    )


async def verifier_dans_le_fil(
    arguments: dict[str, Any], message: str, session: AsyncSession, fil: str | None, projet: str | None,
) -> None:
    """La même vérification, en sachant quelle facture est visée : ses dates ne sont pas celles du paiement."""
    from app.services.changements import Refus

    dates: set[date] = set()
    if arguments.get("geste") != "annuler" and str(arguments.get("cible") or "").strip():
        try:
            client = await changements_factures._client(session, projet, fil)
            piece = await changements_factures._retrouver({**arguments, "quoi": "facture"}, session, client, fil, paiement=True)
            dates = {piece.issue_date.date(), piece.due_date.date()}
        except Refus:
            pass  # Facture introuvable ou ambiguë : la préparation le dira.
    verifier_demande(arguments, message, dates)


def verifier_demande(arguments: dict[str, Any], message: str, dates_de_la_facture: Collection[date] = ()) -> None:
    """Contrôler la proposition du modèle avant de présenter un montant ou une date.

    Seul ce qui contredit la phrase arrête la carte. Ce que la phrase ne dit pas s'écrit dessus."""
    from app.services.changements import Refus

    if arguments.get("geste") == "annuler":
        return  # Le paiement à retirer se relit en base, pas dans la phrase.
    texte = " ".join(normaliser(message).split())
    references = set(_REFERENCE.findall(texte))
    if references and normaliser(str(arguments.get("cible") or "")) not in references:
        raise Refus("Vérifie le numéro de la facture indiquée avant de préparer le règlement.")
    arguments.pop("_devise_dite", None)
    arguments.pop("_sans_montant", None)
    arguments.pop("_autres_sommes", None)
    arguments.pop("_reste_dit", None)
    arguments.pop("_source_verifiee", None)
    arguments.pop("_sommes_datees", None)
    arguments.pop("_date_a_verifier", None)
    arguments.pop("_message", None)
    arguments.pop("_moitie", None)
    try:
        jour = reglements.jour_du_paiement(arguments.get("date"))
        # « La facture du 1er décembre est payée », « elle réglera le reste le 15 janvier » : ni la date de la
        # facture ni une date à venir ne disent quand l'argent est arrivé. « Hier » et « aujourd'hui », si.
        trouvee = any(_jour_lu(d, jour.year) == jour for d in _JOUR.findall(texte))
        expressions = [d for d in _JOUR.findall(texte) if "hier" in d or "aujourd" in d or _jour_lu(d, jour.year) == jour or not (
            _jour_le_plus_proche(d) in dates_de_la_facture or (not trouvee and _jour_le_plus_proche(d) > date.today()))]
        jours = {_jour_lu(d, jour.year) for d in expressions}
        if jours:
            if jour not in jours:
                raise Refus("La date ne correspond pas à la demande. Vérifie la date du versement.")
        elif jour != date.today() and not re.search(rf"\b(?:{_SEMAINE}|semaine|mois|le (?:\d{{1,2}}|1er)\b)", texte):
            # « Il y a trois jours », « ce week-end », « le jour de Noël » : la personne le vérifie sur la carte.
            arguments["_date_a_verifier"] = True
        montants, restes = _montants_du_message(texte, _au_centime(str(arguments.get("montant"))))
        if len(restes) > 1:
            raise Refus("Deux restes différents sont indiqués. Vérifie le versement.")
        if restes and len(montants) > 1:
            arguments["_reste_dit"] = restes.pop()
        if montants:
            montant = reglements.centimes(arguments.get("montant"))
            sommes = [reglements.centimes(brut.replace(" ", "")) for brut, _ in montants]
            if montant in sommes:
                sommes.remove(montant)
            elif not (re.search(r"\bmoitie\b", texte) and montant in {(n + 1) // 2 for n in sommes}):
                raise Refus("Le montant ne correspond pas à la demande. Vérifie le versement, sans solder la facture.")
            devises = {reglements.devise_de(d) for _, d in montants if d}
            if len(devises) > 1:
                raise Refus("Plusieurs devises sont indiquées. Vérifie la devise de ce versement.")
            if devises:
                arguments["_devise_dite"] = devises.pop()
            if sommes:
                arguments["_autres_sommes"] = sommes
                arguments["_message"] = message
                if jours and "_reste_dit" not in arguments:
                    arguments["_sommes_datees"] = _sommes_datees(message)
            if "extrait_versement" in arguments or len(jours) > 1:
                arguments["_source_verifiee"] = _source_du_versement(
                    message, arguments.get("extrait_versement"), montant, jour, plusieurs_jours=len(jours) > 1,
                )
        elif "montant" in arguments or arguments.get("reglement_integral") is True:
            arguments["_sans_montant"] = True
            arguments["_moitie"] = bool(re.search(r"\bmoitie\b", texte))
        else:
            # Ancien appel sans montant. Ne solder d’office ni une avance ni une facture non réglée.
            if re.search(r"\b(?:pas|jamais|rien) (?:encore |tout )?(?:paye|regle|recu|verse)|\bimpaye|"
                         r"\b(?:demain|(?:va|doit|devrait) (?:me )?(?:payer|regler|verser))\b", texte):
                raise Refus("La demande ne confirme pas de règlement reçu. N’enregistre aucun paiement.")
            if re.search(r"\b(?:acompte|partie|partiel\w*|moitie|avance|euros?|eur|chf|usd|gbp|cad)\b|[€£$%]", texte):
                raise Refus("Quel montant a été reçu ? Demande le montant avant de préparer la carte.")
            arguments["_sans_montant"] = True
    except HTTPException as erreur:
        raise Refus(str(erreur.detail)) from erreur
    except ValueError as erreur:
        raise Refus("Vérifie la date du versement.") from erreur


def _texte(piece: Invoice, jour: date, montant: int, avant: int) -> tuple[str, str, str]:
    from app.services.brouillon_facture import _euros
    from app.services.releve_facturation import nom_du_client

    def prix(n: int) -> str:
        return str(_euros(Decimal(n) / 100, piece.currency))

    total, avoir = reglements.centimes(piece.total_ttc), reglements.avoirs_emis(piece)
    etat = "Payée" if montant == avant else "Partiellement payée"
    return (
        f"Paiement de la facture {piece.invoice_number} de {nom_du_client(piece, piece.contact)}",
        f"Total TTC {prix(total)}" + (f" · Avoir déduit {prix(avoir)}" if avoir else "")
        + f" · Déjà reçu {prix(total - avoir - avant)}\nReste dû {prix(avant)}",
        f"Reçu le {jour:%d/%m/%Y} : {prix(montant)}\n{etat} · Reste dû {prix(avant - montant)}",
    )


def _vue_du_choix(piece: Invoice, avant: int, montant: int, jour: date, extrait: str) -> dict[str, str]:
    from app.services.brouillon_facture import _euros

    return {
        "montant": _euros(Decimal(montant) / 100, piece.currency),
        "date": jour.strftime("%d/%m/%Y"), "extrait": extrait,
        "reste": _euros(Decimal(avant - montant) / 100, piece.currency),
    }


def _choix_possibles(piece: Invoice, avant: int, montant: int, jour: date, arguments: dict[str, Any]) -> dict[str, Any]:
    # Le TTC et le solde avant versement ne sont pas des alternatives. Seules
    # les deux parts interchangeables, chacune datée, justifient un geste de plus.
    parties = {montant, avant - montant}
    sources = [(n, d, extrait) for n, d, extrait in arguments.get("_sommes_datees", []) if n in parties]
    paires = {(n, d) for n, d, _ in sources}
    if len(paires) < 2 or (montant, jour.isoformat()) not in paires:
        return {}
    return {
        uuid4().hex: {"centimes": n, "jour": d, "vue": _vue_du_choix(piece, avant, n, date.fromisoformat(d), extrait)}
        for n, d, extrait in sources
    }


async def _preparer_retrait(arguments: dict[str, Any], session: AsyncSession, projet: str | None, fil: str | None, client: str | None) -> _Carte:
    """« Le chèque est revenu impayé », « je me suis trompée de montant » : le dernier paiement noté, avant et après."""
    from app.services.brouillon_facture import _euros
    from app.services.changements import Refus, _Carte
    from app.services.releve_facturation import nom_du_client

    changements_factures.verifier_champs(arguments.keys() - {"geste", "quoi", "cible", "date", "montant"}, "pour retirer un paiement")
    piece = await changements_factures._retrouver({**arguments, "quoi": "facture"}, session, client, fil, paiement=True, statuts=("partial", "paid"))
    dernier = reglements.dernier_versement(piece)
    dit = _euros(Decimal(dernier.centimes) / 100, piece.currency)
    # Un montant ou une date donnés désignent le paiement à retirer : ils doivent être les siens.
    if (("montant" in arguments and reglements.centimes(arguments["montant"]) != dernier.centimes)
            or ("date" in arguments and reglements.jour_du_paiement(arguments["date"]) != dernier.jour)):
        raise Refus(f"Le dernier paiement noté est de {dit}, le {dernier.jour:%d/%m/%Y}. Seul le dernier se retire : demande si c’est celui-là.")
    avant = round(reglements.reste_du(piece) * 100)
    recu = sum(v.centimes for v in reglements.historique(piece)) - dernier.centimes
    apres = max(0, reglements.centimes(piece.total_ttc) - reglements.avoirs_emis(piece) - recu)
    return _Carte(
        f"Dernier paiement de la facture {piece.invoice_number} de {nom_du_client(piece, piece.contact)}",
        {"id": piece.id, "fil": fil, "projet": projet, "version": piece.updated_at.isoformat(), "client": piece.contact_id},
        avant=f"Reçu le {dernier.jour:%d/%m/%Y} : {dit}\nReste dû {_euros(Decimal(avant) / 100, piece.currency)}",
        apres=f"Paiement retiré\nReste dû {_euros(Decimal(apres) / 100, piece.currency)}",
        a_savoir=["Aucun argent ne bouge : seul ce qui est noté ici change."],
        valeurs={"jour": dernier.jour.isoformat(), "centimes": dernier.centimes},
    )


def _choix_entre_sommes(piece: Invoice, avant: int, sommes: list[int], jour: date, message: str) -> dict[str, Any]:
    """Une ligne par somme dite, avec les mots de la personne. Aucune n'est présélectionnée."""
    def mots(somme: int) -> str:
        for phrase in _propositions(message):
            lus, _ = _montants_du_message(" ".join(normaliser(phrase).split()))
            if somme in [reglements.centimes(n.replace(" ", "")) for n, _ in lus]:
                return phrase.strip()[:320]
        return message.strip()[:320]

    return {uuid4().hex: {"centimes": n, "jour": jour.isoformat(), "vue": _vue_du_choix(piece, avant, n, jour, mots(n))} for n in sommes}


_CHOISIR = "Choisis sur la carte le montant que tu as reçu, puis confirme le paiement."


def verifier_choix(carte: dict[str, Any], choix: str | None) -> None:
    """Avant de consommer la carte, refuser aussi un ancien écran sans choix."""
    cible = carte.get("_cible")
    if isinstance(cible, dict) and cible.get("quoi") == "paiement":
        valeurs = carte.get("_valeurs")
        if not isinstance(valeurs, dict):
            raise HTTPException(422, _CHOISIR)
        options = valeurs.get("choix")
        if (options is not None or choix is not None) and choix not in (options or {}):
            raise HTTPException(422, _CHOISIR)


async def preparer(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.services.changements import Refus, _Carte

    if geste == "annuler":
        projet = perimetre.scope_id if perimetre.scope == "project" else None
        if perimetre.scope == "project" and not projet:
            raise Refus("Dossier introuvable. Aucun paiement accessible.")
        if not str(arguments.get("cible") or "").strip():
            raise Refus("Retrouve la facture avec search_invoices et donne sa référence exacte.")
        client = await changements_factures._client(session, projet, perimetre.conversation_id)
        try:
            return await _preparer_retrait(arguments, session, projet, perimetre.conversation_id, client)
        except HTTPException as erreur:
            raise Refus(str(erreur.detail)) from erreur
    # Ces deux champs appartiennent à la carte et à la réponse de la personne.
    # Un appel du modèle ne peut ni choisir une option, ni en fournir la liste.
    preselection = arguments.keys() & {"choix_versement", "_choix_versement"}
    changements_factures.verifier_champs(
        arguments.keys() - {"geste", "quoi", "cible", "date", *PROPRIETES, *preselection,
                            "_devise_dite", "_sans_montant", "_autres_sommes", "_reste_dit", "_source_verifiee", "_sommes_datees",
                            "_date_a_verifier", "_message", "_moitie"},
        "pour un paiement",
    )
    projet = perimetre.scope_id if perimetre.scope == "project" else None
    if perimetre.scope == "project" and not projet:
        raise Refus("Dossier introuvable. Aucun paiement possible.")
    fil = perimetre.conversation_id
    client = await changements_factures._client(session, projet, fil)
    if not str(arguments.get("cible") or "").strip():
        raise Refus("Retrouve la facture avec search_invoices et donne sa référence exacte.")
    piece = await changements_factures._retrouver({**arguments, "quoi": "facture"}, session, client, fil, paiement=True)
    if raison := reglements.anomalie(piece):
        raise Refus(raison)
    if piece.status == "paid":
        raise Refus("Cette facture est déjà payée. Aucun autre paiement à enregistrer.")
    if piece.status not in reglements.OUVERTES:
        raise Refus("Seule une facture déjà émise peut recevoir un paiement. Aucun brouillon n’a été émis.")
    if arguments.get("_devise_dite", piece.currency) != piece.currency:
        raise Refus("La devise de la demande diffère de celle de la facture. Vérifie le versement.")
    if reglements.soldee_par_avoir(piece):
        raise Refus("Plus rien n’est dû sur cette facture, avoir déduit. Aucun paiement à enregistrer.")
    try:
        avant = reglements.centimes(reglements.reste_du(piece))
        montant = reglements.centimes(arguments["montant"]) if "montant" in arguments else avant
        jour = reglements.jour_du_paiement(arguments.get("date"))
        if arguments.get("_date_a_verifier") and jour < piece.issue_date.date():
            raise Refus("Cette date précède la facture et la personne ne l’a pas donnée. Propose la date du jour ou demande quand l’argent est arrivé.")
        # « La moitié » est un montant : il se vérifie sur la facture, au centime.
        moities = {(n + 1) // 2 for n in (avant, reglements.centimes(piece.total_ttc))} if arguments.get("_moitie") else set()
        if (arguments.get("_sans_montant") or arguments.get("reglement_integral") is True) and montant not in {avant, *moities}:
            raise Refus("Aucun montant n’est précisé. Propose le solde de la facture ou demande le montant reçu.")
        options = {}
        # Si les deux montants sont intervertis, leur somme reste exacte.
        if "_reste_dit" in arguments and arguments["_reste_dit"] != avant - montant:
            raise Refus("Le reste indiqué diffère de celui de la carte. Vérifie le montant effectivement reçu.")
        # Accepter les autres chiffres seulement si la facture explique ces montants. Plus grand que le reste dû,
        # un nombre n'est pas un paiement de cette facture : un numéro de ticket, la somme d'un autre client.
        autres = [n for n in arguments.get("_autres_sommes", []) if n <= avant]
        reperes = {reglements.centimes(piece.total_ttc), avant, avant - montant}
        if len(autres) == len(set(autres)) and montant == avant and (possibles := [n for n in autres if n not in reperes and n < avant]):
            # « 1 008 € de Zoé et 250 € de Paul » : la première somme est exactement ce qui reste dû, l'autre pourrait
            # aussi être un acompte sur cette facture. La personne dit laquelle elle a reçue ici.
            options = _choix_entre_sommes(piece, avant, [montant, *possibles], jour, arguments.get("_message", ""))
        elif autres:
            if len(autres) != len(set(autres)) or not set(autres) <= reperes:
                raise Refus("Vérifie le montant reçu sur cette facture, un paiement à la fois.")
            # Deux nombres différents qui se complètent sont interchangeables par le seul calcul.
            # Il faut soit le reste chiffré, soit la source du versement, dans les deux ordres.
            if avant - montant in autres:
                options = _choix_possibles(piece, avant, montant, jour, arguments)
            if (not options and avant - montant in autres and montant != avant - montant
                    and "_reste_dit" not in arguments and "_source_verifiee" not in arguments):
                raise Refus(
                    "Le reçu et le reste pourraient être intervertis. Rappelle modifier_ou_annuler avec extrait_versement, "
                    "la proposition entière qui indique le paiement reçu, avec cette seule somme. Ne devine pas."
                )
        reglements.verifier(piece, montant, avant)
    except HTTPException as erreur:
        raise Refus(str(erreur.detail)) from erreur
    element, maintenant, ensuite = _texte(piece, jour, montant, avant)
    cible = {"id": piece.id, "fil": fil, "projet": projet, "version": piece.updated_at.isoformat(), "client": piece.contact_id}
    demande = [montant, jour.isoformat()]  # Ce que cet appel voulait noter : un second paiement ne se confond pas avec lui.
    if options:
        # Aucune valeur par défaut, même en cas d’appel direct du moteur.
        avis = ["Le choix du versement proposé automatiquement a été refusé."] if preselection else []
        return _Carte(element, cible, avant=maintenant, a_savoir=[*avis, _CHOISIR],
                      valeurs={"avant": avant, "choix": options, "demande": demande})
    changements_factures.verifier_champs(preselection, "pour un versement sans choix")
    avis = ["Vérifie que la somme indiquée a bien été reçue. Le reste n’est pas enregistré."] if montant < avant else []
    if arguments.get("_date_a_verifier"):
        avis.insert(0, f"Vérifie la date : {jour_en_clair(jour)}.")
    if source := arguments.get("_source_verifiee"):
        avis.insert(0, f"Versement relevé dans « {source} ».")
    return _Carte(element, cible, avant=maintenant, apres=ensuite, a_savoir=avis,
                  valeurs={"jour": jour.isoformat(), "centimes": montant, "avant": avant, "demande": demande})


async def faire(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.routers import invoices
    from app.services.changements import _A_CHANGE, Refus

    async with invoices.reservation_de_carte(session):
        session.expire_all()
        client = await changements_factures._client(session, cible["projet"], cible["fil"])
        piece = await invoices._get_invoice_with_lines(session, cible["id"])
        if not piece or (client and client != piece.contact_id) or piece.contact_id != cible["client"]:
            raise Refus("La facture n’est plus accessible dans ce dossier. Rien n’a été enregistré.")
        if geste == "annuler":
            if piece.updated_at.isoformat() != cible["version"]:
                raise Refus(f"{carte['element']} {_A_CHANGE}")
            await reglements.retirer_dernier(
                session, piece, reglements.Versement(date.fromisoformat(valeurs["jour"]), valeurs["centimes"]))
            return f"{carte['element']} : paiement retiré. {carte['apres'].splitlines()[-1]}."
        avant = valeurs["avant"]
        # Un avoir émis depuis la carte change le reste dû sans toucher à la facture : l'enregistrement le relit.
        if piece.updated_at.isoformat() != cible["version"] or avant != round(reglements.reste_du(piece) * 100):
            raise Refus(f"{carte['element']} {_A_CHANGE}")
        option = None
        if "choix" in valeurs:
            option = valeurs["choix"].get(carte.get("_versement_choisi"))
            if not option:
                raise Refus(_CHOISIR)
        retenu = option or valeurs
        jour = reglements.jour_du_paiement(retenu["jour"])
        montant = retenu["centimes"]
        element, maintenant, ensuite = _texte(piece, jour, montant, avant)
        if (element, maintenant) != (carte["element"], carte["avant"]):
            raise Refus(f"{carte['element']} {_A_CHANGE}")
        if option:
            vue = option["vue"]
            if _vue_du_choix(piece, avant, montant, jour, vue["extrait"]) != vue:
                raise Refus(f"{carte['element']} {_A_CHANGE}")
        elif ensuite != carte["apres"]:
            raise Refus(f"{carte['element']} {_A_CHANGE}")
        await reglements.enregistrer(session, piece, jour, montant, avant)
        return f"{element} enregistré. {ensuite}"
