/** Confirmation humaine des mutations préparées par le chat. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { Calendar, Check, Folder, Mail, Send, Shield, X } from '../../lib/icones';
import { desktopDir, dirname, documentDir } from '@tauri-apps/api/path';
import { open } from '@tauri-apps/plugin-dialog';
import {
  CARTE_REMPLACEE,
  useConfirmationsDeLaConversation,
  useToolConfirmationStore,
  type PendingConfirmation,
} from '../../stores/toolConfirmationStore';
import { arreterLaTache, confirmTool, etatDeLaTache, lirePdfDuMail } from '../../services/api/chat';
import { ApiError } from '../../services/api/core';
import { useContactsStore } from '../../stores/contactsStore';
import { auCentime, montantsDeLigne } from '../../lib/auCentime';
import { carteEncoreEnAttente, phraseDEchec } from '../../lib/echecDeCarte';
import { joursEnClair } from '../../lib/joursEnClair';
import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import { libelleDuCompte, useChatStore, type CompteEtapes } from '../../stores/chatStore';
import { useVoletFichiersStore } from '../../stores/voletFichiersStore';
import { nommerLesDocuments } from '../../lib/nommerLesDocuments';
import { Button } from '../ui/Button';
import { useLectureDeCarte } from './lectureDeCarte';
import { useLignesVues } from './lignesVues';
import { BilanVersement, ChoixVersement, type VersementPropose } from './ChoixVersement';
import { PiedDeCarte } from './PiedDeCarte';
import { CompactMarkdown } from '../ui/CompactMarkdown';
import { Spinner } from '../ui/Spinner';

export function ToolConfirmationCard() {
  const pending = useConfirmationsDeLaConversation();
  const relais = useRef<{ id: string; bouton: HTMLButtonElement } | null>(null);

  useLayoutEffect(() => {
    const demande = relais.current;
    if (!demande) return;
    relais.current = null;
    if (document.activeElement === demande.bouton || document.activeElement === document.body) {
      document.getElementById(`titre-confirmation-${demande.id}`)?.focus();
    }
  }, [pending]);

  if (pending.length === 0) return null;
  // Les avis de remplacement restent consultables après les décisions.
  // Garder dans chaque groupe l’ordre des demandes, y compris au clavier.
  const actives = pending.filter(carte => !carte.retiree);
  const cartes = [...actives, ...pending.filter(carte => carte.retiree)];
  return (
    <div className="space-y-2 px-4 py-2">
      {cartes.map((confirmation, rang) => (
        <ConfirmationItem
          key={confirmation.confirmation_id}
          confirmation={confirmation}
          premiereDuMessage={!!confirmation.idMessageAvis && actives.find(c => c.idMessageAvis === confirmation.idMessageAvis) === confirmation}
          rang={rang}
          combien={actives.length}
          passerAuSecondAccord={(id, bouton) => { relais.current = { id, bouton }; }}
        />
      ))}
    </div>
  );
}

function phrasesAVerifier(carte: PendingConfirmation): string[] {
  const phrases = carte.arguments._a_verifier;
  return Array.isArray(phrases) ? phrases.filter((phrase): phrase is string => typeof phrase === 'string' && phrase !== '') : [];
}

/** 0.94 : une adresse, un compte bancaire ou un lien que la personne n'a pas donné. Le moteur seul écrit ces phrases, jamais le modèle. */
function AVerifier({ id, phrases }: { id?: string; phrases: string[] }) {
  return (
    <div id={id} data-testid="a-verifier"
      className="mb-3 rounded-md border border-agent-amber/40 bg-agent-amber/10 p-2 text-xs text-text [overflow-wrap:anywhere]">
      <p className="font-semibold">À vérifier</p>
      {phrases.map(phrase => <p key={phrase} className="mt-1">{phrase}</p>)}
    </div>
  );
}

/** 0.94 : ce que le moteur dit de savoir avant d'accepter. Après le texte d'un mail, la phrase restait sous le bouton : elle se lit en tête. */
function ASavoir({ phrase }: { phrase: string }) {
  return (
    <p data-testid="a-savoir" className="mt-2 w-full rounded-md border border-border bg-surface-2 p-2 text-xs text-text [overflow-wrap:anywhere]">
      <span className="font-semibold">À savoir : </span>{phrase}
    </p>
  );
}

function baseToolName(toolName: string): string {
  return toolName.includes('__') ? toolName.split('__', 2)[1] : toolName;
}

function value(argumentsValue: Record<string, unknown>, key: string): string {
  return String(argumentsValue[key] ?? '');
}

function dateDeConfirmation(raw: string, fuseau = 'Europe/Paris'): string {
  if (!/^\d{4}-\d{2}-\d{2}(?:T|$)/.test(raw)) return raw;
  const dateSeule = raw.length === 10;
  const sansFuseau = !dateSeule && !/(Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(dateSeule ? `${raw}T00:00:00Z` : sansFuseau ? `${raw}Z` : raw);
  if (Number.isNaN(date.getTime())) return raw;
  try {
    return new Intl.DateTimeFormat('fr-FR', {
      weekday: 'long', day: 'numeric', month: 'long', year: 'numeric',
      ...(!dateSeule ? { hour: '2-digit' as const, minute: '2-digit' as const } : {}),
      timeZone: dateSeule || sansFuseau ? 'UTC' : fuseau,
    }).format(date);
  } catch { return raw; }
}

/** De minuit à minuit (ou 23 h 59), le moteur pose des journées entières : la carte nomme le premier et le dernier jour. */
function journeesEntieres(debut: string, fin: string, fuseau: string): [string, string] | null {
  const mural = (raw: string) => {
    const instant = new Date(raw);
    if (!/^\d{4}-\d{2}-\d{2}T.*Z$/.test(raw) || Number.isNaN(instant.getTime())) return null;
    try {
      const [jour, heure] = new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeStyle: 'short', timeZone: fuseau }).format(instant).split(' ');
      return { jour, heure };
    } catch { return null; }
  };
  const [a, z] = [mural(debut), mural(fin)];
  if (!a || !z || a.heure !== '00:00' || z.jour < a.jour || !['00:00', '23:59'].includes(z.heure)) return null;
  if (z.heure === '23:59') return [a.jour, z.jour];
  const veille = new Date(`${z.jour}T00:00:00Z`);
  veille.setUTCDate(veille.getUTCDate() - 1);
  const dernier = veille.toISOString().slice(0, 10);
  return [a.jour, dernier < a.jour ? a.jour : dernier];
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  if (!children) return null;
  return <div><dt className="inline text-text-muted">{label} : </dt><dd className="inline whitespace-pre-wrap text-text">{children}</dd></div>;
}

// Les instants de la carte sont en UTC. Sans fuseau indiqué, les lire comme l’écran Agenda.
function fuseauAgenda(args: Record<string, unknown>): string {
  return value(args, 'timezone') || Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Paris';
}

function DestinationAgenda({ destination }: { destination: Record<string, unknown> }) {
  const provider = value(destination, 'provider');
  const fournisseur = provider === 'google' ? 'Google Calendar' : provider === 'caldav' ? 'CalDAV'
    : provider === 'microsoft' ? 'Outlook' : 'Local';
  const account = value(destination, 'account');
  return (
    <>
      <Detail label={destination.par_defaut ? 'Agenda par défaut' : 'Calendrier'}>{value(destination, 'calendar_name') || 'Destination à vérifier'}</Detail>
      {/* Avant l’accord, rappeler que les autres dossiers voient aussi l’événement. */}
      <p className="pt-1 text-xs leading-4 text-warning">
        Cet agenda est commun à tous tes dossiers : l’événement sera visible
        depuis n’importe quelle conversation.
      </p>
      <Detail label="Fournisseur">{fournisseur}</Detail>
      {account && <Detail label="Compte">{account}</Detail>}
    </>
  );
}

function CalendarDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  const args = confirmation.arguments;
  const destination = (args._confirmation_destination || {}) as Record<string, unknown>;
  const attendees = value(args, 'attendees');
  const willCreateCalendar = Boolean(destination.will_create_calendar);
  const fuseau = fuseauAgenda(args);
  const journees = journeesEntieres(value(args, 'start'), value(args, 'end'), fuseau);
  return (
    <dl className="mb-3 space-y-1 text-xs text-text-muted">
      <Detail label="Événement">{value(args, 'summary')}</Detail>
      {journees ? (
        <Detail label="Journée entière">{journees[0] === journees[1] ? dateDeConfirmation(journees[0]) : `du ${dateDeConfirmation(journees[0])} au ${dateDeConfirmation(journees[1])}`}</Detail>
      ) : (
        <>
          <Detail label="Début">{dateDeConfirmation(value(args, 'start'), fuseau)}</Detail>
          <Detail label="Fin">{dateDeConfirmation(value(args, 'end'), fuseau)}</Detail>
          <Detail label="Fuseau">{fuseau}</Detail>
        </>
      )}
      <DestinationAgenda destination={destination} />
      {attendees && <Detail label="Participants">{attendees}</Detail>}
      {value(args, 'location') && <Detail label="Lieu">{value(args, 'location')}</Detail>}
      {value(args, 'description') && <Detail label="Description">{value(args, 'description')}</Detail>}
      {/* 0.94 : un créneau déjà pris, une date passée ou que la personne n’a pas dite se lit avant le oui. */}
      <Detail label={LIBELLES_DES_ARGUMENTS.a_savoir}>{value(args, 'a_savoir')}</Detail>
      {willCreateCalendar && <div className="mt-2 rounded-md border border-agent-amber/30 bg-agent-amber/10 p-2 text-agent-amber">Aucun calendrier local n’existe encore. La confirmation créera aussi « Mon calendrier ».</div>}
    </dl>
  );
}

interface PieceDuMail {
  nom: string;
  client: string;
  montant: string;
  emission: boolean;
  genre: 'devis' | 'facture';
}

function pieceDuMail(carte: PendingConfirmation): PieceDuMail | null {
  if (carte.tool_name !== 'send_email') return null;
  const piece = carte.arguments._piece_ecran as PieceDuMail | undefined;
  return piece?.nom ? piece : null;
}

function PdfDuMail({ confirmation, piece }: { confirmation: PendingConfirmation; piece: PieceDuMail }) {
  const [ouvert, ouvrir] = useState(false);
  const [url, montrer] = useState('');
  const [texte, afficherTexte] = useState('');
  const [erreur, signaler] = useState(false);
  useEffect(() => {
    if (!ouvert) return;
    let active = true;
    let adresse: string | undefined;
    void lirePdfDuMail(confirmation.conversationId, confirmation.confirmation_id).then(async (contenu) => {
      if (contenu.type.startsWith('text/plain')) {
        const lecture = await contenu.text();
        if (active) afficherTexte(lecture);
        return;
      }
      if (!active) return;
      adresse = URL.createObjectURL(contenu);
      montrer(adresse);
    }).catch(() => { if (active) signaler(true); });
    return () => {
      active = false;
      if (adresse) URL.revokeObjectURL(adresse);
    };
  }, [ouvert, confirmation.conversationId, confirmation.confirmation_id]);

  return (
    <div className="my-2 rounded-md border border-border p-2 text-text [overflow-wrap:anywhere]">
      <dt className="font-medium">Pièce jointe · {piece.nom}</dt>
      <dd>
        <p>{piece.client} · {piece.montant}</p>
        {piece.emission && <p className="mt-1">
          {piece.genre === 'facture' ? 'La facture sera émise' : 'Le devis sera émis'} avant l’envoi, même si l’envoi échoue.
        </p>}
        <button type="button" className="mt-1 underline" aria-expanded={ouvert} onClick={() => {
          montrer('');
          afficherTexte('');
          signaler(false);
          ouvrir(!ouvert);
        }}>{ouvert ? 'Masquer le PDF' : 'Voir le PDF'}</button>
        {ouvert && (erreur ? <p role="alert">Aperçu indisponible. Demande une nouvelle carte.</p>
          : texte ? <div className="mt-2 max-h-80 overflow-y-auto" tabIndex={0} title={piece.nom}>
            <p className="font-medium">Texte du PDF</p>
            <p className="whitespace-pre-wrap">{texte}</p>
          </div> : url ? <object type="application/pdf" title={piece.nom} data={url} className="mt-2 h-80 w-full">
            <a href={url} download={piece.nom} className="underline">Ouvrir le PDF dans un lecteur</a>
          </object> : <p role="status">Ouverture du PDF…</p>)}
      </dd>
    </div>
  );
}

interface CopieCachee {
  nombre: number;
  adresses: string[];
  sans_adresse: string[];
}

function DestinatairesCaches({ liste }: { liste: CopieCachee }) {
  const sansAdresse = liste.sans_adresse.length;
  return (
    <div className="my-2 rounded-md border border-border p-2 text-text [overflow-wrap:anywhere]">
      <dt className="font-semibold">{liste.nombre} destinataire{liste.nombre > 1 ? 's' : ''} en copie cachée</dt>
      <dd>
        <p>Chaque adresse reste invisible aux autres clients.</p>
        {sansAdresse > 0 && <p className="mt-1 text-agent-amber">
          {sansAdresse === 1 ? '1 client sans adresse valide ne recevra pas le mail.'
            : `${sansAdresse} clients sans adresse valide ne recevront pas le mail.`}
        </p>}
        <details className="mt-1">
          <summary className="cursor-pointer underline">Vérifier les adresses</summary>
          <div className="mt-1 max-h-48 overflow-y-auto" tabIndex={0}>
            {sansAdresse > 0 && <>
              <p className="font-medium">Sans adresse valide</p>
              <ul>{liste.sans_adresse.map((nom, i) => <li key={i}>{nom}</li>)}</ul>
            </>}
            <p className="font-medium">Copie cachée (Cci)</p>
            <ul>{liste.adresses.map(adresse => <li key={adresse}>{adresse}</li>)}</ul>
          </div>
        </details>
      </dd>
    </div>
  );
}

function pieceEnAttente(carte: PendingConfirmation) {
  return carte.tool_name === 'send_email' && 'attachments' in carte.arguments;
}

// Même périmètre que plusieurs_adresses_visibles au moment de la décision.
function adressesVisibles(args: Record<string, unknown>): string[] {
  const adresses = [args.to, args.cc].flatMap(champ => Array.isArray(champ) ? champ : [champ])
    .flatMap(ligne => typeof ligne === 'string' ? ligne.split(/[,;]/u) : [])
    .map(adresse => adresse.trim()).filter(Boolean);
  return [...new Set(adresses)];
}

function EmailDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  const args = confirmation.arguments;
  const destination = (args._confirmation_destination || {}) as Record<string, unknown>;
  const piece = pieceDuMail(confirmation);
  const cci = args._cci_ecran as CopieCachee | undefined;
  const expediteur = value(destination, 'account');
  const erreurDestination = value(destination, 'error');
  return (
    <dl className="mb-3 space-y-1 text-xs text-text-muted">
      {/* Finding 1 (30/08) : sans l'expéditeur, on confirmait un envoi
          dont on ne savait pas DE QUEL compte il partait. */}
      {expediteur && <Detail label="De">{expediteur}</Detail>}
      {erreurDestination && (
        <div className="mt-1 rounded-md border border-error/30 bg-error/10 p-2 text-error">{erreurDestination}</div>
      )}
      {cci && <DestinatairesCaches liste={cci} />}
      <Detail label="À">{value(args, 'to')}</Detail>
      <Detail label="Adresse de réponse (Reply-To)">{value(args, 'reply_to')}</Detail>
      {/* B-1293 : la copie part avec le message, elle se voit avant l'envoi. */}
      <Detail label="Copie (Cc)">{value(args, 'cc')}</Detail>
      <Detail label="Objet">{value(args, 'subject')}</Detail>
      {pieceEnAttente(confirmation) && (
        <div className="my-1 rounded-md border border-agent-amber/40 p-2 text-text">
          <dt className="font-medium">Aucun fichier n’est joint. Envoi bloqué.</dt>
          <dd>Pour joindre un devis ou une facture, redemande le mail avec sa référence.</dd>
          {Array.isArray(args.attachments) && args.attachments.map((nom, i) => (
            <dd key={i} className="break-words">{String(nom)}</dd>
          ))}
        </div>
      )}
      {piece && <PdfDuMail confirmation={confirmation} piece={piece} />}
      <Detail label="Message">{value(args, 'body')}</Detail>
      {/* Tout autre argument public part aussi : on le montre plutôt que le taire. */}
      {Object.entries(args)
        .filter(([key]) => !key.startsWith('_') && !CHAMPS_EMAIL_AFFICHES.has(key)
          && !(key === 'attachments' && pieceEnAttente(confirmation)))
        .map(([key, raw]) => (
          <Detail key={key} label={LIBELLES_DES_ARGUMENTS[key] ?? key}>
            {raw == null ? '' : typeof raw === 'string' ? (key === 'prevenir_sans_reponse_le' ? dateDeConfirmation(raw) : raw) : typeof raw === 'boolean' ? (raw ? 'oui' : 'non') : JSON.stringify(raw)}
          </Detail>
        ))}
    </dl>
  );
}

const CHAMPS_EMAIL_AFFICHES = new Set(['to', 'cc', 'subject', 'body', 'is_html', 'reply_to']);

// B-1480 : les actions natives se confirment en français, comme le document
// (B-1454). Une clé inconnue (outil de connecteur) garde son nom.
const TITRES_DES_OUTILS: Record<string, string> = {
  create_task: 'Confirmer la création de la tâche',
  programmer: 'Confirmer la programmation',
  modifier_ou_annuler: 'Confirmer le changement',
  create_invoice: 'Confirmer le brouillon de facture, de devis ou d’avoir',
  create_contact: 'Confirmer la création du contact',
  create_project: 'Confirmer la création du projet',
  web_search: 'Confirmer la recherche sur le web',
  browser_navigate: 'Confirmer la navigation web',
  telecharger_donnees_web: 'Confirmer le téléchargement des données',
  poursuivre_la_tache: 'Continuer la tâche : 25 étapes de plus',
};

/** 0.94 : la carte sait quelle pièce elle prépare, son titre aussi. */
const TITRES_DES_PIECES: Record<string, string> = {
  devis: 'Confirmer le brouillon de devis', facture: 'Confirmer le brouillon de facture', avoir: 'Confirmer le brouillon d’avoir',
};

const GESTES_QUI_CHANGENT_UNE_LISTE = new Set(['modifier_ou_annuler', 'create_task', 'create_calendar_event', 'programmer', 'create_invoice']);

/** 0.93 : changer ou annuler ce qui existe. Le titre dit le geste, la carte dit l'élément, avant et après. */
const TITRES_DU_CHANGEMENT: Record<string, string> = {
  modifier: 'Confirmer la modification',
  terminer: 'Confirmer que c’est terminé',
  rouvrir: 'Remettre la tâche à faire',
  annuler: 'Confirmer la suppression',
};

/** 0.92 (réglage 1 de Ludo du 16/12) : les cartes qui peuvent ouvrir un accord de tâche. */
const OUTILS_QUI_OUVRENT = new Set(['web_search', 'browser_navigate', 'telecharger_donnees_web']);

const LIBELLES_DES_ARGUMENTS: Record<string, string> = {
  title: 'Titre',
  element: 'Concerne',
  avant: 'Avant',
  apres: 'Après',
  a_savoir: 'À savoir',
  due_date: 'Échéance',
  prevenir_sans_reponse_le: 'Me prévenir sans réponse le',
  type: 'Quoi',
  heure: 'Heure',
  jours: 'Jours',
  date: 'Date',
  texte: 'Me rappeler de',
  destinataire: 'Destinataire du mail suivi',
  mail_suivi: 'Mail à surveiller',
  priority: 'Priorité',
  contact_id: 'Client',
  contact_name: 'Contact',
  project_name: 'Projet',
  document_type: 'Type de document',
  facture_origine: 'Facture corrigée',
  suivi_acomptes: 'Suivi des acomptes',
  acompte_sur: 'Acompte sur le devis',
  solde_devis: 'Solde du devis, qui passera à « Converti »',
  devis_origine: 'Devis facturé, qui passera à « Converti »',
  service_date: 'Date des travaux ou de la livraison',
  purchase_order: 'Bon de commande',
  currency: 'Devise',
  tva_applicable: 'TVA',
  lines: 'Lignes du brouillon',
  first_name: 'Prénom',
  last_name: 'Nom',
  company: 'Entreprise',
  email: 'E-mail',
  phone: 'Téléphone',
  address: 'Adresse',
  etape: 'Étape',
  notes: 'Notes',
  client_address: 'Adresse du client',
  name: 'Nom',
  description: 'Description',
  status: 'Statut',
  budget: 'Budget',
  tags: 'Étiquettes',
  query: 'Recherche',
  max_results: 'Nombre maximal de résultats',
  url: 'Adresse web',
  action: 'Action',
  selector: 'Élément visé',
  value: 'Valeur',
};

/** Jumeau de OUTILS_LECTURE_ODOO (services/mcp_odoo.py). Un nom inconnu passe pour une écriture : son détail reste ouvert. */
const LECTURES_ODOO = new Set([
  'search_records', 'get_record', 'get_fields', 'get_current_context', 'list_models', 'list_resource_templates', 'read_attachment',
  'list_record_attachments', 'aggregate_records',
]);

function estOutilDeConnecteur(toolName: string): boolean {
  return toolName.includes('__');
}

/** Lot odoo4 : la phrase de la carte posée par le moteur (Odoo), sinon null. */
function resumeDeCarte(confirmation: PendingConfirmation): string | null {
  const resume = confirmation.arguments._resume_ecran;
  return estOutilDeConnecteur(confirmation.tool_name) && typeof resume === 'string' && resume.trim()
    ? resume : null;
}

// 0.91 (lot phrases, Hélène) : une carte d'action native ne montre que des
// mots. Plus d'identifiant (« Client : c75536a8-… »), de « true », de
// « null » ni de code anglais (« high », « EUR ») : le nom du client vient
// du moteur (`_contact_ecran`), les montants s'écrivent en euros.
const VALEURS_EN_FRANCAIS: Record<string, Record<string, string>> = {
  type: { point: 'Point du jour qui revient', rappel: 'Rappel', alerte_sans_reponse: 'Alerte si un mail reste sans réponse' },
  priority: { low: 'Basse', medium: 'Normale', normal: 'Normale', high: 'Haute', urgent: 'Urgente' },
  document_type: { devis: 'Devis', facture: 'Facture', avoir: 'Avoir', quote: 'Devis', invoice: 'Facture' },
  currency: { EUR: 'Euro (€)', CHF: 'Franc suisse (CHF)', USD: 'Dollar américain ($)', GBP: 'Livre sterling (£)', CAD: 'Dollar canadien ($ CA)' },
  status: { todo: 'À faire', in_progress: 'En cours', done: 'Terminée', active: 'En cours', completed: 'Terminé', on_hold: 'En pause', cancelled: 'Annulé', archived: 'Archivé' },
};

function montant(valeur: unknown, devise: unknown): string {
  const nombre = typeof valeur === 'number' ? valeur : Number(String(valeur ?? '').replace(',', '.'));
  if (!Number.isFinite(nombre)) return String(valeur ?? '');
  const code = typeof devise === 'string' && /^[A-Z]{3}$/.test(devise) ? devise : 'EUR';
  try {
    return new Intl.NumberFormat('fr-FR', { style: 'currency', currency: code }).format(nombre);
  } catch {
    return `${nombre} ${code}`;
  }
}

function tauxDeLigne(ligne: Record<string, unknown>): string {
  return String(ligne.tva_rate ?? 20).replace('.', ',');
}

function lignesDuBrouillon(args: Record<string, unknown>): Record<string, unknown>[] {
  return Array.isArray(args.lines)
    ? args.lines.filter((l): l is Record<string, unknown> => !!l && typeof l === 'object') : [];
}

/** Les cases portent sur les lignes. Le montant accepté est celui de la pièce entière. */
function detailDuBrouillon(args: Record<string, unknown>, avecCases: boolean) {
  const sansTva = args.tva_applicable === false;
  const lues = lignesDuBrouillon(args);
  // Le solde reprend les centimes établis sur les pièces, même pour les déductions.
  const montants = lues.map((ligne) => args.solde_devis && typeof ligne.total_ht === 'number' && typeof ligne.total_ttc === 'number'
    ? { ht: ligne.total_ht, ttc: ligne.total_ttc }
    : montantsDeLigne(Number(ligne.quantity ?? 1), Number(ligne.unit_price_ht), Number(ligne.tva_rate ?? 20), !sansTva));
  const ht = auCentime(montants.reduce((somme, m) => somme + m.ht, 0));
  const ttc = auCentime(montants.reduce((somme, m) => somme + m.ttc, 0));
  const somme = (horsTaxe: number, toutesTaxes: number) => (
    sansTva || toutesTaxes === horsTaxe
      ? <>{montant(toutesTaxes, args.currency)}{sansTva ? '' : ' (TVA 0 %)'}</>
      : <>{montant(toutesTaxes, args.currency)} TTC ({montant(horsTaxe, args.currency)} HT + {montant(auCentime(toutesTaxes - horsTaxe), args.currency)} de TVA)</>
  );
  const total = Number.isFinite(ht) && Number.isFinite(ttc) && (
    <div key="total" className="mt-1 font-semibold" data-testid="carte-total">
      Total : {somme(ht, ttc)}
    </div>
  );
  const Ligne = avecCases ? 'span' : 'div';
  const lignes = lues.map((ligne, i) => {
    const prix = montants[i];
    return (
      <Ligne key={i} className={avecCases ? undefined : 'mt-1 border-l-2 border-border pl-2'}>
        {String(ligne.description ?? '')} : {args.solde_devis
          ? <>{montant(prix.ttc, args.currency)} TTC ({montant(prix.ht, args.currency)} HT)</>
          : <>{String(ligne.quantity ?? 1).replace('.', ',')} × {montant(ligne.unit_price_ht ?? 0, args.currency)} HT</>}
        {sansTva ? '' : ` ; TVA ${tauxDeLigne(ligne)} %`}
        {avecCases && lues.length > 1 && Number.isFinite(prix.ht) && Number.isFinite(prix.ttc) && (
          <span className="block">Sous-total : {somme(prix.ht, prix.ttc)}</span>
        )}
      </Ligne>
    );
  });
  return { lignes, total };
}

/** Une ligne de carte : [libellé, valeur], ou null quand rien d'utile n'est à lire. */
function ligneDeCarte(key: string, raw: unknown, args: Record<string, unknown>): [string, ReactNode] | null {
  const libelle = LIBELLES_DES_ARGUMENTS[key] ?? key;
  if (raw == null || raw === '') return null;
  // Les notes d'un brouillon de facturation partent chez le client, sur le PDF.
  if (key === 'notes' && Array.isArray(args.lines)) return ['Notes imprimées sur la pièce', String(raw)];
  if (key === 'contact_id') {
    // La tâche liée à un contact porte déjà son nom (contact_name).
    if (typeof args.contact_name === 'string' && args.contact_name) return null;
    const nom = typeof args._contact_ecran === 'string' && args._contact_ecran ? args._contact_ecran : 'un contact de ton carnet';
    return [libelle, nom];
  }
  if (key.endsWith('_id') || key === 'geste') return null;
  // Un devis n'est pas dû : sa date dit jusqu'à quand il vaut.
  if (key === 'due_date' && args.document_type === 'devis' && typeof raw === 'string') return ['Valable jusqu’au', dateDeConfirmation(raw)];
  if (key === 'budget' && typeof raw === 'number') return [libelle, montant(raw, 'EUR')];
  if (key === 'etape' && raw === 'client actif') return ['Rangement', 'Dans tes clients : elle recevra tes mails à tous.'];
  if (key === 'tva_applicable') {
    if (raw === false) return ['TVA', 'non applicable'];
    const taux = [...new Set(lignesDuBrouillon(args).map(tauxDeLigne))];
    return ['TVA', taux.length === 1 ? `${taux[0]} %` : taux.length > 1 ? 'selon les lignes' : 'applicable'];
  }
  if (key === 'lines' && Array.isArray(raw)) {
    const { lignes, total } = detailDuBrouillon(args, false);
    return [libelle, [...lignes, total]];
  }
  if (typeof raw === 'boolean') return [libelle, raw ? 'oui' : 'non'];
  if (typeof raw === 'string') {
    if (key === 'jours' && /^[1-7]+$/.test(raw)) return [libelle, joursEnClair(raw)];
    const traduit = VALEURS_EN_FRANCAIS[key]?.[raw];
    if (traduit) return [libelle, traduit];
    if (key === 'start' || key === 'end') {
      // La carte à cocher (document) dit les mêmes jours que la carte simple.
      const fuseau = fuseauAgenda(args);
      const journees = journeesEntieres(value(args, 'start'), value(args, 'end'), fuseau);
      return [libelle, dateDeConfirmation(journees ? journees[key === 'start' ? 0 : 1] : raw, fuseau)];
    }
    return [libelle, ['due_date', 'issue_date', 'service_date', 'valid_until', 'date'].includes(key) ? dateDeConfirmation(raw) : raw];
  }
  if (Array.isArray(raw) && raw.every((element) => typeof element === 'string' || typeof element === 'number')) {
    return raw.length ? [libelle, raw.join(', ')] : null;
  }
  return [libelle, typeof raw === 'number' ? String(raw).replace('.', ',') : JSON.stringify(raw)];
}

function GenericDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  // Passe 4 : hors e-mail et agenda, la carte empruntait le titre « envoi
  // de l'email » et des champs vides. Confirmer à l'aveugle. On montre les
  // arguments, sans les clés internes (_confirmation_*) ; pour un connecteur,
  // le nom complet de l'outil reste la trace du connecteur visé, et ses
  // arguments restent bruts (leur sens dépend du connecteur).
  const entries = Object.entries(confirmation.arguments).filter(
    ([key]) => !key.startsWith('_'),
  );
  const connecteur = estOutilDeConnecteur(confirmation.tool_name);
  if (connecteur) {
    const declares = confirmation.arguments._champs_connecteur;
    if (declares && typeof declares === 'object' && !Array.isArray(declares)) {
      entries.push(...Object.entries(declares));
    }
    // Avec l’accord mémoire, la pile de Jeanne ne fait plus que 88 px.
    // Laisser le chemin à côté du connecteur tant que la largeur le permet.
    const disposition = confirmation.tool_name.endsWith('__create_directory')
      ? 'flex flex-wrap gap-x-3 gap-y-1 [overflow-wrap:anywhere]'
      : 'mb-3 space-y-1';
    const brut = (
      <dl className={`${disposition} text-xs text-text-muted`}>
        <Detail label="Outil du connecteur">{confirmation.tool_name}</Detail>
        {entries.map(([key, raw]) => (
          <Detail key={key} label={key}>
            {raw == null ? 'Valeur vide' : typeof raw === 'string' ? raw || 'Texte vide' : JSON.stringify(raw)}
          </Detail>
        ))}
      </dl>
    );
    // Lot odoo4 : la phrase est dans le titre ; tout ce qui part reste lisible, replié.
    if (!resumeDeCarte(confirmation)) return brut;
    return (
      // 0.94 : « Publier un message sur le contact n° 12 » ne dit pas le message. Ce qui s'écrit dans Odoo se lit sans un clic.
      <details className="mb-3 text-xs text-text-muted" open={!LECTURES_ODOO.has(baseToolName(confirmation.tool_name))}>
        <summary className="cursor-pointer">Détail technique</summary>
        <div className="mt-1">{brut}</div>
      </details>
    );
  }
  const lignes = entries
    .map(([key, raw]) => [key, ligneDeCarte(key, raw, confirmation.arguments)] as const)
    .filter((entree): entree is readonly [string, [string, ReactNode]] => entree[1] !== null);
  // 0.94 : une personne rangée au mauvais endroit se voit avant l'accord, le mail « à tous mes clients » suit ce rangement.
  if (confirmation.tool_name === 'create_contact' && !confirmation.arguments.etape) {
    lignes.push(['etape', ['Rangement', 'Simple contact : elle ne recevra pas tes mails à tous tes clients.']]);
  }
  return (
    <dl className="mb-3 space-y-1 text-xs text-text-muted">
      {lignes.map(([key, [libelle, contenu]]) => (
        <Detail key={key} label={libelle}>{contenu}</Detail>
      ))}
    </dl>
  );
}

/** 0.93 (décision du 17/12) : ce que dit la carte d'une écriture tirée d'un document. */
export const CONSIGNE_DES_CHAMPS = 'Relis jusqu’à la dernière ligne : « Tout est vérifié » s’allume et accepte tout d’un seul geste. Tu peux aussi cocher ligne par ligne. La fiche gardera cette origine.';

const LIBELLES_DU_RENDEZ_VOUS: Record<string, string> = {
  summary: 'Événement', start: 'Début', end: 'Fin', timezone: 'Fuseau', location: 'Lieu', attendees: 'Participants',
  all_day: 'Toute la journée', contact_id: 'Contact', project_id: 'Projet',
};

/** Les champs que le moteur demande de valider un à un, ou null pour une carte ordinaire. */
function champsDemandes(confirmation: PendingConfirmation): string[] | null {
  const champs = confirmation.arguments._champs_a_valider;
  return Array.isArray(champs) && champs.length > 0 && champs.every((c) => typeof c === 'string') ? champs : null;
}

/** Aucun champ demandé ne disparaît : à défaut de libellé, sa clé et sa valeur brutes se lisent. */
function champLisible(champ: string, args: Record<string, unknown>, lignes?: ReactNode[]): [string, ReactNode] {
  const rang = champ.startsWith('lines.') ? Number(champ.slice(6)) : null;
  if (rang !== null) {
    return [`Ligne ${rang + 1}`, lignes?.[rang] ?? ''];
  }
  const nom = champ === 'contact_id' && typeof args.contact_name === 'string' && args.contact_name;
  if (nom) return ['Contact', nom];
  const lu = ligneDeCarte(champ, args[champ], args);
  const libelle = LIBELLES_DES_ARGUMENTS[champ] ?? LIBELLES_DU_RENDEZ_VOUS[champ] ?? champ;
  if (lu) return [libelle, lu[1]];
  const brut = args[champ];
  return [libelle, typeof brut === 'string' ? brut : JSON.stringify(brut)];
}

function ChampsAValider({ confirmation, champs, coches, cocher, liste }: {
  confirmation: PendingConfirmation; champs: string[]; coches: string[]; cocher: (champ: string) => void;
  liste: RefObject<HTMLDivElement | null>;
}) {
  const detail = champs.some(champ => champ.startsWith('lines.'))
    ? detailDuBrouillon(confirmation.arguments, true) : null;
  const reste = champs.filter((champ) => !coches.includes(champ)).length;
  const destination = confirmation.arguments._confirmation_destination as { will_create_calendar?: boolean } | undefined;
  return (
    <fieldset className="m-0 mb-3 min-w-0 border-0 p-0 text-xs">
      <legend className="mb-2 p-0 text-text [overflow-wrap:anywhere]">
        Informations tirées de {nommerLesDocuments(confirmation.arguments._documents_d_origine)}. {CONSIGNE_DES_CHAMPS}
      </legend>
      <div ref={liste} className="space-y-1.5">
        {champs.map((champ) => {
          const [libelle, contenu] = champLisible(champ, confirmation.arguments, detail?.lignes);
          return (
            <label key={champ} data-ligne={champ} className="flex cursor-pointer items-start gap-2">
              <input type="checkbox" checked={coches.includes(champ)} onChange={() => cocher(champ)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent)]" />
              <span className="min-w-0 [overflow-wrap:anywhere]">
                <span className="text-text-muted">{libelle} : </span>
                <span className="whitespace-pre-wrap text-text [&>div]:inline">{contenu}</span>
              </span>
            </label>
          );
        })}
      </div>
      {detail?.total}
      {confirmation.tool_name === 'create_calendar_event' && destination && (
        <dl className="mt-2 space-y-1 [overflow-wrap:anywhere]">
          <DestinationAgenda destination={destination} />
        </dl>
      )}
      {destination?.will_create_calendar && <p className="mt-2 text-text">La confirmation créera aussi « Mon calendrier ».</p>}
      <p role="status" className="mt-2 text-text-muted">
        {reste === 0 ? 'Tout est vérifié.' : reste === 1 ? 'Il reste une ligne à cocher.' : `Il reste ${reste} lignes à cocher.`}
      </p>
    </fieldset>
  );
}

// 0.91 (17 duodecies) : les recherches d'un même tour forment une carte. La
// liste se lit requête par requête, jamais en JSON.
function requetesDuLot(argumentsValue: Record<string, unknown>): string[] | null {
  const recherches = argumentsValue.recherches;
  if (!Array.isArray(recherches)) return null;
  return recherches
    .map((recherche) => (recherche && typeof recherche === 'object'
      ? String((recherche as Record<string, unknown>).query ?? '') : ''))
    .filter((requete) => requete.trim() !== '');
}

function RecherchesDetails({ requetes }: { requetes: string[] }) {
  return (
    <div className="mb-3 text-xs text-text-muted">
      <p>Chaque requête part chez le moteur de recherche :</p>
      <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-text">
        {requetes.map((requete, i) => <li key={i}>{requete}</li>)}
      </ol>
    </div>
  );
}

// B-1454 : la création d'un document se confirme en français, pas par le nom
// de l'outil et ses clés brutes.
const FORMATS_DE_DOCUMENT: Record<string, string> = {
  docx: 'Document Word (.docx)',
  xlsx: 'Tableur Excel (.xlsx)',
  pptx: 'Présentation PowerPoint (.pptx)',
  pdf: 'Document PDF (.pdf)',
};

function ContenuMarkdown({ contenu }: { contenu: string }) {
  return (
    <div>
      <dt className="sr-only">Contenu :</dt>
      <dd className="text-text">
        <CompactMarkdown className="whitespace-pre-line [&_h3]:mb-1" liensActifs={false}>{contenu}</CompactMarkdown>
      </dd>
    </div>
  );
}

interface FeuilleApercuClasseur {
  onglet: string | null;
  lignes: string[][];
}

interface DonneesApercuClasseur {
  feuilles: FeuilleApercuClasseur[];
  tronque: boolean;
  // 0.92 (défauts du 14/12) : graphiques et formules sur du vide, comme dans le fichier.
  constats?: string[];
}

function grilleDuClasseur(brut: unknown): DonneesApercuClasseur | null {
  if (!brut || typeof brut !== 'object') return null;
  const { feuilles, tronque, constats } = brut as Partial<DonneesApercuClasseur>;
  if (!Array.isArray(feuilles) || feuilles.length === 0 || typeof tronque !== 'boolean') return null;
  if (!feuilles.every(feuille => feuille
    && (feuille.onglet === null || typeof feuille.onglet === 'string')
    && Array.isArray(feuille.lignes) && feuille.lignes.length > 0
    && feuille.lignes.every(ligne => Array.isArray(ligne) && ligne.every(cellule => typeof cellule === 'string')))) return null;
  const constatsLus = Array.isArray(constats) ? constats.filter((c): c is string => typeof c === 'string' && c.trim() !== '') : [];
  return { feuilles, tronque, constats: constatsLus };
}

function ApercuClasseur({ feuilles, tronque, constats = [] }: DonneesApercuClasseur) {
  // 0.94 : sept colonnes coupaient les mots en deux (« Quant ité ») ; un tableau large défile, ses mots restent entiers.
  const styleCellule = 'border border-border px-2 py-0.5 whitespace-pre-wrap [overflow-wrap:break-word]';
  return (
    <div>
      <dt className="sr-only">Contenu :</dt>
      <dd className="space-y-2 text-text">
        {feuilles.map(({ onglet, lignes }, index) => {
          const [titre, entetes, ...donnees] = lignes;
          const nom = onglet ? `Onglet « ${onglet} » : ${titre[0]}` : titre[0];
          if (!entetes) return <p key={index}>{nom}</p>;
          const largeur = Math.max(entetes.length, ...donnees.map(ligne => ligne.length));
          const colonnes = Array.from({ length: largeur }, (_, i) => i);
          return (
            <div key={index} className="overflow-x-auto" tabIndex={0}>
            <table className="w-full border-collapse text-left">
              <caption className="text-left font-semibold">{nom}</caption>
              <thead>
                <tr>
                  {colonnes.map(i => <th key={i} scope="col" className={`${styleCellule} bg-surface-2 font-semibold`}>{entetes[i]}</th>)}
                </tr>
              </thead>
              <tbody>
                {donnees.map((ligne, numero) => (
                  <tr key={numero}>
                    {colonnes.map(i => <td key={i} className={`${styleCellule} align-top`}>{ligne[i]}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          );
        })}
        {tronque && <p>…</p>}
        {constats.map((constat, index) => <p key={`constat-${index}`}>{constat}</p>)}
      </dd>
    </div>
  );
}

interface Retouche {
  nom: string; bilan: string; changements: [string, string][]; ajouts: string[]; retires: string[]; aspects?: string[]; avis?: string[];
  /** « Mets tout en vert » : les couleurs du fichier, avant et après, puis ce qui garde la sienne. */
  couleurs?: [string, string][]; gardees?: string[];
}

function Pastille({ couleur }: { couleur: string }) {
  return <span className="inline-block h-4 w-4 rounded-sm border border-border align-middle" style={{ backgroundColor: `#${couleur}` }} />;
}

/** 0.93 : la carte d'un fichier de la personne montre ce qui y change, pas tout son texte. */
function RetoucheDetails({ retouche }: { retouche: Retouche }) {
  return (
    <div className="space-y-2 text-xs text-text-muted" data-testid="carte-retouche">
      <p className="text-text [overflow-wrap:anywhere]">
        Ton fichier « {retouche.nom} » est repris dans une copie, avec {retouche.bilan}.
        Le reste garde sa mise en page.
      </p>
      <ul className="list-disc space-y-1 pl-4 [overflow-wrap:anywhere]">
        {retouche.changements.map(([avant, apres], rang) => (
          <li key={`change-${rang}`}>« {avant} » devient <span className="text-text">« {apres} »</span></li>
        ))}
        {retouche.ajouts.map((ajout, rang) => <li key={`ajout-${rang}`}>Ajout : <span className="text-text">{ajout}</span></li>)}
        {retouche.retires.map((retire, rang) => <li key={`retire-${rang}`}>Retiré : {retire}</li>)}
        {retouche.aspects?.map((aspect, rang) => <li key={`aspect-${rang}`}>Mis en valeur : {aspect}</li>)}
      </ul>
      {(retouche.couleurs?.length ?? 0) > 0 && (
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="sr-only">Les couleurs du fichier, avant et après.</span>
          {retouche.couleurs?.filter(([a, b]) => /^[0-9A-F]{6}$/i.test(a) && /^[0-9A-F]{6}$/i.test(b)).map(([avant, apres]) => (
            <span key={avant} aria-hidden="true" className="inline-flex items-center gap-1" data-testid="couleur-changee">
              <Pastille couleur={avant} /> devient <Pastille couleur={apres} />
            </span>
          ))}
        </p>
      )}
      {(retouche.gardees?.length ?? 0) > 0 && <p className="[overflow-wrap:anywhere]">{retouche.gardees?.join(' ')}</p>}
      {/* Ce qui contredit la réponse au-dessus : le fichier fait foi, la personne le lit avant d'accepter. */}
      {retouche.avis?.map((avis, rang) => <p key={`avis-${rang}`} className="text-warning [overflow-wrap:anywhere]">{avis}</p>)}
    </div>
  );
}

function DocumentDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  const retouche = confirmation.arguments._retouche_ecran as Retouche | undefined;
  const format = String(confirmation.arguments.format ?? '').toLowerCase();
  const tailleAvant = confirmation.arguments._titre_affiche_avant;
  const avisAffiche = confirmation.arguments._avis_affiche;
  // 0.90.2 (Nadia, défaut 4) : pour un classeur, le moteur lit le classeur
  // construit en mémoire et rend ce qui sera écrit (« 5 % », `=C4*D4`).
  const apercuDuMoteur = confirmation.arguments._apercu_ecran;
  const grille = format === 'xlsx' ? grilleDuClasseur(confirmation.arguments._apercu_classeur) : null;
  const texteDuClasseur = typeof apercuDuMoteur === 'string' && apercuDuMoteur.trim() ? apercuDuMoteur : '';
  const contenu = texteDuClasseur || String(confirmation.arguments.content ?? '');
  const apercu = contenu.length > 280 ? `${contenu.slice(0, 280)}…` : contenu;
  const titre = typeof confirmation.arguments.title === 'string' ? confirmation.arguments.title.trim() : '';
  if (retouche) return <RetoucheDetails retouche={retouche} />;
  return (
    <dl className="space-y-1 text-xs text-text-muted">
      {/* N1 (Karim, 08/12) : la ligne Format ne disparaît jamais ; le moteur refuse déjà un appel sans format. */}
      <Detail label="Format">{FORMATS_DE_DOCUMENT[format] ?? (format ? format.toUpperCase() : 'non précisé')}</Detail>
      {titre && <Detail label="Titre">{titre}</Detail>}
      {/* 0.94 : un total qui ne retombe pas sur ses lignes se lit avant l'accord. */}
      {typeof confirmation.arguments.a_savoir === 'string' && confirmation.arguments.a_savoir && (
        <Detail label="À savoir">{confirmation.arguments.a_savoir}</Detail>
      )}
      {format === 'docx' && confirmation.arguments._affiche === true && typeof tailleAvant === 'string' && tailleAvant && (
        <Detail label="Affiche">
          Le titre mesure {tailleAvant}. {typeof avisAffiche === 'string' && avisAffiche ? avisAffiche : 'Sa taille sera vérifiée après la création de la copie.'}
        </Detail>
      )}
      {!grille && contenu.length > 280 && <Detail label="Aperçu">Début du document uniquement</Detail>}
      {grille ? <ApercuClasseur {...grille} /> : apercu && (texteDuClasseur ? (
        <Detail label="Contenu">{apercu}</Detail>
      ) : <ContenuMarkdown contenu={apercu} />)}
    </dl>
  );
}

/**
 * 0.91 (Nadia, Camille, vague 5) : pendant qu'une carte attend, le fil ne garde
 * qu'une bande étroite au-dessus d'elle et ne suit plus le bas (react-virtuoso
 * ne suit que si l'on y était déjà). Le reçu ajouté après « Confirmer » restait
 * donc hors de la vue, sous la réponse, jusqu'au rechargement. Confirmer est un
 * geste de la personne, comme l'envoi : on ramène le fil en bas, une fois le
 * reçu rendu (après le prochain affichage), et seulement dans le fil ouvert.
 */
function montrerLeRecu(conversationId: string) {
  if (useChatStore.getState().currentConversationId !== conversationId) return;
  const ramener = () => window.dispatchEvent(new CustomEvent('therese:scroll-chat-bottom'));
  if (typeof window.requestAnimationFrame === 'function') window.requestAnimationFrame(ramener);
  else setTimeout(ramener, 0);
}

/** 0.92 : ce que couvre « Autoriser toute la tâche », dit sur la carte (réglage 4 de Ludo du 16/12, mot pour mot). */
export const PORTEE_DE_L_ACCORD_DE_TACHE = 'Toute la tâche : THÉRÈSE enchaîne les recherches, lit les pages '
  + 'ou télécharge les données qu’elle trouve et crée le fichier demandé sans autre carte, 25 étapes au plus. '
  + 'Un mail, un rendez-vous ou un envoi par un connecteur te sera toujours demandé.';

/** 0.93 : la mise en page écrite par le modèle dure une à deux minutes. */
export const ATTENTE_DE_LA_MISE_EN_PAGE = 'Mise en page en cours. Elle peut demander une à deux minutes.';
const DELAI_AVANT_DE_LE_DIRE = 6000;

/** Rien pour un fichier prêt tout de suite ; au-delà, l'attente est dite. */
function AttenteDuDocument() {
  const [longue, setLongue] = useState(false);
  useEffect(() => {
    const minuterie = setTimeout(() => setLongue(true), DELAI_AVANT_DE_LE_DIRE);
    return () => clearTimeout(minuterie);
  }, []);
  return longue ? <p role="status" className="mt-2 text-xs text-text">{ATTENTE_DE_LA_MISE_EN_PAGE}</p> : null;
}

/** 0.92 (réglage 3 de Ludo) : ce que dit la carte « 25 étapes de plus ». */
export const PORTEE_DE_LA_POURSUITE = 'THÉRÈSE reprend la même tâche, avec le même accord, pour 25 étapes '
  + 'de plus au plus. Un mail, un rendez-vous ou un envoi par un connecteur te sera toujours demandé.';

/**
 * 0.92 : pendant une tâche menée sous accord, le compte des étapes faites et
 * l'arrêt. Le compte se lit chez le moteur ; rien ne s'affiche hors d'une tâche.
 */
function ProgresDeLaTache({ conversationId }: { conversationId: string }) {
  const [compte, setCompte] = useState<CompteEtapes | null>(null);
  const [arretDemande, setArretDemande] = useState(false);
  useEffect(() => {
    let actif = true;
    const lire = () => {
      // Une lecture impossible n'affiche rien : la carte reste celle d'avant.
      void Promise.resolve().then(() => etatDeLaTache(conversationId)).then((etat) => {
        if (actif) setCompte(etat.en_cours ? { faits: etat.faits, maximum: etat.maximum } : null);
      }).catch(() => undefined);
    };
    lire();
    const minuterie = setInterval(lire, 1000);
    return () => { actif = false; clearInterval(minuterie); };
  }, [conversationId]);
  if (!compte) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center justify-between gap-2" data-testid="progres-tache">
      <p role="status" className="text-xs text-text">
        {arretDemande ? 'Arrêt demandé : l’étape en cours se termine.' : `THÉRÈSE avance : ${libelleDuCompte(compte)}.`}
      </p>
      <Button
        variant="secondary" size="sm" disabled={arretDemande}
        onClick={() => { setArretDemande(true); void arreterLaTache(conversationId).catch(() => setArretDemande(false)); }}
      >
        <X className="mr-1 h-4 w-4" />
        Arrêter
      </Button>
    </div>
  );
}

function ConfirmationItem({ confirmation, premiereDuMessage, rang, combien, passerAuSecondAccord }: {
  confirmation: PendingConfirmation;
  premiereDuMessage: boolean;
  /** Sa place dans la pile et le nombre de cartes à trancher : une seule se voit à la fois sur un petit écran. */
  rang: number;
  combien: number;
  passerAuSecondAccord: (id: string, bouton: HTMLButtonElement) => void;
}) {
  const [busyLocal, setBusy] = useState<'approve' | 'cancel' | null>(null);
  // Sur un écran court la pile masque le fil. L'avis du tour accompagne
  // la première carte jusqu'à la dernière décision, puis revient au message.
  const avisDuMessage = useChatStore(s => confirmation.idMessageAvis
    ? s.currentConversation()?.messages.find(m => m.id === confirmation.idMessageAvis)?.avis
    : undefined);
  const avis = premiereDuMessage ? avisDuMessage : undefined;
  // Au retour, seules les cartes avec une réserve portent la référence.
  // Les deux lectures du fil et des cartes peuvent arriver dans les deux ordres.
  const avisManquant = confirmation.tour === undefined && !!confirmation.idMessageAvis && !avisDuMessage?.length;
  const lecture = useLectureDeCarte(JSON.stringify([confirmation.arguments, avis]), rang);
  const aSavoir = estOutilDeConnecteur(confirmation.tool_name) ? '' : value(confirmation.arguments, 'a_savoir');
  // Dite en tête, la phrase ne se répète pas dans le détail.
  const detail = aSavoir ? { ...confirmation, arguments: { ...confirmation.arguments, a_savoir: undefined } } : confirmation;
  // 0.91 (Camille, vague 4) : l'accord déjà parti survit au retour dans la
  // conversation (carte démontée puis remontée) ; le bouton reste inactif.
  const enCoursAuMagasin = useToolConfirmationStore((state) => state.enCours[confirmation.confirmation_id] ?? null);
  const busy = busyLocal ?? enCoursAuMagasin;
  const remove = useToolConfirmationStore((state) => state.remove);
  const addMessage = useChatStore((state) => state.addMessage);
  const toolName = baseToolName(confirmation.tool_name);
  const isCalendar = toolName === 'create_calendar_event';
  const serie = toolName === 'modifier_ou_annuler'
    ? confirmation.arguments._choix_serie as { ensemble?: string; limite?: string } | undefined
    : undefined;
  const [portee, choisirPortee] = useState<'jour' | 'serie'>();
  const versements = toolName === 'modifier_ou_annuler'
    ? confirmation.arguments._choix_versement as VersementPropose[] | undefined
    : undefined;
  const [choixVersement, choisirVersement] = useState<string>();
  const versement = versements?.find(option => option.id === choixVersement);
  const idBilan = versements ? `bilan-versement-${confirmation.confirmation_id}` : undefined;
  // La carte à lire jusqu'au bout compte comme un choix qui manque : aucun des boutons qui engagent ne répond avant.
  const choixManquant = avisManquant || !lecture.prete || (!!serie && !portee) || (!!versements && !versement);
  const isEmail = toolName === 'send_email';
  const sansPiece = pieceEnAttente(confirmation);
  const visibles = isEmail && !sansPiece ? adressesVisibles(confirmation.arguments) : [];
  const listeVisible = visibles.length > 1 ? JSON.stringify(visibles) : null;
  const [listeAcceptee, accepterListe] = useState<string | null>(null);
  const accordManquant = listeVisible !== null && listeAcceptee !== listeVisible;
  const piece = pieceDuMail(confirmation);
  const isDocument = toolName === 'generate_document';
  const relatif = confirmation.arguments._chemin_page_projet;
  const cheminPage = toolName === 'write_file' && typeof relatif === 'string' && relatif ? relatif : null;
  // Un chemin long repoussait les choix sous le bord de la pile à 800 × 600.
  // Garder le nom complet du connecteur et tous ses arguments dans la carte.
  const rechercheFichiers = confirmation.tool_name.endsWith('__search_files');
  const dossierConnecteur = confirmation.tool_name.endsWith('__create_directory');
  const listeDossier = confirmation.tool_name.endsWith('__list_directory');
  const idListe = listeDossier ? `liste-confirmation-${confirmation.confirmation_id}` : undefined;
  const chemin = confirmation.arguments.path;
  const cheminConnu = typeof chemin === 'string' && chemin.trim() ? chemin : null;
  const ecriture = !cheminPage && confirmation.tool_name.endsWith('__write_file');
  const idEcriture = ecriture ? `ecriture-confirmation-${confirmation.confirmation_id}` : undefined;
  const titreConnecteur = dossierConnecteur
    ? (cheminConnu
      ? <span className="[overflow-wrap:anywhere]">Créer le dossier « {cheminConnu} »</span>
      : 'Créer un dossier')
    : rechercheFichiers ? 'Rechercher des fichiers' : listeDossier ? (
      <span id={idListe} className="block">
        <span>Lister le contenu du dossier</span>
        {cheminConnu && <span className="sr-only"> Dossier « {cheminConnu} » </span>}
        <span className="block text-xs text-text">Cet accord ne crée aucun fichier.</span>
      </span>
    ) : null;
  // Le connecteur fournit le chemin proposé, pas l’existence de la cible.
  // À 800 × 600, le chemin entier peut repousser les deux choix hors de
  // la pile. Il reste dans le détail et dans la description de Confirmer.
  const segments = ecriture && cheminConnu && cheminConnu.length > 36 ? cheminConnu.split(/[\\/]/) : [];
  const cible = segments.at(-1) || cheminConnu;
  const parent = segments.at(-2);
  const avisEcriture = ecriture && (
    <span id={idEcriture} className="block [overflow-wrap:anywhere]">
      <span>{cible ? `Écrire dans « ${cible} »` : 'Écrire un fichier'}</span>
      {parent && <span className="block text-xs" aria-hidden="true">Dossier « {parent} »</span>}
      {cible !== cheminConnu && <span className="sr-only">Destination complète : {cheminConnu}</span>}
      <span className="block text-xs text-text">Si ce fichier existe déjà, son contenu risque d’être remplacé.</span>
    </span>
  );
  // Après « Lire la suite », l’en-tête du connecteur peut être hors du cadre.
  // Les choix restent alors au pied, même une fois la dernière ligne atteinte.
  const choixEnEntete = titreConnecteur !== null && !lecture.longue;
  const requetesDuLotDeRecherches = toolName === 'web_search' ? requetesDuLot(confirmation.arguments) : null;
  const choisirDossier = confirmation.tool_name === 'autoriser_dossier_local';
  const creerDossier = confirmation.tool_name === 'creer_dossier_local';
  // 0.91 (point 17 quinquies) : le dossier du volet devient le dossier de travail.
  const ouvrirDossier = confirmation.tool_name === 'ouvrir_dossier_volet';
  const choixEnCours = choisirDossier && busy === 'approve';
  const champs = champsDemandes(confirmation);
  // Ce que la personne accepte, ce sont ces lignes-là : une ligne qui change remet tout à relire.
  const contenuDesChamps = champs ? JSON.stringify([champs, confirmation.arguments]) : '';
  const [cochage, setCochage] = useState<{ contenu: string; champs: string[] }>({ contenu: '', champs: [] });
  const coches = cochage.contenu === contenuDesChamps ? cochage.champs : [];
  const cocherLesChamps = (choisis: string[]) => setCochage({ contenu: contenuDesChamps, champs: choisis });
  const champsIncomplets = champs !== null && champs.some((champ) => !coches.includes(champ));
  const listeDesChamps = useRef<HTMLDivElement>(null);
  const vue = useLignesVues(listeDesChamps, contenuDesChamps);
  const lignesPasVues = champs?.filter((champ) => !vue(champ)).length ?? 0;
  const [dUnSeulGeste, setDUnSeulGeste] = useState(false);
  const gesteLocal = choisirDossier || creerDossier || ouvrirDossier;
  const libelleDossier = value(confirmation.arguments, 'libelle');
  // 0.91 (lot dossier2) : chaque carte dit pour quel dossier elle demande l'accord.
  const nomACreer = value(confirmation.arguments, 'nom');
  const sousDossiers = Array.isArray(confirmation.arguments.sous_dossiers) ? confirmation.arguments.sous_dossiers.map(String) : [];
  const titreDossier = choisirDossier
    ? 'Autoriser ce dossier'
    : ouvrirDossier ? 'Ouvrir ce dossier à THÉRÈSE ?' : 'Confirmer la création du dossier';
  const Titre = creerDossier ? 'h2' : 'span';
  const idChemin = creerDossier ? `chemin-confirmation-${confirmation.confirmation_id}` : undefined;
  const titreSolde = toolName !== 'create_invoice' ? null
    : confirmation.arguments.solde_devis ? 'Confirmer le brouillon de facture de solde' : TITRES_DES_PIECES[value(confirmation.arguments, 'document_type')] ?? null;
  const title = cheminPage
    ? 'Enregistrer la page du projet'
    : isCalendar
      ? 'Confirmer la création du rendez-vous'
      : isEmail
        ? (sansPiece ? 'Mail en attente de pièce jointe' : 'Confirmer l’envoi de l’email')
        : isDocument
          ? 'Confirmer la création du document'
          : requetesDuLotDeRecherches && requetesDuLotDeRecherches.length > 1
            ? `Confirmer ${requetesDuLotDeRecherches.length} recherches sur le web`
            : (versements ? 'Enregistrer un paiement' : titreSolde)
              ?? resumeDeCarte(confirmation)
              ?? titreConnecteur
              ?? (estOutilDeConnecteur(confirmation.tool_name)
                ? `Confirmer l’outil « ${toolName} » d’un connecteur`
                : (toolName === 'modifier_ou_annuler' ? TITRES_DU_CHANGEMENT[value(confirmation.arguments, 'geste')] : undefined)
                  ?? TITRES_DES_OUTILS[toolName] ?? `Confirmer l’action ${toolName}`);

  // 0.92 : seule une carte que le moteur marque peut ouvrir un accord de tâche.
  const tachePossible = confirmation.accord_tache_possible === true && OUTILS_QUI_OUVRENT.has(toolName);
  const poursuite = toolName === 'poursuivre_la_tache';
  const aVerifier = phrasesAVerifier(confirmation);
  // Une date douteuse et une adresse inconnue partagent le même avertissement.
  const doute = aVerifier.length > 0 && aSavoir.match(/^À vérifier\s*:\s*(.+)$/su);
  if (doute) aVerifier.unshift(doute[1]);
  const idAVerifier = aVerifier.length > 0 ? `a-verifier-${confirmation.confirmation_id}` : undefined;
  const idLignesARelire = `lignes-a-relire-${confirmation.confirmation_id}`;
  const idPortee = tachePossible ? `portee-tache-${confirmation.confirmation_id}` : undefined;

  async function handle(approved: boolean, bouton: HTMLButtonElement, toutLaTache = false, valides = coches) {
    const magasin = useToolConfirmationStore.getState();
    if (approved && (sansPiece || choixManquant || accordManquant)) return;
    if (confirmation.retiree || busy !== null || magasin.enCours[confirmation.confirmation_id]) return;
    let composeur = bouton === document.activeElement ? document.getElementById('chat-input') : null;
    setBusy(approved ? 'approve' : 'cancel');
    // Le dossier à choisir n'est pas encore un accord parti : seul le geste
    // envoyé au moteur est retenu hors de la carte.
    const marquer = () => magasin.marquerEnCours(confirmation.confirmation_id, approved ? 'approve' : 'cancel');
    if (!choisirDossier || !approved) marquer();
    let retirerLaCarte = !choisirDossier || !approved;
    try {
      let dossierChoisi: string | undefined;
      if (choisirDossier && approved) {
        const dossierParDefaut = libelleDossier === 'Bureau' ? desktopDir : documentDir;
        // En ouvrant le parent, le dossier demandé peut être sélectionné dans la liste.
        const defaultPath = await dossierParDefaut().then(dirname).catch(() => undefined);
        const selection = await open({
          directory: true, multiple: false, defaultPath,
          title: libelleDossier === 'Bureau' ? 'Choisir le Bureau' : 'Choisir Documents',
        });
        if (typeof selection !== 'string'
          || useChatStore.getState().currentConversationId !== confirmation.conversationId) return;
        dossierChoisi = selection;
        retirerLaCarte = true;
        marquer();
      }
      const response = await confirmTool(confirmation.confirmation_id, approved, {
        conversation_id: confirmation.conversationId,
        dossier_choisi: dossierChoisi,
        ...(approved && toutLaTache && tachePossible ? { accord_tache: true } : {}),
        ...(approved && champs ? { champs_valides: valides } : {}),
        ...(approved && listeVisible ? { accord_adresses_visibles: true } : {}),
        ...(approved && versement ? { choix_versement: versement.id } : {}),
        ...(approved && serie && portee ? { portee_rendez_vous: portee } : {}),
      });
      if (!approved && gesteLocal) {
        addMessage({
          role: 'assistant', gesteLocal,
          content: response.result || (ouvrirDossier
            ? 'Rien n’a changé : THÉRÈSE n’a pas accès à ce dossier.' : 'Rien n’a été créé.'),
        }, confirmation.conversationId);
      }
      if (approved) {
        // 0.91 : la reprise après recherche peut préparer plusieurs actions
        // (document, mail, tâche) ; chacune attend son propre accord.
        for (const suite of response.confirmations ?? []) {
          useToolConfirmationStore.getState().add({
            ...suite, conversationId: confirmation.conversationId, tour: confirmation.tour,
          });
        }
        // 0.92 (D-01) : les cartes sœurs que l'accord de tâche a prises en charge.
        for (const couverte of response.cartes_couvertes ?? []) {
          if (couverte !== confirmation.confirmation_id) remove(couverte);
        }
        if (response.confirmation) {
          if (choisirDossier && response.confirmation.tool_name === 'creer_dossier_local'
            && bouton === document.activeElement
            && useChatStore.getState().currentConversationId === confirmation.conversationId) {
            composeur = null;
            passerAuSecondAccord(response.confirmation.confirmation_id, bouton);
          }
          // La suite (tâche après le contact) hérite de l'envoi de sa carte.
          useToolConfirmationStore.getState().add({
            ...response.confirmation, conversationId: confirmation.conversationId, tour: confirmation.tour,
          });
        }
        if (typeof response.dossier_cree === 'string' && response.dossier_cree) {
          useVoletFichiersStore.getState().signalerDossierCree();
        }
        if (toolName === 'create_contact' || toolName === 'modifier_ou_annuler') {
          void useContactsStore.getState().fetchContacts().catch(() => undefined);
        }
        // 0.93 : l'agenda ou les tâches ouverts à côté du fil montraient encore l'ancienne heure.
        if (piece || GESTES_QUI_CHANGENT_UNE_LISTE.has(toolName)) window.dispatchEvent(new CustomEvent(LISTES_A_RELIRE));
        const fichiers = response.skill_files ?? [];
        addMessage({
          id: response.message_id,
          dossierCree: response.message_id ? response.dossier_cree : undefined,
          detailTechnique: response.detail_technique || undefined,
          gesteLocal,
          role: 'assistant',
          content: response.result || (isCalendar ? 'Rendez-vous créé.' : isEmail ? 'Email envoyé.' : 'Action exécutée.'),
          skillFile: fichiers[0],
          skillFiles: fichiers.length > 0 ? fichiers : undefined,
        }, confirmation.conversationId);
        montrerLeRecu(confirmation.conversationId);
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.message === CARTE_REMPLACEE) {
        // 0.90.2 : le moteur a retiré cette carte (demande plus récente) ;
        // rien n'a été fait, la carte le dit au lieu d'une erreur.
        retirerLaCarte = false;
        useToolConfirmationStore.getState().marquerRetiree(confirmation.confirmation_id);
        return;
      }
      // Tant que le moteur garde la carte (choix à compléter, disque plein), ou qu'il ne répond pas, elle reste à l'écran.
      const encoreLa = await carteEncoreEnAttente(confirmation.confirmation_id, confirmation.conversationId);
      if (encoreLa !== false) retirerLaCarte = false;
      addMessage({ role: 'assistant', content: phraseDEchec(error, encoreLa) }, confirmation.conversationId);
    } finally {
      if (retirerLaCarte) {
        // Le navigateur peut déjà avoir déplacé le focus sur la page en désactivant le bouton.
        if (composeur?.isConnected && bouton.isConnected
          && useChatStore.getState().currentConversationId === confirmation.conversationId
          && (document.activeElement === bouton || document.activeElement === document.body)) {
          composeur.focus({ preventScroll: true });
        }
        remove(confirmation.confirmation_id);
      }
      useToolConfirmationStore.getState().marquerEnCours(confirmation.confirmation_id, null);
      setBusy(null);
      setDUnSeulGeste(false);
    }
  }

  if (confirmation.retiree) {
    // 0.90.2 (décision de Ludo du 08/12) : une demande plus récente a retiré
    // cette carte. Elle ne se confirme plus et dit pourquoi en une phrase.
    return (
      <div className="rounded-md border border-border bg-surface p-3" data-testid="tool-confirmation-retiree">
        <div className="mb-2 flex items-center gap-2 text-text-muted">
          <Shield className="h-4 w-4" />
          <span className="text-sm font-medium [font-family:var(--font-family-sans)] tracking-normal">
            {gesteLocal ? titreDossier : title}
          </span>
        </div>
        <p role="status" className="mb-3 text-sm text-text">{CARTE_REMPLACEE}</p>
        <Button variant="ghost" size="sm" onClick={() => remove(confirmation.confirmation_id)}>
          <X className="mr-1 h-4 w-4" />
          Fermer
        </Button>
      </div>
    );
  }

  const choix = (
    <div className="flex shrink-0 flex-wrap gap-2">
      {!sansPiece && tachePossible && (
        <Button
          variant="secondary"
          size="sm"
          onClick={(event) => void handle(true, event.currentTarget, true)}
          disabled={busy !== null || choixManquant}
          aria-describedby={idPortee}
        >
          <Check className="mr-1 h-4 w-4" />
          Autoriser toute la tâche
        </Button>
      )}
      {!sansPiece && champs && (champsIncomplets || dUnSeulGeste) && (
        <Button
          variant="primary"
          size="sm"
          onClick={(event) => {
            setDUnSeulGeste(true);
            cocherLesChamps(champs);
            void handle(true, event.currentTarget, false, champs);
          }}
          disabled={busy !== null || lignesPasVues > 0 || choixManquant || accordManquant}
          aria-describedby={lignesPasVues > 0 ? idLignesARelire : undefined}
        >
          {dUnSeulGeste ? <Spinner taille="bouton" className="mr-1" /> : <Check className="mr-1 h-4 w-4" />}
          Tout est vérifié
        </Button>
      )}
      {/* Le déclencheur du sélecteur garde le focus si l’utilisateur annule. */}
      {!sansPiece && <Button
        variant={champs && (champsIncomplets || dUnSeulGeste) ? 'secondary' : 'primary'}
        size="sm"
        onClick={(event) => void handle(true, event.currentTarget)}
        disabled={(busy !== null && !choixEnCours) || champsIncomplets || choixManquant || accordManquant}
        aria-disabled={choixEnCours || undefined}
        aria-describedby={[idBilan ?? idEcriture ?? idListe, idAVerifier].filter(Boolean).join(' ') || undefined}
        className="aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
      >
        {busy === 'approve' && !dUnSeulGeste ? <Spinner taille="bouton" className="mr-1" /> : choisirDossier ? <Folder aria-hidden="true" className="mr-1 h-4 w-4" /> : isCalendar ? <Check className="mr-1 h-4 w-4" /> : isEmail ? <Send className="mr-1 h-4 w-4" /> : champsIncomplets ? null /* à 800 px, tout le pied tient sur une ligne */ : <Check className="mr-1 h-4 w-4" />}
        {choisirDossier ? 'Choisir le dossier' : ouvrirDossier ? 'Ouvrir ce dossier' : isCalendar || creerDossier ? 'Créer' : piece?.emission ? 'Émettre et envoyer' : isEmail ? 'Envoyer'
          : versement ? `Enregistrer ${versement.montant}` : versements ? 'Enregistrer le paiement' : 'Confirmer'}
      </Button>}
      <Button variant="ghost" size="sm" onClick={(event) => void handle(false, event.currentTarget)} disabled={busy !== null}>
        <X className="mr-1 h-4 w-4" />
        Annuler
      </Button>
      {champs && champsIncomplets && lignesPasVues > 0 && (
        <p id={idLignesARelire} className="sr-only">
          « Tout est vérifié » s’allume quand toutes les lignes sont passées à l’écran : encore {lignesPasVues}.
        </p>
      )}
    </div>
  );

  return (
    <div ref={lecture.carte} className="rounded-md border border-accent-cyan/30 bg-surface p-3" data-testid="tool-confirmation">
      <div className={choixEnEntete ? 'mb-1 flex flex-wrap items-center justify-between gap-x-2 gap-y-1' : 'mb-2'}>
        <div className="flex items-center gap-2 text-accent-cyan-ink">
          {isCalendar ? <Calendar className="h-4 w-4" /> : isEmail ? <Mail className="h-4 w-4" /> : <Shield className="h-4 w-4" />}
          <Titre
            id={creerDossier ? `titre-confirmation-${confirmation.confirmation_id}` : undefined}
            tabIndex={creerDossier ? -1 : undefined}
            aria-describedby={idChemin}
            // h2 pour le focus du second accord (j89-bureau-006), mais la police des titres de
            // globals.css colle les mots dans la WebView Linux : le titre garde celle du texte (j89-opus-001).
            className="text-sm font-medium text-text [font-family:var(--font-family-sans)] tracking-normal"
          >
            {gesteLocal ? titreDossier : avisEcriture || title}
          </Titre>
          {combien > 1 && <span className="ml-auto shrink-0 pl-2 text-xs text-text-muted">{rang + 1} sur {combien}</span>}
        </div>
        {choixEnEntete && choix}
        {aSavoir && !doute && <ASavoir phrase={aSavoir} />}
      </div>
      {aVerifier.length > 0 && <AVerifier id={idAVerifier} phrases={aVerifier} />}
      {premiereDuMessage && avisManquant && (
        <p role="status" className="mb-2 text-xs text-text">Un avis reste à lire avant de confirmer. Si le message ne s’affiche pas, rouvre la conversation.</p>
      )}
      {avis && avis.length > 0 && (
        <div role="note" aria-label="Avis de THÉRÈSE" className="mb-2 space-y-1 rounded-sm border border-border px-2 py-1 text-xs text-text [overflow-wrap:anywhere]">
          {[...new Set(avis)].map(texte => <p key={texte}>{texte}</p>)}
        </div>
      )}
      {gesteLocal ? (
        <dl id={idChemin} className="mb-3 text-sm [overflow-wrap:anywhere]">
          {nomACreer && <Detail label="Dossier à créer">{nomACreer}</Detail>}
          {sousDossiers.length > 0 && <Detail label="Sous-dossiers">{sousDossiers.join(', ')}</Detail>}
          <Detail label={creerDossier ? 'Chemin' : choisirDossier ? 'Lieu' : 'Dossier'}>
            {choisirDossier ? libelleDossier : value(confirmation.arguments, 'chemin')}
          </Detail>
        </dl>
      ) : cheminPage ? (
        <dl className="space-y-1 text-xs text-text-muted [overflow-wrap:anywhere]">
          <Detail label="Dans le projet">{cheminPage}</Detail>
          <ContenuMarkdown contenu={value(confirmation.arguments, 'content')} />
        </dl>
      ) : poursuite ? (
        <p className="mb-2 text-sm text-text">{PORTEE_DE_LA_POURSUITE}</p>
      ) : champs ? (
        <ChampsAValider confirmation={detail} champs={champs} coches={coches} liste={listeDesChamps} cocher={(champ) => {
          cocherLesChamps(coches.includes(champ) ? coches.filter((c) => c !== champ) : [...coches, champ]);
        }} />
      ) : versements ? (
        <ChoixVersement groupe={confirmation.confirmation_id} options={versements}
          facture={value(confirmation.arguments, 'element')} avant={value(confirmation.arguments, 'avant')}
          selection={versement} choisir={choisirVersement} occupe={busy !== null} />
      ) : isCalendar ? <CalendarDetails confirmation={detail} /> : isEmail ? <EmailDetails confirmation={detail} /> : isDocument ? <DocumentDetails confirmation={detail} /> : requetesDuLotDeRecherches ? <RecherchesDetails requetes={requetesDuLotDeRecherches} /> : <GenericDetails confirmation={detail} />}
      {listeVisible && (
        <label className="mb-3 flex cursor-pointer items-start gap-2 rounded-md border border-border p-2 text-sm text-text">
          <input type="checkbox" className="mt-1" checked={!accordManquant} disabled={busy !== null}
            onChange={event => accepterListe(event.target.checked ? listeVisible : null)} />
          <span>J’accepte que chaque destinataire voie les {visibles.length} adresses.</span>
        </label>
      )}
      {serie && (
        <fieldset disabled={busy !== null} className="my-2 space-y-1 text-sm text-text">
          <legend className="font-medium">Quels rendez-vous modifier ?</legend>
          <label className="flex cursor-pointer items-start gap-2">
            <input type="radio" name={confirmation.confirmation_id} className="mt-1" checked={portee === 'jour'} onChange={() => choisirPortee('jour')} />
            Ce jour seulement
          </label>
          {serie.ensemble ? (
            <label className="flex cursor-pointer items-start gap-2">
              <input type="radio" name={confirmation.confirmation_id} className="mt-1" checked={portee === 'serie'} onChange={() => choisirPortee('serie')} />
              {serie.ensemble}
            </label>
          ) : <p className="text-xs text-text-muted">{serie.limite}</p>}
        </fieldset>
      )}
      {tachePossible && <p id={idPortee} className="mb-2 text-xs text-text-muted">{PORTEE_DE_L_ACCORD_DE_TACHE}</p>}
      <PiedDeCarte lecture={lecture}>
        {idBilan && <BilanVersement id={idBilan} selection={versement} />}
        {!choixEnEntete && choix}
      </PiedDeCarte>
      {/* Le compte et l'arrêt ne s'affichent que si le moteur dit qu'une tâche tourne
          (accord donné ici, ou tâche reprise après un oui en cours de route). */}
      {busy === 'approve' && <ProgresDeLaTache conversationId={confirmation.conversationId} />}
      {busy === 'approve' && isDocument && <AttenteDuDocument />}
    </div>
  );
}
