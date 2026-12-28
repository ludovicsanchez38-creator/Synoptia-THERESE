"""Groupes fonctionnels pour un allégement local progressif."""
import re
import unicodedata
from typing import Any

GROUPES = {
 'programmation': {'programmer'},
 'changement': {'modifier_ou_annuler'},
 'agenda': {'list_calendar_events', 'create_calendar_event'},
 'courrier': {'read_emails', 'search_emails', 'summarize_emails', 'send_email', 'lire_piece_recue'},
 'taches': {'list_tasks', 'create_task'},
 'factures': {'create_invoice', 'search_invoices', 'invoice_totals', 'calculer'},
 'fichiers': {'search_files', 'read_file', 'generate_document', 'compter_dans_un_fichier'},
 'memoire': {'upsert_memory_card', 'create_contact', 'create_project', 'read_contact'},
 'web': {'web_search', 'browser_navigate', 'telecharger_donnees_web', 'totaux_des_telechargements'},
}
MOTS = {
 'programmation': r'rappel|previen|alerte|programm|tous les|chaque|quotidien|sans reponse|pas de reponse',
 'changement': (r'annul|report|repouss|decal|deplac|avanc|termin|\bfini|c.est fait|supprim|efface|enleve|retire|oubli|corrig|modifi|chang|'
                r'\bre?ouvr|\bremet\w*[^.!?]{0,80}\ba faire\b|finalement|renomm|remise|rabais|%\s*(?:de )?moins|quantite|(?:ajout|rajout).*ligne'),
 'agenda': r'agenda|calendrier|rendez|rdv|reunion|demain|aujourd',
 'courrier': r'mail|courrier|message|envoy|boite|pieces? jointes?|\bpj\b',
 'taches': r'tache|todo|a faire',
 'factures': r'factur|devis|\biban\b|encaisser|tresorerie|avoir|remise|rabais|%\s*(?:de )?moins',
 'fichiers': r'fichier|document|pdf|word|excel|powerpoint',
 'memoire': r'retiens|memor|souviens|contact|client|dossier',
 'web': r'internet|site|actualite|https?://',
}

VERBE_ENVOI_PIECE = r"\b(?:r?envoi\w*|r?envoy\w*|transmet\w*|transmis|expedi\w*|join\w*)"


def groupe_outil(outil: dict[str, Any]) -> str:
    nom = outil.get('function', {}).get('name', '')
    return next((g for g, noms in GROUPES.items() if nom in noms), 'externe:' + nom.split('__')[0])


def domaines_demandes(messages: list[Any]) -> set[str]:
    # Trois demandes récentes et appels d'outils : « et demain ? » conserve
    # l'agenda du tour précédent sans figer tous les sujets de l'historique.
    demandes = [m for m in messages if m.role == 'user'][-3:]
    texte = ' '.join(str(m.content) for m in demandes).lower()
    texte = ''.join(c for c in unicodedata.normalize('NFKD', texte) if not unicodedata.combining(c))
    groupes = {g for g, motif in MOTS.items() if re.search(motif, texte)}
    if re.search(r"\b(?:pay[ée]\w*|paiements?|regle\w*|versements?|virements?|encaisse\w*)\b", texte):
        groupes.update(('factures', 'changement'))
    # Une somme suffit à proposer la recherche de facture et la carte de paiement.
    from app.services.reglements import MONTANTS
    from app.services.sommes_dictees import somme_dictee

    if MONTANTS.search(texte) or somme_dictee(texte):
        groupes.add('factures')
    if 'factures' in groupes:
        groupes.add('changement')
    # « Transmets-lui ce devis » nécessite les deux familles pour préparer une seule carte.
    if 'factures' in groupes and re.search(VERBE_ENVOI_PIECE, texte):
        groupes.add('courrier')
    for m in messages[-6:]:
        for appel in getattr(m, 'tool_calls', None) or []:
            nom = appel.get('function', {}).get('name', '') if isinstance(appel, dict) else appel.name
            groupes.add(groupe_outil({'function': {'name': nom}}))
    if 'clien' in texte or 'courrier' in groupes:
        from .mail_aux_clients import demande_collective

        if any(demande_collective(str(m.content)) for m in demandes):
            groupes.update({'courrier', 'agenda', 'memoire'})
    if re.search(r'\b(?:points?|briefings?|topos?)\b', texte):
        groupes.update({'programmation', 'taches', 'changement'})
    return groupes
