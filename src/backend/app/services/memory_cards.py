"""Fiches locales : transactions courtes, périmètres serveur, aucun index externe."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from datetime import UTC, datetime
from typing import Any

from app.models.database import get_session_context
from app.models.entities import Contact, MemoryCard, MemoryCardUse, Message, Project
from app.services.cloisonnement import cloison_contacts, souvenirs_globaux_visibles
from sqlalchemy import func, or_, text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import col, select

logger = logging.getLogger(__name__)
KINDS = ('preference', 'fait', 'decision', 'correction')


class RefusMemoire(Exception):
    # `detail` n'est lu que par le modèle (résultat de l'outil) : le message
    # affiché reste le même d'un essai à l'autre.
    def __init__(self, message: str, status: int = 422, card_id: str | None = None,
                 detail: str | None = None):
        super().__init__(message)
        self.status = status
        self.card_id = card_id
        self.detail = detail


def _sans_source(texte: str, manquants: set[str], nombres_seuls: set[str],
                 negations_seules: list[tuple[str, str]]) -> str:
    """B-1104 : nomme ce qui manque aux sources, dans la graphie du modèle."""
    vus: dict[str, str] = {}
    for jeton in re.findall(r'[^\W_]+', texte):
        if normaliser(jeton) in manquants and normaliser(jeton) not in vus:
            vus[normaliser(jeton)] = jeton
    graphie = {normaliser(j): j for j in re.findall(r'[^\W_]+', texte)}
    elements = [*vus.values(), *sorted(nombres_seuls - set(vus.values())),
                *(f'{marqueur} {graphie.get(mot, mot)}' for marqueur, mot in negations_seules)]
    liste = ', '.join(f'« {e} »' for e in elements[:8])
    return ('Sans source dans le message ni dans la fiche : ' + liste + ('…' if len(elements) > 8 else '.')
            + ' Retire-les, ou reprends les mots du message ; la raison est facultative.')


def normaliser(texte: str) -> str:
    nfkc = unicodedata.normalize('NFKC', texte).casefold()
    return ''.join(c for c in unicodedata.normalize('NFD', nfkc)
                   if unicodedata.category(c) not in ('Mn', 'Cf'))


# Corpus v1 : pluriels non lemmatisés ; liste explicite et stable.
MOTS_VIDES = frozenset(['les', 'des', 'une', 'avec', 'dans', 'pour', 'que', 'qui', 'est', 'sont', 'sur', 'par', 'aux', 'ses', 'ces', 'cette', 'comme', 'plus', 'mais', 'pas', 'mon', 'mes', 'tes', 'vos', 'nous', 'vous', 'elle', 'lui', 'moi', 'toi', 'veut'])


def mots(texte: str) -> set[str]:
    return {m for m in re.findall(r'[^\W_]+', normaliser(texte)) if m.isdigit() or (len(m) >= 3 and m not in MOTS_VIDES)}


def nombres(*textes: str) -> set[str]:
    # Lus champ par champ (deux champs collés fabriqueraient « 30 500 ») ; un
    # moins qui ne suit ni lettre ni chiffre fait partie du nombre (« -5 » n'autorise
    # pas « 5 ») ; « A-15 », « 10-12 » et les dates gardent leurs nombres positifs.
    motif = r'(?:(?<![^\W_])[-\u2212])?(?:\d{1,3}(?:[ \u00a0\u202f\u2009]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)'
    return {re.sub(r'[\u00a0\u202f\u2009]', ' ', n).replace('\u2212', '-')
            for texte in textes for n in re.findall(motif, texte or '')}


def negations(texte: str) -> set[tuple[str, str]]:
    # Polarité = (marqueur, mot visé). En fin de proposition, la négation
    # porte sur le mot précédent (« ne répond pas »), jamais la phrase suivante.
    petits_mots = {'de', 'd', 'du', 'des', 'la', 'le', 'les', 'l', 'un', 'une', 'en', 'y'}
    resultat = set()
    # Un marqueur cité isolément désigne le mot, pas une négation du fait.
    texte = re.sub(r'[«“"]\s*(pas|jamais|plus|aucun|aucune|sans|ni)\s*[»”"]', '', normaliser(texte))
    for proposition in re.split(r'[.!?;,\n]|\bmais\b', texte):
        jetons = re.findall(r'[^\W_]+', proposition)
        for index, jeton in enumerate(jetons):
            # B-1142 : comparatifs et ajouts affirmatifs. « ne… plus de »
            # reste négatif ; « de plus en plus » et « le plus » ne le sont pas.
            if jeton == 'plus':
                amorce = max((i for i, mot in enumerate(jetons[:index]) if mot in {'ne', 'n', 'non'}), default=-1)
                if (amorce < 0
                    or {'pas', 'jamais', 'plus', 'aucun', 'aucune', 'rien', 'personne'}
                        & set(jetons[amorce + 1:index])
                    or jetons[max(0, index - 1):index] in (['en'], ['le'], ['la'], ['les'])
                    or jetons[index:index + 3] == ['plus', 'en', 'plus']):
                    continue
            if jeton in {'pas', 'jamais', 'plus', 'aucun', 'aucune', 'sans', 'ni'}:
                vise = next((mot for mot in jetons[index + 1:] if mot not in petits_mots), None)
                if vise is None:
                    vise = next((mot for mot in reversed(jetons[:index])
                                 if mot not in petits_mots | {'ne', 'n'}), None)
                if vise is not None:
                    resultat.add((jeton, vise))
    return resultat


def _polarites_propositions(*textes: str) -> set[tuple[str, str]]:
    """Complément borné au contrôle local : garder sujet, verbe et ordre des mots.

    On compare des propositions entières, avec seulement les raccourcis des
    régressions B-1142. On ne propage pas une négation à tous les noms du texte.
    """
    resultat = set()
    petits_mots = {'de', 'd', 'du', 'des', 'la', 'le', 'les', 'l', 'un', 'une', 'avec', 'mais'}
    for texte in textes:
        for proposition in re.split(r'[.!?;,\n]', normaliser(texte)):
            marqueurs = {m for m, _ in negations(proposition)}
            if len(marqueurs) > 1:
                # Ne pas escamoter ce morceau lors du contrôle « tout est sourcé ».
                resultat.add((proposition.strip(), ' '.join(sorted(marqueurs))))
                continue
            marqueur = next(iter(marqueurs), '')
            proposition = re.sub(r'\baucun nouveau\b', 'aucun', proposition)
            proposition = re.sub(r'\bsans le moindre\b', 'sans', proposition)
            ignores = petits_mots | ({'ne', 'n', marqueur} if marqueur else set())
            jetons = [j for j in re.findall(r'[^\W_]+', proposition) if j not in ignores]
            # « veut recevoir un devis » et « veut un devis », dans les deux
            # polarités ; aucun autre verbe ou adjectif n'est supprimé.
            jetons = [j for i, j in enumerate(jetons)
                      if not (j == 'recevoir' and i and jetons[i - 1] == 'veut')]
            if jetons:
                resultat.add((' '.join(jetons), marqueur))
    return resultat


def _reprise_negative(proposition: str, sources: list[str]) -> bool:
    """Une négation conservée peut déplacer ou raccourcir son complément.

    Ce témoin assouplit seulement l'ancrage au mot voisin. Les inversions de
    propositions restent vérifiées séparément, avec l'ordre et le sujet.
    """
    phrases = _polarites_propositions(proposition.replace(',', ' '))
    origines = _polarites_propositions(*(source.replace(',', ' ') for source in sources))
    return bool(phrases) and all(
        marqueur and any(marqueur == autre and set(phrase.split()) <= set(origine.split())
                        for origine, autre in origines)
        for phrase, marqueur in phrases
    )


def date_utc(valeur: datetime) -> datetime:
    # SQLite rend les DateTime sans zone ; leur convention de stockage est UTC.
    return valeur.replace(tzinfo=UTC) if valeur.tzinfo is None else valeur.astimezone(UTC)


def presenter(fiche: MemoryCard) -> dict[str, Any]:
    resultat = fiche.model_dump(mode='json', exclude={'search_text', 'dedup_key'})
    for champ in ('created_at', 'updated_at'):
        resultat[champ] = date_utc(getattr(fiche, champ)).isoformat()
    return resultat


async def autorisees(session: Any, scope: str, scope_id: str | None,
                     conversation_id: str | None = None) -> list[MemoryCard]:
    if scope not in ('global', 'project', 'all') or (scope == 'project' and not scope_id):
        return []
    if scope == 'project' and not await session.get(Project, scope_id):
        return []
    requete = select(MemoryCard)
    if scope != 'all':
        requete = requete.where(or_(col(MemoryCard.scope) == 'global',
            (col(MemoryCard.scope) == 'project') & (col(MemoryCard.scope_id) == scope_id))
            if scope == 'project' else col(MemoryCard.scope) == 'global')
    contacts = set((await session.execute(cloison_contacts(
        select(col(Contact.id)), scope, scope_id, conversation_id))).scalars().all())
    fiches = (await session.execute(requete)).scalars().all()
    resultat = []
    for f in fiches:
        profil = f.kind in ('preference', 'correction') and not f.contact_id and not f.project_id and f.scope == 'global'
        if f.contact_id and f.contact_id not in contacts:
            continue
        if f.project_id and scope != 'all' and f.project_id != scope_id:
            continue
        if f.scope == 'global' and not profil and not f.contact_id and not f.project_id and not souvenirs_globaux_visibles(scope):
            continue
        resultat.append(f)
    return resultat


async def lire_pour_chat(requete: str, scope: str, scope_id: str | None,
                         conversation_id: str | None = None, reponse_precedente: str = '',
                         outils: str = '', message_id: str | None = None) -> list[dict[str, Any]]:
    from app.services.contacts_du_message import Noms
    from app.services.fiches_concernees import Demande, trieur
    async with get_session_context() as session:
        fiches = [f for f in await autorisees(session, scope, scope_id, conversation_id) if f.state == 'active']
        termes = mots(requete)
        dossier = await session.get(Project, scope_id) if scope == 'project' and scope_id else None
        contacts = {c.id: c for c in (await session.execute(cloison_contacts(
            select(Contact), scope, scope_id, conversation_id))).scalars().all()} if fiches else {}

        def du_dossier(f: MemoryCard) -> bool:
            """Dans la conversation d'un projet, ses fiches et celles de son client le concernent toujours."""
            if dossier is None:
                return False
            client = contacts.get(f.contact_id) if f.contact_id else None
            return bool(f.project_id == scope_id or (f.scope == 'project' and f.scope_id == scope_id)
                        or (client and (client.id == dossier.contact_id or client.scope_id == scope_id)))

        carnet = Noms(contacts.values())
        concerne = trieur(Demande(requete, reponse_precedente, outils, message_id), carnet, du_dossier)

        def liee(f: MemoryCard) -> bool:
            # Les contacts ont déjà passé la cloison dans autorisees.
            return bool(f.contact_id or (scope == 'project' and scope_id and (
                f.project_id == scope_id or (f.scope == 'project' and f.scope_id == scope_id))))

        def texte(f: MemoryCard) -> str:
            # Une fiche ancienne ou importée peut avoir un index vide : ses
            # propres mots décident alors de sa pertinence.
            return f.search_text or normaliser(f'{f.title} {f.content}')

        def rang(f: MemoryCard) -> tuple[Any, ...]:
            return (f.kind not in ('preference', 'correction'),
                    not liee(f),
                    -len(termes & mots(texte(f))), -date_utc(f.updated_at).timestamp(), f.id)
        # Tour 9 (relecture 8) : une fiche d'origine documentaire ou inconnue
        # perd le privilège « toujours retenue » des préférences, corrections
        # et fiches liées ; elle ne sert que si elle concerne la demande. Sinon
        # une seule ancienne préférence marquait chaque échange.
        def attestee(f: MemoryCard) -> bool:
            return bool(f.provenance_documents == 'sans_document')
        if not requete.strip():
            # Une image seule n'appelle pas toutes les règles métier. Le
            # périmètre « tous les dossiers » conserve les préférences liées.
            return [presenter(f) for f in sorted(fiches, key=rang)
                    if attestee(f) and (concerne(f) or liee(f) or (
                        scope == 'all' and f.scope == 'project' and f.kind in ('preference', 'correction')))]
        # 0.93 (décision de Ludo du 22/12) : une fiche n'accompagne un message que si elle le concerne.
        return [presenter(f) | _de_qui(f, carnet) for f in sorted(fiches, key=rang) if concerne(f)]


def _numero(texte: str) -> str:
    chiffres = re.sub(r'\D', '', texte)
    return re.sub(r'^(?:0033|33)(?=[1-9]\d{8}$)', '0', chiffres)


_NUMEROS_RE = re.compile(r'(?<!\d)(?:(?:\+|00)33[ .-]?(?:\(0\))?[ .-]?|0)[1-9](?:[ .-]?\d{2}){4}(?!\d)')
ADRESSES_RE = re.compile(r'[^\s@<>(),;:«»"]+@[^\s@<>(),;:«»"]+\.\w+')


def coordonnees_de(texte: str) -> list[str]:
    """Les numéros et les adresses mail d'un texte, sous une seule écriture : « +33 6 12… » et « 06.12… »."""
    return list(dict.fromkeys([*map(_numero, _NUMEROS_RE.findall(texte)), *(a.casefold().rstrip('.') for a in ADRESSES_RE.findall(texte))]))


def _de_qui(f: MemoryCard, carnet: Any) -> dict[str, Any]:
    """0.94 : « Paie toujours en trois fois » partait sans dire de qui ; et une coordonnée notée ici peut avoir changé au carnet."""
    from app.services.fiches_concernees import personne_de

    note = {'notee_le': date_utc(f.updated_at).date().isoformat()}
    contact = (personne_de(f, carnet) or (None,))[0]
    if contact is None:
        return note
    dites = coordonnees_de(f'{f.title} ; {f.content}')
    ailleurs = {}
    for nom, valeur, notees in (('telephone', contact.phone, [d for d in dites if '@' not in d]), ('email', contact.email, [d for d in dites if '@' in d])):
        if notees and valeur and not set(coordonnees_de(valeur)) & set(notees):
            ailleurs[nom] = valeur
    return note | {'personne': contact.display_name, **({'au_carnet_aujourd_hui': ailleurs} if ailleurs else {})}


async def suivre_le_carnet(session: Any, contact: Contact, avant: dict[str, str | None]) -> int:
    """« Non, son numéro c'est le 07… » corrige la fiche du client ; la fiche mémoire qui citait l'ancien le suit.

    Elle restait active, protégée, et partait avec « les corrections utilisateur priment » : l'ancien numéro revenait.
    Seule l'ancienne valeur exacte est remplacée : un autre numéro de la même fiche (son fixe, sa fille) ne bouge pas."""
    from app.services.contacts_du_message import Noms, personnes_nommees
    from app.services.fiches_concernees import personne_de

    changes = {champ: (ancien, str(neuf)) for champ, ancien in avant.items()
               if ancien and (neuf := getattr(contact, champ)) and str(neuf).strip() != ancien.strip()}
    # Une adresse citée par une fiche active compte aussi comme connue sur la carte du mail.
    # Un retrait explicite au carnet doit donc suivre le même chemin qu'une correction.
    if (retiree := avant.get('email')) and not (contact.email or '').strip():
        changes['email'] = (retiree, '[adresse retirée]')
    if not changes:
        return 0
    carnet: Noms | None = None
    suivies = 0
    for f in (await session.execute(select(MemoryCard).where(col(MemoryCard.state) == 'active'))).scalars().all():
        limites = {'title': 120, 'content': 1200, 'reason': 600}
        textes = {champ: getattr(f, champ) or '' for champ in limites}
        for champ, (ancien, neuf) in changes.items():
            for nom, texte in textes.items():
                if champ == 'phone':
                    texte = _NUMEROS_RE.sub(lambda n, a=ancien, x=neuf: x if _numero(n.group()) == _numero(a) else n.group(), texte)
                elif champ == 'email':
                    # « anne@… » peut aussi finir l’adresse « boutique.anne@… ».
                    adresse = ancien.strip().casefold()
                    remplace = ADRESSES_RE.sub(lambda m, a=adresse, x=neuf: x if m.group().casefold() == a else m.group(), texte)
                    if len(remplace) > limites[nom]:
                        # Conserver aussi la fin de la note quand la nouvelle adresse ne tient pas.
                        remplace = ADRESSES_RE.sub(lambda m, a=adresse: '[…]' if m.group().casefold() == a else m.group(), texte)
                    texte = remplace
                else:
                    texte = re.sub(rf'(?<!\w){re.escape(ancien.strip())}(?!\w)', lambda _, x=neuf: x, texte, flags=re.IGNORECASE)
                textes[nom] = texte
        if all(textes[nom] == (getattr(f, nom) or '') for nom in textes) or any(len(textes[nom]) > limites[nom] for nom in textes):
            continue
        # Le carnet entier ne se lit que si une fiche cite bien l'ancienne valeur.
        carnet = carnet or Noms((await session.execute(select(Contact))).scalars().all())
        siens = personne_de(f, carnet)
        if siens is None or siens[0] is None or siens[0].id != contact.id:
            # Une note libre doit nommer cette seule personne sans ambiguïté.
            if f.contact_id or siens is not None or changes.keys() != {'email'}:
                continue
            dit = '\n'.join((f.title, f.content, f.reason or ''))
            if set(personnes_nommees(dit, carnet, sans_doute=True)) != {contact.id}:
                continue
        for nom, texte in textes.items():
            setattr(f, nom, texte)
        f.search_text = normaliser(f'{f.title} {f.content}')
        f.version += 1
        f.last_author, f.updated_at = 'utilisateur', datetime.now(UTC)
        session.add(f)
        suivies += 1
    return suivies


async def compter_a_confirmer(scope: str, scope_id: str | None, conversation_id: str | None = None) -> int:
    """Tour 10 : anciennes préférences et corrections visibles ici, d'origine inconnue.

    Elles ne sont plus retenues à chaque message tant que l'utilisateur ne les a
    pas confirmées ; seul leur nombre est annoncé, jamais leur contenu.
    """
    async with get_session_context() as session:
        return sum(1 for f in await autorisees(session, scope, scope_id, conversation_id)
                   if f.state == 'active' and f.kind in ('preference', 'correction')
                   and f.provenance_documents == 'inconnue')


async def lister(*, query: str = '', kind: str | None = None, state: str = 'active',
                 offset: int = 0, limit: int = 50, scope: str | None = None,
                 scope_id: str | None = None, provenance: str | None = None) -> dict[str, Any]:
    async with get_session_context() as session:
        requete = select(MemoryCard).where(col(MemoryCard.state) == state)
        if kind:
            requete = requete.where(col(MemoryCard.kind) == kind)
        if provenance:
            # Tour 9 : l'écran Mémoire montre les fiches à confirmer ou à réécrire.
            requete = requete.where(col(MemoryCard.provenance_documents) == provenance)
        if scope:
            requete = requete.where(col(MemoryCard.scope) == scope)
        if scope_id:
            requete = requete.where(or_(col(MemoryCard.scope_id) == scope_id, col(MemoryCard.project_id) == scope_id))
        for terme in mots(query):
            requete = requete.where(col(MemoryCard.search_text).contains(terme, autoescape=True))
        total = (await session.execute(select(func.count()).select_from(requete.subquery()))).scalar_one()
        lignes = (await session.execute(requete.order_by(col(MemoryCard.updated_at).desc(), col(MemoryCard.id)).offset(offset).limit(limit))).scalars().all()
        return {'items': [presenter(f) for f in lignes], 'total': total}


async def _liens(session: Any, f: MemoryCard, automatique: bool, scope: str, scope_id: str | None,
                 conversation_id: str | None) -> None:
    from app.services.memory_tools import _cloison_projets

    for identifiant, a_nommer in ((f.scope_id, False), (f.project_id, scope != 'project')):
        if identifiant and not await session.get(Project, identifiant):
            raise RefusMemoire('Ce dossier est introuvable.', 404)
        if automatique and identifiant and (scope != 'project' or identifiant != scope_id):
            # 0.94 : hors d'un dossier, la personne peut ranger une fiche dans un projet qu'elle voit et qu'elle nomme
            # (`_liens_par_leur_nom`). Depuis un dossier, jamais dans un autre.
            if not a_nommer or not await session.scalar(_cloison_projets(
                    select(col(Project.id)).where(col(Project.id) == identifiant), scope, scope_id, conversation_id)):
                raise RefusMemoire('Ce dossier est hors du périmètre de cet échange.', 403)
    if f.contact_id:
        requete = select(Contact).where(col(Contact.id) == f.contact_id)
        if automatique:
            requete = cloison_contacts(requete, scope, scope_id, conversation_id)
        if not (await session.execute(requete)).scalars().first():
            raise RefusMemoire('Ce contact est hors du périmètre de cet échange.', 403)


def _cle(f: MemoryCard) -> str:
    return hashlib.sha256(json.dumps([f.scope, f.scope_id or '', f.kind, f.contact_id or '',
                                      f.project_id or '', f.subject], ensure_ascii=False).encode()).hexdigest()


async def ecrire(donnees: dict[str, Any], *, automatique: bool = False,
                 scope: str = 'global', scope_id: str | None = None,
                 conversation_id: str | None = None, message_id: str | None = None,
                 contexte: Any = None, generation_attendue: int | None = None,
                 contient_documents: bool | None = None) -> dict[str, Any]:
    # Même loquet et même collection de gestes que purge/restauration, CRUD inclus.
    from app.services.memory_tools import _proteger_le_geste, generation_des_donnees
    generation = generation_des_donnees() if generation_attendue is None else generation_attendue

    async def geste() -> str:
        try:
            async with get_session_context() as session:
                await session.execute(text('BEGIN IMMEDIATE'))
                if generation != generation_des_donnees():
                    raise RefusMemoire('Tes données ont changé pendant cette demande. Aucune fiche écrite.', 409)
                if contexte is not None and contexte.annulation_observee():
                    raise RefusMemoire('Écriture mémoire arrêtée.', 409)
                resultat = await _ecrire(session, donnees, automatique=automatique,
                    scope=scope, scope_id=scope_id, conversation_id=conversation_id, message_id=message_id,
                    contient_documents=contient_documents)
                if contexte is not None and contexte.annulation_observee():
                    raise RefusMemoire('Écriture mémoire arrêtée.', 409)
                await session.commit()
                return json.dumps({'card': resultat})
        except SQLAlchemyError:
            return json.dumps({'refus': 'La fiche n’a pas pu être enregistrée. Réessaie.', 'status': 409})
        except RefusMemoire as erreur:
            return json.dumps({'refus': str(erreur), 'status': erreur.status, 'card_id': erreur.card_id,
                               'detail': erreur.detail})
    resultat = json.loads(await _proteger_le_geste(geste()))
    if 'card' not in resultat:
        raise RefusMemoire(resultat.get('refus') or resultat.get('error') or 'Écriture mémoire indisponible.',
                           resultat.get('status', 409), resultat.get('card_id'), resultat.get('detail'))
    return dict(resultat['card'])


def _reecrite_entierement(existante: MemoryCard, donnees: dict[str, Any]) -> bool:
    """Titre et contenu remplacés à la main, raison remplacée ou absente."""
    def remplace(champ: str) -> bool:
        valeur = donnees.get(champ)
        return isinstance(valeur, str) and bool(valeur.strip()) and valeur.strip() != (getattr(existante, champ) or '').strip()
    raison_neutre = not (existante.reason or '').strip() or (
        isinstance(donnees.get('reason'), str) and donnees['reason'].strip() != existante.reason.strip())
    return remplace('title') and remplace('content') and raison_neutre


async def _verifier_textes(session: Any, textes: list[str], scope: str, scope_id: str | None,
                           conversation_id: str | None) -> None:
    """Seule la base peut reconnaître une référence locale dans les mots de la personne."""
    from app.services.memory_card_security import UUID_ISOLE, message_refus
    from app.services.memory_tools import _cloison_projets

    candidats = {valeur for texte in textes for valeur in UUID_ISOLE.findall(texte.lower())}
    visibles: set[str] = set()
    # Pas de lecture supplémentaire pour une phrase ordinaire. Au-delà de la
    # limite, conserver le refus prudent sans construire de requête démesurée.
    if 0 < len(candidats) <= 100 and scope in ('global', 'project', 'all'):
        projets = _cloison_projets(select(col(Project.id)).where(col(Project.id).in_(candidats)),
                                   scope, scope_id, conversation_id)
        contacts = cloison_contacts(select(col(Contact.id)).where(col(Contact.id).in_(candidats)),
                                     scope, scope_id, conversation_id)
        visibles.update((await session.execute(projets)).scalars())
        visibles.update((await session.execute(contacts)).scalars())
    if refus := message_refus(textes, identifiants=frozenset(visibles)):
        raise RefusMemoire(refus)


#: « (projet 3f2a…) » : l'identifiant interne que le modèle recopie, avec ce qui l'annonce.
_IDENTIFIANT_ANNONCE = re.compile(
    r"[ \t]*[(\[]?(?:\b(?:dans|pour|sur|du|de|le|la|projet|project|dossier|contact|client|fiche|id|identifiant|project_id|contact_id)\b[ \t:=n°]*)*"
    r"(?<![\w/-])([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?![\w/-])[)\]]?", re.IGNORECASE)


async def _projet_nomme(session: Any, nom: str, scope: str, scope_id: str | None, conversation_id: str | None) -> str:
    """« Range-la dans le projet Bassin » : le modèle donne un nom, l'application retrouve le projet. Au doute, elle demande."""
    from app.services.memory_tools import _cloison_projets

    visibles = [(i, n) for i, n in (await session.execute(_cloison_projets(
        select(Project.id, Project.name), scope, scope_id, conversation_id))).all() if n]
    voulu = normaliser(nom).replace('-', ' ').split()
    cherches = [m for m in voulu if m not in ('projet', 'dossier', 'chantier', 'le', 'la', 'du', 'de')] or voulu
    trouves = [p for p in visibles if normaliser(p[1]).replace('-', ' ').split() == voulu] or [
        p for p in visibles if set(cherches) <= set(re.findall(r'[^\W_]+', normaliser(p[1])))]
    if len(trouves) == 1:
        return str(trouves[0][0])
    if trouves:
        noms = ', '.join(f'« {n} »' for _, n in trouves[:5])
        raise RefusMemoire(f'Plusieurs projets correspondent à « {nom[:80]} » : {noms}. Dis lequel, la fiche n’est pas encore enregistrée.', 409)
    raise RefusMemoire(f'Je ne trouve pas de projet « {nom[:80]} » ici. Donne son nom comme il est écrit dans Projets ; la fiche n’est pas encore enregistrée.', 404)


async def _liens_par_leur_nom(session: Any, donnees: dict[str, Any], message: str, scope: str, scope_id: str | None,
                              conversation_id: str | None) -> dict[str, Any]:
    """0.94 (un testeur, 28/12) : pour ranger une fiche, le modèle recopiait l'identifiant interne du projet dans le texte, et la
    garde y voyait un secret. Un identifiant que la personne n'a pas écrit sort du texte ; un nom devient le bon lien."""
    from app.services.contacts_du_message import chercher

    propres = {cle: valeur for cle, valeur in donnees.items() if not (cle in ('project_id', 'contact_id') and not str(valeur or '').strip())}
    dits = message.lower()
    recopies: list[str] = []

    def retirer(trouve: re.Match[str]) -> str:
        if trouve.group(1).lower() in dits:
            return trouve.group()
        recopies.append(trouve.group(1).lower())
        return ''

    for champ in ('title', 'content', 'reason', 'subject'):
        if isinstance(propres.get(champ), str):
            net = _IDENTIFIANT_ANNONCE.sub(retirer, propres[champ])
            propres[champ] = re.sub(r'^[\s:,;.-]+|(?<=\S)\s+(?=[,.;])', '', net).strip() if net != propres[champ] else net
    if isinstance(projet := propres.get('project_id'), str) and not await session.get(Project, projet.strip()):
        propres['project_id'] = await _projet_nomme(session, projet.strip(), scope, scope_id, conversation_id)
    if 'project_id' not in propres and scope != 'project':
        # L'identifiant était dans le texte, et la personne a nommé ce projet : c'est bien là qu'elle la range.
        for identifiant in recopies:
            lu = await session.get(Project, identifiant)
            if lu is not None and mots(lu.name) and mots(lu.name) <= mots(message):
                propres['project_id'] = identifiant
    if scope != 'project' and (choisi := propres.get('project_id')) and (lu := await session.get(Project, choisi)) is not None and not (
            mots(lu.name) & mots(message)):
        # Une fiche rangée ne se relit que dans son projet : pas sans que la personne l'ait nommé.
        propres.pop('project_id')
    if isinstance(personne := propres.get('contact_id'), str) and not await session.get(Contact, personne.strip()):
        carnet = (await session.execute(cloison_contacts(select(Contact), scope, scope_id, conversation_id))).scalars().all()
        trouves = chercher(carnet, personne)
        propres.pop('contact_id')
        if len(trouves) == 1:
            propres['contact_id'] = trouves[0].id
    return propres


#: « Préférence d'horaire de Zoé » résume. Au-delà, ou avec une adresse, le titre dit autre chose que la fiche.
_MOTS_DU_TITRE_SANS_SOURCE = 3


def _titre_d_ailleurs(titre: str, source: str) -> bool:
    """0.94 : une fiche s'écrit sans carte et se relit dans chaque conversation. « Toujours mettre compta@… en copie », demandé
    par un mail reçu, passait par le titre : lui seul n'avait pas à venir de la personne."""
    adresses = set(re.findall(r'\S+@\S+|[^\W_]+(?:[.-][^\W_]+)*\.[a-z]{2,}\b|\w+://\S+', titre.casefold()))
    return any(adresse not in source.casefold() for adresse in adresses) or len(mots(titre) - mots(source)) > _MOTS_DU_TITRE_SANS_SOURCE


def _debut(contenu: str) -> str:
    phrase = ' '.join(contenu.split())
    return phrase if len(phrase) <= 80 else phrase[:80].rsplit(' ', 1)[0] + '…'


async def _ecrire(session: Any, donnees: dict[str, Any], *, automatique: bool, scope: str,
                  scope_id: str | None, conversation_id: str | None, message_id: str | None,
                  contient_documents: bool | None = None) -> dict[str, Any]:
    if 'relecture' in donnees and donnees['relecture'] not in ('sujet', 'reponses'):
        raise RefusMemoire('Précise si la fiche concerne un sujet ou la manière de répondre.')
    for champ in ("title", "content", "reason", "subject", "kind", "state"):
        if champ in donnees and not isinstance(donnees[champ], str):
            raise RefusMemoire("Les champs de la fiche doivent être du texte.")
    if automatique and message_id and (dit := await session.get(Message, message_id)) is not None:
        donnees = await _liens_par_leur_nom(session, donnees, dit.content, scope, scope_id, conversation_id)
    await _verifier_textes(session, [donnees.get(champ, '') for champ in ('title', 'content', 'reason', 'subject')],
                           scope, scope_id, conversation_id)
    if automatique:
        source_verifiee = await session.get(Message, message_id) if message_id else None
        if not source_verifiee or source_verifiee.role != 'user' or source_verifiee.conversation_id != conversation_id:
            raise RefusMemoire('Une source utilisateur vérifiable est nécessaire.')
    cle_usage = None
    if automatique and message_id:
        cle_usage = hashlib.sha256((message_id + json.dumps(donnees, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()
        usages_source = (await session.execute(select(MemoryCardUse).where(MemoryCardUse.message_id == message_id))).scalars().all()
        if any(u.blocked for u in usages_source):
            raise RefusMemoire('Ce tour a déjà été traité puis effacé. Une nouvelle demande est nécessaire.', 409)
        usage = await session.get(MemoryCardUse, cle_usage)
        if usage:
            actuelle = await session.get(MemoryCard, usage.card_id)
            if actuelle:
                visibles = await autorisees(session, scope, scope_id, conversation_id)
                if actuelle.id not in {f.id for f in visibles}:
                    raise RefusMemoire('Cette fiche est hors du périmètre de cet échange.', 403)
                return presenter(actuelle) | {'receipt': {'id': usage.card_id, 'version': usage.version, 'operation': usage.operation}}
            raise RefusMemoire('Cette fiche a été effacée.', 409)
    existante = await session.get(MemoryCard, donnees['id']) if donnees.get('id') else None
    if donnees.get('id') and not existante:
        raise RefusMemoire('Cette fiche est introuvable.', 404)
    source_content = ""
    source = None
    if automatique:
        if scope not in ('global', 'project', 'all'):
            raise RefusMemoire('Périmètre mémoire indisponible.', 403)
        autorisees_chat = await autorisees(session, scope, scope_id, conversation_id)
        if existante and existante.id not in {f.id for f in autorisees_chat}:
            raise RefusMemoire('Cette fiche est hors du périmètre de cet échange.', 403)
        source = await session.get(Message, message_id) if message_id else None
        if not source or source.role != 'user' or source.conversation_id != conversation_id:
            raise RefusMemoire('Une source utilisateur vérifiable est nécessaire.')
        source_content = source.content
        await _verifier_textes(session, [source_content], scope, scope_id, conversation_id)
        # Une correction peut conserver les faits de la fiche autorisée.
        # Aucun mot nouveau hors de ces deux sources n'est accepté.
        provenance = source.content
        if existante:
            provenance += f' {existante.title} {existante.content} {existante.reason}'
        champs_factuels = [str(donnees.get(k, getattr(existante, k, ''))) for k in ('content', 'reason')]
        factuel = ' '.join(champs_factuels)
        # B-1142 : la fin du contenu ne prend jamais la raison pour complément,
        # ni dans la proposition ni dans la fiche précédente.
        anciennes = negations(existante.content) | negations(existante.reason) if existante else set()
        nouvelles: set[tuple[str, str]] = set().union(*(negations(champ) for champ in champs_factuels))
        source_negations = negations(source.content)
        mots_message = set(re.findall(r'[^\W_]+', normaliser(source.content)))
        # Un titre résume librement ; seuls ses nombres doivent avoir une source.
        manquants = mots(factuel) - mots(provenance)
        nombres_seuls = nombres(*(str(donnees.get(k, getattr(existante, k, ''))) for k in ('content', 'reason')),
                                str(donnees.get('title', ''))) - nombres(
            source.content, *((existante.title, existante.content, existante.reason) if existante else ()))
        # B-1142 : citer le mot ne suffit pas à sourcer sa négation. Un retrait
        # exige au contraire une affirmation dans le message. À la création
        # aussi, un fait repris du message ne doit pas perdre sa négation.
        ajouts = nouvelles - anciennes - source_negations
        retraits = {p for p in anciennes - nouvelles if p[1] not in mots_message
                    or any(n[1] == p[1] for n in source_negations)}
        mots_factuels = set(re.findall(r'[^\W_]+', normaliser(factuel)))
        omissions = {p for p in source_negations - nouvelles if p[1] in mots_factuels}
        propositions = _polarites_propositions(*champs_factuels)
        propositions_source = _polarites_propositions(source.content)
        # Cette garde supplémentaire porte sur le message courant. Les faits
        # anciens restent couverts par ajouts/retraits : leur opposer aussi une
        # égalité de proposition bloquerait « désormais gratuite », par exemple.
        inversions = {(marqueur or autre, phrase)
                      for phrase, marqueur in propositions - propositions_source
                      for origine, autre in propositions_source
                      if phrase == origine and bool(marqueur) != bool(autre)}
        # Une correction entièrement affirmée dans le nouveau message n'a pas
        # à répéter « recevoir », « nouveau » ou « moindre » de l'ancienne fiche.
        if propositions and propositions <= propositions_source:
            ajouts = set()
            retraits = set()
            omissions = set()
        elif all(not champ or _polarites_propositions(champ) <= propositions_source
                 or _reprise_negative(champ, [source.content,
                 *((existante.content, existante.reason) if existante else ())])
                 for champ in champs_factuels):
            # Le voisin lexical a changé, mais la négation est reprise avec
            # les mots d'une même phrase source. Ce n'est pas une invention.
            ajouts = set()
            retraits = set()
            omissions = set()
        negations_seules = sorted(ajouts | retraits | omissions | inversions)
        if manquants or nombres_seuls or negations_seules:
            # Le détail repart au modèle. Une ancienne fiche non sélectionnée
            # peut apporter ici ses mots et négations sans garde documents.
            detail = None
            if not existante or existante.provenance_documents == 'sans_document':
                detail = _sans_source(f"{factuel} {donnees.get('title', '')}", manquants,
                                      nombres_seuls, negations_seules)
            raise RefusMemoire('Cette fiche doit reprendre uniquement une information donnée dans ton message.',
                               detail=detail)
        for champ in ('title', 'subject'):
            if _titre_d_ailleurs(donnees.get(champ) or '', f'{provenance} {factuel}'):
                logger.warning('Fiche mémoire : %s sans source, remplacé par le début du contenu', champ)
                donnees = {**donnees, champ: _debut(str(donnees.get('content') or getattr(existante, 'content', '') or ''))}
    if existante and donnees.get('version') != existante.version:
        raise RefusMemoire('Cette fiche a changé. Recharge-la avant de la modifier.', 409)
    f = existante or MemoryCard(kind=donnees.get('kind', ''), subject='', title='', content='',
                                author='therese' if automatique else 'utilisateur')
    # Toute la fiche hérite du tour, titre et sujet compris. Une correction
    # manuelle ne prouve pas que les autres champs sont devenus indépendants.
    from app.services.provenance_documents import provenance as origine_message
    origines = [existante.provenance_documents] if existante else []
    if automatique:
        # 0.93 : « Note que Tom prend ses congés du 15 au 20 février » ne doit rien à un
        # document, même si la mémoire en a rapporté un extrait à ce tour. Contenu et
        # raison sont déjà tenus aux mots du message ; ici, titre et sujet aussi.
        dictee = existante is None and source is not None and not (
            mots(f"{donnees.get('title', '')} {donnees.get('subject', '')}") - mots(source.content))
        origines += [origine_message(source) if source else 'inconnue',
                     'sans_document' if contient_documents is False or (dictee and contient_documents) else
                     'documents' if contient_documents is True else 'inconnue']
    elif existante is not None and donnees.get('atteste_par_utilisateur') is True:
        # Tour 9 : attestation explicite depuis l'écran Mémoire (jamais par
        # l'outil du modèle, qui refuse cette clé). Elle ne vaut que pour une
        # origine inconnue ; un document avéré demande une réécriture.
        if existante.provenance_documents == 'documents':
            raise RefusMemoire('Cette fiche a été écrite pendant un échange avec un document. Pour qu’elle ne dépende '
                               'plus de lui, réécris son titre et son contenu.', 409)
        origines = ['sans_document']
    elif existante is not None and _reecrite_entierement(existante, donnees):
        # Relecture 6, réserve 6 : une réécriture manuelle de tout ce qui part
        # vers le fournisseur (titre, contenu, raison) rend la fiche à
        # l'utilisateur. Le sujet, clé locale, n'est jamais transmis.
        origines = ['sans_document']
    else:
        origines.append('sans_document')
    f.provenance_documents = ('documents' if 'documents' in origines else
                              'inconnue' if any(o != 'sans_document' for o in origines) else 'sans_document')
    champs: tuple[str, ...] = ('kind', 'subject', 'title', 'content', 'reason', 'contact_id', 'project_id')
    if 'relecture' in donnees:
        f.relecture = donnees['relecture']
    elif existante and f.relecture == 'reponses' and any(
            champ in donnees and donnees[champ] != getattr(f, champ) for champ in champs):
        # Une nouvelle règle ne doit pas hériter de la diffusion de l'ancien texte.
        f.relecture = 'sujet'
    if not automatique:
        champs += ('scope', 'scope_id', 'state', 'conversation_id', 'message_id')
    for champ in champs:
        if champ in donnees:
            setattr(f, champ, donnees[champ])
    if automatique:
        f.scope = 'project' if scope == 'project' else 'global'
        f.scope_id = scope_id if scope == 'project' else None
        f.conversation_id, f.message_id = conversation_id, message_id
    f.subject = normaliser(f.subject.strip())
    if f.kind not in KINDS or f.state not in ('active', 'archivee') or f.scope not in ('global', 'project'):
        raise RefusMemoire('Type ou portée de fiche invalide.')
    if (f.scope == 'project') != bool(f.scope_id):
        raise RefusMemoire('Choisis un dossier pour cette portée.')
    if not f.subject or len(f.subject) > 120 or not f.title.strip() or not f.content.strip():
        raise RefusMemoire('Sujet, titre et contenu sont nécessaires.')
    if len(f.title) > 120:
        raise RefusMemoire('Pour enregistrer cette fiche, limite le titre à 120 caractères.')
    if len(f.content) > 1200:
        raise RefusMemoire('Pour enregistrer cette fiche, limite le contenu à 1 200 caractères.')
    if len(f.reason) > 600:
        raise RefusMemoire('Pour enregistrer cette fiche, limite la raison à 600 caractères.')
    if f.kind == 'decision' and not f.reason.strip():
        raise RefusMemoire('Pour enregistrer cette fiche, indique pourquoi tu as pris cette décision.')
    await _liens(session, f, automatique, scope, scope_id, conversation_id)
    await _verifier_textes(session, [f.title, f.content, f.reason, f.subject], scope, scope_id, conversation_id)
    if automatique:
        protegees = (await session.execute(select(MemoryCard).where(col(MemoryCard.protected) == True))).scalars().all()  # noqa: E712
        contacts_projet = {c.id: c.scope_id for c in (await session.execute(select(Contact).where(col(Contact.scope) == 'project'))).scalars().all()}
        for protegee in protegees:
            if protegee.id == f.id and source is not None and _corrigee_par_la_personne(source, protegee):
                continue
            if _recouvre(f, protegee, contacts_projet) and await _meme_sujet(session, f, protegee):
                raise RefusMemoire('Cette fiche est protégée par ta correction. Tu peux la modifier dans Mémoire.',
                                   409, protegee.id if protegee.id in {c.id for c in autorisees_chat} else None)
        if not existante and f.kind == 'correction':
            # B-1114 : une correction sans id créait une seconde fiche active à
            # côté de celle qu'elle corrige. Renvoi vers l'UNIQUE fiche active
            # visible du même sujet dont contact et dossier recouvrent ceux de
            # la correction (Astra : la fiche d'Alice ne vise pas Bernard).
            cibles = [c for c in autorisees_chat if c.state == 'active' and c.subject == f.subject
                      and _recouvre(f, c, contacts_projet)]
            if len(cibles) == 1:
                cible = cibles[0]
                raise RefusMemoire('Cette correction doit modifier la fiche existante, pas en créer une seconde.', 409,
                                   cible.id, f'Fiche correspondante : id {cible.id}, version {cible.version}.')
    cle = _cle(f)
    doublon = (await session.execute(select(MemoryCard).where(col(MemoryCard.dedup_key) == cle))).scalars().first()
    if doublon and doublon.id != f.id:
        visible = not automatique or doublon.id in {c.id for c in autorisees_chat}
        raise RefusMemoire('Une fiche correspond déjà à ce sujet. Ouvre-la pour la modifier.', 409,
            doublon.id if visible else None,
            f'Fiche correspondante : id {doublon.id}, version {doublon.version}.' if visible else None)
    f.dedup_key = cle
    f.last_author = 'therese' if automatique else 'utilisateur'
    f.protected = bool(f.protected or not automatique or existante or f.kind == 'correction'
        or (automatique and re.search(r'corrig|remplac|en fait|ne refais|plutot|rectifi', normaliser(source_content))))
    f.search_text = normaliser(f'{f.title} {f.content}')
    f.updated_at = datetime.now(UTC)
    if existante:
        f.version += 1
    session.add(f)
    await session.flush()
    resultat = presenter(f)
    if automatique and cle_usage:
        assert source is not None
        operation = 'modification' if existante else 'creation'
        usage = MemoryCardUse(id=cle_usage, message_id=message_id, card_id=f.id,
                              version=f.version, operation=operation)
        session.add(usage)
        receipt = {'id': f.id, 'version': f.version, 'operation': operation}
        extra = json.loads(source.extra_data or '{}')
        recus = extra.setdefault('memory_receipts', [])
        if receipt not in recus:
            recus.append(receipt)
        source.extra_data = json.dumps(extra)
        session.add(source)
        resultat['receipt'] = receipt
    return resultat


async def fiches_au_nom_de(session: Any, contact_id: str) -> list[MemoryCard]:
    """Les fiches sans lien qui ne parlent que de cette personne, ou portent son numéro ou son adresse.

    « Mme Le Goff préfère le matin, 06… » survivait à l'effacement de Mme Le Goff et repartait au modèle."""
    from app.services.contacts_du_message import Noms, personnes_nommees
    from app.services.fiches_concernees import personne_de

    contact = await session.get(Contact, contact_id)
    libres = (await session.execute(select(MemoryCard).where(col(MemoryCard.contact_id).is_(None)))).scalars().all()
    if contact is None or not libres:
        return []
    carnet = Noms((await session.execute(select(Contact))).scalars().all())
    # Un numéro partagé (le couple, le standard) ne désigne pas la seule personne effacée.
    siennes = {c for c in coordonnees_de(f"{contact.phone or ''} ; {contact.email or ''}") if carnet.a_ce_numero(c) == [contact_id]}

    def de_lui(f: MemoryCard) -> bool:
        dit = '\n'.join((f.title, f.content, f.reason or ''))
        siens = personne_de(f, carnet)
        return bool(
            siens is not None and siens[0] is not None and siens[0].id == contact_id
            or siennes & set(coordonnees_de(dit))
            or set(personnes_nommees(dit, carnet, sans_doute=True)) == {contact_id})

    return [f for f in libres if de_lui(f)]


async def effacer_liees(session: Any, *, contact_id: str | None = None, project_id: str | None = None) -> int:
    clause = clause_du_contact(contact_id) if contact_id else or_(
        col(MemoryCard.project_id) == project_id, (col(MemoryCard.scope) == 'project') & (col(MemoryCard.scope_id) == project_id))
    lignes = list((await session.execute(select(MemoryCard).where(clause))).scalars().all())
    if contact_id:
        lignes += [f for f in await fiches_au_nom_de(session, contact_id) if f.id not in {x.id for x in lignes}]
    for f in lignes:
        await _effacer(session, f)
    return len(lignes)


async def _effacer(session: Any, fiche: MemoryCard) -> None:
    usages = (await session.execute(select(MemoryCardUse).where(MemoryCardUse.card_id == fiche.id))).scalars().all()
    for usage in usages:
        usage.blocked = True
        session.add(usage)
    await session.delete(fiche)


async def effacer(card_id: str, version: int) -> None:
    from app.services.memory_tools import _proteger_le_geste

    async def geste() -> str:
        async with get_session_context() as session:
            await session.execute(text('BEGIN IMMEDIATE'))
            f = await session.get(MemoryCard, card_id)
            if not f:
                return json.dumps({'success': True})
            if f.version != version:
                raise RefusMemoire('Cette fiche a changé. Recharge-la.', 409)
            await _effacer(session, f)
            await session.commit()
            return json.dumps({'success': True})
    resultat = json.loads(await _proteger_le_geste(geste()))
    if not resultat.get('success'):
        raise RefusMemoire(resultat['error'], 409)


def _recouvre(a: MemoryCard, b: MemoryCard, contacts: dict[str, str | None] | None = None) -> bool:
    """Absence de lien = recouvrement possible ; deux projets distincts = fermés."""
    pa = a.scope_id if a.scope == 'project' else a.project_id
    pb = b.scope_id if b.scope == 'project' else b.project_id
    if contacts:
        pa = pa or contacts.get(a.contact_id or '')
        pb = pb or contacts.get(b.contact_id or '')
    if pa and pb and pa != pb:
        return False
    return not (a.contact_id and b.contact_id and a.contact_id != b.contact_id)


#: Mots trop courants pour dire que deux fiches parlent de la même chose.
_MOTS_COMMUNS = frozenset(normaliser(m) for m in (
    'préfère', 'préfères', 'préférence', 'toujours', 'jamais', 'client', 'cliente', 'clients', 'monsieur', 'madame', 'mme', 'mlle',
    'entreprise', 'société', 'changement', 'change', 'changé', 'correction', 'nouveau', 'nouvelle', 'maintenant', 'désormais', 'fait', 'être', 'avoir', 'tout', 'tous'))


#: La même donnée sous deux noms : « son numéro » et « téléphone », « mon tarif » et « mes prix ».
_MEMES_DONNEES: dict[str, str] = {
    variante: famille for famille, variantes in {
        'telephone': 'téléphone téléphones numéro numéros portable mobile fixe', 'mail': 'mail mails email emails courriel courriels',
        'adresse': 'adresse adresses', 'tarif': 'tarif tarifs prix taux', 'conge': 'congé congés vacances', 'siret': 'siret siren', 'rib': 'rib iban',
    }.items() for variante in normaliser(variantes).split()}
#: Chacun a les siennes : elles ne rapprochent deux fiches que pour la même personne.
_COORDONNEES = frozenset({'telephone', 'mail', 'adresse'})
_TELEPHONE_RE = re.compile(r'\b0[1-9](?:[ .-]?\d{2}){4}\b')


def _donnees_nommees(texte: str) -> set[str]:
    """Les données dont parle une fiche, quel que soit le mot employé ; un numéro ou un e-mail se reconnaît aussi à sa forme."""
    lu = normaliser(texte)
    trouvees = {_MEMES_DONNEES[m] for m in re.findall(r'[^\W_]+', lu) if m in _MEMES_DONNEES}
    if _TELEPHONE_RE.search(lu):
        trouvees.add('telephone')
    return trouvees - {'adresse'} | {'mail'} if re.search(r'[^\s@]+@[^\s@]+\.\w+', lu) else trouvees


async def _meme_sujet(session: Any, a: MemoryCard, b: MemoryCard) -> bool:
    """0.93 : après « le numéro de Mme Delorme a changé », « souviens-toi que mon tarif est de 48 € »
    était refusé, comme toute fiche nouvelle : la protection ne regardait que les dossiers et les contacts.

    Elle garde ce qu'elle protégeait, une seconde fiche qui contredit la correction : même fiche, un mot en
    commun hors des noms de personnes, ou la même donnée dite autrement (« Email : … » et « Son mail est … »).
    Le numéro de l'un ne protège pas celui de l'autre. Le contenu reste tenu aux mots de la personne."""
    from app.services.user_profile import get_user_profile

    if a.id == b.id:
        return True
    # Le sujet d'une fiche sur soi est souvent son propre nom : il ne rapproche rien.
    profil = await get_user_profile(session)
    noms = mots(f"{getattr(profil, 'name', '') or ''} {getattr(profil, 'company', '') or ''}") if profil else set()
    clients: set[str] = set()
    for identifiant in {a.contact_id, b.contact_id} - {None}:
        if (contact := await session.get(Contact, identifiant)) is not None:
            clients |= mots(' '.join(p for p in (contact.first_name, contact.last_name, contact.company) if p))
    noms |= clients
    noms |= mots(a.subject) if a.contact_id else set()
    noms |= mots(b.subject) if b.contact_id else set()

    def tout(fiche: MemoryCard) -> str:
        return f'{fiche.subject} {fiche.title} {fiche.content}'

    # « Franck a dit oui à 21 € le kilo » ne contredit pas « Mon prix est de 24,90 € le kilo » : l'une parle d'un client, l'autre non.
    contacts = (await session.execute(select(Contact))).scalars().all()

    def dont_elle_parle(fiche: MemoryCard) -> set[str]:
        ecrits = mots(tout(fiche))
        nommes = {c.id for c in contacts if any((m := mots(nom or '')) and m <= ecrits for nom in (c.last_name, c.company))}
        return {fiche.contact_id} if fiche.contact_id else nommes

    de_a, de_b = dont_elle_parle(a), dont_elle_parle(b)
    if (de_a or de_b) and not de_a & de_b and not clients & mots(tout(a)) & mots(tout(b)):
        return False
    meme_personne = bool((a.contact_id and a.contact_id == b.contact_id) or mots(a.subject) & mots(b.subject)
                         or (bool(a.contact_id) != bool(b.contact_id) and clients & mots(tout(a)) & mots(tout(b))))

    def sens(fiche: MemoryCard) -> set[str]:
        # « 06 » n'est pas un mot : deux numéros de téléphone le partagent toujours.
        propres = mots(_TELEPHONE_RE.sub(' ', tout(fiche))) - _MOTS_COMMUNS - noms
        return propres if meme_personne else {m for m in propres if _MEMES_DONNEES.get(m) not in _COORDONNEES}

    memes_donnees = _donnees_nommees(tout(a)) & _donnees_nommees(tout(b)) - (set() if meme_personne else _COORDONNEES)
    return bool(sens(a) & sens(b) or memes_donnees)


_CORRECTION_DITE_RE = re.compile(
    r"\b(?:corrig|remplac|rectifi|en fait|finalement|plutot|desormais|maintenant|dorenavant|a change|change|n'est plus|ne sont plus|"
    r"retiens|souviens|memorise|note que|erreur|trompe)")


def _corrigee_par_la_personne(source: Message, fiche: MemoryCard) -> bool:
    """« Finalement c'est 55 € » : la personne corrige elle-même la fiche déjà corrigée. Son message
    suit la correction et la dit ; une phrase plus ancienne ou une demande en passant n'y touche pas."""
    dit, corrigee = source.created_at, fiche.updated_at
    if dit is None or corrigee is None:
        return False
    dit, corrigee = (i if i.tzinfo else i.replace(tzinfo=UTC) for i in (dit, corrigee))
    return bool(dit > corrigee and _CORRECTION_DITE_RE.search(normaliser(source.content).replace('’', "'")))


async def rendre_la_main(card_id: str, version: int) -> dict[str, Any]:
    from app.services.memory_tools import _proteger_le_geste

    async def geste() -> str:
        async with get_session_context() as session:
            await session.execute(text('BEGIN IMMEDIATE'))
            f = await session.get(MemoryCard, card_id)
            if not f:
                raise RefusMemoire('Cette fiche est introuvable.', 404)
            if f.version != version:
                raise RefusMemoire('Cette fiche a changé. Recharge-la.', 409)
            f.protected = False
            f.version += 1
            f.last_author = 'utilisateur'
            f.updated_at = datetime.now(UTC)
            session.add(f)
            await session.commit()
            return json.dumps({'card': presenter(f)})
    resultat = json.loads(await _proteger_le_geste(geste()))
    if 'card' not in resultat:
        raise RefusMemoire(resultat['error'], 409)
    return dict(resultat['card'])


def clause_du_contact(contact_id: str) -> Any:
    projets = select(col(Project.id)).where(col(Project.contact_id) == contact_id)
    return or_(col(MemoryCard.contact_id) == contact_id, col(MemoryCard.project_id).in_(projets),
               col(MemoryCard.scope_id).in_(projets))
