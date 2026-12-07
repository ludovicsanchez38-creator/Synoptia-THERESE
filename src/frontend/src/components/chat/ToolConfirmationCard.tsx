/** Confirmation humaine des mutations préparées par le chat. */
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Calendar, Check, Folder, Mail, Send, Shield, X } from '../../lib/icones';
import { desktopDir, dirname, documentDir } from '@tauri-apps/api/path';
import { open } from '@tauri-apps/plugin-dialog';
import {
  useConfirmationsDeLaConversation,
  useToolConfirmationStore,
  type PendingConfirmation,
} from '../../stores/toolConfirmationStore';
import { confirmTool } from '../../services/api/chat';
import { useContactsStore } from '../../stores/contactsStore';
import { useChatStore } from '../../stores/chatStore';
import { Button } from '../ui/Button';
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
  return (
    <div className="space-y-2 px-4 py-2">
      {pending.map((confirmation) => (
        <ConfirmationItem
          key={confirmation.confirmation_id}
          confirmation={confirmation}
          passerAuSecondAccord={(id, bouton) => { relais.current = { id, bouton }; }}
        />
      ))}
    </div>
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

function Detail({ label, children }: { label: string; children: ReactNode }) {
  if (!children) return null;
  return <div><dt className="inline text-text-muted">{label} : </dt><dd className="inline whitespace-pre-wrap text-text">{children}</dd></div>;
}

function CalendarDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  const args = confirmation.arguments;
  const destination = (args._confirmation_destination || {}) as Record<string, unknown>;
  const attendees = value(args, 'attendees');
  const provider = value(destination, 'provider');
  const account = value(destination, 'account');
  const willCreateCalendar = Boolean(destination.will_create_calendar);
  return (
    <dl className="mb-3 space-y-1 text-xs text-text-muted">
      <Detail label="Événement">{value(args, 'summary')}</Detail>
      <Detail label="Début">{dateDeConfirmation(value(args, 'start'), value(args, 'timezone') || 'Europe/Paris')}</Detail>
      <Detail label="Fin">{dateDeConfirmation(value(args, 'end'), value(args, 'timezone') || 'Europe/Paris')}</Detail>
      <Detail label="Fuseau">{value(args, 'timezone') || 'Europe/Paris'}</Detail>
      <Detail label="Calendrier">{value(destination, 'calendar_name') || 'Destination à vérifier'}</Detail>
      {/* Campagne cinq personas : Inès a validé « Séance Martin » en lisant
          « Mon calendrier », sans qu'on lui dise que la ligne serait visible
          depuis le dossier d'un autre patient. Le leak était CONSENTI, donc
          pire : elle avait lu, et ce qu'on lui montrait était incomplet.
          Avouer avant de réparer — le cloisonnement de l'agenda vient après. */}
      <p className="pt-1 text-xs leading-4 text-warning">
        Cet agenda est commun à tous tes dossiers : l’événement sera visible
        depuis n’importe quelle conversation.
      </p>
      <Detail label="Fournisseur">{provider === 'google' ? 'Google Calendar' : provider === 'caldav' ? 'CalDAV' : 'Local'}</Detail>
      {account && <Detail label="Compte">{account}</Detail>}
      {attendees && <Detail label="Participants">{attendees}</Detail>}
      {value(args, 'location') && <Detail label="Lieu">{value(args, 'location')}</Detail>}
      {value(args, 'description') && <Detail label="Description">{value(args, 'description')}</Detail>}
      {willCreateCalendar && <div className="mt-2 rounded-md border border-agent-amber/30 bg-agent-amber/10 p-2 text-agent-amber">Aucun calendrier local n’existe encore. La confirmation créera aussi « Mon calendrier ».</div>}
    </dl>
  );
}

function EmailDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  const args = confirmation.arguments;
  const destination = (args._confirmation_destination || {}) as Record<string, unknown>;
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
      <Detail label="À">{value(args, 'to')}</Detail>
      <Detail label="Adresse de réponse (Reply-To)">{value(args, 'reply_to')}</Detail>
      {/* B-1293 : la copie part avec le message, elle se voit avant l'envoi. */}
      <Detail label="Copie (Cc)">{value(args, 'cc')}</Detail>
      <Detail label="Objet">{value(args, 'subject')}</Detail>
      <Detail label="Message">{value(args, 'body')}</Detail>
      {/* Tout autre argument public part aussi : on le montre plutôt que le taire. */}
      {Object.entries(args)
        .filter(([key]) => !key.startsWith('_') && !CHAMPS_EMAIL_AFFICHES.has(key))
        .map(([key, raw]) => (
          <Detail key={key} label={key}>{raw == null ? '' : typeof raw === 'string' ? raw : JSON.stringify(raw)}</Detail>
        ))}
    </dl>
  );
}

const CHAMPS_EMAIL_AFFICHES = new Set(['to', 'cc', 'subject', 'body', 'is_html', 'reply_to']);

// B-1480 : les actions natives se confirment en français, comme le document
// (B-1454). Une clé inconnue (outil de connecteur) garde son nom.
const TITRES_DES_OUTILS: Record<string, string> = {
  create_task: 'Confirmer la création de la tâche',
  create_invoice: 'Confirmer le brouillon de facture ou de devis',
  create_contact: 'Confirmer la création du contact',
  create_project: 'Confirmer la création du projet',
  web_search: 'Confirmer la recherche sur le web',
  browser_navigate: 'Confirmer la navigation web',
};

const LIBELLES_DES_ARGUMENTS: Record<string, string> = {
  title: 'Titre',
  due_date: 'Échéance',
  priority: 'Priorité',
  contact_id: 'Client',
  contact_name: 'Contact',
  document_type: 'Type de document',
  currency: 'Devise',
  tva_applicable: 'TVA applicable',
  lines: 'Lignes du brouillon',
  first_name: 'Prénom',
  last_name: 'Nom',
  company: 'Entreprise',
  email: 'E-mail',
  phone: 'Téléphone',
  address: 'Adresse',
  notes: 'Notes',
  name: 'Nom',
  description: 'Description',
  status: 'Statut',
  budget: 'Budget',
  tags: 'Étiquettes',
  query: 'Recherche',
  max_results: 'Nombre de résultats',
  url: 'Adresse web',
  action: 'Action',
  selector: 'Élément visé',
  value: 'Valeur',
};

function estOutilDeConnecteur(toolName: string): boolean {
  return toolName.includes('__');
}

function GenericDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  // Passe 4 : hors e-mail et agenda, la carte empruntait le titre « envoi
  // de l'email » et des champs vides. Confirmer à l'aveugle. On montre les
  // arguments, sans les clés internes (_confirmation_*) ; pour un connecteur,
  // le nom complet de l'outil reste la trace du connecteur visé.
  const entries = Object.entries(confirmation.arguments).filter(
    ([key]) => !key.startsWith('_'),
  );
  const connecteur = estOutilDeConnecteur(confirmation.tool_name);
  return (
    <dl className="mb-3 space-y-1 text-xs text-text-muted">
      {connecteur && <Detail label="Outil du connecteur">{confirmation.tool_name}</Detail>}
      {entries.map(([key, raw]) => (
        <Detail key={key} label={connecteur ? key : (LIBELLES_DES_ARGUMENTS[key] ?? key)}>
          {key === 'lines' && Array.isArray(raw)
            ? raw.map((line: Record<string, unknown>, i: number) => <div key={i}>{String(line.description ?? '')} — {String(line.quantity ?? 1)} × {String(line.unit_price_ht ?? 0)} HT ; TVA {String(line.tva_rate ?? 20)} %</div>)
            : raw == null ? '' : typeof raw === 'string'
              ? !connecteur && ['due_date', 'issue_date', 'start', 'end'].includes(key) ? dateDeConfirmation(raw) : raw
              : JSON.stringify(raw)}
        </Detail>
      ))}
    </dl>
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
};

function DocumentDetails({ confirmation }: { confirmation: PendingConfirmation }) {
  const format = String(confirmation.arguments.format ?? '').toLowerCase();
  const contenu = String(confirmation.arguments.content ?? '');
  const apercu = contenu.length > 280 ? `${contenu.slice(0, 280)}…` : contenu;
  return (
    <dl className="mb-3 space-y-1 text-xs text-text-muted">
      <Detail label="Format">{FORMATS_DE_DOCUMENT[format] ?? format.toUpperCase()}</Detail>
      {apercu && <Detail label="Contenu">{apercu}</Detail>}
    </dl>
  );
}

function ConfirmationItem({ confirmation, passerAuSecondAccord }: {
  confirmation: PendingConfirmation;
  passerAuSecondAccord: (id: string, bouton: HTMLButtonElement) => void;
}) {
  const [busy, setBusy] = useState<'approve' | 'cancel' | null>(null);
  const remove = useToolConfirmationStore((state) => state.remove);
  const addMessage = useChatStore((state) => state.addMessage);
  const toolName = baseToolName(confirmation.tool_name);
  const isCalendar = toolName === 'create_calendar_event';
  const isEmail = toolName === 'send_email';
  const isDocument = toolName === 'generate_document';
  const requetesDuLotDeRecherches = toolName === 'web_search' ? requetesDuLot(confirmation.arguments) : null;
  const choisirDossier = confirmation.tool_name === 'autoriser_dossier_local';
  const creerDossier = confirmation.tool_name === 'creer_dossier_local';
  // 0.91 (point 17 quinquies) : le dossier du volet devient le dossier de travail.
  const ouvrirDossier = confirmation.tool_name === 'ouvrir_dossier_volet';
  const choixEnCours = choisirDossier && busy === 'approve';
  const gesteLocal = choisirDossier || creerDossier || ouvrirDossier;
  const libelleDossier = value(confirmation.arguments, 'libelle');
  // 0.91 (lot dossier2) : chaque carte dit pour quel dossier elle demande l'accord.
  const nomACreer = value(confirmation.arguments, 'nom');
  const titreDossier = choisirDossier
    ? 'Autoriser ce dossier'
    : ouvrirDossier ? 'Ouvrir ce dossier à THÉRÈSE ?' : 'Confirmer la création du dossier';
  const Titre = creerDossier ? 'h2' : 'span';
  const idChemin = creerDossier ? `chemin-confirmation-${confirmation.confirmation_id}` : undefined;
  const title = isCalendar
    ? 'Confirmer la création du rendez-vous'
    : isEmail
      ? 'Confirmer l’envoi de l’email'
      : isDocument
        ? 'Confirmer la création du document'
        : requetesDuLotDeRecherches && requetesDuLotDeRecherches.length > 1
          ? `Confirmer ${requetesDuLotDeRecherches.length} recherches sur le web`
        : estOutilDeConnecteur(confirmation.tool_name)
          ? `Confirmer l’outil « ${toolName} » d’un connecteur`
          : TITRES_DES_OUTILS[toolName] ?? `Confirmer l’action ${toolName}`;

  async function handle(approved: boolean, bouton?: HTMLButtonElement) {
    if (busy !== null) return;
    setBusy(approved ? 'approve' : 'cancel');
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
      }
      const response = await confirmTool(confirmation.confirmation_id, approved, {
        conversation_id: confirmation.conversationId,
        dossier_choisi: dossierChoisi,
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
          useToolConfirmationStore.getState().add({ ...suite, conversationId: confirmation.conversationId });
        }
        if (response.confirmation) {
          if (choisirDossier && response.confirmation.tool_name === 'creer_dossier_local'
            && bouton === document.activeElement
            && useChatStore.getState().currentConversationId === confirmation.conversationId) {
            passerAuSecondAccord(response.confirmation.confirmation_id, bouton);
          }
          useToolConfirmationStore.getState().add({
            ...response.confirmation, conversationId: confirmation.conversationId,
          });
        }
        if (toolName === 'create_contact') {
          void useContactsStore.getState().fetchContacts().catch(() => undefined);
        }
        const fichiers = response.skill_files ?? [];
        addMessage({
          id: response.message_id,
          dossierCree: response.message_id ? response.dossier_cree : undefined,
          gesteLocal,
          role: 'assistant',
          content: response.result || (isCalendar ? 'Rendez-vous créé.' : isEmail ? 'Email envoyé.' : 'Action exécutée.'),
          skillFile: fichiers[0],
          skillFiles: fichiers.length > 0 ? fichiers : undefined,
        }, confirmation.conversationId);
      }
    } catch (error) {
      addMessage({
        role: 'assistant',
        content: `Erreur lors de l’action : ${error instanceof Error ? error.message : 'inconnue'}`,
      }, confirmation.conversationId);
    } finally {
      if (retirerLaCarte) remove(confirmation.confirmation_id);
      setBusy(null);
    }
  }

  return (
    <div className="rounded-md border border-accent-cyan/30 bg-surface p-3" data-testid="tool-confirmation">
      <div className="mb-2 flex items-center gap-2 text-accent-cyan-ink">
        {isCalendar ? <Calendar className="h-4 w-4" /> : isEmail ? <Mail className="h-4 w-4" /> : <Shield className="h-4 w-4" />}
        <Titre
          id={creerDossier ? `titre-confirmation-${confirmation.confirmation_id}` : undefined}
          tabIndex={creerDossier ? -1 : undefined}
          aria-describedby={idChemin}
          // h2 pour le focus du second accord (j89-bureau-006), mais la police des titres de
          // globals.css colle les mots dans la WebView Linux : le titre garde celle du texte (j89-opus-001).
          className="text-sm font-medium text-text [font-family:var(--font-family-sans)] tracking-normal"
        >
          {gesteLocal ? titreDossier : title}
        </Titre>
      </div>
      {gesteLocal ? (
        <dl id={idChemin} className="mb-3 text-sm [overflow-wrap:anywhere]">
          {nomACreer && <Detail label="Dossier à créer">{nomACreer}</Detail>}
          <Detail label={creerDossier ? 'Chemin' : choisirDossier ? 'Lieu' : 'Dossier'}>
            {choisirDossier ? libelleDossier : value(confirmation.arguments, 'chemin')}
          </Detail>
        </dl>
      ) : isCalendar ? <CalendarDetails confirmation={confirmation} /> : isEmail ? <EmailDetails confirmation={confirmation} /> : isDocument ? <DocumentDetails confirmation={confirmation} /> : requetesDuLotDeRecherches ? <RecherchesDetails requetes={requetesDuLotDeRecherches} /> : <GenericDetails confirmation={confirmation} />}
      <div className="flex gap-2">
        {/* Le déclencheur du sélecteur garde le focus si l’utilisateur annule. */}
        <Button
          variant="primary"
          size="sm"
          onClick={(event) => void handle(true, event.currentTarget)}
          disabled={busy !== null && !choixEnCours}
          aria-disabled={choixEnCours || undefined}
          className="aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
        >
          {busy === 'approve' ? <Spinner taille="bouton" className="mr-1" /> : choisirDossier ? <Folder aria-hidden="true" className="mr-1 h-4 w-4" /> : isCalendar ? <Check className="mr-1 h-4 w-4" /> : isEmail ? <Send className="mr-1 h-4 w-4" /> : <Check className="mr-1 h-4 w-4" />}
          {choisirDossier ? 'Choisir le dossier' : ouvrirDossier ? 'Ouvrir ce dossier' : isCalendar || creerDossier ? 'Créer' : isEmail ? 'Envoyer' : 'Confirmer'}
        </Button>
        <Button variant="ghost" size="sm" onClick={() => void handle(false)} disabled={busy !== null}>
          <X className="mr-1 h-4 w-4" />
          Annuler
        </Button>
      </div>
    </div>
  );
}
