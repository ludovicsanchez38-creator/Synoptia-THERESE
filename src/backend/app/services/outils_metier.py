"""Adaptateurs chat des opérations tâches et brouillons déjà utilisées par l'API.

Aucun transport HTTP : même validation, calculs et transactions que les modules.
Les mutations sont appelées uniquement par le portillon de confirmation du chat.
"""
import json
import re
from datetime import date, datetime
from typing import Any

from app.models.schemas import ConvertDevisRequest, CreateInvoiceRequest, CreateTaskRequest
from app.services import changements
from app.services.civil_time import jour_en_clair
from app.services.origines_documentaires import noter_lecture
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

CHAMPS_TACHE = {'title', 'description', 'priority', 'due_date', 'contact_id'}


def arguments_tache_apres_contact(arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Prépare un brouillon dont le rattachement viendra du reçu du contact."""
    if arguments.get('lier_au_contact_en_attente') is not True or arguments.get('contact_id') is not None:
        return None
    try:
        demande = CreateTaskRequest.model_validate({k: v for k, v in arguments.items() if k in CHAMPS_TACHE})
        if demande.due_date:
            datetime.fromisoformat(demande.due_date.replace('Z', ''))
    except ValueError:
        return None
    return dict(demande.model_dump(include=CHAMPS_TACHE, exclude_unset=True, exclude_none=True))


def _outil(nom: str, description: str, proprietes: dict[str, Any], requis: list[str]) -> dict[str, Any]:
    return {'type': 'function', 'function': {
        'name': nom, 'description': description,
        'parameters': {'type': 'object', 'properties': proprietes, 'required': requis},
    }}


OUTILS_METIER = [
    _outil('list_tasks', 'Lire les tâches du module Tâches (pas les rendez-vous), dans le projet courant si choisi, les rappels, les points programmés, les suivis de réponses et les projets en cours.', {
        'status': {'type': 'string', 'enum': ['todo', 'in_progress', 'done', 'cancelled']},
        'priority': {'type': 'string', 'enum': ['low', 'medium', 'high', 'urgent']},
    }, []),
    _outil('create_task', 'Préparer une tâche dans le module Tâches. Écriture seulement après Confirmer. Ne pas créer un rendez-vous pour une tâche.', {
        'title': {'type': 'string'}, 'description': {'type': 'string'},
        'due_date': {'type': 'string', 'description': 'Échéance ISO 8601 si demandée.'},
        'priority': {'type': 'string', 'enum': ['low', 'medium', 'high', 'urgent']},
        'contact_id': {'type': 'string', 'description': 'Pour lier un contact existant, reprends son identifiant obtenu avec read_contact.'},
        'lier_au_contact_en_attente': {'type': 'boolean', 'description': (
            'Vrai uniquement si la tâche demandée concerne le contact en cours de création dans ce tour. '
            'Dans ce cas, omets contact_id : la carte de la tâche suivra l’accord sur le contact.'
        )},
    }, ['title']),
    _outil('create_invoice', 'Préparer un BROUILLON de facture, de devis ou d’avoir dans Devis et factures, jamais un document Word/Excel. Le client et le prix convenu suffisent pour un devis au forfait, même sans dates. Écriture seulement après Confirmer ; aucune émission ni envoi.', {
        'contact_id': {'type': 'string', 'description': 'Identifiant obtenu avec read_contact.'},
        'lier_au_contact_en_attente': {'type': 'boolean', 'description': (
            'Vrai si le client n’a pas de fiche et que create_contact est demandé dans ce tour : omets alors contact_id.'
        )},
        'document_type': {'type': 'string', 'enum': ['facture', 'devis', 'avoir']},
        'piece_distincte': {'type': 'boolean', 'description': (
            'Vrai uniquement si la personne demande expressément un autre brouillon pour les mêmes prestations du même client. '
            'Pour une correction ou une remise sur un brouillon existant, utilise modifier_ou_annuler.'
        )},
        'preparer_envoi': {'type': 'boolean', 'description': (
            'Vrai si la personne demande aussi le mail au client. Après création du brouillon, une autre carte propose le mail avec le PDF. '
            'Le logo du profil figure automatiquement sur les devis et factures, son IBAN seulement sur les factures.'
        )},
        'facture_origine': {'type': 'string', 'description': (
            'Avoir seulement : référence de la facture émise qu’il corrige ou annule. Ses lignes portent le montant rendu, en positif.'
        )},
        'tva_applicable': {'type': 'boolean'},
        'currency': {'type': 'string', 'enum': ['EUR', 'CHF', 'USD', 'GBP', 'CAD']},
        'devis_origine': {'type': 'string', 'description': (
            'Facture qui reprend un devis EN ENTIER (« convertis le devis ») : sa référence, avec toutes ses lignes. Il passera à « Converti ». '
            'Jamais pour un acompte.'
        )},
        'pourcentage_acompte': {'type': 'number', 'description': 'Avec acompte_sur, 30 pour 30 %. Omettre lines, le calcul se fait par taux de TVA.'},
        'acompte_sur': {'type': 'string', 'description': 'Référence du devis pour une facture d’acompte. Le devis reste à facturer.'},
        'solde_devis': {'type': 'string', 'description': (
            '« Facture le solde » : la référence du devis, sans lines, avec due_date si une échéance est demandée. '
            'THÉRÈSE relit le devis et ses factures d’acompte.'
        )},
        'service_date': {'type': 'string', 'description': 'AAAA-MM-JJ : date des travaux ou de la livraison, si la personne la donne.'},
        'purchase_order': {'type': 'string', 'description': 'Numéro du bon de commande du client, s’il est donné.'},
        'due_date': {'type': 'string', 'description': (
            'AAAA-MM-JJ : fin de validité d’un devis (« valable jusqu’au 31 janvier ») ou échéance d’une facture, si la personne '
            'la donne (« à réception » : aujourd’hui ; « à 45 jours » : dans 45 jours). Absente, THÉRÈSE pose 30 jours : rien à compléter. Jamais dans notes : le PDF l’imprime.'
        )},
        'client_address': {'type': 'string', 'description': (
            'Adresse postale du client, si la personne la donne. Absente, prépare quand même le brouillon : elle se complète avant le PDF.'
        )},
        'notes': {'type': 'string', 'description': (
            'Imprimées sur la pièce remise au client : conditions ou précisions pour lui. Jamais une information manquante, '
            'une remarque interne ni la mention de TVA, que THÉRÈSE imprime.'
        )},
        'lines': {'type': 'array', 'minItems': 1, 'items': {
            'type': 'object', 'properties': {
                'description': {'type': 'string'}, 'quantity': {'type': 'number'},
                'unit_price_ht': {'type': 'number'}, 'tva_rate': {'type': 'number'},
                'unit_price_ttc': {'type': 'number', 'description': (
                    'À la place de unit_price_ht pour un prix TTC ou « tout compris », sans le convertir. Pour un forfait global, quantité 1.'
                )},
            }, 'required': ['description', 'quantity', 'tva_rate'],
        }, 'description': (
            'Une ligne par prestation, à son plein tarif. Remise ou acompte déjà réglé : une ligne de plus à prix négatif (« Remise 10 % »), '
            'avec son taux de TVA ; THÉRÈSE la répartit. Acompte sur un devis : utilise acompte_sur avec pourcentage_acompte ou une ligne par taux.'
        )},
    }, ['document_type']),
    # 0.93 : le même réglage que la carte locale (services/demandes_programmees.py),
    # pour les demandes dites autrement.
    _outil('programmer', (
        'Ajouter un point qui se répète sans changer les autres, un rappel UNIQUE à une date et une heure, ou une alerte si un mail ENVOYÉ reste '
        'sans réponse (« rien de la mairie lundi ? dis-le-moi »). Écriture seulement après Confirmer. Sans heure précise, un rappel '
        'est une tâche : create_task.'
    ), {
        'type': {'type': 'string', 'enum': ['point', 'rappel', 'alerte_sans_reponse'], 'description': (
            'point : agenda, tâches, relances, factures et mails du jour, rien d’autre (ni actualités ni consigne libre).'
        )},
        'heure': {'type': 'string', 'description': 'HH:MM, pour un point ou un rappel.'},
        'jours': {'type': 'string', 'description': 'Point : jours ISO choisis, 12345 du lundi au vendredi, 1234567 tous les jours.'},
        'date': {'type': 'string', 'description': 'AAAA-MM-JJ, pour un rappel ou une alerte.'},
        'texte': {'type': 'string', 'description': 'Rappel : ce qu’il faut rappeler.'},
        'destinataire': {'type': 'string', 'description': 'Alerte : adresse ou nom de la personne à qui le mail a été envoyé.'},
    }, ['type']),
    _outil(changements.OUTIL, changements.DESCRIPTION, changements.PROPRIETES, ['quoi', 'geste', 'cible']),
]
NOMS_OUTILS_METIER = {o['function']['name'] for o in OUTILS_METIER}


def regime_du_profil(arguments: dict[str, Any]) -> dict[str, Any]:
    """Franchise ou exonération déclarée au profil : aucun brouillon ne porte de TVA, même si le modèle met 20 %."""
    from app.services.user_profile import get_cached_profile

    profil = get_cached_profile()
    if profil is None or not profil.sans_tva():
        return arguments
    lignes = arguments.get('lines')
    if isinstance(lignes, list):
        lignes = [{**ligne, 'tva_rate': 0} if isinstance(ligne, dict) else ligne for ligne in lignes]
    return {**arguments, 'tva_applicable': False, **({'lines': lignes} if lignes is not None else {})}


async def _mention_de_tva_a_declarer(tva_applicable: bool, session: AsyncSession) -> str:
    """Sans TVA et sans régime déclaré, le PDF ne peut pas imprimer la mention légale : la personne sait où le dire."""
    from app.services.user_profile import get_user_profile

    if tva_applicable:
        return ''
    profil = await get_user_profile(session)
    if profil is not None and profil.sans_tva():
        return ''
    if profil is not None and (profil.tva_intra or '').strip():
        # Une société assujettie (client étranger, exonération d'un chantier) n'est pas en franchise.
        return ' Sans TVA : écris-en le motif dans les notes, il s’imprime sur la pièce.'
    return (' Pour y imprimer la mention légale (« TVA non applicable, art. 293 B… »), choisis ton régime de TVA dans '
            'Paramètres, rubrique Profil : je ne te le redemanderai plus.')


#: La pièce dit déjà pourquoi elle n'a pas de TVA.
_MOTIF_SANS_TVA_RE = re.compile(r'autoliquidation|exon[ée]r|293 ?B|article \d|\bart\. ?\d|reverse charge', re.IGNORECASE)


def _jour_de_l_echeance(due_date: str | None, statut: str = "todo") -> dict[str, str]:
    """Le jour de la semaine avec la date : le modèle qui le calcule se trompe d'un jour."""
    if not due_date:
        return {}
    jour = datetime.fromisoformat(due_date.replace('Z', '')).date()
    resultat = {'echeance': f'{jour_en_clair(jour)} {jour.year}'}
    if statut in ("todo", "in_progress"):
        delai = (jour - date.today()).days
        resultat["situation_echeance"] = "en retard" if delai < 0 else {0: "aujourd’hui", 1: "demain"}.get(delai, "à venir")
    return resultat


async def _projets_en_cours(session: AsyncSession, project_id: str | None) -> dict[str, Any]:
    """0.93 : « quels sont mes projets en cours ? » répondait « aucun projet » : aucun outil ne les lisait.

    Décision de Ludo du 22/12 : ils se nomment tous, ceux nés en discutant compris. Une conversation
    rattachée à un projet, elle, n'en lit qu'un : le sien."""
    from app.models.entities import Project
    from sqlmodel import col, select

    ouverts = select(Project).where(col(Project.status).in_(("active", "on_hold")))
    if project_id is not None:
        ouverts = ouverts.where(Project.id == project_id)
    trouves = list((await session.execute(ouverts.order_by(col(Project.updated_at).desc()))).scalars().all())
    visibles = trouves[:50]
    noter_lecture('project', [p.id for p in visibles])
    return {
        **({'projets_en_cours': [
            {'id': p.id, 'nom': p.name, **({'statut': 'en pause'} if p.status == 'on_hold' else {}),
             **({'budget': p.budget} if p.budget is not None else {})} for p in visibles]} if visibles else {}),
        **({'autres_projets_en_cours': (
            f"{len(trouves) - 50} de plus, moins récents : dis-le ; la rubrique Projets les montre tous")} if len(trouves) > 50 else {}),
    }


async def executer_outil_metier(
    nom: str, arguments: dict[str, Any], session: AsyncSession, project_id: str | None, conversation_id: str | None = None,
) -> str:
    from app.routers import invoices, tasks
    from app.services import mail_apres_brouillon
    from app.services.workspace_tools import _client_du_dossier

    try:
        if nom == 'list_tasks':
            lignes = await tasks.list_tasks(
                status=arguments.get('status'), priority=arguments.get('priority'),
                project_id=project_id, contact_id=None, limit=200, offset=0, session=session,
            )
            noter_lecture('task', [t.id for t in lignes])
            # Une liste vide dans le projet ne dit rien des tâches de l'accueil.
            portee = {}
            if project_id:
                limite = "Je consulte seulement les tâches de ce projet."
                if not lignes and not arguments.get('status') and not arguments.get('priority'):
                    limite = "Je ne trouve aucune tâche dans ce projet."
                portee['portee_des_taches'] = f"{limite} Pour les voir toutes, ouvre « Tâches »."
            return json.dumps({
                **portee,
                'tasks': [t.model_dump() | _jour_de_l_echeance(t.due_date, t.status) for t in lignes], 'limit': 200, **await _programme(session, arguments.get('status')),
                **(await _projets_en_cours(session, project_id) if arguments.get('status') in (None, 'todo', 'in_progress') else {}),
            }, ensure_ascii=False)
        if nom == 'create_task':
            demande = CreateTaskRequest.model_validate({
                **{k: v for k, v in arguments.items() if k in CHAMPS_TACHE},
                'project_id': project_id,
            })
            tache = await tasks.create_task(demande, session)
            return json.dumps({'success': True, 'task_id': tache.id, 'message': f'Tâche créée : {tache.title}.'}, ensure_ascii=False)
        if nom == 'programmer':
            return await _programmer(arguments, session)
        if nom == changements.OUTIL:
            fait: str = await changements.executer(arguments, session)
            return fait
        if arguments.get('document_type') not in ('facture', 'devis', 'avoir'):
            raise HTTPException(400, 'Choisis une facture, un devis ou un avoir en brouillon.')
        if arguments['document_type'] == 'avoir' and not arguments.get('converted_from_id'):
            raise HTTPException(400, 'Choisis la facture que cet avoir corrige.')
        if not arguments.get('lines'):
            raise HTTPException(400, 'Ajoute au moins une ligne au brouillon.')
        cloisonne, client = await _client_du_dossier(project_id, session)
        if cloisonne and (not client or arguments.get("contact_id") != client):
            raise HTTPException(400, 'Choisis le client du projet courant pour ce brouillon.')
        devis_id = arguments.get('_devis_origine_id')
        # Une échéance dite est celle de la facture envoyée ; un délai (« payable à 45 jours ») se recompte à l'envoi.
        choisie = not arguments.get('_echeance_du_delai')
        if arguments.get('solde_devis'):
            if not isinstance(devis_id, str) or not arguments.get('_solde_attendu'):
                raise HTTPException(409, 'Demande une nouvelle carte pour vérifier le solde du devis.')
            finale = await invoices.convert_devis_to_invoice(devis_id, ConvertDevisRequest(
                solde_attendu=arguments['_solde_attendu'], due_date=arguments.get('due_date'), echeance_choisie=choisie), session)
            deductions = ', '.join(dict.fromkeys(ligne.description for ligne in finale.lines if ligne.total_ttc < 0))
            montant = f'{finale.total_ttc:.2f}'.replace('.', ',')
            return json.dumps({'success': True, 'invoice_id': finale.id, 'message': (
                f'Brouillon de solde créé, {montant} {finale.currency} TTC. {deductions}. Le devis est converti. '
                'Aucune émission ni envoi.')}, ensure_ascii=False)
        demande_facture = CreateInvoiceRequest.model_validate({**arguments, 'echeance_choisie': choisie})
        if isinstance(devis_id, str) or demande_facture.acompte_sur:
            facture = await invoices._creer_piece(demande_facture, session, devis_id=devis_id, version_acompte=arguments.get('_version_acompte'))
        else:
            facture = await invoices.create_invoice(demande_facture, session)
        motif_ecrit = _MOTIF_SANS_TVA_RE.search(' '.join([facture.notes or '', *(ligne.description for ligne in facture.lines)]))
        suite = '' if motif_ecrit else await _mention_de_tva_a_declarer(facture.tva_applicable, session)
        if isinstance(devis_id, str):
            suite = f" Le devis {arguments['devis_origine']} est marqué « Converti »." + suite
        if facture.document_type != 'devis' and not mail_apres_brouillon.attendus(arguments):
            # Le PDF d'un brouillon n'a pas de numéro : la personne le remettait avant de l'émettre.
            suite += (" Elle prend son numéro quand tu la passes à « Envoyée »" if facture.document_type == 'facture'
                      else " Il prend son numéro quand tu le passes à « Envoyé »") + " ; télécharge le PDF ensuite."
        return json.dumps({'success': True, 'invoice_id': facture.id, 'message': f"Brouillon {'d’avoir' if facture.document_type == 'avoir' else 'de ' + facture.document_type} créé dans Devis et factures.{suite}"}, ensure_ascii=False)
    except ValidationError:
        return json.dumps({'success': False, 'message': 'Vérifie les champs obligatoires, les dates et les montants de la carte.'}, ensure_ascii=False)
    except HTTPException as erreur:
        if nom == 'create_invoice':
            # Libérer la réservation SQLite avant l’écriture du journal de la carte refusée.
            await session.rollback()
        if nom == 'create_task' and erreur.status_code == 404:
            return json.dumps({
                'success': False, 'rattachement_introuvable': True,
                'message': f"La tâche n'a pas été créée. {erreur.detail}.",
            }, ensure_ascii=False)
        return json.dumps({'success': False, 'message': str(erreur.detail)}, ensure_ascii=False)


async def _programme(session: AsyncSession, statut: str | None) -> dict[str, Any]:
    """Les rappels et les points qui reviennent, avec les tâches : la personne ne les distingue pas."""
    from app.services import programmations

    if statut not in (None, 'todo'):
        return {}
    maintenant = datetime.now()
    rappels = await programmations.rappels_a_venir(session, maintenant)
    points = await programmations.points_actifs(session)
    # Une date et un compte suffisent ici. Le contenu du mail, ses adresses
    # et son objet restent dans le volet Mail.
    from app.models.entities import EmailFollowUp
    from sqlmodel import col, select

    dates = (await session.execute(select(EmailFollowUp.due_date).where(
        col(EmailFollowUp.attend_reponse).is_(True), col(EmailFollowUp.status) == 'pending',
    ).order_by(col(EmailFollowUp.due_date)))).scalars().all()
    if not rappels and not points and not dates:
        return {}
    noter_lecture('programmation', [p.id for p in points])
    resultat: dict[str, Any] = {'ou_les_changer': programmations.OU_LES_CHANGER}
    if dates:
        resultat['reponses_attendues'] = {
            'nombre': len(dates), 'echeances': [d[:10] for d in dates[:20]], 'detail': 'Mail, « En attente »',
        }
    if rappels:
        resultat['rappels_poses'] = rappels
    if points:
        resultat['points_programmes'] = [
            {'id': p.id, 'jours': programmations.jours_en_clair(p.jours or ''), 'heure': p.heure,
             'prochain_passage': programmations.resume(p, maintenant)['prochaine_en_clair']} for p in points
        ]
        if len(points) == 1:
            seul = resultat['points_programmes'][0]
            resultat['point_qui_revient'] = f"{seul['jours']}, prochain passage {seul['prochain_passage']}"
    return resultat


async def preparer_ajout_point(arguments: dict[str, Any], session: AsyncSession) -> dict[str, str]:
    """La carte montre le réglage entier, y compris les valeurs proposées par défaut."""
    from app.routers.programmations import ReglagePoint
    from app.services import programmations

    try:
        reglage = ReglagePoint.model_validate(programmations.reglage_ecrit({
            'heure': arguments.get('heure', '08:00'), 'jours': arguments.get('jours', '1234567'),
        }))
    except ValidationError:
        raise changements.Refus('Aucune carte posée. Donne une heure HH:MM et les jours de 1 (lundi) à 7 (dimanche).') from None
    jours = ''.join(sorted(set(reglage.jours)))
    for point in await programmations.points_actifs(session):
        if (point.jours, point.heure) == (jours, reglage.heure):
            noter_lecture('programmation', [point.id])
            raise changements.Refus(f'Un point est déjà programmé {programmations.horaire_du_point(jours, reglage.heure)}. '
                                    'Aucune carte ajoutée. Pour le changer, utilise modifier_ou_annuler.')
    return {'type': 'point', 'heure': reglage.heure, 'jours': jours}


async def preparer_alerte(arguments: dict[str, Any], session: AsyncSession) -> dict[str, Any]:
    """Montrer le dernier envoi avant accord. Seul le moteur conserve la référence du mail."""
    from app.models.schemas import adresse_unique_valide
    from app.routers import suivi_reponses
    from app.services.workspace_tools import _id_compte_demande

    qui = str(arguments.get('destinataire') or '').strip()
    try:
        jour = datetime.strptime(str(arguments.get('date')), '%Y-%m-%d').date()
    except ValueError:
        raise changements.Refus('Précise la date de l’alerte au format AAAA-MM-JJ.') from None
    try:
        suivi_reponses._echeance_a_venir(jour)
        envoi = await suivi_reponses.dernier_envoi_a(session, qui, compte_id=_id_compte_demande(), apercu=True)
    except HTTPException as erreur:
        raise changements.Refus(str(erreur.detail)) from None
    if envoi is None:
        raise changements.Refus("Je n’ai trouvé aucun mail envoyé à cette personne ces trente derniers jours. Rien n’est surveillé.")
    try:
        suivi_reponses.DemandeSuivi.model_validate({**envoi, 'echeance': jour})
    except ValidationError:
        raise changements.Refus('La référence du mail est invalide. Rien n’est surveillé.') from None
    if not all(adresse_unique_valide(adresse) for adresse in envoi['destinataires']):
        raise changements.Refus('Une adresse du mail est invalide. Rien n’est surveillé.')
    return {
        'type': 'alerte_sans_reponse', 'date': jour.isoformat(), 'destinataire': ', '.join(envoi['destinataires']),
        'mail_suivi': f"« {envoi['objet']} », envoyé le {envoi['quand']} depuis {envoi['compte']}",
        '_mail_suivi': envoi, '_nom_recherche': qui,
    }


async def _programmer(arguments: dict[str, Any], session: AsyncSession) -> str:
    """Point, rappel ou alerte confirmés sur la carte. Le reçu dit ce qui est vraiment programmé."""
    from app.routers import programmations as routes
    from app.routers import suivi_reponses
    from app.services import programmations

    genre = arguments.get('type')
    if genre == 'point':
        regle = await routes.regler_le_point(routes.ReglagePoint.model_validate(
            {'heure': arguments.get('heure', '08:00'), 'jours': arguments.get('jours', '1234567')},
        ), session)
        horaire = programmations.horaire_du_point(regle['jours'], regle['heure'])
        phrase = (f"Point programmé {horaire}. Prochain passage : {regle['prochaine_en_clair']}. "
                  "Tu peux le modifier ou l’arrêter sur l’accueil. Si THÉRÈSE est fermée, il attend la prochaine ouverture.")
    elif genre == 'rappel':
        regle = await routes.poser_un_rappel(routes.DemandeRappel.model_validate(
            {'texte': arguments.get('texte') or '', 'le': arguments.get('date'), 'heure': arguments.get('heure')},
        ), session)
        phrase = f"Rappel programmé {regle['prochaine_en_clair']} : {regle['texte'].rstrip(' .')}. Il s'affichera dans THÉRÈSE, sans sonner."
    elif genre == 'alerte_sans_reponse':
        attendu = arguments.get('_mail_suivi')
        qui = str(arguments.get('_nom_recherche') or arguments.get('destinataire') or '')
        envoi = await suivi_reponses.dernier_envoi_a(
            session, qui, compte_id=attendu['account_id'] if attendu else None, attendu=attendu,
        )
        if envoi is None:
            return json.dumps({'success': False, 'message': (
                "Je n'ai trouvé aucun mail envoyé à cette personne ces trente derniers jours. Rien n'est surveillé."
            )}, ensure_ascii=False)
        suivi = await suivi_reponses.suivre_une_reponse(suivi_reponses.DemandeSuivi.model_validate({
            'account_id': envoi['account_id'], 'message_id': envoi['message_id'], 'message_rfc': envoi['message_rfc'],
            'echeance': arguments.get('date'),
        }), session)
        phrase = (f"C'est noté : je regarde la boîte {suivi['echeance_en_clair']} pour « {suivi['objet']} », envoyé à "
                  f"{', '.join(suivi['destinataires'])}. Sans réponse, je préviens et je prépare une relance à relire.")
    else:
        raise HTTPException(400, 'Choisis un point, un rappel ou une alerte sans réponse.')
    return json.dumps({'success': True, 'message': phrase}, ensure_ascii=False)
