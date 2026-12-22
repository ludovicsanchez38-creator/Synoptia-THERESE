import { libelleCompteEmail } from '../../lib/libelleCompteEmail';
import { DEMANDE_INITIALE_BUREAU } from '../../lib/premiersGestes';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Z_LAYER } from '../../styles/z-layers';
import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { useDemandeDeFicheClient } from '../../lib/demandeDeFicheClient';
import { abandonRetenuParLaRedaction, useDemandeDeRedaction } from '../../lib/redactionDuMail';
import { RedactionDuMail } from './RedactionDuMail';
import { useContactsStore } from '../../stores/contactsStore';
import { useEmailStore } from '../../stores/emailStore';
import { useCRMStore } from '../../stores/crmStore';
import { BoutonFermerLePanneau } from './BoutonFermerLePanneau';
import { AnimatePresence, motion, useIsPresent } from 'framer-motion';
import {
  ArrowUp,
  Bot,
  Briefcase,
  Calendar,
  ChevronRight,
  FileText,
  Folder,
  FolderPlus,
  HardDrive,
  Brain,
  Keyboard,
  LayoutGrid,
  Mail,
  ListChecks,
  Plug,
  Plus,
  Receipt,
  Search,
  ShieldCheck,
  Sparkles,
  FolderOpen,
  MessageSquare,
  Users,
  X,
  Home,
} from '../../lib/icones';
import {
  CapabilityCenter,
  TrustCenter,
  capabilities,
  featuredCapabilities,
  type CapabilityItem,
} from './CapabilityCenter';
import { CompetencesDialog } from '../competences/CompetencesDialog';
import { CharacterPortrait } from './DecisionMissionPrototype';
import { ConnectionStatus } from '../ui/ConnectionStatus';
import { DialogShell } from '../ui/DialogShell';
import { Button } from '../ui/Button';
import { WindowControls } from '../window/WindowControls';
import { isMacPlatform } from '../../lib/platform';
import { replierPourRecherche } from '../../lib/replierPourRecherche';
import { classerCommandes, indexDeLaMeilleureOption } from '../../lib/classerCommandes';
import { actionArreterLaReponse } from '../../lib/arretDeLaReponse';
import { startWindowDrag, toggleWindowMaximize } from '../../lib/windowChrome';
import {
  AtelierHistoryCard,
  AtelierWorkspaceCanvas,
  type AtelierReviewAction,
  type AtelierTarget,
} from './AtelierConversationCard';
import { BoardHistoryCard, BoardWorkspaceCanvas, type BoardTarget } from './BoardConversationCard';
import { ContactsMemoryCanvas, ContactsMemoryCard } from './ContactsMemoryCard';
import { EmailInboxCard, EmailMessageCanvas } from './EmailConversationCard';
import { InvoiceWorkspaceCanvas, InvoiceWorkspaceCard } from './InvoiceConversationCard';
import {
  MeetingAgendaCard,
  MeetingWorkspaceCanvas,
  type MeetingTarget,
} from './MeetingConversationCard';
import { TodayDashboardCard } from './TodayDashboardCard';
import { LigneDuPoint } from '../programmation/LigneDuPoint';
import { ligneDuJour } from './ligneDuJour';
import { IndiceDeDefilement } from './IndiceDeDefilement';
import { destinationDuPoint } from '../../lib/pointDAttention';
import { CalculatorWorkspaceCanvas } from './CalculatorWorkspaceCanvas';
import { DeliverablesWorkspaceCanvas } from './DeliverablesWorkspaceCanvas';
import { ImagesWorkspaceCanvas } from './ImagesWorkspaceCanvas';
import { FollowUpsWorkspaceCanvas } from './FollowUpsWorkspaceCanvas';
import { VoiceWorkspaceCanvas } from './VoiceWorkspaceCanvas';
import { Spinner } from '../ui/Spinner';
import {
  PrototypeConversationDrawer,
  type PrototypeConversationDrawerSurface,
} from './PrototypeConversationDrawer';
import { PrototypeChatSurface } from './PrototypeChatSurface';
import { PrototypeUnifiedViewCanvas } from './PrototypeUnifiedViewCanvas';
import { BarreLaterale, ICONE_DE_BARRE, type EntreeDeBarre } from './BarreLaterale';
import { BULLE_DU_BOUTON_A_DROITE, BoutonsDuVolet, EnTeteDuVolet, OngletsDuVolet, VoletDeVue } from './VoletDeVue';
import {
  conversationOuverte,
  droiteOccupee,
  etatInitial,
  fermerLaConversation,
  fermerLaDroite,
  fermerLaPage,
  fermerLeParcours,
  fermerLesOutils,
  fermerLOutil,
  ouvrirLaConversation,
  ouvrirLeParcours,
  ouvrirUnePage,
  ouvrirUnOutil,
  outilOuvert,
  pageAffichee,
  rangerPourLAccueil as rangerLesSurfacesPourLAccueil,
  retourParLeStore,
  type EtatDesSurfaces,
  type OutilDeDroite,
  basculerAgrandi,
  fermerLeVolet,
  ouvrirLeVolet,
  voletAffiche,
  VUES_DU_VOLET,
  ongletsClientsVisibles,
  ongletClientsDuCRM,
  ONGLET_DU_CRM,
  ONGLETS_DU_MAIL,
  raccourciDuVolet,
  vueDuVoletVisible,
  type OngletClients,
  type VueDuVolet,
  classeDuCadre,
} from './surfacesDeLaCoque';
import { usePrototypeEmailData, type EmailLength, type EmailTone } from './usePrototypeEmailData';
import { usePrototypeInvoiceData, type InvoiceWorkspaceData } from './usePrototypeInvoiceData';
import {
  meetingEventKey,
  usePrototypeMeetingData,
  type MeetingWorkspaceData,
} from './usePrototypeMeetingData';
import { usePrototypeBoardData, type BoardWorkspaceData } from './usePrototypeBoardData';
import { usePrototypeAtelierData, type AtelierWorkspaceData } from './usePrototypeAtelierData';
import { useContactsResource, useTodayDashboardResource, type ReadResource } from './usePrototypeReadData';
import { getActions, runAction } from '../../lib/actionRegistry';
import { CLIENT_ACTION_EVENT } from '../../lib/clientActions';
import type { CreateInvoiceRequest, Invoice } from '../../services/api/invoices';
import type { EmailMessage, SendEmailRequest } from '../../services/api/email';
import { getContact, type Contact } from '../../services/api/memory';
import type { OrigineEcheance } from '../../services/api/calendarEcheances';
import { deleteBoardDecision, type BoardDecisionDetail, type BoardRequest } from '../../services/api/board';
import { DansLeVolet } from '../../lib/dansLeVolet';
import type { AgentTaskResponse, DiffResponse } from '../../services/api/agents';
import type { CalendarEvent, CreateEventRequest } from '../../services/api/calendar';
import type { ActivityResponse } from '../../services/api/crm-extended';
import { getProfile, type UserProfile } from '../../services/api/config';
import { entreeEnvoieLeMessage } from '../../lib/entreeEnvoieLeMessage';
import { useChatStore } from '../../stores/chatStore';
import {
  EVENEMENT_OUVRIR_TRAVAIL,
  ouvrirLeTravail,
  refuserLOuverture,
  type DestinationDuTravail,
  type RefusDOuverture,
} from '../../lib/destinationDuTravail';
import { lienProfondPresent, lireLaVueQuittee, memoriserLaVue } from '../../lib/vueQuittee';
import { useDemoMask, useRemplirLeMasqueDeDemo } from '../../hooks/useDemoMask';
import { AUCUN_RESULTAT_DE_DONNEES, chercherDansLesDonnees, type ResultatDeDonnee } from '../../lib/rechercheDeDonnees';
import { getProject as lireLeProjetDeLaPalette, listProjects as listerLesProjetsDeLaPalette } from '../../services/api/memory';
import { ApiError } from '../../services/api/core';
import type { Project as ProjetDeLaPalette } from '../../services/api/memory';
import { useDocumentStore } from '../../stores/documentStore';
import { useStatusStore } from '../../stores/statusStore';
import { useTaskStore } from '../../stores/taskStore';
import { CetteSemaine } from './CetteSemaine';
import { useProcessingTasksStore } from '../../stores/processingTasksStore';
import { useConversationSync } from '../../hooks/useConversationSync';
import { useKeyboardShortcuts } from '../../hooks/useKeyboardShortcuts';
import { usePanelStore } from '../../stores/panelStore';
import { useAccessibilityStore } from '../../stores/accessibilityStore';
import { useAtelierStore } from '../../stores/atelierStore';
import { useDemoStore } from '../../stores/demoStore';
import { useNavigationStore, type AppView } from '../../stores/navigationStore';
import { consumeHandoffPrompt, resolveDeepLinkAction, resolveDeepLinkPanel, resolveDeepLinkView, resolveSettingsTab, nettoyerLiensProfondsConsommes } from '../../lib/deepLinks';
import { usePanelStore as usePanelStoreDirect } from '../../stores/panelStore';
import { useAtelierStore as useAtelierStoreDirect } from '../../stores/atelierStore';
import { useActionsStore as useActionsStoreDirect } from '../../stores/actionsStore';
import { runTopEscapeHandler } from '../../lib/escapeStack';
import { useContactsStore as useContactsStoreDirect } from '../../stores/contactsStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { PanelContainer } from '../chat/PanelContainer';
import { listUserCommands, type UserCommand } from '../../services/api/commands';
import type { SlashCommand } from '../chat/SlashCommandsMenu';
import { ShortcutsModal } from '../chat/ShortcutsModal';
import { VoiceDictationButton } from '../chat/VoiceDictationButton';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { estCoteACote, usePanneauCouvrant } from '../../hooks/usePanneauCouvrant';
import { useFenetreEtroite } from '../../hooks/useFenetreEtroite';
import { VoilePanneau } from './VoilePanneau';
import { ACTIONS_ETABLI, ICONES_ETABLI, PLACEHOLDER_COMPOSEUR, TITRES_ETABLI } from '../../lib/etabli';
import { actionsDeLEtabli } from '../../lib/etabliDePremierLancement';
import { MODULE_PAR_PARCOURS, capaciteVisible, commandeVisible } from '../../lib/modulesInterface';
import { CAPACITES_DES_CONNECTEURS, CAPACITES_DES_OUTILS } from '../../lib/pointsDEntree';
import { actionsAuRepos, sansLesDestinationsDesCapacites } from '../../lib/paletteAuRepos';
import { fetchSetupStatus, type SetupStatus } from '../../services/api/dashboard';
import { sortieRetenueParUneSaisie } from '../../lib/saisieEnCours';
import { ouvrirLeConnecteurOdooComplet } from '../../lib/connecteurOdooComplet';

type Scenario = 'today' | 'memory' | 'email' | 'meeting' | 'invoice' | 'board' | 'atelier';

/**
 * 0.90, lot 3 : les vues qui quittent la colonne pour le volet de droite.
 * `navigationStore.activeView` ne les désigne jamais : il dit ce que montre
 * la COLONNE (une page, la conversation, ou l'accueil). Une demande de l'une
 * de ces vues (palette, accueil, raccourci, lien) ouvre le volet, et le store
 * revient aussitôt à l'écran de la colonne. Ainsi « Retour » et la pile ne
 * parcourent que la colonne, et le volet se ferme sans toucher à la pile.
 */
const VUE_VERS_VOLET: Partial<Record<AppView, [VueDuVolet, OngletClients?]>> = {
  email: ['email'],
  calendar: ['calendar'],
  crm: ['crm', 'pipeline'],
  memory: ['crm', 'contacts'],
  files: ['files'],
};

/** Choix q2 de la carte 05 : chaque parcours s'ouvre dans le volet de sa vue. */
const SCENARIO_VERS_VOLET: Partial<Record<Scenario, VueDuVolet>> = {
  email: 'email',
  memory: 'crm',
  meeting: 'calendar',
  board: 'board',
};

type RightPanelTool = OutilDeDroite;
// E3 : les titres des CINQ verbes de l'établi viennent de `lib/etabli`, à côté
// des verbes eux-mêmes. Leur éloignement est ce qui a permis la dérive de la
// v0.53.0 : l'entrée 10 a changé ce que « Écrire » fait, cette table est restée
// sur « Consulter mes emails », et le canevas l'annonçait aux lecteurs d'écran.
// `today` et `atelier` ne sont pas des verbes de l'établi : ils restent ici.
const scenarioLabels: Record<Scenario, string> = {
  ...TITRES_ETABLI,
  today: 'Mes priorités du jour',
  atelier: 'Confier une mission',
};

const scenarioPrompts: Record<Scenario, string> = {
  today: "Qu'est-ce qui demande mon attention aujourd'hui ?",
  memory: 'Retrouve mes contacts récents et leur contexte mémorisé.',
  email: 'Aide-moi à écrire un message : propose un objet et un corps que je pourrai relire.',
  meeting: 'Prépare mon prochain rendez-vous et montre-moi uniquement le contexte vérifiable.',
  invoice: 'Retrouve mes derniers devis et factures, ou aide-moi à préparer un devis brouillon.',
  board: 'Retrouve mes dernières décisions ou aide-moi à cadrer une nouvelle question stratégique.',
  atelier: 'Demande à l’Atelier de simplifier l’onboarding sans toucher aux données existantes.',
};

function SourceChip({ icon, label }: { icon: ReactNode; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text-muted">
      {icon}
      {label}
    </span>
  );
}

function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <div role="presentation" className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-text-muted">
      {children}
    </div>
  );
}

/** Q8 (05/12) : une saisie vit dans le volet si elle est dans sa région. */
const estDansLeVolet = (racine: Element) =>
  racine.closest('[data-testid="volet-de-vue"], [data-testid="volet-decision"], [role="region"][data-volet]') !== null;
/** Q8, l'autre sens (Ludo, 05/12 à 19h10) : quand seule la colonne change et
 *  que le volet reste monté à côté, une saisie du volet ne perd rien ; seules
 *  les saisies hors du volet (et celles sans place connue) posent la question. */
const horsDuVolet = (racine: Element) => !estDansLeVolet(racine);

function ContextCanvas({
  scenario,
  redactionLibre,
  onClose,
  contactsResource,
  emailMessageResource,
  aucuneBoiteEmail,
  meetingResource,
  meetingEventResource,
  meetingTarget,
  invoiceResource,
  invoiceDetailResource,
  boardResource,
  boardDecisionResource,
  boardRun,
  boardTarget,
  atelierResource,
  atelierTaskResource,
  atelierDiffResource,
  atelierRun,
  atelierTarget,
  atelierActionPending,
  selectedInvoiceId,
  selectedContactId,
  demandeDeFiche,
  onSelectContact,
  onRetryContacts,
  onRetryEmailMessage,
  onGenerateEmailDraft,
  onSaveEmailDraft,
  onRetryMeeting,
  onRetryMeetingEvent,
  onCreateMeetingEvent,
  onCreateMeetingNote,
  onEnsureMeetingCalendar,
  onRetryInvoices,
  onRetryInvoice,
  onCreateDevisDraft,
  onCreateInvoiceContact,
  onRetryBoard,
  onRetryBoardDecision,
  onStartBoard,
  onCancelBoard,
  onResetBoard,
  onRetryAtelier,
  onRetryAtelierTask,
  onStartAtelier,
  onCancelAtelier,
  onResetAtelier,
  onMutateAtelierTask,
  onOpenView,
  onOpenBoardPanel,
  cadre,
  onOpenAtelierPanel,
  masque = false,
}: {
  scenario: Exclude<Scenario, 'today'>;
  /** Entrée 10 : « Écrire » ouvre une rédaction, pas une liste. */
  redactionLibre: boolean;
  onClose: () => void;
  contactsResource: ReadResource<Contact[]>;
  emailMessageResource: ReadResource<EmailMessage> | null;
  /** B-1435 : la boîte lue est vide, la rédaction le dit avant de confirmer. */
  aucuneBoiteEmail: boolean;
  meetingResource: ReadResource<MeetingWorkspaceData>;
  meetingEventResource: ReturnType<typeof usePrototypeMeetingData>['eventResource'];
  meetingTarget: MeetingTarget;
  invoiceResource: ReadResource<InvoiceWorkspaceData>;
  invoiceDetailResource: ReadResource<Invoice> | null;
  boardResource: ReadResource<BoardWorkspaceData>;
  boardDecisionResource: ReadResource<BoardDecisionDetail> | null;
  boardRun: ReturnType<typeof usePrototypeBoardData>['run'];
  boardTarget: BoardTarget;
  atelierResource: ReadResource<AtelierWorkspaceData>;
  atelierTaskResource: ReadResource<AgentTaskResponse> | null;
  atelierDiffResource: ReadResource<DiffResponse> | null;
  atelierRun: ReturnType<typeof usePrototypeAtelierData>['run'];
  atelierTarget: AtelierTarget;
  atelierActionPending: AtelierReviewAction | null;
  selectedInvoiceId: string | 'new-devis' | null;
  selectedContactId: string | null;
  /** Jeton d'une demande explicite de fiche : le panneau Contacts vide sa recherche. */
  demandeDeFiche: number;
  onSelectContact: (contactId: string) => void;
  onRetryContacts: () => void;
  onRetryEmailMessage: () => void;
  onGenerateEmailDraft: (messageId: string, tone: EmailTone, length: EmailLength, intent?: string) => Promise<string | { draft: string; ai_generation_id: string }>;
  onSaveEmailDraft: (request: SendEmailRequest, draftId?: string | null) => Promise<{ id: string }>;
  onRetryMeeting: () => void;
  onRetryMeetingEvent: () => void;
  onCreateMeetingEvent: (request: CreateEventRequest) => Promise<CalendarEvent>;
  onCreateMeetingNote: (eventId: string, contactId: string, description: string) => Promise<ActivityResponse>;
  onEnsureMeetingCalendar: () => Promise<void>;
  onRetryInvoices: () => void;
  onRetryInvoice: () => void;
  onCreateDevisDraft: (request: CreateInvoiceRequest, idExistant?: string) => Promise<Invoice>;
  onCreateInvoiceContact: (data: Partial<Contact>) => Promise<Contact>;
  onRetryBoard: () => void;
  onRetryBoardDecision: () => void;
  onStartBoard: (request: BoardRequest) => Promise<void>;
  onCancelBoard: () => void;
  onResetBoard: () => void;
  onRetryAtelier: () => void;
  onRetryAtelierTask: () => void;
  onStartAtelier: (instruction: string) => Promise<void>;
  onCancelAtelier: () => Promise<void>;
  onResetAtelier: () => void;
  onMutateAtelierTask: (
    taskId: string,
    action: AtelierReviewAction,
  ) => Promise<AgentTaskResponse | undefined>;
  onOpenView: (view: Exclude<AppView, 'chat'>) => void;
  onOpenBoardPanel: () => void;
  /** 0.90 : le parcours s'affiche dans le cadre du volet de sa vue. */
  cadre?: {
    vue: VueDuVolet; agrandi: boolean; pleinePage: boolean; onBasculerAgrandi: () => void;
    /** Q7 (05/12) : la Rédaction du Mail mène à la Boîte sans se perdre. */
    onBoite?: () => void;
  };
  onOpenAtelierPanel: () => void;
  /** Q7 : la Rédaction gardée, masquée pendant la Boîte, n'isole rien et ne prend pas Échap. */
  masque?: boolean;
}) {
  const dialogRef = useRef<HTMLElement>(null);
  const isPresent = useIsPresent();
  // Hotfix 0.48.1 : isolation seulement quand le panneau RECOUVRE la zone.
  // Revue passe 2 : le clavier reste À LA PAGE en toutes circonstances -
  // le rail et l'en-tête sont actifs, un piège les rendrait inatteignables,
  // et un réarmement au redimensionnement volerait Escape à une modale.
  const estCouvrant = usePanneauCouvrant();
  useDialogFocusTrap(dialogRef, {
    active: isPresent && !masque,
    onEscape: onClose,
    isolateBackground: estCouvrant,
    piegeClavier: false,
  });

  const ongletsDuMail = scenario === 'email' && cadre?.vue === 'email' && cadre.onBoite !== undefined;
  return (
    <motion.aside
      ref={dialogRef}
      // E5 : `role="dialog"` promettait un focus contenu, une page neutralisée
      // et un Échap qui rend la main. Avec `piegeClavier: false` — délibéré,
      // le panneau vit côte à côte avec la conversation au-dessus du seuil xl —
      // rien de tout cela n'est vrai, et un lecteur d'écran annonçait
      // « dialogue ». La revue 0.49 avait corrigé les six panneaux frères ;
      // celui-ci y avait échappé, étant une fonction interne de la coque et
      // non un fichier `*Canvas.tsx`. C'est pourtant la surface que les cinq
      // verbes ouvrent.
      role="region"
      aria-labelledby="prototype-context-canvas-title"
      tabIndex={-1}
      initial={{ x: 32, opacity: 0 }}
      animate={{ x: 0, opacity: 1 }}
      exit={{ x: 32, opacity: 0 }}
      transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}
      data-volet={cadre?.vue}
      className={cadre
        ? `${classeDuCadre(cadre.agrandi || cadre.pleinePage)} bg-surface-2`
        : 'absolute inset-y-0 right-0 z-20 h-full w-full max-w-[620px] border-l border-border bg-surface-2 shadow-lg sm:w-[calc(100%-48px)] xl:relative xl:w-[43%] xl:min-w-[440px] xl:shadow-none'}
    >
      {cadre ? (
        // Un seul en-tête, au nom du bouton (q3 de la carte 05).
        <EnTeteDuVolet
          vue={cadre.vue}
          titreId="prototype-context-canvas-title"
          agrandi={cadre.agrandi}
          pleinePage={cadre.pleinePage}
          onBasculerAgrandi={cadre.onBasculerAgrandi}
          onFermer={onClose}
        />
      ) : (
        <>
          <h2 id="prototype-context-canvas-title" data-dialog-autofocus tabIndex={-1} className="sr-only">
            {scenarioLabels[scenario]}
          </h2>
          <BoutonFermerLePanneau onClose={onClose} />
        </>
      )}
      {ongletsDuMail && (
        <OngletsDuVolet
          libelle="Mail"
          prefixeId="redaction-onglet"
          onglets={ONGLETS_DU_MAIL}
          actif="redaction"
          idPanneau="volet-redaction-panneau"
          onChoisir={(onglet) => { if (onglet === 'boite') cadre?.onBoite?.(); }}
        />
      )}
      <div
        id={ongletsDuMail ? 'volet-redaction-panneau' : undefined}
        role={ongletsDuMail ? 'tabpanel' : undefined}
        aria-labelledby={ongletsDuMail ? 'redaction-onglet-redaction' : undefined}
        className={cadre ? 'relative min-h-0 flex-1 overflow-hidden' : 'contents'}
      >
      {scenario === 'email' && ongletsDuMail && redactionLibre ? (
        // Q1 des personas (05/12) : un seul endroit pour écrire, le formulaire
        // d'envoi de la 0.89, Envoyer derrière la carte de confirmation.
        <DansLeVolet.Provider value>
          <RedactionDuMail aucuneBoite={aucuneBoiteEmail} onBoite={cadre?.onBoite} />
        </DansLeVolet.Provider>
      ) : scenario === 'email' ? (
        <EmailMessageCanvas
          resource={emailMessageResource}
          nouvelleRedaction={redactionLibre}
          aucuneBoite={aucuneBoiteEmail}
          onRetry={onRetryEmailMessage}
          onGenerateDraft={onGenerateEmailDraft}
          onSaveDraft={onSaveEmailDraft}
          onOpenClassic={() => onOpenView('email')}
          dansLesOngletsDuMail={ongletsDuMail}
        />
      ) : scenario === 'memory' ? (
        <ContactsMemoryCanvas
          resource={contactsResource}
          selectedContactId={selectedContactId}
          demande={demandeDeFiche}
          onSelectContact={onSelectContact}
          onRetry={onRetryContacts}
          onOpenClassic={() => onOpenView('memory')}
        />
      ) : scenario === 'meeting' ? (
        <MeetingWorkspaceCanvas
          resource={meetingResource}
          eventResource={meetingEventResource}
          target={meetingTarget}
          onRetry={onRetryMeeting}
          onRetryEvent={onRetryMeetingEvent}
          onCreateEvent={onCreateMeetingEvent}
          onCreateNote={onCreateMeetingNote}
          onEnsureCalendar={onEnsureMeetingCalendar}
          onAbandon={onClose}
          onOpenClassic={() => onOpenView('calendar')}
        />
      ) : scenario === 'invoice' ? (
        <InvoiceWorkspaceCanvas
          resource={invoiceResource}
          invoiceResource={invoiceDetailResource}
          selection={selectedInvoiceId}
          /* Entrée 2 : le client déjà à l'écran arme le nouveau devis. La
             valeur reste modifiable dans le formulaire. */
          contactInitial={selectedContactId ?? undefined}
          onRetry={onRetryInvoices}
          onRetryInvoice={onRetryInvoice}
          onCreateDraft={onCreateDevisDraft}
          onCreateContact={onCreateInvoiceContact}
          onOpenClassic={() => onOpenView('invoices')}
        />
      ) : scenario === 'board' ? (
        <BoardWorkspaceCanvas
          resource={boardResource}
          decisionResource={boardDecisionResource}
          run={boardRun}
          target={boardTarget}
          onRetry={onRetryBoard}
          onRetryDecision={onRetryBoardDecision}
          onStart={onStartBoard}
          onCancel={onCancelBoard}
          onHide={onClose}
          onReset={onResetBoard}
          onOpenClassic={onOpenBoardPanel}
        />
      ) : (
        <AtelierWorkspaceCanvas
          resource={atelierResource}
          taskResource={atelierTaskResource}
          diffResource={atelierDiffResource}
          run={atelierRun}
          target={atelierTarget}
          actionPending={atelierActionPending}
          onRetry={onRetryAtelier}
          onRetryTask={onRetryAtelierTask}
          onStart={onStartAtelier}
          onCancel={onCancelAtelier}
          onReset={onResetAtelier}
          onMutate={onMutateAtelierTask}
          onOpenClassic={onOpenAtelierPanel}
        />
      )}
      </div>
    </motion.aside>
  );
}

const capacitesDeLaPalette = capabilities.map((capacite) => capacite.titrePalette
  ? { ...capacite, title: capacite.titrePalette, keywords: [...capacite.keywords, capacite.title] }
  : capacite);

function CommandPalette({
  onClose,
  onSelect,
  onCapability,
  onAction,
  onDonnee,
}: {
  onClose: () => void;
  onSelect: (scenario: Scenario) => void;
  onCapability: (capability: CapabilityItem) => void;
  onAction: (actionId: string) => void;
  onDonnee: (resultat: ResultatDeDonnee) => void;
}) {
  const [query, setQuery] = useState('');
  const modulesMasques = usePersonalisationStore((etat) => etat.modulesMasques);
  const parcoursVisibles = useMemo(
    () => ACTIONS_ETABLI.filter(({ id }) => !modulesMasques.includes(MODULE_PAR_PARCOURS[id])),
    [modulesMasques],
  );
  // P-016 : la palette cherche aussi dans les contacts, les projets et les
  // conversations déjà lus (recherche locale, rien n'est envoyé).
  const contactsConnus = useContactsStoreDirect((s) => s.contacts);
  const contactsLus = useContactsStoreDirect((s) => s.loaded);
  const conversationsConnues = useChatStore((s) => s.conversations);
  const [projetsConnus, setProjetsConnus] = useState<ProjetDeLaPalette[]>([]);
  const { maskText } = useDemoMask();
  useEffect(() => {
    if (!contactsLus) void useContactsStoreDirect.getState().fetchContacts().catch(() => undefined);
  }, [contactsLus]);
  useEffect(() => {
    let vivant = true;
    Promise.resolve(listerLesProjetsDeLaPalette())
      .then((projets) => { if (vivant) setProjetsConnus(projets ?? []); })
      .catch(() => undefined);
    return () => { vivant = false; };
  }, []);
  const donnees = useMemo(
    () => (query.trim()
      ? chercherDansLesDonnees(query, { contacts: contactsConnus, projets: projetsConnus, conversations: conversationsConnues })
      : AUCUN_RESULTAT_DE_DONNEES),
    [query, contactsConnus, projetsConnus, conversationsConnues],
  );
  const groupesDeDonnees = [
    { titre: 'Contacts', resultats: donnees.contacts },
    { titre: 'Projets', resultats: donnees.projets },
    { titre: 'Conversations', resultats: donnees.conversations },
  ].filter((groupe) => groupe.resultats.length > 0);
  const listeDesDonnees = groupesDeDonnees.flatMap((groupe) => groupe.resultats);
  const nbDonnees = listeDesDonnees.length;
  const [activeOption, setActiveOption] = useState(0);
  const dialogRef = useRef<HTMLDivElement>(null);
  const isPresent = useIsPresent();
  useDialogFocusTrap(dialogRef, { active: isPresent, onEscape: onClose, isolateBackground: true });
  const visibleCapabilities = useMemo(() => {
    const normalized = replierPourRecherche(query.trim());
    if (!normalized) {
      // Les parcours sont listés juste au-dessus : une capacité qui mène au
      // même scénario ferait doublon dans la même palette, et deux entrées
      // pour une seule destination font douter qu'elles soient identiques.
      // Le cas préexistait pour Email, Contacts et Devis et factures ; la
      // puce « Décider » en aurait ajouté un quatrième.
      const dejaEnParcours = new Set<string>(parcoursVisibles.map((a) => a.id));
      return featuredCapabilities
        .map((id) => capacitesDeLaPalette.find((item) => item.id === id))
        .filter((item): item is CapabilityItem => Boolean(item))
        .filter((item) => capaciteVisible(item.id, modulesMasques))
        .filter((item) => !item.scenario || !dejaEnParcours.has(item.scenario));
    }
    // B-637 (Nadia, c4) : les deux listes se filtraient par simple `includes`,
    // sans classement ; la première passait toujours devant. Le titre prime
    // sur les mots-clés et les fonctions, qui priment sur la description.
    return classerCommandes(
      capacitesDeLaPalette.map((item) => ({ ...item, name: item.title, keywords: [...item.keywords, ...item.features] })),
      query,
    ).slice(0, 8);
  }, [query, modulesMasques, parcoursVisibles]);
  const visibleActions = useMemo(() => {
    const normalized = replierPourRecherche(query.trim());
    if (!normalized) {
      // Entrée 1 : la palette rendait une liste vide tant qu'on n'avait rien
      // tapé, alors que des destinations câblées attendaient. Elle suggère
      // maintenant celles qu'aucune autre section n'annonce déjà — les
      // parcours et les capacités sont listés juste au-dessus.
      return actionsAuRepos(
        getActions().filter((action) => commandeVisible(action.id, modulesMasques)),
        parcoursVisibles.map((a) => a.id),
        visibleCapabilities.map((c) => c.id),
      );
    }
    // P-050 (Nadia, c4) : avec une requête, une action déjà portée par une
    // capacité affichée (« Actions et relances » → actions.open) n'est pas
    // proposée une seconde fois sous un autre nom.
    return classerCommandes(
      sansLesDestinationsDesCapacites(getActions(), visibleCapabilities).map((action) => ({ ...action, name: action.label })),
      query,
    ).slice(0, 6);
  }, [query, visibleCapabilities, modulesMasques, parcoursVisibles]);
  const scenarioCount = query ? 0 : parcoursVisibles.length;
  const optionCount = scenarioCount + nbDonnees + visibleCapabilities.length + visibleActions.length;
  const isMac = isMacPlatform();

  useEffect(() => {
    // B-637 : la sélection initiale vise la meilleure correspondance toutes
    // listes confondues (« Conversations » = la commande, pas « Tâches »).
    setActiveOption(
      query
        ? indexDeLaMeilleureOption(
            [
              listeDesDonnees.map((d) => ({ name: d.titre, keywords: [], description: d.detail })),
              visibleCapabilities.map((c) => ({ name: c.title, keywords: [...c.keywords, ...c.features], description: c.description })),
              visibleActions.map((a) => ({ name: a.label, keywords: a.keywords, description: a.description })),
            ],
            query,
          )
        : 0,
    );
    // listeDesDonnees se recalcule à chaque rendu ; `donnees` en est la source.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, visibleCapabilities, visibleActions, donnees]);

  const handleSearchKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || event.key === 'Home' || event.key === 'End') {
      event.preventDefault();
      setActiveOption((current) => {
        if (optionCount === 0) return 0;
        if (event.key === 'Home') return 0;
        if (event.key === 'End') return optionCount - 1;
        return event.key === 'ArrowDown'
          ? (current + 1) % optionCount
          : (current - 1 + optionCount) % optionCount;
      });
    } else if (event.key === 'Enter' && optionCount > 0) {
      event.preventDefault();
      dialogRef.current?.querySelectorAll<HTMLElement>('[role="option"]')[activeOption]?.click();
    }
  };

  function choisir(action: () => void) {
    // Une destination choisie doit apparaître ; Échap conserve les réglages.
    const panneaux = usePanelStore.getState();
    if (panneaux.showSettings) panneaux.closeSettings();
    action();
    onClose();
  }

  // Hors de l'ancêtre rendu inert par les réglages. Le portail garde le
  // contexte AnimatePresence et le piège restitue le focus au champ initial.
  return createPortal(
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      inert={!isPresent}
      className={`fixed inset-0 ${Z_LAYER.COMMAND_PALETTE} flex items-start justify-center bg-text/35 px-4 pt-[13vh] backdrop-blur-[3px]`}
      onClick={onClose}
    >
      <motion.div
        ref={dialogRef}
        role="dialog"
        // Dès la fermeture, le fondu ne doit plus réserver les raccourcis à la palette.
        aria-modal={isPresent}
        // B-1375 : un nom pour ⌘K, qui dit ce qu'il parcourt.
        aria-label="Rechercher une commande, une capacité ou une donnée"
        tabIndex={-1}
        initial={{ y: -12, scale: 0.98 }}
        animate={{ y: 0, scale: 1 }}
        exit={{ y: -12, scale: 0.98 }}
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-[570px] overflow-hidden rounded-md border border-border bg-surface shadow-lg"
      >
        <div className="flex items-center gap-2 border-b border-border px-3 py-3.5 sm:gap-3 sm:px-4">
          <Search className="h-5 w-5 shrink-0 text-text-muted" />
          {/* B-278 : PAS d'`autoFocus` ici. React le pose pendant le commit,
              donc avant les effets passifs de `useDialogFocusTrap` : quand
              l'effet de capture s'exécute, le focus est déjà dans le dialogue,
              sa garde `!dialog.contains(document.activeElement)` saute, et le
              déclencheur n'est jamais mémorisé - Échap laissait alors le focus
              sur BODY, et toute surface ouverte depuis la palette héritait du
              trou. `data-dialog-autofocus` désigne déjà ce champ au hook : le
              focus initial arrive au même endroit, un cran plus tard. */}
          <input
            data-dialog-autofocus
            role="combobox"
            aria-label="Rechercher une commande, une capacité, un contact, un projet ou une conversation"
            aria-expanded="true"
            aria-autocomplete="list"
            aria-controls="prototype-command-results"
            aria-activedescendant={optionCount > 0 ? `prototype-command-option-${activeOption}` : undefined}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={handleSearchKeyDown}
            placeholder="Chercher ou demander à Thérèse…"
            className="min-w-0 flex-1 bg-transparent text-sm text-text outline-none placeholder:text-text-muted"
          />
          <kbd className="hidden shrink-0 rounded-sm border border-border bg-surface-2 px-1.5 py-0.5 text-xs text-text-muted sm:inline">Échap</kbd>
          <button type="button" onClick={onClose} className="shrink-0 rounded-sm border border-border px-2 py-1 text-sm font-semibold text-text-muted hover:text-text">Fermer</button>
        </div>
        <div id="prototype-command-results" role="listbox" aria-label="Résultats" className="max-h-[440px] overflow-y-auto p-2">
          <div className="sr-only" role="status" aria-live="polite">{optionCount} résultat{optionCount > 1 ? 's' : ''}</div>
          {scenarioCount > 0 && (
            <>
              <SectionLabel>Parcours</SectionLabel>
              {parcoursVisibles.map((action, optionIndex) => (
                <button
                  key={action.id}
                  id={`prototype-command-option-${optionIndex}`}
                  role="option"
                  aria-selected={activeOption === optionIndex}
                  tabIndex={-1}
                  type="button"
                  onMouseEnter={() => setActiveOption(optionIndex)}
                  onClick={() => {
                    choisir(() => onSelect(action.id));
                  }}
                  className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left hover:bg-bg"
                >
                  <span className="grid h-8 w-8 place-items-center overflow-hidden rounded-sm bg-accent-tint text-accent">
                    {(() => {
                      // Table exhaustive plutôt qu'une cascade : la branche
                      // fourre-tout d'avant donnait l'icône de la facture à
                      // toute action nouvelle, sans rien casser.
                      const Icone = ICONES_ETABLI[action.id];
                      return <Icone className="h-4 w-4" />;
                    })()}
                  </span>
                  <span className="flex-1">
                    <span className="block text-sm font-semibold text-text">{action.label}</span>
                    <span className="block text-xs text-text-muted">{scenarioPrompts[action.id]}</span>
                  </span>
                  <ChevronRight className="h-4 w-4 text-text-muted" />
                </button>
              ))}
              <div className="my-2 h-px bg-border" />
            </>
          )}

          {/* B-244 : ce slot portait un COMPTEUR sous requête, rendu par le même
              SectionLabel que « Commandes de l'application » — une catégorie et un
              compte de résultats se lisaient pareil. Et son N ne comptait que les
              capacités, quand l'annonce sr-only porte optionCount (capacités PLUS
              commandes) : deux chiffres divergents pour un même écran. L'en-tête
              redevient un nom ; le compte reste au seul endroit qui l'annonce
              justement. « fréquentes » ne vaut qu'au repos : sous filtre, la
              section liste toutes les capacités qui correspondent. */}
          {(() => {
            let rang = scenarioCount;
            return groupesDeDonnees.map((groupe) => (
              <div key={groupe.titre}>
                <SectionLabel>{groupe.titre}</SectionLabel>
                {groupe.resultats.map((resultat) => {
                  const optionIndex = rang;
                  rang += 1;
                  const IconeDeDonnee = resultat.kind === 'contact' ? Users : resultat.kind === 'projet' ? FolderOpen : MessageSquare;
                  return (
                    <button
                      key={`${resultat.kind}-${resultat.id}`}
                      id={`prototype-command-option-${optionIndex}`}
                      role="option"
                      aria-selected={activeOption === optionIndex}
                      tabIndex={-1}
                      type="button"
                      onMouseEnter={() => setActiveOption(optionIndex)}
                      onClick={() => {
                        choisir(() => onDonnee(resultat));
                      }}
                      className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left hover:bg-bg"
                    >
                      <span className="grid h-8 w-8 place-items-center rounded-sm bg-surface-2 text-text-muted">
                        <IconeDeDonnee className="h-4 w-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold text-text">{maskText(resultat.titre)}</span>
                        <span className="block truncate text-xs text-text-muted">{maskText(resultat.detail)}</span>
                      </span>
                      <ChevronRight className="h-4 w-4 text-text-muted" />
                    </button>
                  );
                })}
              </div>
            ));
          })()}
          {nbDonnees > 0 && <div className="my-2 h-px bg-border" />}

          {(visibleCapabilities.length > 0 || !query) && (
            <SectionLabel>{query ? 'Capacités' : 'Capacités fréquentes'}</SectionLabel>
          )}
          {visibleCapabilities.map((capability, capabilityIndex) => {
            const Icon = capability.icon;
            const optionIndex = scenarioCount + nbDonnees + capabilityIndex;
            return (
              <button
                key={capability.id}
                id={`prototype-command-option-${optionIndex}`}
                role="option"
                aria-selected={activeOption === optionIndex}
                tabIndex={-1}
                type="button"
                onMouseEnter={() => setActiveOption(optionIndex)}
                onClick={() => {
                  choisir(() => onCapability(capability));
                }}
                className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left hover:bg-bg"
              >
                {capability.id === 'decision-board' ? (
                  <CharacterPortrait index={1} className="h-8 w-8 rounded-sm" />
                ) : (
                  <span className="grid h-8 w-8 place-items-center rounded-sm bg-domaine-prospects-tint text-domaine-prospects">
                    <Icon className="h-4 w-4" />
                  </span>
                )}
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-text">{capability.title}</span>
                  <span className="block truncate text-xs text-text-muted">{capability.description}</span>
                </span>
                <ChevronRight className="h-4 w-4 text-text-muted" />
              </button>
            );
          })}
          {nbDonnees === 0 && visibleCapabilities.length === 0 && visibleActions.length === 0 && (
            <div className="px-4 py-8 text-center text-sm text-text-muted">
              Rien ne correspond.
              {/* B-1375 : dire la limite plutôt que laisser croire à une recherche générale. */}
              <span className="mt-1 block">Cette recherche parcourt les commandes, les capacités, tes contacts, tes projets et tes conversations ; pas encore tes documents ni ton agenda.</span>
            </div>
          )}
          {visibleActions.length > 0 && (
            <>
              <div className="my-2 h-px bg-border" />
              <SectionLabel>Commandes de l’application</SectionLabel>
              {visibleActions.map((action, actionIndex) => {
                const optionIndex = scenarioCount + nbDonnees + visibleCapabilities.length + actionIndex;
                const raccourci = action.id === 'calendar.open'
                  ? raccourciDuVolet('calendar')
                  : action.shortcut && `${isMac ? '⌘' : 'Ctrl+'}${action.shortcut}`;
                return <button key={action.id} id={`prototype-command-option-${optionIndex}`} role="option" aria-selected={activeOption === optionIndex} tabIndex={-1} type="button" onMouseEnter={() => setActiveOption(optionIndex)} onClick={() => choisir(() => onAction(action.id))} className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left hover:bg-bg">
                  <span className="grid h-8 w-8 place-items-center rounded-sm bg-accent-tint text-accent"><Keyboard className="h-4 w-4" /></span>
                  <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-text">{action.label}</span><span className="block truncate text-xs text-text-muted">{action.description}</span></span>
                  {raccourci && <kbd className="rounded-sm bg-bg px-1.5 py-0.5 text-xs text-text-muted">{raccourci}</kbd>}
                </button>;
              })}
            </>
          )}
        </div>
        <div className="flex items-center justify-between border-t border-border bg-surface-2 px-4 py-2 text-xs text-text-muted">
          <span>{capabilities.length} capacités indexées</span>
          <span>Recherche par résultat, fonction ou outil · {isMac ? '⌘K' : 'Ctrl+K'}</span>
        </div>
      </motion.div>
    </motion.div>,
    document.body,
  );
}


/**
 * Overlays de la pile unifiée, dans l'ordre de `cascade Échap de la coque` mais SANS son
 * retour de vue final : la coque enchaîne ensuite sur ses propres surfaces.
 * Retourne vrai si Échap a été consommé ici.
 */
/**
 * L'AUTORITÉ d'Échap pour toute l'application, avec la cascade de l'effet
 * clavier plus bas dans ce fichier.
 *
 * Il exista un `lib/cascade Échap de la coque.ts` qui se déclarait « UNE seule autorité
 * pour la touche Échap ». Il n'avait plus AUCUN appelant, alors que quatorze
 * composants lui déléguaient par commentaire : Échap ne marchait plus que par
 * l'ordre de cette cascade, que personne ne pouvait vérifier depuis les
 * composants qui le subissaient. Ses onze branches étant toutes couvertes ici
 * — et sept d'entre elles ne pouvant PAS l'être ailleurs, puisqu'elles portent
 * sur des états locaux de la coque que les stores ne voient pas —, il a été
 * retiré le 27/08/2026 plutôt que rebranché.
 *
 * Deux moitiés, dans cet ordre : ici les overlays portés par les STORES, puis
 * dans l'effet clavier les surfaces LOCALES (palette, tiroir, centre de
 * confiance, chat, vue embarquée, panneaux). Une surface nouvelle doit
 * s'inscrire dans l'une des deux — il n'y a pas de troisième endroit.
 */
/** B-645 (Nadia, c4) : le tiroir des conversations tient-il le focus ? */
/** B-992 : le tiroir signale un overlay interne ouvert (menu, renommage, confirmation). */
function leTiroirAUnOverlayOuvert(): boolean {
  return Boolean(document.querySelector('[aria-labelledby="prototype-conversation-drawer-title"][data-overlay-interne="true"]'));
}

function leTiroirALeFocus(): boolean {
  const tiroir = document.querySelector('[aria-labelledby="prototype-conversation-drawer-title"]');
  return Boolean(tiroir && document.activeElement && tiroir.contains(document.activeElement));
}

/**
 * Une modale de la coque est demandée (Réglages, raccourcis, bibliothèque,
 * Décision, contact, projet, enregistrement de commande). Elle possède Échap
 * même si elle n'est pas encore montée : ces panneaux sont chargés en lazy, et
 * pendant ce délai le focus est encore dans le tiroir. Sans cette garde, le
 * raccourci B-645 fermait le tiroir et laissait la modale ouverte (S1-3).
 */
/** B-816 : de quoi retrouver le déclencheur d'une vue embarquée une fois l'accueil remonté. */
interface MemoireDuDeclencheur { tag: string; testid: string | null; label: string | null; texte: string }

function memoriserLeDeclencheur(element: Element | null): MemoireDuDeclencheur | null {
  if (!(element instanceof HTMLElement) || element === document.body) return null;
  return {
    tag: element.tagName.toLowerCase(),
    testid: element.getAttribute('data-testid'),
    label: element.getAttribute('aria-label'),
    texte: (element.textContent || '').trim(),
  };
}

function retrouverLeDeclencheur(memoire: MemoireDuDeclencheur): HTMLElement | null {
  if (memoire.testid) {
    const parTestid = document.querySelector<HTMLElement>(`[data-testid="${CSS.escape(memoire.testid)}"]`);
    if (parTestid) return parTestid;
  }
  const candidats = Array.from(document.querySelectorAll<HTMLElement>(memoire.tag));
  return (
    candidats.find((c) => memoire.label !== null && c.getAttribute('aria-label') === memoire.label)
    ?? candidats.find((c) => memoire.texte !== '' && (c.textContent || '').trim() === memoire.texte)
    ?? null
  );
}

function uneModaleDeLaCoqueEstDemandee(): boolean {
  const ps = usePanelStoreDirect.getState();
  return Boolean(
    ps.showSaveCommand || ps.showContactModal || ps.showProjectModal || ps.showBoardPanel
    || ps.showShortcuts || ps.showSettings || ps.showPromptLibrary,
  );
}

function consommeEchapUnifie(): boolean {
  if (runTopEscapeHandler()) return true;
  const ps = usePanelStoreDirect.getState();
  if (ps.showSaveCommand) { ps.closeSaveCommand(); return true; }
  if (ps.showContactModal) { ps.closeContactModal(); return true; }
  if (ps.showProjectModal) { ps.closeProjectModal(); return true; }
  if (ps.showBoardPanel) { ps.closeBoardPanel(); return true; }
  if (ps.showShortcuts) { ps.closeShortcuts(); return true; }
  if (ps.showSettings) { ps.closeSettings(); return true; }
  if (ps.showPromptLibrary) { ps.closePromptLibrary(); return true; }
  if (useAtelierStoreDirect.getState().isOpen) { useAtelierStoreDirect.getState().closePanel(); return true; }
  if (useActionsStoreDirect.getState().isPanelOpen) { useActionsStoreDirect.getState().closePanel(); return true; }
  return false;
}

function heureCourante(): string {
  return new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

export function ConversationCanvasPrototype() {
  const theme = useAccessibilityStore((state) => state.theme);
  const highContrast = useAccessibilityStore((state) => state.highContrast);
  const modulesMasques = usePersonalisationStore((etat) => etat.modulesMasques);
  const barreRepliee = usePersonalisationStore((etat) => etat.barreRepliee);
  const initialScenario = useMemo<Scenario>(() => {
    const value = new URLSearchParams(window.location.search).get('scenario');
    return value === 'memory' || value === 'email' || value === 'meeting' || value === 'invoice' || value === 'board' || value === 'atelier' ? value : 'today';
  }, []);
  const { resource: todayResource, refresh: refreshToday } = useTodayDashboardResource();
  // B1 (0.48) : la coque charge le SetupStatus (l'état vide honnête du brief).
  const [setupStatus, setSetupStatus] = useState<SetupStatus | null>(null);
  /**
   * La préférence est immédiate. Le filtre de premier lancement attend la
   * lecture de `setupStatus` pour ne pas faire clignoter un verbe.
   */
  const actionsVisibles = useMemo(
    () =>
      (setupStatus === null
        ? ACTIONS_ETABLI
        : actionsDeLEtabli({
            auMoinsUneFacture: setupStatus.has_invoices,
            infosSocieteCompletes: setupStatus.billing_complete,
          })).filter(({ id }) => !modulesMasques.includes(MODULE_PAR_PARCOURS[id])),
    [setupStatus, modulesMasques],
  );
  // B-1348 : lu une seule fois au montage, l'état restait celui d'avant les
  // Paramètres (« Compléter le profil de facturation » après l'avoir fait).
  // Tout ce que la mise en route mesure se règle dans Paramètres : on relit
  // à leur fermeture.
  // Audit bêta 27/10 (A2-34) : la fin de la mise en route règle aussi la clé
  // IA ; elle émet `therese:profile-updated`, qu'on écoute pour relire l'état.
  // Le volet Mail actualise les comptes après une connexion ou une déconnexion.
  const nombreDeComptesMail = useEmailStore((state) => state.accounts.length);
  const parametresOuverts = usePanelStore((state) => state.showSettings);
  useEffect(() => {
    if (parametresOuverts) return;
    let annule = false;
    const relire = () => {
      fetchSetupStatus()
        .then((statut) => { if (!annule) setSetupStatus(statut); })
        .catch(() => { /* indisponible : l'état vide standard s'affiche */ });
    };
    relire();
    window.addEventListener('therese:profile-updated', relire);
    return () => {
      annule = true;
      window.removeEventListener('therese:profile-updated', relire);
    };
  }, [parametresOuverts, nombreDeComptesMail]);
  const { resource: contactsResource, refresh: refreshContacts } = useContactsResource();
  const [scenario, setScenario] = useState<Scenario>(initialScenario);
  // 0.90, lot 1 : UN état des surfaces (colonne, droite, agrandi) à la place
  // des huit booléens de la 0.89. Les lectures ci-dessous gardent les noms
  // d'avant pour que chaque garde se relise à sa place ; les écritures passent
  // par les transitions nommées de `surfacesDeLaCoque`.
  // B-860 : même règle que `chooseScenario`, sinon `?scenario=email` laissait
  // le canevas fermé là où « Écrire » ouvre une rédaction libre.
  const [surfaces, setSurfaces] = useState<EtatDesSurfaces>(() => etatInitial(
    initialScenario !== 'today' && initialScenario !== 'invoice' && initialScenario !== 'board',
  ));
  const embeddedView = pageAffichee(surfaces);
  const chatOpen = conversationOuverte(surfaces);
  const canvasOpen = droiteOccupee(surfaces);
  const calculatorOpen = outilOuvert(surfaces, 'calculator');
  const deliverablesOpen = outilOuvert(surfaces, 'deliverables');
  const imagesOpen = outilOuvert(surfaces, 'images');
  const followUpsOpen = outilOuvert(surfaces, 'follow-ups');
  const voiceOpen = outilOuvert(surfaces, 'voice');
  const parcoursOuvert = surfaces.droite?.type === 'parcours';
  // 0.90, lot 3 : le volet. `vueDuVolet` = une vue ouverte par un des cinq
  // boutons ; `voletDuParcours` = le volet qui accueille le parcours courant
  // (Écrire dans Mail, Retrouver dans Clients, Préparer dans Agenda, Décider
  // dans Décision). Les deux ne coexistent jamais : la droite est unique.
  const vueDuVolet = voletAffiche(surfaces);
  const voletDuParcours = parcoursOuvert && scenario !== 'today' ? SCENARIO_VERS_VOLET[scenario] ?? null : null;
  const [ongletChoisi, setOngletClients] = useState<OngletClients>('pipeline');
  // Q7 de Ludo (05/12) : deux onglets dans le volet Mail, Rédaction et Boîte.
  // La Rédaction (le parcours Écrire) reste montée, masquée, quand on passe à
  // la Boîte ou à une autre vue : le brouillon ne se perd plus en chemin.
  const [redactionGardee, setRedactionGardee] = useState(false);
  useEffect(() => {
    if (scenario !== 'email') setRedactionGardee(false);
    else if (parcoursOuvert) setRedactionGardee(true);
  }, [scenario, parcoursOuvert]);
  const redactionEnFond = scenario === 'email' && redactionGardee && !parcoursOuvert;
  // Q1 des personas (05/12) : la Boîte demande la Rédaction ; la composition
  // finie y ramène la Boîte. Les fonctions changent à chaque rendu : seuls le
  // numéro de la demande et la fin de la composition comptent.
  const ouvrirLaRedactionRef = useRef<() => void>(() => {});
  const quitterLaRedactionFinieRef = useRef<() => void>(() => {});
  const numeroDeRedaction = useDemandeDeRedaction((etat) => etat.numero);
  const numeroDeRedactionVu = useRef(numeroDeRedaction);
  useEffect(() => {
    if (numeroDeRedaction === numeroDeRedactionVu.current) return;
    numeroDeRedactionVu.current = numeroDeRedaction;
    ouvrirLaRedactionRef.current();
  }, [numeroDeRedaction]);
  const enComposition = useEmailStore((etat) => etat.isComposing);
  const enCompositionAvant = useRef(enComposition);
  useEffect(() => {
    const finie = enCompositionAvant.current && !enComposition;
    enCompositionAvant.current = enComposition;
    if (finie) quitterLaRedactionFinieRef.current();
  }, [enComposition]);
  // Modules masqués (Paramètres > Affichage) : un bouton du volet suit son
  // module, et l'onglet de Clients se rabat sur celui qui reste visible.
  const vuesDuVoletVisibles = useMemo(() => VUES_DU_VOLET.filter((vue) => vueDuVoletVisible(vue, modulesMasques)), [modulesMasques]);
  const ongletsClients = useMemo(() => ongletsClientsVisibles(modulesMasques), [modulesMasques]);
  // Lot 4 : Pipeline, Activités et Pont Odoo sont l'onglet interne de la vue
  // Pipeline (`crmStore`), qu'elle change aussi d'elle-même : la rangée suit.
  const ongletDuCRM = useCRMStore((state) => state.activeTab);
  const ongletVoulu: OngletClients = ongletChoisi === 'contacts' ? 'contacts' : ongletClientsDuCRM(ongletDuCRM);
  const ongletClients: OngletClients = ongletsClients.includes(ongletVoulu) ? ongletVoulu : ongletsClients[0] ?? ongletVoulu;
  const choisirLOngletClients = (onglet: OngletClients) => {
    if (onglet !== 'contacts') useCRMStore.getState().setActiveTab(ONGLET_DU_CRM[onglet]);
    setOngletClients(onglet);
  };
  // Décision est monté à la première ouverture puis gardé, masqué : sa
  // question et une délibération en cours survivent à la fermeture du volet
  // (jamais d'abandon silencieux : on l'arrête par son propre bouton).
  const [decisionMontee, setDecisionMontee] = useState(false);
  const surfacesRef = useRef(surfaces);
  const vueRestaurableDuVoletRef = useRef<AppView | null>(null);
  useLayoutEffect(() => {
    surfacesRef.current = surfaces;
  }, [surfaces]);
  const declencheurDuVoletRef = useRef<HTMLElement | null>(null);
  // Une relance ouverte depuis l'Agenda du volet remplace le volet (une seule
  // chose à droite) ; la fermer y ramène, comme la 0.89 rendait l'Agenda.
  const agendaDOrigineRef = useRef(false);
  const [idRelanceDepuisAgenda, setIdRelanceDepuisAgenda] = useState<string | null>(null);
  const ouvertureOrigineAgenda = useRef(0);
  // B-1370 : incrémenté quand une conversation est choisie dans le tiroir.
  const [focusDuComposeurDemande, setFocusDuComposeurDemande] = useState(0);
  // B-1370 : incrémenté quand une carte pose une demande à relire.
  const [relectureDemandee, setRelectureDemandee] = useState(0);
  const relectureServieRef = useRef(0);
  // B-1386 : le panneau qui a ouvert la vue affichée, et celui à rouvrir quand
  // l'écran aura suivi la pile après un retour.
  const panneauDOrigineRef = useRef<{ outil: RightPanelTool; vue: AppView } | null>(null);
  const panneauARouvrirRef = useRef<RightPanelTool | null>(null);
  const {
    inboxResource: emailInboxResource,
    messageResource: emailMessageResource,
    refreshInbox: refreshEmailInbox,
    openMessage: openEmailMessage,
    retryMessage: retryEmailMessage,
    generateDraft: generateEmailDraft,
    saveDraft: saveEmailDraft,
    // 0.90 : la vue Mail du volet peut changer la boîte active, comme la page
    // Email de la 0.89 ; la carte se recharge quand le volet se ferme.
  } = usePrototypeEmailData(scenario === 'email' && embeddedView === null && vueDuVolet !== 'email');
  const {
    resource: meetingResource,
    eventResource: meetingEventResource,
    refresh: refreshMeeting,
    openEvent: openMeetingEvent,
    retryEvent: retryMeetingEvent,
    ensureDefaultCalendar: ensureMeetingCalendar,
    createCalendarEvent: createMeetingEvent,
    createMeetingNote,
  } = usePrototypeMeetingData(scenario === 'meeting');
  const {
    resource: invoiceResource,
    invoiceResource: invoiceDetailResource,
    refresh: refreshInvoices,
    openInvoice,
    retryInvoice,
    createDevisDraft,
    createInvoiceContact,
  } = usePrototypeInvoiceData(scenario === 'invoice');
  const {
    resource: boardResource,
    decisionResource: boardDecisionResource,
    run: boardRun,
    refresh: refreshBoard,
    openDecision: openBoardDecision,
    retryDecision: retryBoardDecision,
    startDeliberation: startBoardDeliberation,
    cancelDeliberation: cancelBoardDeliberation,
    resetRun: resetBoardRun,
  } = usePrototypeBoardData(scenario === 'board' || vueDuVolet === 'board');
  const {
    resource: atelierResource,
    taskResource: atelierTaskResource,
    diffResource: atelierDiffResource,
    run: atelierRun,
    actionPending: atelierActionPending,
    refresh: refreshAtelier,
    openTask: openAtelierTask,
    retryTask: retryAtelierTask,
    startMission: startAtelierMission,
    cancelMission: cancelAtelierMission,
    mutateTask: mutateAtelierTask,
    closeSavedTask: closeAtelierTask,
    resetRun: resetAtelierRun,
  } = usePrototypeAtelierData(scenario === 'atelier');
  useEffect(() => {
    if (scenario !== 'atelier') return;
    const relireAtelier = () => { void refreshAtelier(); };
    window.addEventListener('therese:agents-config-updated', relireAtelier);
    return () => window.removeEventListener('therese:agents-config-updated', relireAtelier);
  }, [scenario, refreshAtelier]);
  const [drawerOpen, setDrawerOpen] = useState(false);
  /* L'heure du contenu affiché, figée à son apparition : une horloge qui
     défile attirerait l'œil sans rien apprendre de plus.
     BUG-182 (Dr_logic-3D, 23/09) : elle était figée au MONTAGE du canevas, qui
     ne se remonte pas quand on change de vue ; « Contacts et mémoire » ouvert
     deux heures plus tard affichait encore l'heure du lancement. Chaque
     apparition d'un contenu (changement de scénario) refixe l'heure. */
  const [heureDAffichage, setHeureDAffichage] = useState(heureCourante);
  useEffect(() => {
    setHeureDAffichage(heureCourante());
  }, [scenario]);
  // B-981, B-997, B-1007 : « Rafraîchi à » de l'accueil a sa PROPRE heure,
  // celle de la dernière lecture réussie du brief (« Accueil » depuis
  // l'accueil, « Réessayer », retour sur la fenêtre). Partagée avec l'heure
  // des autres scénarios, elle annonçait l'heure d'un passage par
  // « Retrouver », ou d'une relecture en échec, sur des données plus anciennes.
  const [heureDuBrief, setHeureDuBrief] = useState(heureCourante);
  useEffect(() => {
    if (todayResource.status === 'ready') setHeureDuBrief(heureCourante());
  }, [todayResource]);
  const [drawerSurface, setDrawerSurface] = useState<PrototypeConversationDrawerSurface>('history');
  const [commandOpen, setCommandOpen] = useState(false);
  const [capabilityCenterOpen, setCapabilityCenterOpen] = useState(false);
  const [competencesOuvertes, setCompetencesOuvertes] = useState(false);
  const boutonPlusDOutilsRef = useRef<HTMLButtonElement>(null);
  const boutonRechercherRef = useRef<HTMLButtonElement>(null);
  const entreeDesCompetences = useRef<HTMLButtonElement | null>(null);
  const [trustCenterOpen, setTrustCenterOpen] = useState(false);
  const [selectedCapability, setSelectedCapability] = useState<CapabilityItem | null>(null);
  const [selectedContactId, setSelectedContactId] = useState<string | null>(null);
  // Revue P-148, passe 2, constat 1 : une demande explicite de fiche (projet,
  // palette, carte Contacts de l'accueil, Cette semaine, point d'attention)
  // porte un jeton. Le panneau Contacts, resté monté, vide sa recherche à
  // chaque jeton : sans quoi une recherche tapée plus tôt montrait son premier
  // résultat à la place de la fiche demandée. Une sélection faite dans la
  // liste du panneau n'en émet pas.
  const [demandeDeFiche, setDemandeDeFiche] = useState(0);
  const demanderLaFiche = useCallback((id: string) => {
    setSelectedContactId(id);
    setDemandeDeFiche((n) => n + 1);
  }, []);
  const [selectedMeetingTarget, setSelectedMeetingTarget] = useState<MeetingTarget>(null);
  const [selectedInvoiceId, setSelectedInvoiceId] = useState<string | 'new-devis' | null>(null);
  // Entrée 10 : pendant exact de 'new-devis'. « Écrire » ouvre une rédaction,
  // là où il menait à « Messages à consulter ».
  const [redactionLibre, setRedactionLibre] = useState(initialScenario === 'email');
  const [selectedBoardTarget, setSelectedBoardTarget] = useState<BoardTarget>(null);
  // Le volet Décision peut aussi montrer une décision passée pendant le direct.
  const directDuBoardVisible = boardRun.status === 'running' && vueDuVolet === 'board'
    && (selectedBoardTarget === null || selectedBoardTarget === 'new-board' || selectedBoardTarget === 'current');
  const [selectedAtelierTarget, setSelectedAtelierTarget] = useState<AtelierTarget>(
    initialScenario === 'atelier' ? 'new-mission' : null,
  );
  const [composerValue, setComposerValue] = useState('');
  const [composerVoiceError, setComposerVoiceError] = useState<string | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  // BUG-157 : `profile` seul ne distingue pas « chargement », « échec » et
  // « profil sans nom ». L'interface affichait donc un faux état normal (et
  // l'icône des Paramètres en repli du bouton Profil).
  const [profileState, setProfileState] = useState<'loading' | 'loaded' | 'error'>('loading');
  const [chatInitialPrompt, setChatInitialPrompt] = useState<string | null>(null);
  const [nouvelleConversationEnAttente, setNouvelleConversationEnAttente] = useState(false);
  // B-816 : au retour d'une vue embarquée, le focus revient au déclencheur
  // (comme pour les canevas, le panneau Travaux et les Paramètres).
  // L'accueil est démonté pendant la vue : on ne garde pas le nœud (il sera
  // détaché) mais de quoi retrouver son équivalent une fois l'accueil remonté.
  const declencheurDeVueRef = useRef<MemoireDuDeclencheur | null>(null);
  const vuePrecedenteRef = useRef<typeof embeddedView>(null);
  useEffect(() => {
    const precedente = vuePrecedenteRef.current;
    vuePrecedenteRef.current = embeddedView;
    if (embeddedView !== null) return;
    const memoire = declencheurDeVueRef.current;
    declencheurDeVueRef.current = null;
    if (!memoire && precedente === null) return;
    const minuteur = setTimeout(() => {
      const declencheur = memoire ? retrouverLeDeclencheur(memoire) : null;
      if (declencheur) {
        declencheur.focus();
        return;
      }
      // B-1544 : une vue rouverte après un rechargement (P-142) n'a pas de
      // déclencheur ; le focus tombait sur la page. Il revient au composeur,
      // sans jamais le reprendre à un élément qui l'a déjà.
      if (!document.activeElement || document.activeElement === document.body) {
        composerRef.current?.focus();
      }
    }, 0);
    return () => clearTimeout(minuteur);
  }, [embeddedView]);
  const [userSlashCommands, setUserSlashCommands] = useState<SlashCommand[]>([]);
  const conversationScrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const composerBackdropRef = useRef<HTMLDivElement>(null);
  const [composerClearance, setComposerClearance] = useState(224);
  const createConversation = useChatStore((state) => state.createConversation);
  const isStreaming = useChatStore((state) => state.isStreaming);
  // 0.93 : après un envoi, la colonne ne dit plus « aucun envoi » à côté du reçu.
  const mailVientDePartir = useEmailStore((etat) => etat.dernierEnvoi !== null);
  const openSettings = usePanelStore((state) => state.openSettings);
  const showShortcuts = usePanelStore((state) => state.showShortcuts);
  const openShortcuts = usePanelStore((state) => state.openShortcuts);
  const closeShortcuts = usePanelStore((state) => state.closeShortcuts);
  const toggleBoardPanel = usePanelStore((state) => state.toggleBoardPanel);
  const openAtelierPanel = useAtelierStore((state) => state.openPanel);
  const toggleAtelierPanel = useAtelierStore((state) => state.togglePanel);
  const toggleDemoMode = useDemoStore((state) => state.toggle);
  useConversationSync();

  // B-320 / B-1713 : le composeur peut grandir (capacité, erreur de dictée,
  // destination). Réserver sa hauteur hors du viewport du fil empêche ses
  // textes de passer derrière l'indice. 224 px précède la première mesure.
  useEffect(() => {
    const composer = composerBackdropRef.current;
    if (!composer) return;

    const reserveComposer = () => {
      const height = Math.ceil(composer.getBoundingClientRect().height);
      if (height > 0) setComposerClearance(height + 24);
    };
    reserveComposer();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(reserveComposer);
    observer.observe(composer);
    return () => observer.disconnect();
  }, [chatOpen, embeddedView]);

  // P-148 : le motif du refus, pour qu'une fenêtre posée par-dessus (celle
  // d'un projet) sache dire pourquoi elle reste ouverte.
  const motifDuBlocage = useCallback((zone?: (racine: Element) => boolean): RefusDOuverture | null => {
    // BUG-139 : lire l'état VIVANT du store, pas la valeur capturée au dernier
    // rendu - la navigation déterministe s'exécute juste après la fin du flux,
    // avant le re-rendu, et se faisait refuser par une fermeture périmée.
    // B-978 : un formulaire modifié retient aussi la sortie ; il pose alors
    // lui-même sa question « Abandonner les modifications ? ».
    if (!useChatStore.getState().isStreaming) return sortieRetenueParUneSaisie(zone) ? 'saisie-en-cours' : null;
    useStatusStore.getState().addNotification({
      type: 'warning',
      title: 'Réponse en cours',
      message: 'Arrête la réponse avant de changer de vue ou de conversation.',
      // B-1369 : le bandeau s'affiche par-dessus le bouton d'arrêt du composeur.
      action: actionArreterLaReponse(),
    });
    return 'reponse-en-cours';
  }, []);
  const blockStreamingNavigation = useCallback(
    (zone?: (racine: Element) => boolean) => motifDuBlocage(zone) !== null,
    [motifDuBlocage],
  );

  const closeConversationDrawer = useCallback(() => {
    setDrawerOpen(false);
    // Le store reste la définition de l'action « Conversations » : le tenir
    // d'accord avec l'écran évite qu'un geste local et la commande divergent.
    if (usePanelStoreDirect.getState().showConversationSidebar) {
      usePanelStoreDirect.getState().closeConversationSidebar();
    }
  }, []);
  const closeCommandPalette = useCallback(() => setCommandOpen(false), []);
  const closeCapabilityCenter = useCallback(() => setCapabilityCenterOpen(false), []);
  const closeTrustCenter = useCallback(() => setTrustCenterOpen(false), []);

  const openConversationDrawer = useCallback((surface: PrototypeConversationDrawerSurface) => {
    setDrawerSurface(surface);
    setDrawerOpen(true);
    setCommandOpen(false);
    setCapabilityCenterOpen(false);
    setTrustCenterOpen(false);
    // B-456 : l'ouverture locale tient aussi le store d'accord, comme la fermeture.
    if (!usePanelStoreDirect.getState().showConversationSidebar) {
      usePanelStoreDirect.getState().toggleConversationSidebar();
    }
  }, []);

  const toggleConversationDrawer = useCallback(() => {
    if (drawerOpen) closeConversationDrawer();
    else openConversationDrawer('history');
  }, [closeConversationDrawer, drawerOpen, openConversationDrawer]);

  // Même patron que le pont J0a des vues, pour la même raison. L'action
  // « Conversations » (raccourci B, palette ⌘K) bascule
  // `showConversationSidebar` dans le panelStore ; la coque, elle, a son
  // propre tiroir en état local. La commande basculait donc un booléen que
  // personne n'affichait : un geste annoncé, exécuté sans erreur, et sans le
  // moindre effet visible.
  const tiroirDemande = usePanelStore((state) => state.showConversationSidebar);
  const dernierTiroirRef = useRef<boolean | null>(null);
  const tiroirOuvertRef = useRef(drawerOpen);
  tiroirOuvertRef.current = drawerOpen;
  useEffect(() => {
    if (dernierTiroirRef.current === null) {
      dernierTiroirRef.current = tiroirDemande;
      return;
    }
    if (dernierTiroirRef.current === tiroirDemande) return;
    dernierTiroirRef.current = tiroirDemande;
    // B-456 : une commande ne rouvre pas (ni ne change la surface d') un tiroir déjà ouvert.
    if (tiroirDemande === tiroirOuvertRef.current) return;
    if (tiroirDemande) openConversationDrawer('history');
    else closeConversationDrawer();
    // openConversationDrawer est recréé à chaque rendu : l'inclure bouclerait.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tiroirDemande]);

  useEffect(() => {
    let active = true;
    // Contre-vérification N4 : plusieurs chargements peuvent se chevaucher
    // (montage + enregistrements successifs). Sans jeton, une réponse ancienne
    // écrase une plus récente et réaffiche l'ancien profil.
    let jeton = 0;
    const charger = () => {
      const courant = ++jeton;
      getProfile()
        .then((value) => {
          if (active && courant === jeton) { setProfile(value); setProfileState('loaded'); }
        })
        .catch(() => {
          if (active && courant === jeton) { setProfile(null); setProfileState('error'); }
        });
    };
    charger();
    // Revue Soso 27/07 (F6) : le profil n'était lu qu'au montage. Après un
    // enregistrement dans les Paramètres, les initiales, le nom d'espace et la
    // salutation restaient sur l'ancienne valeur jusqu'au redémarrage.
    window.addEventListener('therese:profile-updated', charger);
    return () => {
      active = false;
      window.removeEventListener('therese:profile-updated', charger);
    };
  }, []);

  useEffect(() => {
    listUserCommands()
      .then((commands: UserCommand[]) => {
        setUserSlashCommands(commands.map((command) => ({
          id: `user-${command.name}`,
          name: command.name,
          description: command.description || command.name,
          icon: <Sparkles className="h-4 w-4" />,
          prefix: command.content,
        })));
      })
      .catch(() => setUserSlashCommands([]));
  }, []);

  // J0 (31/07) : l'écouteur `therese:insert-prompt` qui vivait ici a été
  // supprimé — il faisait doublon avec celui déclaré plus bas. Les deux
  // consultaient la garde de streaming, qui NOTIFIE quand elle refuse : un
  // seul geste produisait deux bandeaux « Réponse en cours ». Celui qui reste
  // délègue à `openChat`, qui pose en plus la vue canonique et remet à zéro le
  // composeur — ce que cette version ne faisait pas.

  /** Une page ouverte dans la colonne garde-t-elle le volet affiché à côté ? */
  function voletGardeParLaColonne(): boolean {
    return estCoteACote() && voletAffiche(surfacesRef.current) !== null;
  }
  const openChat = (prompt?: string) => {
    // Q8, l'autre sens : côte à côte, la conversation s'ouvre à côté du volet,
    // qui reste monté (`ouvrirLaConversation`).
    if (blockStreamingNavigation(estCoteACote() ? horsDuVolet : undefined)) return;
    setChatInitialPrompt(prompt?.trim() || null);
    if (useNavigationStore.getState().activeView !== 'chat') {
      useNavigationStore.getState().setView('chat');
    }
    // Entrée 9 : ouvrir le chat fermait l'objet qu'on venait de lire. Poser
    // une question sur un message coûtait de le perdre, puis de le rouvrir.
    // Sous le seuil, en revanche, le canevas recouvre la colonne et l'isole
    // (voile 0.48.1) : l'y laisser poserait `inert` sur la conversation qu'on
    // vient d'ouvrir — un chat à l'écran, et mort. (Règle portée par
    // `ouvrirLaConversation`.)
    const coteACote = estCoteACote();
    setSurfaces((etat) => ouvrirLaConversation(etat, coteACote));
    setSelectedCapability(null);
    setComposerValue('');
  };
  const startConversation = () => {
    // Le tiroir couvrant isole aussi les dialogues de la coque. Le fermer
    // avant toute question, même si la navigation doit rester en attente.
    if (drawerOpen) closeConversationDrawer();
    if (useChatStore.getState().isStreaming) {
      setNouvelleConversationEnAttente(true);
      return;
    }
    setNouvelleConversationEnAttente(false);
    if (blockStreamingNavigation(estCoteACote() ? horsDuVolet : undefined)) return;
    createConversation();
    openChat();
    // P-124 : le rail « Nouvelle conversation » et ⌘N placent le curseur
    // dans le champ de message, comme le choix d'une conversation (B-1370).
    setFocusDuComposeurDemande((n) => n + 1);
  };
  const openEmbeddedView = (view: Exclude<AppView, 'chat'>): boolean => {
    // 0.90 : Mail, Agenda, Clients et Fichiers s'ouvrent dans le volet ; la
    // colonne reste, une réponse en cours n'est donc jamais interrompue.
    const cibleDuVolet = VUE_VERS_VOLET[view];
    if (cibleDuVolet) return ouvrirLeVoletDe(cibleDuVolet[0], cibleDuVolet[1]);
    // Q8, l'autre sens : une page de la colonne garde le volet côte à côte
    // (`ouvrirUnePage`) ; un parcours, lui, se ferme, ses saisies comptent.
    if (blockStreamingNavigation(voletGardeParLaColonne() ? horsDuVolet : undefined)) return false;
    // B-1386 : une navigation vers une autre vue oublie le panneau d'origine.
    panneauDOrigineRef.current = null;
    if (embeddedView === null) {
      declencheurDeVueRef.current = memoriserLeDeclencheur(document.activeElement);
    }
    setChatInitialPrompt(null);
    const coteACote = estCoteACote();
    setSurfaces((etat) => ouvrirUnePage(etat, view, coteACote));
    setSelectedCapability(null);
    setComposerValue('');
    // J0a : `navigationStore` est la source de navigation canonique. La coque
    // pilotait ses vues par un état local que le store ignorait, si bien que
    // les composants communs (accueil, registre d'actions, commandes) posaient
    // une vue que personne n'affichait.
    if (useNavigationStore.getState().activeView !== view) {
      useNavigationStore.getState().setView(view);
    }
    return true;
  };
  async function ouvrirOrigineEcheance(type: OrigineEcheance, id: string) {
    const demande = ++ouvertureOrigineAgenda.current;
    if (type === 'tache') {
      if (openEmbeddedView('tasks')) useTaskStore.setState({ currentTaskId: id, isTaskFormOpen: true });
    } else if (type === 'relance-email') {
      if (blockStreamingNavigation()) return;
      setIdRelanceDepuisAgenda(id);
      const depuisLeVolet = voletAffiche(surfacesRef.current) === 'calendar';
      setSurfaces((etat) => ouvrirUnOutil(etat, 'follow-ups'));
      agendaDOrigineRef.current = depuisLeVolet;
    } else {
      const estAttendue = () => demande === ouvertureOrigineAgenda.current
        && (voletAffiche(surfacesRef.current) === 'calendar' || useNavigationStore.getState().activeView === 'calendar');
      try {
        const fiche = await getContact(id);
        if (estAttendue()) usePanelStoreDirect.getState().openEditContact(fiche);
      } catch {
        if (!estAttendue()) return;
        useStatusStore.getState().addNotification({
          type: 'error',
          title: 'Fiche indisponible',
          message: 'La fiche à l’origine de cette relance n’a pas pu être ouverte.',
        });
      }
    }
  }

  /**
   * B-1386 (persona Nathalie, cycle 13) : un panneau-outil (Relances,
   * Livrables) ouvre une vue, qui le referme. La pile ne connaît que les vues :
   * « Retour » ou Échap menaient ailleurs et le panneau avait disparu. Le
   * panneau est retenu comme origine de la vue qu'il ouvre, et le geste de
   * retour qui ferme cette vue le rouvre.
   */
  const ouvrirVueDepuisPanneau = (outil: RightPanelTool, view: Exclude<AppView, 'chat'>) => {
    if (openEmbeddedView(view)) panneauDOrigineRef.current = { outil, vue: view };
  };
  // J0a : l'autre sens. Toute navigation posée dans le store - accueil
  // (QuickActions, TodayPanels, RecentConversations), registre d'actions,
  // commandes déterministes - doit devenir visible ici. Sans cet abonnement,
  // ces gestes changeaient un état que la coque n'observait pas.
  const viewDemandee = useNavigationStore((state) => state.activeView);
  // La référence part de la vue COURANTE, pas de `null`.
  //
  // `null` servait ici de sentinelle « effet pas encore initialisé ». Depuis
  // que `null` est aussi une valeur métier légitime — « aucune vue, la coque
  // montre son accueil » —, les deux sens sont entrés en collision : la
  // PREMIÈRE navigation depuis l'accueil était prise pour l'initialisation et
  // avalée. L'écran restait sur l'accueil pendant que le store disait autre
  // chose, pour tout geste qui appelle seulement `setView` (actions rapides de
  // l'accueil, « Tout voir » de l'agenda, raccourcis de mise en route).
  //
  // Partir de la valeur courante donne le même « ne rien forcer au montage »
  // sans avoir besoin d'une valeur réservée.
  const derniereVueRef = useRef<AppView | null>(viewDemandee);
  useEffect(() => {
    // Seuls les CHANGEMENTS de vue comptent : au montage, la référence vaut
    // déjà la vue courante, donc rien ne se déclenche.
    if (derniereVueRef.current === viewDemandee) return;
    // 0.90 : une vue du volet demandée par le store (palette, accueil,
    // commandes, raccourci) ouvre le volet ; le store revient aussitôt à
    // l'écran de la colonne, qui n'a pas changé (voir VUE_VERS_VOLET).
    const cibleDuVolet = viewDemandee ? VUE_VERS_VOLET[viewDemandee] : undefined;
    if (cibleDuVolet) {
      // Le store revient à ce que montre la colonne. Venue d'un `setView`, la
      // demande a empilé cet écran : on le dépile. Venue d'un `goBack` (une
      // pile écrite avant la 0.90), rien n'a été empilé.
      const restauree: AppView | null = embeddedView ?? (chatOpen ? 'chat' : null);
      const navigation = useNavigationStore.getState();
      derniereVueRef.current = restauree;
      useNavigationStore.setState({
        activeView: restauree,
        history: restauree !== null && navigation.history.at(-1) === restauree
          ? navigation.history.slice(0, -1)
          : navigation.history,
      });
      ouvrirLeVoletDe(cibleDuVolet[0], cibleDuVolet[1]);
      return;
    }
    // La référence n'avance QUE si la navigation aboutit. Refusée pendant un
    // flux, la demande resterait sinon perdue : `activeView` n'ayant pas
    // changé, aucun rattrapage n'aurait lieu à la fin du flux. D'où `isStreaming`
    // en dépendance : la demande en attente est rejouée dès que le flux finit.
    if (isStreaming) return;
    // B-994 : une vue posée dans le store (registre, accueil, commandes)
    // pendant qu'un formulaire modifié la retient : la question est posée et
    // le store revient à la vue affichée, sinon il garderait une vue
    // fantôme (« Retour » rouvrait ensuite la mauvaise vue).
    if (embeddedView !== null && viewDemandee !== embeddedView
      && sortieRetenueParUneSaisie(voletGardeParLaColonne() ? horsDuVolet : undefined)) {
      const navigation = useNavigationStore.getState();
      if (navigation.history.at(-1) === embeddedView) navigation.goBack();
      else useNavigationStore.setState({ activeView: embeddedView });
      return;
    }
    derniereVueRef.current = viewDemandee;
    // B-816 : la navigation venue du store (actions rapides, registre) ouvre
    // aussi une vue embarquée ; le déclencheur est l'élément encore focalisé.
    if (viewDemandee !== null && embeddedView === null) {
      declencheurDeVueRef.current = memoriserLeDeclencheur(document.activeElement);
    }
    if (viewDemandee === null) {
      // Retour à l'accueil : le store ne désigne plus aucune vue, l'écran
      // doit suivre. Sans cette branche, fermer par le store laissait la
      // dernière vue affichée - l'écran et la pile divergeaient à nouveau.
      // 28/08 : le chat aussi. « Revenir à l'accueil » depuis une
      // conversation ne ramenait rien, puisque le chat n'est pas une vue
      // embarquée — il occupe la colonne par un autre chemin.
      setSurfaces(retourParLeStore);
      return;
    }
    if (viewDemandee === 'chat') {
      if (!chatOpen) openChat();
      return;
    }
    if (embeddedView === viewDemandee) return;
    openEmbeddedView(viewDemandee);
    // openEmbeddedView et openChat sont recréés à chaque rendu : les inclure
    // relancerait l'effet en boucle.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewDemandee, isStreaming]);

  // B-1419 : la démonstration masque aussi l'Accueil et la palette, sans
  // attendre qu'un panneau ait rempli la table de remplacement.
  const contactsPourLeMasque = useContactsStoreDirect((etat) => etat.contacts);
  const contactsPourLeMasqueLus = useContactsStoreDirect((etat) => etat.loaded);
  useRemplirLeMasqueDeDemo(
    useContactsStoreDirect.getState().fetchContacts,
    contactsPourLeMasque,
    contactsPourLeMasqueLus,
    listerLesProjetsDeLaPalette,
  );

  // P-142 : après un rechargement, l'écran quitté se rouvre (sauf lien
  // profond). Lu au premier rendu, avant que l'accueil ne l'efface.
  const vueQuitteeRef = useRef<AppView | null | undefined>(undefined);
  if (vueQuitteeRef.current === undefined) {
    vueQuitteeRef.current = lienProfondPresent(window.location.search) ? null : lireLaVueQuittee();
  }
  useEffect(() => {
    const vue = vueQuitteeRef.current;
    vueQuitteeRef.current = null;
    if (vue) useNavigationStore.getState().setView(vue);
  }, []);
  useEffect(() => {
    memoriserLaVue(embeddedView ?? vueRestaurableDuVoletRef.current);
  }, [embeddedView, vueDuVolet, ongletClients]);

  // B-1370 : la demande posée par une carte reçoit le focus, curseur en fin,
  // après la fermeture du tiroir et de la palette (qui rendent le focus à
  // leur déclencheur en se fermant).
  useEffect(() => {
    if (relectureDemandee <= relectureServieRef.current || capabilityCenterOpen || commandOpen) return;
    relectureServieRef.current = relectureDemandee;
    const champ = composerRef.current;
    if (!champ) return;
    champ.focus();
    champ.setSelectionRange(champ.value.length, champ.value.length);
  }, [relectureDemandee, capabilityCenterOpen, commandOpen]);

  // B-1386 : le panneau d'origine se rouvre une fois l'écran aligné sur la
  // pile (l'effet ci-dessus referme les panneaux en ouvrant la vue précédente).
  useEffect(() => {
    const outil = panneauARouvrirRef.current;
    if (!outil || embeddedView !== viewDemandee) return;
    panneauARouvrirRef.current = null;
    setSurfaces((etat) => ouvrirUnOutil(etat, outil));
  }, [embeddedView, viewDemandee]);

  // J0b : reprises de l'ancienne coque, qui les portait seule.
  //
  // 1. Le pont de recette `window.__therese` (appel bas niveau des actions et
  //    lecture des stores) : c'est l'outil de diagnostic des testeurs.
  // 2. L'insertion d'un prompt venu d'ailleurs (⌘K « Produire un document »,
  //    bibliothèque de prompts).
  // 3. Les liens profonds `?view=` / `?settings_tab=` et le prompt transmis.
  useEffect(() => {
    const surDemande = (e: Event) => {
      const evenement = (e as CustomEvent<{ evenement?: CalendarEvent }>).detail?.evenement;
      if (evenement) ouvrirLaSeanceRef.current(evenement);
    };
    window.addEventListener('therese:preparer-seance', surDemande);
    return () => window.removeEventListener('therese:preparer-seance', surDemande);
  }, []);

  // P-148, lot 5 : le projet est relu (le résultat de la palette n'en porte
  // que le nom) ; supprimé entre-temps, il se dit, jamais une fenêtre vide.
  async function ouvrirLeProjetTrouve(id: string) {
    try {
      const projet = await lireLeProjetDeLaPalette(id);
      usePanelStoreDirect.getState().openEditProject(projet);
    } catch (erreur) {
      const disparu = erreur instanceof ApiError && erreur.status === 404;
      useStatusStore.getState().addNotification(disparu
        ? { type: 'warning', title: 'Ce projet n’existe plus', message: 'Il a été supprimé depuis. La liste des projets est à jour dans Projets.' }
        : { type: 'error', title: 'Projet illisible', message: 'Le projet n’a pas pu être lu. Réessaie dans un instant.' });
    }
  }

  // P-016 : un résultat de données de la palette ouvre son objet.
  function ouvrirUneDonnee(resultat: ResultatDeDonnee) {
    // P-148 : un projet trouvé ouvre sa fenêtre, par-dessus l'écran courant.
    // Ce n'est pas une navigation : ni une réponse en cours ni une saisie
    // modifiée n'ont à la retenir (la fenêtre, elle, le fera pour ses liens).
    if (resultat.kind === 'projet') {
      void ouvrirLeProjetTrouve(resultat.id);
      return;
    }
    if (blockStreamingNavigation()) return;
    if (resultat.kind === 'contact') {
      chooseScenario('memory');
      demanderLaFiche(resultat.id);
    } else {
      useChatStore.getState().loadConversation(resultat.id);
      openChat();
    }
  }

  // P-140 : une ligne de « Travaux » (panneau de l'en-tête) ouvre son objet.
  // P-148 : la fenêtre d'un projet aussi ; le refus rend son motif.
  const ouvrirLeTravailRef = useRef<(cible: DestinationDuTravail) => RefusDOuverture | null>(() => null);
  ouvrirLeTravailRef.current = (cible) => {
    const refus = motifDuBlocage();
    if (refus) return refus;
    ouvrirLeTravail(cible, {
      ouvrirVue: (vue) => openEmbeddedView(vue),
      ouvrirDocument: (id) => useDocumentStore.getState().demanderLOuverture(id),
      ouvrirConversation: (id) => {
        useChatStore.getState().loadConversation(id);
        openChat();
        // P-148 (constat 13) : la fenêtre ou le panneau qui demandait
        // disparaît ; le focus rejoint le champ du message, pas la page.
        setFocusDuComposeurDemande((n) => n + 1);
      },
      ouvrirContact: (id) => {
        // Comme « Cette semaine » : la fiche dans le panneau de contexte, dont
        // le titre prend le focus à l'ouverture.
        chooseScenario('memory');
        demanderLaFiche(id);
      },
      ouvrirLesTachesDuProjet: (projetId) => {
        if (!openEmbeddedView('tasks')) return;
        // Constat 12 : statut et priorité sont persistés et s'appliquent au
        // chargement ; les garder montrerait moins de tâches qu'annoncé.
        // Revue P-148, constat 8 : l'étiquette aussi, et la vue dit ce qui a
        // été retiré.
        useTaskStore.getState().ouvrirSurLeProjet(projetId);
      },
      ouvrirScenario: (scenario) => {
        // Q6 (05/12) : un seul écran Décision, dans son volet.
        if (scenario === 'board') {
          setSelectedBoardTarget('current');
          ouvrirLeVoletDe('board');
          return;
        }
        setScenario(scenario);
        setSelectedAtelierTarget('current');
        setSurfaces(ouvrirLeParcours);
      },
      ouvrirAction: (id) => void useActionsStoreDirect.getState().ouvrirLaTache(id),
    });
    return null;
  };
  useEffect(() => {
    const surDemande = (event: Event) => {
      const cible = (event as CustomEvent<DestinationDuTravail>).detail;
      if (!cible) return;
      // P-148 : la demande annulable apprend qu'elle a été refusée, et pourquoi.
      const refus = ouvrirLeTravailRef.current(cible);
      if (refus) refuserLOuverture(event, refus);
    };
    window.addEventListener(EVENEMENT_OUVRIR_TRAVAIL, surDemande);
    return () => window.removeEventListener(EVENEMENT_OUVRIR_TRAVAIL, surDemande);
  }, []);

  useEffect(() => {
    const surPromptInsere = (evenement: Event) => {
      const texte = (evenement as CustomEvent<string>).detail;
      // Garde reprise de l'écouteur fusionné : un prompt vide ne doit pas
      // ouvrir le chat (`openChat` accepte `null` et l'ouvrirait quand même).
      if (typeof texte !== 'string' || !texte.trim()) return;
      openChat(texte);
    };
    window.addEventListener('therese:insert-prompt', surPromptInsere as EventListener);
    (window as unknown as { __therese?: unknown }).__therese = {
      runAction,
      getActions,
      stores: {
        navigation: useNavigationStore,
        panel: usePanelStore,
        chat: useChatStore,
        atelier: useAtelierStore,
        actions: useActionsStoreDirect,
        contacts: useContactsStoreDirect,
      },
    };
    return () => window.removeEventListener('therese:insert-prompt', surPromptInsere as EventListener);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const navigationInitialeAppliquee = useRef(false);
  useEffect(() => {
    // StrictMode rejoue le montage. Au second passage, l’URL ne porte
    // plus le lien consommé et l’ouverture par défaut écraserait sa vue.
    if (navigationInitialeAppliquee.current) return;
    navigationInitialeAppliquee.current = true;
    // F3 : la préférence « ignorer l'accueil » n'avait plus aucun effet depuis
    // le retrait du classic. On l'honore ici sans appeler `initializeView`, qui
    // poserait la vue 'home' et écraserait l'accueil conversationnel natif de
    // la coque (ce dernier REMPLACE l'ancien tableau de bord).
    const ignorerAccueil = usePersonalisationStore.getState().skipDashboard ?? false;
    const recherche = window.location.search;
    const vueDemandee = resolveDeepLinkView(recherche);
    const ongletReglages = resolveSettingsTab(recherche);
    const promptTransmis = consumeHandoffPrompt(recherche);
    if (promptTransmis) {
      openChat(promptTransmis);
    } else if (vueDemandee === 'chat') {
      openChat();
    } else if (vueDemandee) {
      openEmbeddedView(vueDemandee);
    }
    // F5 : ces deux paramètres étaient lus mais jamais appliqués - un lien
    // profond vers le Board ou les Actions n'ouvrait rien.
    const panneau = resolveDeepLinkPanel(recherche);
    if (panneau === 'board') toggleBoardPanel();
    else if (panneau === 'atelier') openAtelierPanel();
    const actionDemandee = resolveDeepLinkAction(recherche);
    if (actionDemandee) runAction(actionDemandee);
    if (ongletReglages) openSettings(ongletReglages);
    if (ignorerAccueil && !promptTransmis && !vueDemandee && !panneau && !actionDemandee) {
      openChat();
    }
    // Finding 9 : sans ce nettoyage, les paramètres restent dans l'URL et sont
    // rejoués à chaque rechargement — un lien vers les Réglages devenait
    // collant.
    nettoyerLiensProfondsConsommes();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const collapseEmbeddedView = useCallback(() => {
    if (!embeddedView) return;
    // B-978 : le « Retour » d'en-tête démontait un formulaire modifié sans question.
    // Q8, l'autre sens : `fermerLaPage` garde la droite, ses saisies ne perdent rien.
    if (sortieRetenueParUneSaisie(horsDuVolet)) return;
    const origine = panneauDOrigineRef.current;
    panneauDOrigineRef.current = null;
    if (origine?.vue === embeddedView) panneauARouvrirRef.current = origine.outil;
    const fermerLaRelance = embeddedView === 'calendar';
    if (fermerLaRelance) setIdRelanceDepuisAgenda(null);
    setSurfaces((etat) => fermerLaPage(fermerLaRelance ? fermerLOutil(etat, 'follow-ups') : etat));
    // Remédiation NO-GO J0 : sans retour dans le store, `activeView` restait
    // sur la vue fermée. Rejouer la même action devenait un no-op
    // (`setView` ignore une valeur identique) et la vue ne se rouvrait plus.
    if (useNavigationStore.getState().activeView === embeddedView) {
      useNavigationStore.getState().goBack();
    }
  }, [embeddedView]);
  const fermerLeChat = useCallback(() => {
    setSurfaces(fermerLaConversation);
    setChatInitialPrompt(null);
    // Finding 7 : fermer le chat ne touchait que l'état local. Le store restait
    // sur `chat`, si bien qu'un `setView('chat')` ultérieur — celui qu'émet
    // `actionsStore` à la fin d'une Action — devenait un no-op. Le résultat
    // était ajouté à la conversation sans jamais la rouvrir : du travail qui
    // paraît perdu. Même patron que `collapseEmbeddedView`.
    if (useNavigationStore.getState().activeView === 'chat') {
      useNavigationStore.getState().goBack();
    }
  }, []);
  const collapseToolPanel = useCallback((tool: RightPanelTool) => {
    if (tool === 'follow-ups') setIdRelanceDepuisAgenda(null);
    const versLAgenda = tool === 'follow-ups' && agendaDOrigineRef.current;
    agendaDOrigineRef.current = false;
    setSurfaces((etat) => (versLAgenda && outilOuvert(etat, tool) ? ouvrirLeVolet(fermerLOutil(etat, tool), 'calendar') : fermerLOutil(etat, tool)));
  }, []);
  const collapseScenarioPanel = useCallback(() => {
    if (scenario === 'today') return;
    // Fermer la Rédaction (X, Échap, second appui sur Mail) la referme pour de
    // bon, comme avant ; seul le passage à la Boîte ou à une autre vue la garde.
    // Q1 des personas (05/12) : avec un brouillon, le formulaire d'envoi pose
    // d'abord « Abandonner ce brouillon ? » ; vide, la composition se jette.
    if (scenario === 'email' && redactionLibre) {
      if (abandonRetenuParLaRedaction()) return;
      useEmailStore.getState().clearDraft();
    }
    setRedactionGardee(false);
    setSurfaces(fermerLeParcours);
  }, [scenario, redactionLibre]);
  const displayName = profile?.nickname?.trim() || profile?.display_name?.trim().split(/\s+/)[0] || null;
  const workspaceName = profile?.company?.trim() || 'Espace de travail';

  /**
   * 0.90, lot 3 : ouvrir une vue dans le volet. Elle remplace ce qui occupait
   * la droite (parcours, outil, autre vue) ; la colonne ne bouge pas, si bien
   * qu'aucune réponse en cours n'est interrompue. Les panneaux Actions et
   * Atelier, qui s'ancrent aussi à droite, se ferment : jamais par-dessus.
   */
  function ouvrirLeVoletDe(vue: VueDuVolet, onglet?: OngletClients, declencheur?: Element | null): boolean {
    const affichee = voletAffiche(surfacesRef.current);
    // B-978 : remplacer une vue où une saisie est en cours pose la question.
    // Q8 de Ludo (05/12) : seules les saisies du volet posent la question ;
    // la colonne reste montée et ne perd rien.
    if (affichee && affichee !== 'board' && (affichee !== vue || vue === 'crm') && sortieRetenueParUneSaisie(estDansLeVolet)) return false;
    if (affichee === null) {
      const element = declencheur ?? document.activeElement;
      declencheurDuVoletRef.current = element instanceof HTMLElement && element !== document.body ? element : null;
    }
    agendaDOrigineRef.current = false;
    if (onglet) choisirLOngletClients(onglet);
    if (vue === 'board') setDecisionMontee(true);
    setSurfaces((etat) => ouvrirLeVolet(etat, vue));
    if (useActionsStoreDirect.getState().isPanelOpen) useActionsStoreDirect.getState().closePanel();
    if (useAtelierStoreDirect.getState().isOpen) useAtelierStoreDirect.getState().closePanel();
    return true;
  }
  /** Q7 : de la Rédaction à la Boîte ; la Rédaction reste montée, masquée. */
  function passerALaBoite() {
    setRedactionGardee(true);
    if (!ouvrirLeVoletDe('email', undefined, null)) return;
    declencheurDuVoletRef.current = null;
    setTimeout(() => document.getElementById('volet-onglet-boite')?.focus(), 0);
  }
  /** Q7 : de la Boîte à la Rédaction, celle qui était en cours ou une nouvelle. */
  function passerALaRedaction() {
    if (sortieRetenueParUneSaisie(estDansLeVolet)) return;
    if (!(scenario === 'email' && redactionGardee)) {
      setScenario('email');
      setRedactionLibre(true);
    }
    setSurfaces(ouvrirLeParcours);
    setTimeout(() => document.getElementById('redaction-onglet-redaction')?.focus(), 0);
  }
  /**
   * Q1 : « Nouveau message », Répondre, Transférer, une relance, « Reprendre
   * la rédaction » : la Boîte demande la Rédaction, où la composition vit.
   * Une réponse préparée dans la conversation (parcours avec message) cède la
   * place : la Rédaction est l'unique endroit pour écrire.
   */
  function ouvrirLaRedactionDemandee() {
    if (!(scenario === 'email' && redactionLibre)) {
      setScenario('email');
      setRedactionLibre(true);
    }
    setSurfaces(ouvrirLeParcours);
    setTimeout(() => document.getElementById('redaction-onglet-redaction')?.focus(), 0);
  }
  /** Q1 : la composition finie (envoyée ou abandonnée), la Boîte revient. */
  function quitterLaRedactionFinie() {
    setRedactionGardee(false);
    if (!parcoursOuvert) return;
    if (!ouvrirLeVoletDe('email', undefined, null)) return;
    declencheurDuVoletRef.current = null;
    setTimeout(() => document.getElementById('volet-onglet-boite')?.focus(), 0);
  }
  ouvrirLaRedactionRef.current = ouvrirLaRedactionDemandee;
  quitterLaRedactionFinieRef.current = () => {
    if (scenario === 'email' && redactionLibre && (parcoursOuvert || redactionGardee)) quitterLaRedactionFinie();
  };
  /** Le focus revient à ce qui avait ouvert le volet (B-816), sinon au champ. */
  function rendreLeFocusApresLeVolet() {
    const declencheur = declencheurDuVoletRef.current;
    declencheurDuVoletRef.current = null;
    setTimeout(() => {
      if (declencheur?.isConnected) declencheur.focus();
      else if (!document.activeElement || document.activeElement === document.body) composerRef.current?.focus();
    }, 0);
  }
  function fermerLeVoletDeVue() {
    const affichee = voletAffiche(surfacesRef.current);
    if (!affichee) return;
    if (affichee !== 'board' && sortieRetenueParUneSaisie(estDansLeVolet)) return;
    // B-1386 : une vue ouverte depuis un panneau-outil (Relances → Mail) le
    // rouvre en se fermant.
    const origine = panneauDOrigineRef.current;
    const outilARouvrir = origine && VUE_VERS_VOLET[origine.vue]?.[0] === affichee ? origine.outil : null;
    if (outilARouvrir) panneauDOrigineRef.current = null;
    setSurfaces((etat) => (outilARouvrir ? ouvrirUnOutil(fermerLeVolet(etat), outilARouvrir) : fermerLeVolet(etat)));
    if (!outilARouvrir) rendreLeFocusApresLeVolet();
  }
  /** Les cinq boutons et Ctrl+1 à Ctrl+5 : un second appui referme la vue. */
  function basculerLeVolet(vue: VueDuVolet, onglet?: OngletClients, declencheur?: Element | null) {
    const affichee = voletAffiche(surfacesRef.current);
    if (affichee === vue && (!onglet || onglet === ongletClients)) fermerLeVoletDeVue();
    // Un parcours occupe le volet de sa vue (Écrire dans Mail) : le bouton est
    // allumé, un appui ferme le parcours comme son bouton Fermer.
    else if (!affichee && voletDuParcours === vue && !onglet) collapseScenarioPanel();
    else ouvrirLeVoletDe(vue, onglet, declencheur);
  }
  const basculerLeVoletRef = useRef(basculerLeVolet);
  const fermerLeVoletRef = useRef(fermerLeVoletDeVue);
  useLayoutEffect(() => {
    basculerLeVoletRef.current = basculerLeVolet;
    fermerLeVoletRef.current = fermerLeVoletDeVue;
  });
  // Ctrl+1 à Ctrl+5 (⌘ sur Mac) : les cinq boutons, dans leur ordre.
  useEffect(() => {
    const surTouche = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey) return;
      const rang = ['1', '2', '3', '4', '5'].indexOf(event.key);
      if (rang < 0 || uneModaleDeLaCoqueEstDemandee()) return;
      if (!vueDuVoletVisible(VUES_DU_VOLET[rang], usePersonalisationStore.getState().modulesMasques)) return;
      event.preventDefault();
      basculerLeVoletRef.current(VUES_DU_VOLET[rang]);
    };
    window.addEventListener('keydown', surTouche);
    return () => window.removeEventListener('keydown', surTouche);
  }, []);
  // Q5 des personas (05/12) : le nom d'un expéditeur ouvre sa fiche en lecture
  // dans Clients, onglet Activités ; la garde des saisies du Mail s'applique.
  const ficheClientDemandee = useDemandeDeFicheClient((etat) => etat.contactId);
  useEffect(() => {
    if (!ficheClientDemandee) return;
    useDemandeDeFicheClient.setState({ contactId: null });
    if (!ouvrirLeVoletDe('crm', 'activites')) return;
    useContactsStore.getState().setSelectedContact(ficheClientDemandee);
    // `ouvrirLeVoletDe` change à chaque rendu ; seule la demande compte.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ficheClientDemandee]);
  // « Ouvrir Décision » par le store (action board.open, lien profond, bouton
  // du parcours Décider) : la modale n'existe plus, le volet prend le relais.
  const decisionDemandee = usePanelStore((state) => state.showBoardPanel);
  useEffect(() => {
    if (!decisionDemandee) return;
    usePanelStoreDirect.getState().closeBoardPanel();
    ouvrirLeVoletDe('board');
    // `ouvrirLeVoletDe` change à chaque rendu ; seule la demande compte.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [decisionDemandee]);
  // Q6 (05/12) : un seul écran Décision. Si un chemin oublié ouvrait encore
  // le parcours Décider à part, il devient l'écran Décision du volet.
  useEffect(() => {
    if (!parcoursOuvert || scenario !== 'board') return;
    setSurfaces(fermerLeParcours);
    ouvrirLeVoletDe('board');
    // `ouvrirLeVoletDe` change à chaque rendu ; seul le couple compte.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parcoursOuvert, scenario]);
  // Actions et Atelier s'ouvrent à droite eux aussi : jamais par-dessus le volet.
  const atelierOuvert = useAtelierStore((state) => state.isOpen);
  const actionsOuvert = useActionsStoreDirect((state) => state.isPanelOpen);
  useEffect(() => {
    if (actionsOuvert || atelierOuvert) setSurfaces(fermerLeVolet);
  }, [actionsOuvert, atelierOuvert]);
  // P-142 : une vue du volet se rouvre aussi après un rechargement (la page de
  // la colonne passe d'abord).
  const vueRestaurableDuVolet: AppView | null = vueDuVolet === null || vueDuVolet === 'board'
    ? null
    : vueDuVolet === 'crm' ? (ongletClients === 'contacts' ? 'memory' : 'crm') : vueDuVolet;

  useLayoutEffect(() => {
    vueRestaurableDuVoletRef.current = vueRestaurableDuVolet;
  }, [vueRestaurableDuVolet]);

  useKeyboardShortcuts({
    onCommandPalette: () => {
      setCapabilityCenterOpen(false);
      setTrustCenterOpen(false);
      setCommandOpen(true);
    },
    onNewConversation: startConversation,
    onShowShortcuts: openShortcuts,
    // B-1842 : fermer par le même chemin que Retour et Échap. `setEmbeddedView(null)`
    // seul démontait une saisie en cours et laissait `activeView` sur memory.
    // 0.90 : Contacts vit dans le volet Clients ; Ctrl+M le bascule toujours.
    onToggleMemoryPanel: () => basculerLeVolet('crm', 'contacts'),
    onToggleConversationSidebar: toggleConversationDrawer,
    onToggleBoardPanel: () => basculerLeVolet('board'),
    onToggleEmailPanel: () => openEmbeddedView('email'),
    onToggleCalendarPanel: () => openEmbeddedView('calendar'),
    onToggleTasksPanel: () => openEmbeddedView('tasks'),
    onToggleInvoicesPanel: () => openEmbeddedView('invoices'),
    onToggleCRMPanel: () => openEmbeddedView('crm'),
    // Entrée 6 : le gestionnaire avait sa branche, la coque ne la remplissait
    // jamais. La fiche des raccourcis annonçait un groupe Fichiers vide.
    onOpenFile: () => openEmbeddedView('files'),
    onOpenSettings: () => openSettings('profile'),
    // B-1471 : l'action `memory.search` ouvre les Contacts ET y pose la
    // demande de focus de la recherche ; ouvrir la vue seule laissait le
    // curseur sur son titre, alors que le raccourci promet la recherche.
    onSearch: () => runUnifiedActionRef.current('memory.search'),
    onToggleDemoMode: toggleDemoMode,
    onToggleAtelierPanel: toggleAtelierPanel,
    // B-641 (Nadia, c4) : « Katia - nouvelle tâche » ouvre le Chat de l'Atelier, focus dans le composeur.
    onOpenKatiaNewTask: () => openAtelierPanel({ focusComposer: true }),
    // Q3 des personas (05/12) : ⌘⇧S pour la barre, ⌘⇧↵ pour Agrandir.
    onToggleBarreLaterale: () => basculerLaBarre(),
    onBasculerAgrandi: () => {
      // Comme le bouton : seulement pour un volet ou un parcours dans son
      // cadre, et pas en pleine page (sous 1 280 px), où Agrandir n'existe pas.
      if (panneauCouvrant || (!voletAffiche(surfacesRef.current) && !voletDuParcours)) return;
      setSurfaces(basculerAgrandi);
    },
  });

  // Hotfix 0.48.1 : un panneau latéral est ouvert ET recouvre la zone ?
  const panneauCouvrant = usePanneauCouvrant();
  // Correction des personas (audit 0.90, p. 3) : sous 1 280 px, quand la
  // droite recouvre la colonne, la barre se replie d'elle-même pour lui
  // laisser la place. Ce repli ne touche pas à la préférence ; l'utilisateur
  // peut la déplier quand même, jusqu'à ce que la droite se ferme.
  const droiteCouvrante = panneauCouvrant && canvasOpen;
  // Lot 6 : sous 768 px, la barre se replie aussi d'elle-même (le rail de la
  // 0.89 faisait 56 px, la barre dépliée 240 : elle écrasait la colonne).
  const fenetreEtroite = useFenetreEtroite();
  const repliSansPreference = droiteCouvrante || fenetreEtroite;
  const [barreDeplieeMalgreTout, setBarreDeplieeMalgreTout] = useState(false);
  useEffect(() => {
    if (!repliSansPreference) setBarreDeplieeMalgreTout(false);
  }, [repliSansPreference]);
  const barreRepliseSeule = repliSansPreference && !barreDeplieeMalgreTout;
  /** Le bouton de la barre et ⌘⇧S (Q3 des personas) : un seul geste. */
  function basculerLaBarre() {
    if (barreRepliseSeule && !barreRepliee) setBarreDeplieeMalgreTout(true);
    else if (repliSansPreference && barreDeplieeMalgreTout && !barreRepliee) setBarreDeplieeMalgreTout(false);
    else usePersonalisationStore.getState().setBarreRepliee(!barreRepliee);
  }
  const panneauActionsOuvert = useActionsStoreDirect((state) => state.isPanelOpen);
  // B-277 : cette liste ÉNUMÈRE les panneaux par nom, et le tiroir des
  // conversations n'y figurait pas. Il isolait pourtant `main` sous le seuil
  // (B-204, `usePanneauCouvrant`) : le fond ne répondait plus, à pleine
  // luminosité, sans rien pour le dire. Isolement et voile vont ensemble.
  // 0.90 : un parcours dans le volet n'en fait plus partie ; en pleine page,
  // la colonne est masquée, il n'y a rien à voiler.
  const panneauLateralOuvert =
    drawerOpen || calculatorOpen || deliverablesOpen || imagesOpen || followUpsOpen || voiceOpen
    || (parcoursOuvert && scenario !== 'today' && !voletDuParcours);
  const voletPlein = (vueDuVolet !== null || voletDuParcours !== null) && (surfaces.agrandi || panneauCouvrant);

  // Relecture Grok, objection 2 : `openChat` lit la largeur UNE FOIS, alors que
  // l'isolation, elle, la suit (`usePanneauCouvrant` écoute `matchMedia`, le
  // piège de focus se réarme). Ouvrir large puis rétrécir posait donc `inert`
  // sur la conversation restée à côté — l'échec que l'entrée 9 refuse, avec un
  // geste de retard. Sous le seuil, le canevas cède la place, exactement comme
  // s'il avait été ouvert à cette largeur.
  useEffect(() => {
    if (chatOpen && parcoursOuvert && panneauCouvrant) setSurfaces(fermerLeParcours);
  }, [chatOpen, parcoursOuvert, panneauCouvrant]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (event.defaultPrevented) return;
        // Remédiation NO-GO J0 : la cascade locale ignorait les modales gérées
        // par la pile unifiée (Réglages, contact, projet, bibliothèque, Actions,
        // Atelier). Échap fermait alors le chat DERRIÈRE la modale, ou ne
        // faisait rien. Ces overlays passent en premier.
        // B-645 (Nadia, c4) : panneau Actions ouvert PUIS tiroir des
        // conversations (⌘B), le premier Échap fermait le panneau et laissait
        // le tiroir avec son focus. La surface qui tient le focus se ferme
        // d'abord.
        if (drawerOpen && leTiroirALeFocus() && !uneModaleDeLaCoqueEstDemandee()) {
          // B-992 : un menu, un renommage ou une confirmation du tiroir se
          // ferme d'abord ; le tiroir au prochain Échap.
          if (leTiroirAUnOverlayOuvert() && runTopEscapeHandler()) return;
          closeConversationDrawer();
          return;
        }
        if (consommeEchapUnifie()) return;
        if (commandOpen) closeCommandPalette();
        else if (capabilityCenterOpen) closeCapabilityCenter();
        else if (trustCenterOpen) closeTrustCenter();
        else if (drawerOpen) closeConversationDrawer();
        // 0.90 : le volet, dernière couche ouverte à droite (et pleine page
        // sous 1 280 px), se ferme avant la conversation.
        else if (vueDuVolet) fermerLeVoletRef.current();
        else if (chatOpen) {
          if (blockStreamingNavigation()) return;
          fermerLeChat();
        } else if (embeddedView === 'calendar' && followUpsOpen) collapseToolPanel('follow-ups');
        else if (embeddedView) collapseEmbeddedView();
        else if (calculatorOpen) collapseToolPanel('calculator');
        else if (deliverablesOpen) collapseToolPanel('deliverables');
        else if (imagesOpen) collapseToolPanel('images');
        else if (followUpsOpen) collapseToolPanel('follow-ups');
        else if (voiceOpen) collapseToolPanel('voice');
        else if (canvasOpen) collapseScenarioPanel();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [blockStreamingNavigation, calculatorOpen, canvasOpen, capabilityCenterOpen, chatOpen, closeCapabilityCenter, closeCommandPalette, closeConversationDrawer, closeTrustCenter, collapseEmbeddedView, collapseScenarioPanel, collapseToolPanel, commandOpen, deliverablesOpen, drawerOpen, embeddedView, fermerLeChat, followUpsOpen, imagesOpen, trustCenterOpen, voiceOpen, vueDuVolet]);

  /**
   * Ramener l'écran à l'accueil : l'établi sur le brief, aucun panneau, aucune
   * conversation. Distincte du retour PAR LE STORE (`viewDemandee === null`),
   * qui ferme les surfaces sans toucher au parcours : revenir d'une vue vers
   * l'établi ne doit pas effacer le parcours qu'on y avait choisi.
   */
  function rangerPourLAccueil() {
    setSurfaces(rangerLesSurfacesPourLAccueil);
    setSelectedCapability(null);
    setRedactionLibre(false);
    setScenario('today');
    setComposerValue('');
    void refreshToday();
  }

  function chooseScenario(next: Scenario) {
    if (blockStreamingNavigation()) return;
    setScenario(next);
    fermerLeChat();
    // B-1843 : depuis une vue, fermer l'écran sans vider le store laissait
    // `activeView` sur l'ancienne vue. Un `setView` identique ne la rouvrait
    // plus. Le parcours vit sur l'accueil (pas un retour d'historique) : on
    // aligne la référence AVANT, sinon l'effet qui suit un `null` referme
    // le canevas qu'on vient d'ouvrir.
    if (embeddedView) {
      panneauDOrigineRef.current = null;
      derniereVueRef.current = null;
      const navigation = useNavigationStore.getState();
      if (navigation.activeView === embeddedView) navigation.retourAccueil();
    }
    const parcoursAOuvrir = next !== 'today' && next !== 'invoice' && next !== 'board';
    setSurfaces((etat) => {
      const sansPage = fermerLaPage(etat);
      return parcoursAOuvrir ? ouvrirLeParcours(sansPage) : fermerLaDroite(sansPage);
    });
    if (next === 'atelier') {
      setSelectedAtelierTarget(atelierRun.status === 'idle' ? 'new-mission' : 'current');
    }
    if (next === 'meeting') setSelectedMeetingTarget(null);
    // Entrée 10 : le verbe le plus simple de l'établi demandait trois clics.
    // Il ouvre maintenant une rédaction, comme « Facturer » ouvre un devis.
    setRedactionLibre(next === 'email');
    setComposerValue('');
    setSelectedCapability(null);
    if (next === 'today') void refreshToday();
    if (typeof conversationScrollRef.current?.scrollTo === 'function') {
      conversationScrollRef.current.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }

  function fermerCompetences(puis?: () => void) {
    setCompetencesOuvertes(false);
    const entree = entreeDesCompetences.current;
    requestAnimationFrame(() => {
      entree?.focus();
      puis?.();
    });
  }

  function chooseCapability(capability: CapabilityItem, declencheur?: HTMLButtonElement | null) {
    if (blockStreamingNavigation()) return;
    setCapabilityCenterOpen(false);
    setCommandOpen(false);
    if (capability.destination?.kind === 'competences') {
      // 0.90 : ouvertes depuis la barre, elles rendent le focus à son entrée.
      entreeDesCompetences.current = declencheur ?? (capabilityCenterOpen
        ? boutonPlusDOutilsRef.current
        : boutonRechercherRef.current);
      setCompetencesOuvertes(true);
      return;
    }
    if (capability.destination?.kind === 'connexion') {
      ouvrirDestination(capability.destination);
      return;
    }
    setSelectedCapability(capability);
    fermerLeChat();
    // B-1386 : une carte qui ne mène pas à une vue (panneau, demande à relire,
    // parcours) remplace la vue par l'accueil ; la pile le suit, sinon
    // « Retour » ramenait ensuite à un écran déjà quitté. Une carte qui mène
    // à une vue, elle, empile l'écran d'où l'on vient (Pipeline → Tâches →
    // « Retour » ramène au Pipeline).
    const menerAUneVue = capability.destination?.kind === 'view' && capability.destination.view !== 'chat';
    if (embeddedView !== null && !menerAUneVue) {
      panneauDOrigineRef.current = null;
      derniereVueRef.current = null;
      useNavigationStore.getState().retourAccueil();
    }
    setSurfaces((etat) => fermerLesOutils(fermerLaPage(etat)));
    if (capability.scenario) {
      chooseScenario(capability.scenario);
      return;
    }
    // 0.90 : le parcours se ferme (0.89) ; le volet, lui, reste à côté d'une
    // page, comme partout ailleurs.
    setSurfaces(fermerLeParcours);
    // La destination est DÉCLARÉE dans la carte : l'ouvrir au clic, plutôt
    // que d'attendre une validation du composeur que rien n'annonce. Le
    // premier geste suffit là où il en fallait deux.
    //
    // Frontière : seules les destinations de NAVIGATION s'ouvrent ainsi. Une
    // carte de type `prompt` propose un texte à relire et à corriger avant
    // envoi — cette étape est une fonctionnalité, pas un frottement, et la
    // supprimer enverrait un message que personne n'a validé.
    if (capability.destination && capability.destination.kind !== 'prompt') {
      ouvrirDestination(capability.destination);
      setSelectedCapability(null);
      setComposerValue('');
      return;
    }
    setComposerValue(capability.prompt);
    // B-1370 : le texte attend d'être relu ; le focus l'y rejoint une fois le
    // tiroir fermé (il rend sinon le focus à « Plus d'outils »).
    setRelectureDemandee((n) => n + 1);
  }

  // P-117 (Claire, cycle 13) : « Compte rendu de la séance » ou « Préparer la
  // séance », depuis l'Agenda, ouvre le parcours sur CETTE séance. La vue
  // Agenda se ferme, la pile suit l'écran (B-1386), et l'événement est passé
  // au parcours : une séance passée n'est pas dans la liste qu'il charge.
  const ouvrirLaSeanceRef = useRef<(evenement: CalendarEvent) => void>(() => {});
  ouvrirLaSeanceRef.current = (evenement) => {
    if (blockStreamingNavigation()) return;
    if (embeddedView !== null) {
      panneauDOrigineRef.current = null;
      derniereVueRef.current = null;
      useNavigationStore.getState().retourAccueil();
    }
    chooseScenario('meeting');
    const cle = meetingEventKey(evenement);
    setSelectedMeetingTarget(cle);
    setSurfaces(ouvrirLeParcours);
    void openMeetingEvent(cle, evenement);
  };

  /**
   * B-1378 : retirer une capacité retire aussi la demande qu'elle avait posée
   * dans le champ, sauf si l'utilisateur l'a retouchée (c'est alors sa saisie),
   * et rend le focus au champ au lieu de le laisser tomber sur la page.
   */
  function retirerLaCapacite() {
    if (selectedCapability?.prompt && composerValue === selectedCapability.prompt) setComposerValue('');
    setSelectedCapability(null);
    composerRef.current?.focus();
  }

  /**
   * Ouvre ce qu'une carte désigne. Partagé par le clic sur la carte et par la
   * validation du composeur : deux portes, une seule définition de ce que
   * « ouvrir » veut dire.
   */
  function ouvrirDestination(destination: NonNullable<CapabilityItem['destination']>) {
    if (destination.kind === 'pending') return;
    if (destination.kind === 'connexion') {
      const { service } = destination;
      if (service === 'agenda') {
        openSettings('services', 'agendas');
      } else if (service === 'odoo') {
        if (openEmbeddedView('crm')) useCRMStore.getState().setActiveTab('odoo');
      } else if (service === 'odoo-complet') {
        ouvrirLeConnecteurOdooComplet();
      } else if (openEmbeddedView('email')) {
        demanderLaConnexionEmail(service);
      }
      return;
    }
    if (destination.kind === 'calculator') { setSurfaces((etat) => ouvrirUnOutil(etat, 'calculator')); return; }
    if (destination.kind === 'deliverables') { setSurfaces((etat) => ouvrirUnOutil(etat, 'deliverables')); return; }
    if (destination.kind === 'images') { setSurfaces((etat) => ouvrirUnOutil(etat, 'images')); return; }
    if (destination.kind === 'follow-ups') {
      setIdRelanceDepuisAgenda(null);
      setSurfaces((etat) => ouvrirUnOutil(etat, 'follow-ups'));
      return;
    }
    if (destination.kind === 'voice') { setSurfaces((etat) => ouvrirUnOutil(etat, 'voice')); return; }
    if (destination.kind === 'view') {
      if (destination.view === 'chat') openChat();
      else openEmbeddedView(destination.view);
      return;
    }
    if (destination.kind === 'action') {
      if (destination.action === 'settings.open') openSettings(destination.settingsTab);
      else runAction(destination.action);
    }
  }

  function submitComposer() {
    const destination = selectedCapability?.destination;
    // Les destinations de navigation s'ouvrent maintenant dès le clic sur la
    // carte ; ce chemin reste pour les cartes atteintes autrement (palette,
    // lien profond) et pour ne pas perdre une capacité déjà sélectionnée.
    if (destination && destination.kind !== 'prompt') {
      ouvrirDestination(destination);
      setSelectedCapability(null);
      setComposerValue('');
      return;
    }
    if (destination?.kind === 'prompt') {
      openChat(composerValue || selectedCapability?.prompt || '');
      return;
    }

    // Sans capacité choisie, le champ est une vraie entrée de conversation.
    // Les parcours déterministes restent accessibles par leurs cartes et leurs
    // raccourcis ; une demande libre ne doit jamais être remplacée par un
    // scénario approché ou perdre son texte.
    // B-626 (Karim) : Entrée depuis l'accueil ENVOIE (file d'attente du chat),
    // au lieu de recopier le texte dans un composeur qu'il fallait revalider.
    if (composerValue.trim()) {
      // 0.91 (Nadia) : une demande tapée à l'accueil ouvre une conversation
      // NEUVE ; elle partait dans la dernière conversation ouverte. Une
      // conversation locale encore vierge (« Nouvelle conversation » juste
      // créée) sert telle quelle, sans en empiler une seconde.
      if (blockStreamingNavigation(estCoteACote() ? horsDuVolet : undefined)) return;
      const chat = useChatStore.getState();
      const courante = chat.currentConversation();
      const vierge = courante && !courante.synced && !courante.ephemeral && courante.messages.length === 0;
      if (!vierge) createConversation();
      chat.setQueuedPrompt(composerValue.trim());
      setComposerValue('');
      openChat();
      // Le champ de la conversation est désactivé le temps de vérifier le
      // modèle et de vider la file : la demande de focus attend qu'il soit
      // actif (un focus posé à l'image suivante tombait sur la page).
      setFocusDuComposeurDemande((n) => n + 1);
    }
  }

  const handleComposerTranscript = useCallback((text: string) => {
    setComposerValue((previous) => {
      const trimmed = previous.trim();
      return trimmed ? `${trimmed} ${text}` : text;
    });
    composerRef.current?.focus();
    setComposerVoiceError(null);
  }, []);

  const handleComposerVoiceError = useCallback((error: string) => {
    setComposerVoiceError(error);
  }, []);

  // BUG-139 : les navigations déterministes du chat ({action: ouvrir crm})
  // arrivent par cet événement - la coque le revendique et ouvre la vue
  // EMBARQUÉE (le registre classique ne pilote pas cette interface).
  const runUnifiedActionRef = useRef<(actionId: string) => void>(() => {});
  useEffect(() => {
    const onClientAction = (event: Event) => {
      const detail = (event as CustomEvent<{ actionId?: string }>).detail;
      if (!detail?.actionId) return;
      event.preventDefault();
      runUnifiedActionRef.current(detail.actionId);
    };
    window.addEventListener(CLIENT_ACTION_EVENT, onClientAction);
    return () => window.removeEventListener(CLIENT_ACTION_EVENT, onClientAction);
  }, []);

  function runUnifiedAction(actionId: string) {
    const viewByAction: Partial<Record<string, Exclude<AppView, 'chat'>>> = {
      'memory.open': 'memory',
      'agent_memory.open': 'agent_memory',
      'memory.search': 'memory',
      'crm.open': 'crm',
      'email.open': 'email',
      'calendar.open': 'calendar',
      'tasks.open': 'tasks',
      'invoices.open': 'invoices',
      'projects.open': 'projects',
      'files.open': 'files',
      'documents.open': 'documents',
      'documents.new': 'documents',
    };
    const view = viewByAction[actionId];
    if (view) {
      // B-1004 : la vue est déjà affichée : l'action garde ses effets propres
      // (demande de modale, focus de recherche), sans navigation ni question.
      if (view === embeddedView) { runAction(actionId); return; }
      // B-994 : la garde passe AVANT `runAction`, qui pose la vue dans le
      // store : retenue, la demande laissait sinon une vue fantôme.
      if (blockStreamingNavigation()) return;
      runAction(actionId);
      openEmbeddedView(view);
      return;
    }
    // 28/08 : « Accueil » ne désigne plus une vue embarquée mais l'accueil de
    // la coque — celui qu'on voit en ouvrant l'application.
    if (actionId === 'home.open') {
      if (blockStreamingNavigation()) return;
      useNavigationStore.getState().retourAccueil();
      // Relecture Grok, objection 1 : `retourAccueil()` remet `activeView` à
      // `null`. Depuis l'établi il y est DÉJÀ — « Écrire » passe par
      // `chooseScenario`, qui ne touche pas au store — et l'effet qui range
      // l'écran n'écoute que les CHANGEMENTS de vue. Le bouton ne faisait donc
      // rien sur le parcours le plus fréquent. Le ménage se fait ici.
      rangerPourLAccueil();
      return;
    }
    if (actionId === 'chat.new') { startConversation(); return; }
    if (actionId === 'chat.clear') {
      if (blockStreamingNavigation()) return;
      useChatStore.getState().clearCurrentConversation();
      openChat();
      return;
    }
    // B-456 : un seul chemin pour « Conversations », qui tient le store d'accord avec l'écran.
    if (actionId === 'conversations.toggle') { toggleConversationDrawer(); return; }
    if (actionId === 'contact.new') { usePanelStore.getState().openNewContact(); return; }
    if (actionId === 'project.new') { usePanelStore.getState().openNewProject(); return; }
    if (actionId === 'board.open') { toggleBoardPanel(); return; }
    if (actionId === 'data.export') { openSettings('privacy'); return; }
    if (actionId === 'settings.open') { openSettings('profile'); return; }
    if (actionId === 'shortcuts.open') { openShortcuts(); return; }
    runAction(actionId);
  }
  runUnifiedActionRef.current = runUnifiedAction;

  const SelectedCapabilityIcon = selectedCapability?.icon;
  const selectedDestination = selectedCapability?.destination;
  const destinationIsPending = selectedDestination?.kind === 'pending';
  const destinationUsesChat = !selectedDestination || selectedDestination.kind === 'prompt';
  const composerActionLabel = destinationIsPending
    ? 'Parcours en cours de raccordement'
    : selectedDestination?.kind === 'calculator'
      ? 'Ouvrir les calculateurs'
      : selectedDestination?.kind === 'deliverables'
        ? 'Ouvrir le suivi client'
      : selectedDestination?.kind === 'images'
        ? 'Ouvrir le studio Images'
      : selectedDestination?.kind === 'follow-ups'
        ? 'Ouvrir les relances'
      : selectedDestination?.kind === 'voice'
        ? 'Ouvrir l’espace Voix'
      : selectedDestination?.kind === 'view' || selectedDestination?.kind === 'action'
      ? 'Ouvrir le parcours réel'
      : selectedDestination?.kind === 'prompt'
        ? 'Poursuivre dans le chat'
        : 'Poursuivre dans le chat';

  // 0.90, lot 2 : les entrées de la barre de gauche. Chaque entrée porte
  // l'identifiant de la capacité ou de l'action de la 0.89 qu'elle remplace
  // (garde de parité, `lib/pointsDEntree`).
  const entreesDuHaut: EntreeDeBarre[] = [
    { entree: 'chat.new', libelle: 'Nouvelle conversation', icone: <Plus className={ICONE_DE_BARRE} />, onClick: startConversation },
    // Signalé par Ludo le 28/08 : aucun bouton ne ramenait à l'accueil.
    { entree: 'home.open', libelle: 'Accueil', icone: <Home className={ICONE_DE_BARRE} />, actif: !chatOpen && !embeddedView, onClick: () => runUnifiedAction('home.open') },
  ];
  const entreeDeCapacite = (id: string, icone?: ReactNode): EntreeDeBarre[] => {
    const capacite = capabilities.find((c) => c.id === id);
    if (!capacite || !capaciteVisible(id, modulesMasques)) return [];
    const Icone = capacite.icon;
    // 0.93 (décision de Ludo du 22/12) : dans la barre, « Connecter Odoo » mène au connecteur
    // dont se sert la conversation ; le Pont, d'Odoo 19 seulement, garde son onglet dans Clients.
    const ouverte = (id === 'connecter-odoo' && capabilities.find((c) => c.id === 'connecter-odoo-complet')) || capacite;
    return [{
      entree: id,
      libelle: id === 'office' ? 'Documents Office' : capacite.title,
      icone: icone ?? <Icone className={ICONE_DE_BARRE} />,
      onClick: () => chooseCapability(ouverte, document.querySelector<HTMLButtonElement>(`[data-entree="${id}"]`)),
    }];
  };
  const rubriques: EntreeDeBarre[] = [
    ...(!modulesMasques.includes('projects')
      ? [{ entree: 'projects', libelle: 'Projets', icone: <Folder className={ICONE_DE_BARRE} />, actif: embeddedView === 'projects', onClick: () => { openEmbeddedView('projects'); } }]
      : []),
    ...(!modulesMasques.includes('tasks')
      ? [{ entree: 'tasks', libelle: 'Tâches', icone: <ListChecks className={ICONE_DE_BARRE} />, actif: embeddedView === 'tasks', onClick: () => { openEmbeddedView('tasks'); } }]
      : []),
    ...(!modulesMasques.includes('billing')
      ? [{ entree: 'invoices.open', libelle: 'Devis et factures', icone: <Receipt className={ICONE_DE_BARRE} />, actif: embeddedView === 'invoices', onClick: () => { openEmbeddedView('invoices'); } }]
      : []),
    ...(!modulesMasques.includes('document-workshop')
      ? [{ entree: 'document-workshop', libelle: 'Documents', icone: <FileText className={ICONE_DE_BARRE} />, actif: embeddedView === 'documents', onClick: () => { openEmbeddedView('documents'); } }]
      : []),
    ...(!modulesMasques.includes('agent-memory')
      ? [{ entree: 'agent-memory', libelle: 'Mémoire', icone: <Brain className={ICONE_DE_BARRE} />, actif: embeddedView === 'agent_memory', onClick: () => { openEmbeddedView('agent_memory'); } }]
      : []),
    ...entreeDeCapacite('skills-commands'),
    // Q2 de Ludo (05/12) : les quatre connexions quittent les Outils pour
    // Connecteurs, qui devient un groupe ; sa page garde la première ligne.
    ...(() => {
      const connecteurs = [
        ...entreeDeCapacite('mcp', <Plug className={ICONE_DE_BARRE} />).map((e) => ({ ...e, libelle: 'Vue d’ensemble' })),
        ...CAPACITES_DES_CONNECTEURS.flatMap((id) => entreeDeCapacite(id)),
      ];
      return connecteurs.length > 0
        ? [{ entree: 'connecteurs', libelle: 'Connecteurs', icone: <Plug className={ICONE_DE_BARRE} />, onClick: () => {}, enfants: connecteurs }]
        : [];
    })(),
  ];
  const outilsDeLaBarre: EntreeDeBarre[] = [
    ...CAPACITES_DES_OUTILS.flatMap((id) => entreeDeCapacite(id)),
    // « Ne rien perdre » (Ludo, 05/12 à 14h11) : la fenêtre de l'ancien
    // « Plus d'outils » est le seul endroit qui montre aussi les modules
    // masqués (« Afficher les modules masqués »). Elle reste au bas des
    // Outils : réponse de Ludo à Q1 (05/12, 15h53).
    { entree: 'catalogue', libelle: 'Tout le catalogue', icone: <LayoutGrid className={ICONE_DE_BARRE} />, onClick: () => setCapabilityCenterOpen(true) },
  ];

  // Q7 : le cadre de la Rédaction reste celui du Mail pendant qu'elle est masquée.
  const vueDuCadre = voletDuParcours ?? (redactionEnFond ? 'email' : null);
  // Q1 des personas : la Rédaction du volet porte le formulaire qui envoie
  // (derrière la carte de confirmation). La colonne ne promet donc plus
  // « aucun envoi » tant qu'elle est là ; la réponse préparée depuis la
  // conversation, elle, reste un brouillon.
  const redactionQuiEnvoie = scenario === 'email' && redactionLibre && vueDuCadre === 'email';
  const canevasDuParcours = scenario === 'today' ? null : (
    <ContextCanvas
                    masque={!parcoursOuvert}
                    redactionLibre={redactionLibre}
                    scenario={scenario}
                    onClose={() => {
                      collapseScenarioPanel();
                    }}
                    contactsResource={contactsResource}
                    emailMessageResource={emailMessageResource}
                    aucuneBoiteEmail={emailInboxResource.status === 'ready' && !emailInboxResource.data.currentAccount}
                    meetingResource={meetingResource}
                    meetingEventResource={meetingEventResource}
                    meetingTarget={selectedMeetingTarget}
                    invoiceResource={invoiceResource}
                    invoiceDetailResource={invoiceDetailResource}
                    boardResource={boardResource}
                    boardDecisionResource={boardDecisionResource}
                    boardRun={boardRun}
                    boardTarget={selectedBoardTarget}
                    atelierResource={atelierResource}
                    atelierTaskResource={atelierTaskResource}
                    atelierDiffResource={atelierDiffResource}
                    atelierRun={atelierRun}
                    atelierTarget={selectedAtelierTarget}
                    atelierActionPending={atelierActionPending}
                    selectedInvoiceId={selectedInvoiceId}
                    selectedContactId={selectedContactId}
                    demandeDeFiche={demandeDeFiche}
                    onSelectContact={setSelectedContactId}
                    onRetryContacts={() => void refreshContacts()}
                    onRetryEmailMessage={() => void retryEmailMessage()}
                    onGenerateEmailDraft={generateEmailDraft}
                    onSaveEmailDraft={saveEmailDraft}
                    onRetryMeeting={() => void refreshMeeting()}
                    onRetryMeetingEvent={() => void retryMeetingEvent()}
                    onCreateMeetingEvent={async (request) => {
                      const created = await createMeetingEvent(request);
                      setSelectedMeetingTarget(meetingEventKey(created));
                      return created;
                    }}
                    onCreateMeetingNote={createMeetingNote}
                    onEnsureMeetingCalendar={ensureMeetingCalendar}
                    onRetryInvoices={() => void refreshInvoices()}
                    onRetryInvoice={() => void retryInvoice()}
                    onCreateDevisDraft={createDevisDraft}
                    onCreateInvoiceContact={createInvoiceContact}
                    onRetryBoard={() => void refreshBoard()}
                    onRetryBoardDecision={() => void retryBoardDecision()}
                    onStartBoard={startBoardDeliberation}
                    onCancelBoard={cancelBoardDeliberation}
                    onResetBoard={() => {
                      resetBoardRun();
                      setSelectedBoardTarget('new-board');
                    }}
                    onRetryAtelier={() => void refreshAtelier()}
                    onRetryAtelierTask={() => void retryAtelierTask()}
                    onStartAtelier={startAtelierMission}
                    onCancelAtelier={cancelAtelierMission}
                    onResetAtelier={() => {
                      resetAtelierRun();
                      setSelectedAtelierTarget('new-mission');
                    }}
                    onMutateAtelierTask={mutateAtelierTask}
                    onOpenView={openEmbeddedView}
                    onOpenBoardPanel={toggleBoardPanel}
                    onOpenAtelierPanel={openAtelierPanel}
                    cadre={vueDuCadre ? {
                      vue: vueDuCadre,
                      agrandi: surfaces.agrandi,
                      pleinePage: panneauCouvrant,
                      onBasculerAgrandi: () => setSurfaces(basculerAgrandi),
                      onBoite: scenario === 'email' ? passerALaBoite : undefined,
                    } : undefined}
                  />
  );
  return (
    <div
      className="h-screen w-screen overflow-hidden bg-bg text-text"
      // B-1728 : Actions est dessiné en fixed à droite, sur 380 px. Au-delà
      // du seuil côte à côte, sa présence doit retirer cette largeur à la
      // coque ; sinon ses commandes de droite restent visibles au clavier
      // mais se trouvent physiquement sous le panneau.
      style={{
        width: panneauActionsOuvert && !panneauCouvrant ? 'calc(100vw - 380px)' : undefined,
        // 0.90 : la largeur de la barre de gauche, pour ce qui s'ancre contre elle.
        ['--largeur-barre' as string]: barreRepliee || barreRepliseSeule ? '3.5rem' : '15rem',
      }}
      data-testid="conversation-canvas-prototype"
      data-theme={theme}
      data-high-contrast={highContrast ? 'true' : undefined}
      /* J0a : la vue courante de la coque, lisible sans monter les panneaux
         embarqués (chargés en lazy). Sert aux tests et à la recette. */
      data-embedded-view={embeddedView ?? (chatOpen ? 'chat' : 'accueil')}
      /* 0.90 : ce que montre le volet de droite, lisible de la même façon. */
      data-volet={vueDuVolet ?? voletDuParcours ?? 'aucun'}
      /* La vue du volet sous son nom de la 0.89 (`crm` ou `memory` selon
         l'onglet de Clients), pour les essais écrits avant le volet. */
      data-volet-vue={vueDuVolet === 'board' ? 'board' : vueRestaurableDuVolet ?? 'aucune'}
      data-volet-plein={voletPlein ? 'true' : undefined}
    >
      <div className="flex h-full flex-col">
        {/* Lot 6 : sous 768 px, les cinq boutons du volet et la recherche
            passent sur une seconde ligne ; la marque et l'état du moteur
            gardent la première (à 375 px, la pastille était écrasée à 24 px,
            essai de bout en bout `parcours-06-navigation`). */}
        <header
          data-dialog-allow
          onMouseDown={startWindowDrag}
          onDoubleClick={toggleWindowMaximize}
          className="flex min-h-13 shrink-0 items-center gap-2 border-b border-border bg-surface px-3 py-1 select-none max-md:flex-wrap sm:gap-3 sm:px-4"
        >
          <WindowControls side="left" />
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1">
            <div className="flex shrink-0 items-center gap-2.5">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-accent-fill" aria-hidden="true" />
              <span className="shrink-0 whitespace-nowrap text-sm font-bold tracking-[0.02em] text-text">THÉRÈSE</span>
            </div>
            {/* Finding 10 : l'état de connexion ne vivait que dans la surface
                de chat. Un utilisateur dans CRM, Fichiers ou Factures ne voyait
                plus rien quand le backend tombait — ses actions échouaient sans
                explication. Ici, il couvre toutes les vues et passe sous la
                marque quand la barre manque de largeur. */}
            <div data-testid="etat-connexion-coque" className="min-w-0 max-w-full overflow-hidden">
              <ConnectionStatus />
            </div>
          </div>

          {/* B-1943 : `hidden` jusqu'à md retirait le nom de l'arbre. Le texte
              se replie, le conteneur reste annonçable. */}
          <div className="flex items-center gap-2 rounded-full border border-border bg-surface-2 px-3 py-1.5 text-sm text-text-muted md:flex" data-testid="workspace-label" aria-label={`Espace de travail : ${workspaceName}`}>
            <Briefcase className="h-3.5 w-3.5 text-accent" />
            <b className="max-md:sr-only font-medium text-text">{workspaceName}</b>
          </div>

          {/* Quand une vue est ouverte, ses commandes occupent l'en-tête sous les boutons. */}
          <div className={`flex flex-1 items-center justify-end gap-1.5 max-md:basis-full ${
            vueDuVolet || voletDuParcours ? '[--haut-bulle-entete:calc(100%+3.5rem)]' : ''
          }`}>
            {/* 0.90 (q1 de la carte 04) : les cinq boutons du volet. */}
            <BoutonsDuVolet
              vues={vuesDuVoletVisibles}
              vueAffichee={vueDuVolet ?? voletDuParcours}
              onBasculer={(vue, declencheur) => basculerLeVolet(vue, undefined, declencheur)}
            />
            <button
              ref={boutonRechercherRef}
              type="button"
              onClick={() => {
                setCommandOpen(true);
                setCapabilityCenterOpen(false);
                setTrustCenterOpen(false);
              }}
              // B-1403 (Zoé, cycle 13) : `hidden md:flex` retirait la seule entrée
              // visible de la palette sous 768 px (200 % sur un écran de 1 440).
              data-bulle={`Rechercher · ${isMacPlatform() ? '⌘K' : 'Ctrl+K'}`}
              className={`${BULLE_DU_BOUTON_A_DROITE} relative flex h-9 w-9 items-center justify-center rounded-full border border-border bg-surface text-sm text-text-muted hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring`}
            >
              <Search size={20} aria-hidden="true" />
              {/* 0.90.1 (Ludo, TG 24776) : picto seul comme les cinq boutons du
                  volet, le nom et le raccourci dans la bulle. B-761 tient
                  toujours : mot et raccourci restent dans le nom accessible. */}
              <span className="sr-only">Rechercher</span>
              <kbd className="sr-only">{isMacPlatform() ? '⌘K' : 'Ctrl+K'}</kbd>
            </button>
            <WindowControls side="right" />
          </div>
        </header>

        <div className="relative flex min-h-0 flex-1">
          {/* 0.90, lot 2 : la barre de gauche remplace le rail (q3, q5, q6 de
              la carte 04 ; q1, q4 de la carte 05). « Plus d'outils » disparaît
              (q4) : ses cartes ont chacune une place (lib/pointsDEntree). */}
          <BarreLaterale
            repliee={barreRepliee || barreRepliseSeule}
            onBasculer={basculerLaBarre}
            entreesDuHaut={entreesDuHaut}
            rubriques={rubriques}
            outils={outilsDeLaBarre}
            conversationOuverte={chatOpen}
            onOuvrirConversation={(id) => {
              // Q8, l'autre sens : un fil ouvert depuis la barre garde le volet côte à côte.
              if (blockStreamingNavigation(estCoteACote() ? horsDuVolet : undefined)) return;
              useChatStore.getState().loadConversation(id);
              openChat();
              setFocusDuComposeurDemande((n) => n + 1);
            }}
            // Entrée 4 : le tiroir garde la recherche dans les messages, le
            // filtre par projet et l'export.
            onToutesLesConversations={() => (usePanelStoreDirect.getState().showConversationSidebar ? closeConversationDrawer() : openConversationDrawer('search'))}
            bas={{
              controleOuvert: trustCenterOpen,
              onControleDesDonnees: () => {
                setTrustCenterOpen((open) => !open);
                setCapabilityCenterOpen(false);
                setCommandOpen(false);
                // B-1401 : « Travaux » restait ouvert sous le Centre.
                useProcessingTasksStore.getState().fermerPanneau();
              },
              // BUG-159 : accès permanent aux Paramètres.
              onParametres: () => openSettings(),
              onProfil: () => openSettings('profile'),
              // BUG-157 : chargement, échec et profil sans nom restent distincts.
              etatDuProfil: profileState,
              nomAffiche: displayName,
              espace: workspaceName,
            }}
          />

          <AnimatePresence>{drawerOpen && <PrototypeConversationDrawer surface={drawerSurface} navigationLocked={isStreaming} onClose={closeConversationDrawer} onOpenChat={() => { openChat(); setFocusDuComposeurDemande((n) => n + 1); }} onNewConversation={startConversation} />}</AnimatePresence>

          <main id="main-content" className="relative flex min-w-0 flex-1 overflow-hidden">
            {/* 0.90 : agrandi, ou en pleine page sous 1 280 px, le volet occupe
                toute la zone ; la colonne reste montée (la conversation et sa
                saisie survivent), seulement masquée. */}
            <div data-testid="coque-colonne" className={voletPlein ? 'hidden' : 'contents'}>
            {chatOpen ? (
              <PrototypeChatSurface
                initialPrompt={chatInitialPrompt}
                userCommands={userSlashCommands}
                demandeDeFocus={focusDuComposeurDemande}
                onInitialPromptConsumed={() => setChatInitialPrompt(null)}
                onOpenCommandPalette={() => {
                  setCommandOpen(true);
                  setCapabilityCenterOpen(false);
                  setTrustCenterOpen(false);
                }}
                onClose={() => {
                  if (blockStreamingNavigation()) return;
                  fermerLeChat();
                }}
              />
            ) : embeddedView ? (
              <PrototypeUnifiedViewCanvas view={embeddedView} onClose={collapseEmbeddedView} onOuvrirOrigineEcheance={ouvrirOrigineEcheance} />
            ) : (
            <section data-testid="coque-colonne-principale" className="relative flex min-w-0 flex-1 flex-col bg-bg">
              <div
                ref={conversationScrollRef}
                data-testid="prototype-conversation-scroll"
                className="min-h-0 flex-1 overflow-y-auto px-5 pt-7 sm:px-8"
                style={{ marginBottom: composerClearance }}
              >
                <div className={`mx-auto transition-[max-width] duration-200 ${canvasOpen ? 'max-w-[760px]' : 'max-w-colonne'}`}>
                  {(boardRun.status === 'running' || atelierRun.status === 'running') && (
                    <div
                      hidden={directDuBoardVisible && atelierRun.status !== 'running'}
                      className="mb-4 flex flex-wrap gap-2"
                      data-testid="shell-background-activities"
                      role="status"
                    >
                      {boardRun.status === 'running' && (
                        <button
                          type="button"
                          hidden={directDuBoardVisible}
                          onClick={() => { setSelectedBoardTarget('current'); ouvrirLeVoletDe('board'); }}
                          className="inline-flex items-center gap-2 rounded-md border border-domaine-prospects/30 bg-domaine-prospects-tint px-3 py-2 text-sm font-semibold text-domaine-prospects"
                        >
                          <Spinner taille="ligne" />Board en arrière-plan · {boardRun.phase || 'délibération en cours'}
                        </button>
                      )}
                      {atelierRun.status === 'running' && <button type="button" onClick={() => { setScenario('atelier'); setSelectedAtelierTarget('current'); setSurfaces(ouvrirLeParcours); }} className="inline-flex items-center gap-2 rounded-md border border-accent-cyan/30 bg-accent-tint px-3 py-2 text-sm font-semibold text-accent"><Spinner taille="ligne" />Atelier en arrière-plan · {atelierRun.phase || 'mission en cours'}</button>}
                    </div>
                  )}
                  {scenario === 'today' ? (
                  <div data-testid="accueil-entete" className="mb-7 grid grid-cols-[2rem_1fr] items-start gap-3">
                    <CharacterPortrait index={0} avatar className="mt-0.5 h-8 w-8" />
                    <div>
                      <h1 tabIndex={-1} className="font-editorial text-text">Bonjour{displayName ? <>{' '}<em className="not-italic">{displayName}</em></> : null}.</h1>
                      <button
                        type="button"
                        onClick={() => {
                          if (blockStreamingNavigation()) return;
                          createConversation();
                          openChat(DEMANDE_INITIALE_BUREAU);
                        }}
                        className="mt-3 inline-flex items-center gap-2 rounded-md border border-accent-cyan/40 bg-accent-tint px-3 py-2 text-left text-sm font-semibold text-accent-cyan-ink hover:border-accent-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <FolderPlus aria-hidden="true" className="h-4 w-4 shrink-0" />
                        Créer un dossier sur le Bureau
                      </button>
                      <p data-testid="accueil-jour" className="mt-3 text-xs font-medium text-text-muted">{ligneDuJour(todayResource.data ?? null, heureDuBrief)}</p>
                    </div>
                  </div>
                  ) : (
                  <>
                  <div className="mb-7 flex items-start gap-3">
                    <CharacterPortrait index={0} avatar className="mt-0.5 h-8 w-8" />
                    <div>
                      <h1 tabIndex={-1} className="text-text">Bonjour{displayName ? ` ${displayName}` : ''}.</h1>
                      <p className="mt-1 text-sm leading-6 text-text-muted">
                        {scenario === 'memory'
                            ? 'Je consulte les contacts réellement enregistrés et leur contexte local, sans rien modifier.'
                          : scenario === 'email'
                            ? (redactionQuiEnvoie
                              ? 'Je prépare un message. Tu peux le relire et le corriger : rien ne part sans ta confirmation.'
                              : 'Je prépare un message. Tu peux le relire et le corriger : rien ne part d’ici.')
                          : scenario === 'meeting'
                            ? 'Je consulte les événements, les participants et le contexte CRM réellement relié, sans rien inventer.'
                            : scenario === 'invoice'
                              ? 'Je consulte les documents réellement enregistrés. Tu peux aussi préparer un devis brouillon avant toute génération ou envoi.'
                              : scenario === 'board'
                                ? 'Je consulte les décisions enregistrées. Tu peux relire un historique ou préparer une nouvelle question avant de lancer quoi que ce soit.'
                                : 'Je consulte les missions réellement enregistrées. Tu peux cadrer un changement, suivre son exécution isolée et relire le diff avant toute application.'}
                      </p>
                    </div>
                  </div>

                  <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-text-muted">
                    <CharacterPortrait index={0} avatar className="h-5 w-5" />
                    THÉRÈSE
                    {/* « maintenant » était écrit en dur : il ne changeait
                        jamais et n'apprenait donc rien, tout en occupant une
                        place permanente. Une heure réelle dit de quand date
                        ce qu'on lit. */}
                    <span className="font-normal">· {heureDAffichage}</span>
                  </div>
                  </>
                  )}

                  {scenario === 'today' ? (
                    <>
                    <TodayDashboardCard
                      resource={todayResource}
                      onRetry={() => void refreshToday()}
                      onOpenView={(view) => {
                        if (view === 'chat') openChat();
                        else openEmbeddedView(view);
                      }}
                      onOpenItem={(item) => {
                        // B-563 : un point d'attention nommé ouvre l'objet
                        // précis quand on le connaît, pas la liste du module.
                        if (item.suiviId) {
                          useEmailStore.setState({ enAttenteDemandee: true, suiviDemande: item.suiviId });
                          openEmbeddedView('email');
                          return;
                        }
                        const cible = destinationDuPoint(item);
                        if (cible.kind === 'invoice') {
                          setSelectedInvoiceId(cible.id);
                          setScenario('invoice');
                          setSurfaces(ouvrirLeParcours);
                          void openInvoice(cible.id);
                          return;
                        }
                        if (cible.kind === 'contact') {
                          chooseScenario('memory');
                          demanderLaFiche(cible.id);
                          return;
                        }
                        if (cible.view === 'chat') openChat();
                        else openEmbeddedView(cible.view);
                      }}
                      setup={setupStatus}
                      onSetupEmail={() => {
                        // B-1436 : geste explicite, l'assistant s'ouvre.
                        if (openEmbeddedView('email')) demanderLaConnexionEmail();
                      }}
                      sousLeTitre={<LigneDuPoint montrer="programme" />}
                      pied={<LigneDuPoint montrer="propose" />}
                    />
                    {/* P-135 : ce qui vient sur sept jours, et deux chiffres sourcés. */}
                    <CetteSemaine
                      onOpenContact={(id) => {
                        chooseScenario('memory');
                        demanderLaFiche(id);
                      }}
                      onOpenTasks={() => openEmbeddedView('tasks')}
                      onOpenAgenda={() => openEmbeddedView('calendar')}
                      onOpenInvoices={() => openEmbeddedView('invoices')}
                    />
                    </>
                  ) : scenario === 'memory' ? (
                    <ContactsMemoryCard
                      resource={contactsResource}
                      onRetry={() => void refreshContacts()}
                      onOpenContact={(contactId) => {
                        demanderLaFiche(contactId);
                        setSurfaces(ouvrirLeParcours);
                      }}
                      onOpenClassic={() => openEmbeddedView('memory')}
                    />
                  ) : scenario === 'email' ? (
                    <EmailInboxCard
                      resource={emailInboxResource}
                      onRetry={() => void refreshEmailInbox()}
                      onOpenMessage={(messageId) => {
                        // B-061 : ouvrir un message, c'est QUITTER la rédaction
                        // libre. `chooseScenario('email')` pose redactionLibre et
                        // rien ne le retirait : tant que la garde d'affichage ne
                        // testait que `ready`, le message reparaissait par
                        // accident ; la garde juste l'aurait masqué à vie après un
                        // seul « Écrire ».
                        setRedactionLibre(false);
                        setSurfaces(ouvrirLeParcours);
                        void openEmailMessage(messageId);
                      }}
                      onOpenClassic={() => openEmbeddedView('email')}
                    />
                  ) : scenario === 'meeting' ? (
                    <MeetingAgendaCard
                      resource={meetingResource}
                      onRetry={() => void refreshMeeting()}
                      onOpenEvent={(eventId) => {
                        setSelectedMeetingTarget(eventId);
                        setSurfaces(ouvrirLeParcours);
                        void openMeetingEvent(eventId);
                      }}
                      onNewEvent={() => {
                        setSelectedMeetingTarget('new-event');
                        setSurfaces(ouvrirLeParcours);
                      }}
                      onOpenClassic={() => openEmbeddedView('calendar')}
                    />
                  ) : scenario === 'invoice' ? (
                    <InvoiceWorkspaceCard
                      resource={invoiceResource}
                      onRetry={() => void refreshInvoices()}
                      onOpenInvoice={(invoiceId) => {
                        setSelectedInvoiceId(invoiceId);
                        setSurfaces(ouvrirLeParcours);
                        void openInvoice(invoiceId);
                      }}
                      onCreateDevis={() => {
                        setSelectedInvoiceId('new-devis');
                        setSurfaces(ouvrirLeParcours);
                      }}
                      onOpenClassic={() => openEmbeddedView('invoices')}
                    />
                  ) : scenario === 'board' ? (
                    <BoardHistoryCard
                      resource={boardResource}
                      run={boardRun}
                      onRetry={() => void refreshBoard()}
                      onOpenDecision={(decisionId) => {
                        setSelectedBoardTarget(decisionId);
                        ouvrirLeVoletDe('board');
                        void openBoardDecision(decisionId);
                      }}
                      onNewBoard={() => {
                        resetBoardRun();
                        setSelectedBoardTarget('new-board');
                        ouvrirLeVoletDe('board');
                      }}
                      onOpenCurrent={() => {
                        setSelectedBoardTarget('current');
                        ouvrirLeVoletDe('board');
                      }}
                      onOpenClassic={toggleBoardPanel}
                    />
                  ) : (
                    <AtelierHistoryCard
                      resource={atelierResource}
                      run={atelierRun}
                      onRetry={() => void refreshAtelier()}
                      onOpenTask={(taskId) => {
                        setSelectedAtelierTarget(taskId);
                        setSurfaces(ouvrirLeParcours);
                        void openAtelierTask(taskId);
                      }}
                      onCloseTask={closeAtelierTask}
                      onNewMission={() => {
                        resetAtelierRun();
                        setSelectedAtelierTarget('new-mission');
                        setSurfaces(ouvrirLeParcours);
                      }}
                      onOpenCurrent={() => {
                        setSelectedAtelierTarget('current');
                        setSurfaces(ouvrirLeParcours);
                      }}
                      onOpenClassic={openAtelierPanel}
                    />
                  )}

                  <div className="mt-4 flex flex-wrap items-center gap-2">
                    {/* Entrée 3 : sur le brief, la carte affiche déjà ses
                        « Lu dans », visibles seulement une fois les données
                        chargées. Cette rangée-ci, écrite en dur, disait la
                        même chose deux centimètres plus bas. Les autres
                        parcours gardent la leur : elles ne se répètent pas,
                        elles disent ce que CE parcours peut faire. */}
                    {scenario !== 'today' && (
                      <span className="mr-1 text-xs font-medium text-text-muted">Sources</span>
                    )}
                    {scenario === 'today' ? null : scenario === 'memory' ? (
                      <>
                        <SourceChip icon={<HardDrive className="h-3 w-3" />} label="Mémoire locale" />
                        <SourceChip icon={<Users className="h-3 w-3" />} label="Contacts réels" />
                        <SourceChip icon={<ShieldCheck className="h-3 w-3" />} label="Lecture seule" />
                      </>
                    ) : scenario === 'email' ? (
                      <>
                        <SourceChip
                          icon={<Mail className="h-3 w-3" />}
                          label={emailInboxResource.status === 'ready' && emailInboxResource.data.currentAccount
                            ? `${libelleCompteEmail(emailInboxResource.data.currentAccount.provider)} connecté`
                            : 'Mail'}
                        />
                        <SourceChip icon={<ShieldCheck className="h-3 w-3" />} label={redactionQuiEnvoie ? 'Envoi après ta confirmation' : mailVientDePartir ? 'Mail envoyé, reçu dans Mail' : 'Brouillon confirmé, aucun envoi'} />
                      </>
                    ) : scenario === 'meeting' ? (
                      <>
                        <SourceChip
                          icon={<Calendar className="h-3 w-3" />}
                          label={meetingResource.status === 'ready'
                            ? `${meetingResource.data.calendars.length} calendrier${meetingResource.data.calendars.length > 1 ? 's' : ''}`
                            : 'Agenda'}
                        />
                        <SourceChip
                          icon={<Users className="h-3 w-3" />}
                          label={meetingResource.status === 'ready'
                            ? `${meetingResource.data.contacts.length} contacts consultables`
                            : 'CRM local'}
                        />
                        <SourceChip icon={<ShieldCheck className="h-3 w-3" />} label="Écriture confirmée" />
                      </>
                    ) : scenario === 'invoice' ? (
                      <>
                        <SourceChip icon={<HardDrive className="h-3 w-3" />} label="Devis et factures" />
                        <SourceChip icon={<Users className="h-3 w-3" />} label="Tes clients" />
                        <SourceChip icon={<ShieldCheck className="h-3 w-3" />} label="Brouillon confirmé, aucun envoi" />
                      </>
                    ) : scenario === 'board' ? (
                      <>
                        <SourceChip icon={<HardDrive className="h-3 w-3" />} label="Historique local" />
                        <SourceChip icon={<Users className="h-3 w-3" />} label="5 conseillers" />
                        <SourceChip icon={<ShieldCheck className="h-3 w-3" />} label="Disponibilité du moteur non vérifiée" />
                      </>
                    ) : (
                      <>
                        <SourceChip icon={<Folder className="h-3 w-3" />} label="Dépôt Git autorisé" />
                        <SourceChip icon={<Bot className="h-3 w-3" />} label="Katia + Zézette réelles" />
                        <SourceChip icon={<ShieldCheck className="h-3 w-3" />} label="Worktree isolé · validation séparée" />
                      </>
                    )}
                  </div>

                </div>
              </div>

              <div
                ref={composerBackdropRef}
                /* Lot 2 DA : un plan au-dessus des lignes (`Ligne` pose z-10 sur sa zone
                   droite) ; sans lui, une étiquette repliée sous le composeur se
                   dessinait par-dessus (recette du 11/09 à 800 px). */
                // B-1403 : fenêtre basse (200 %, 720×450), le composeur et son fond
                // prenaient 245 px sur 398 ; ils se resserrent sous 560 px de haut.
                className="pointer-events-none absolute inset-x-0 bottom-0 z-20 bg-[linear-gradient(to_top,var(--color-bg)_70%,transparent)] px-5 pb-5 pt-12 sm:px-8 [@media(max-height:560px)]:pb-3 [@media(max-height:560px)]:pt-9"
                data-testid="prototype-composer-backdrop"
              >
                {/* B-562 : tant que le fil n'est pas au bout, on le dit. */}
                {/* B-947 : l'indice occupe les 48 px déjà réservés en haut.
                    Hors flux, sa visibilité ne redimensionne plus le fond et
                    ne réinjecte pas 38 px dans le dégagement mesuré du fil. */}
                <div className="pointer-events-none absolute inset-x-0 top-2.5 [@media(max-height:560px)]:top-0.5">
                  <IndiceDeDefilement cible={conversationScrollRef} />
                </div>
                <div className={`pointer-events-auto mx-auto transition-[max-width] duration-200 ${canvasOpen ? 'max-w-[760px]' : 'max-w-colonne'}`}>
                  {/* 0.91 (lot dossier2) : repère du calque des cartes (B-1437) ; sans
                      lui, une carte en attente se posait sur cette saisie. */}
                  <div data-testid="composeur-carte" data-zone-composeur="" className="rounded-md border border-bordure-champ bg-surface p-2 shadow-lg focus-within:border-accent focus-within:ring-[3px] focus-within:ring-ring/30">
                    {/* DA lot 1 : l'établi (cinq verbes) vit au bord du composeur,
                        toujours visible, jamais recouvert (B-320). Le libellé
                        reste « Par où commencer » quand un parcours est affiché. */}
                    {actionsVisibles.length > 0 && (
                      <div data-testid="etabli-composeur" className="mb-2 flex flex-wrap items-center gap-1.5 px-1 pt-1">
                        <span className="mr-1 text-sm text-text-muted">Par où commencer</span>
                        {actionsVisibles.map((action) => (
                          <button
                            key={action.id}
                            type="button"
                            data-entree={`etabli:${action.id}`}
                            onClick={() => chooseScenario(action.id)}
                            aria-pressed={scenario === action.id}
                            className={`rounded-full border px-3 py-1 text-sm font-medium whitespace-nowrap transition-colors ${
                              scenario === action.id
                                ? 'border-accent bg-accent-tint text-accent'
                                : 'border-border bg-surface text-text hover:border-accent hover:text-accent'
                            }`}
                          >
                            {action.label}
                          </button>
                        ))}
                      </div>
                    )}
                    {selectedCapability && SelectedCapabilityIcon && (
                      <div className="mx-1 mt-1 flex items-center gap-2 rounded-md border border-domaine-prospects/30 bg-domaine-prospects-tint px-2.5 py-2 text-xs text-domaine-prospects">
                        <span className="grid h-6 w-6 place-items-center rounded-sm bg-domaine-prospects-tint text-domaine-prospects">
                          <SelectedCapabilityIcon className="h-3.5 w-3.5" />
                        </span>
                        <span className="min-w-0 flex-1 truncate"><span className="font-semibold">Capacité :</span> {selectedCapability.title}</span>
                        <button type="button" onClick={retirerLaCapacite} aria-label="Retirer la capacité" className="grid h-6 w-6 place-items-center rounded-sm hover:bg-surface">
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )}
                    {destinationUsesChat ? (
                      <textarea
                        ref={composerRef}
                        aria-label="Message à Thérèse"
                        value={composerValue}
                        onChange={(event) => setComposerValue(event.target.value)}
                        onKeyDown={(event) => {
                          // Point 13 (0.91) : même règle que le composeur de
                          // la conversation (composition, Entrée maintenue).
                          if (entreeEnvoieLeMessage(event)) {
                            event.preventDefault();
                            submitComposer();
                          } else if (event.key === 'Enter' && !event.shiftKey && event.repeat) {
                            event.preventDefault();
                          }
                        }}
                        rows={2}
                        placeholder={PLACEHOLDER_COMPOSEUR}
                        className="max-h-28 min-h-12 w-full resize-none bg-transparent px-2.5 py-2 text-sm leading-6 text-text outline-none placeholder:text-text-muted [@media(max-height:560px)]:h-9 [@media(max-height:560px)]:min-h-9 [@media(max-height:560px)]:py-1.5"
                      />
                    ) : (
                      <div
                        className={`mx-1 my-2 rounded-md border px-3 py-2.5 text-xs leading-5 ${
                          destinationIsPending
                            ? 'border-warning/40 bg-[var(--color-warning-tint)] text-warning'
                            : 'border-accent-cyan/30 bg-accent-tint text-accent'
                        }`}
                        data-testid="capability-destination-message"
                      >
                        {selectedDestination?.kind === 'pending'
                          ? selectedDestination.reason
                          : 'Cette capacité ouvre sa surface fonctionnelle réelle. Aucun message ne sera envoyé et aucune donnée ne sera modifiée par ce passage.'}
                      </div>
                    )}
                    {composerVoiceError && (
                      <div role="alert" className="mx-1 mb-2 flex items-start gap-2 rounded-sm border border-error/20 bg-error/10 px-3 py-2 text-xs text-error">
                        <span className="flex-1">{composerVoiceError}</span>
                        <button type="button" onClick={() => setComposerVoiceError(null)} aria-label="Fermer l’erreur de dictée"><X className="h-3.5 w-3.5" /></button>
                      </div>
                    )}
                    <div className="flex items-center justify-between gap-3 px-1 pb-1">
                      {/* B1 (0.48) : le bouton « Capacités » du composeur est
                          retiré - le tiroir s'ouvre par sa porte unique du
                          rail (« Plus d'outils »). */}
                      <div className="flex items-center gap-1" />
                      <div className="flex items-center gap-2">
                        <span className="hidden text-xs font-medium text-text-muted sm:inline">Dans la conversation, les cartes de confirmation précisent les actions à autoriser.</span>
                        {destinationUsesChat && (
                          <VoiceDictationButton
                            onTranscript={handleComposerTranscript}
                            onError={handleComposerVoiceError}
                            testId="prototype-chat-voice-btn"
                            className="rounded-md border border-transparent text-text-muted hover:border-border hover:bg-bg hover:text-text"
                          />
                        )}
                        <button
                          type="button"
                          onClick={submitComposer}
                          disabled={destinationIsPending || (destinationUsesChat && !composerValue.trim())}
                          aria-label={composerActionLabel}
                          title={composerActionLabel}
                          className="grid h-9 w-9 place-items-center rounded-sm bg-accent-fill text-accent-ink transition-colors hover:brightness-95 disabled:cursor-not-allowed disabled:bg-surface-2 disabled:text-text-muted"
                        >
                          {destinationUsesChat ? <ArrowUp className="h-[18px] w-[18px]" /> : <ChevronRight className="h-[18px] w-[18px]" />}
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
            )}
            </div>

            {/* Hotfix 0.48.1 : quand un panneau devient modal (petit écran),
                le fond isolé doit se VOIR - sinon l'app paraît figée. */}
            {panneauCouvrant && panneauLateralOuvert && <VoilePanneau />}

            <AnimatePresence>
              {vueDuVolet && vueDuVolet !== 'board' ? (
                <VoletDeVue
                  key="volet"
                  vue={vueDuVolet}
                  agrandi={surfaces.agrandi}
                  pleinePage={panneauCouvrant}
                  ongletClients={ongletClients}
                  ongletsClients={ongletsClients}
                  onOngletClients={(onglet) => {
                    if (onglet !== ongletClients && sortieRetenueParUneSaisie(estDansLeVolet)) return;
                    choisirLOngletClients(onglet);
                  }}
                  onBasculerAgrandi={() => setSurfaces(basculerAgrandi)}
                  onFermer={fermerLeVoletDeVue}
                  onOuvrirOrigineEcheance={ouvrirOrigineEcheance}
                  onRedaction={vueDuVolet === 'email' ? passerALaRedaction : undefined}
                />
              ) : calculatorOpen ? (
                <CalculatorWorkspaceCanvas
                  onClose={() => {
                    collapseToolPanel('calculator');
                  }}
                />
              ) : deliverablesOpen ? (
                <DeliverablesWorkspaceCanvas
                  onClose={() => {
                    collapseToolPanel('deliverables');
                  }}
                  onOpenProjects={() => ouvrirVueDepuisPanneau('deliverables', 'projects')}
                  onOpenInvoices={() => ouvrirVueDepuisPanneau('deliverables', 'invoices')}
                />
              ) : imagesOpen ? (
                <ImagesWorkspaceCanvas
                  onClose={() => {
                    collapseToolPanel('images');
                  }}
                />
              ) : followUpsOpen ? (
                <FollowUpsWorkspaceCanvas
                  idRelanceDemandee={idRelanceDepuisAgenda}
                  onClose={() => {
                    collapseToolPanel('follow-ups');
                  }}
                  onOpenEmail={() => ouvrirVueDepuisPanneau('follow-ups', 'email')}
                />
              ) : voiceOpen ? (
                <VoiceWorkspaceCanvas
                  onClose={() => {
                    collapseToolPanel('voice');
                  }}
                  onContinueInChat={(prompt) => {
                    setSurfaces(fermerLaDroite);
                    openChat(prompt);
                  }}
                />
              ) : parcoursOuvert && scenario !== 'today' && scenario !== 'email' && canevasDuParcours}
            </AnimatePresence>

            {/* Q7 (05/12) : la Rédaction du Mail, hors de la chaîne pour garder
                sa place dans l'arbre : masquée pendant la Boîte ou une autre
                vue, elle revient avec son brouillon. */}
            {scenario === 'email' && (parcoursOuvert || redactionEnFond) && (
              <div hidden={!parcoursOuvert} className={parcoursOuvert ? 'contents' : undefined} data-redaction-gardee={parcoursOuvert ? undefined : ''}>
                {canevasDuParcours}
              </div>
            )}

            {/* Le volet Décision : monté une fois, gardé masqué quand une
                autre vue ou rien n'est affiché, pour que la question et une
                délibération en cours ne soient jamais perdues en silence. */}
            {decisionMontee && (
              <aside
                role="region"
                aria-labelledby="volet-decision-titre"
                data-testid="volet-decision"
                hidden={vueDuVolet !== 'board'}
                className={vueDuVolet === 'board' ? classeDuCadre(voletPlein) : undefined}
              >
                {vueDuVolet === 'board' && (
                  <EnTeteDuVolet
                    vue="board"
                    titreId="volet-decision-titre"
                    agrandi={surfaces.agrandi}
                    pleinePage={panneauCouvrant}
                    onBasculerAgrandi={() => setSurfaces(basculerAgrandi)}
                    onFermer={fermerLeVoletDeVue}
                  />
                )}
                {/* Q6 de Ludo (05/12) : Décider et le Board complet ne font plus
                    qu'un écran. Le canevas du parcours, enrichi de ce que
                    seul le Board complet avait (sonde Ollama, modèle local de
                    chaque conseiller, suppression, avis repliés), avec
                    l'historique sous la question. Monté une fois et gardé. */}
                <div className="min-h-0 flex-1 overflow-hidden">
                  <DansLeVolet.Provider value>
                    <BoardWorkspaceCanvas
                      resource={boardResource}
                      decisionResource={boardDecisionResource}
                      run={boardRun}
                      target={selectedBoardTarget ?? 'new-board'}
                      onRetry={() => void refreshBoard()}
                      onRetryDecision={() => void retryBoardDecision()}
                      onStart={startBoardDeliberation}
                      onCancel={cancelBoardDeliberation}
                      onHide={fermerLeVoletDeVue}
                      onReset={() => {
                        resetBoardRun();
                        setSelectedBoardTarget('new-board');
                      }}
                      onOpenDecision={(decisionId) => {
                        setSelectedBoardTarget(decisionId);
                        void openBoardDecision(decisionId);
                      }}
                      onDelete={async (decisionId) => {
                        await deleteBoardDecision(decisionId);
                        setSelectedBoardTarget('new-board');
                        await refreshBoard();
                      }}
                    />
                  </DansLeVolet.Provider>
                </div>
              </aside>
            )}
          </main>
        </div>
      </div>

      <PanelContainer onUserCommandsRefresh={setUserSlashCommands} />
      <ShortcutsModal isOpen={showShortcuts} onClose={closeShortcuts} />
      <DialogShell
        open={nouvelleConversationEnAttente}
        onClose={() => setNouvelleConversationEnAttente(false)}
        ariaLabel="Nouvelle conversation"
        isolateBackground
        className="mx-4 max-w-md rounded-md border border-border bg-surface p-5 shadow-xl"
      >
        <h2 className="text-base font-semibold">Nouvelle conversation</h2>
        <p role="status" className="mt-2 text-sm text-text-muted">
          {isStreaming ? 'Une réponse est en cours dans ce fil.' : 'La réponse est terminée.'}
        </p>
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => setNouvelleConversationEnAttente(false)}>Rester dans ce fil</Button>
          <Button variant="primary" disabled={isStreaming} onClick={startConversation}>Ouvrir la nouvelle conversation</Button>
        </div>
      </DialogShell>

      <AnimatePresence>
        {commandOpen && (
          <CommandPalette
            onClose={closeCommandPalette}
            onSelect={chooseScenario}
            onCapability={chooseCapability}
            onAction={runUnifiedAction}
            onDonnee={ouvrirUneDonnee}
          />
        )}
        {capabilityCenterOpen && (
          <CapabilityCenter onClose={closeCapabilityCenter} onChoose={chooseCapability} />
        )}
        {trustCenterOpen && (
          <TrustCenter
            ancrage="bas-gauche"
            onClose={closeTrustCenter}
            onOpenPrivacy={() => {
              // B-1359/B-1360 : resté ouvert, le Centre masquait la page de
              // Confidentialité et Échap fermait la couche du dessous.
              closeTrustCenter();
              openSettings('privacy');
            }}
            onOpenAdvanced={() => {
              // B-1472 : même défaut que B-1359, et l'onglet Avancé est
              // réservé au mode Contributeur. Le Centre passe la main et
              // ouvre l'onglet qu'il nomme (service d'IA et modèle).
              closeTrustCenter();
              openSettings('ai');
            }}
          />
        )}
      </AnimatePresence>
      {competencesOuvertes && (
        <CompetencesDialog
          onClose={() => fermerCompetences()}
          onCreerCommande={() => fermerCompetences(() => usePanelStoreDirect.getState().openSaveCommand('', ''))}
          onChoisirCommande={(consigne) => {
            if (blockStreamingNavigation()) return;
            setCompetencesOuvertes(false);
            openChat(consigne);
            setFocusDuComposeurDemande((n) => n + 1);
          }}
        />
      )}
    </div>
  );
}
