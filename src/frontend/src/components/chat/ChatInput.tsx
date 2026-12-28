import { ChoixMistral } from '../llm/ChoixMistral';
import { UtilisationChatGPT } from '../llm/UtilisationChatGPT';
import { responseDataCategories } from '../../lib/consent';
import { CloudConsentDialog } from '../shared/CloudConsentDialog';
import { notifyMemoryChange } from '../../services/api/memoryCards';
import {
  useState,
  useRef,
  useCallback,
  useEffect,
  useMemo,
  type KeyboardEvent,
  type ChangeEvent,
} from 'react';
import { AlertCircle, ArrowUp, Square, Paperclip, X, Cpu, Globe, Settings } from '../../lib/icones';
import { useActionsStore } from '../../stores/actionsStore';
import { AnimatePresence, motion } from 'framer-motion';
import { open } from '@tauri-apps/plugin-dialog';
import { Button } from '../ui/Button';
import { SlashCommandsMenu, detectSlashCommand, type SlashCommand } from './SlashCommandsMenu';
import { cibleEcritureAbsolue, cibleHorsDossier, DEMANDE_LIEU, demandeLocale } from '../../lib/premiersGestes';
import { handleClientActionChunk, runNavigationAction } from '../../lib/clientActions';
import { ActionChips } from './ActionChips';
import { InlineDropZone, FileChip } from '../files/DropZone';
import { entreeEnvoieLeMessage } from '../../lib/entreeEnvoieLeMessage';
import { useChatStore, type Message } from '../../stores/chatStore';
import { usePanelStore } from '../../stores/panelStore';
import { champsDuVoletFichiers } from '../../stores/voletFichiersStore';
import { useStatusStore } from '../../stores/statusStore';
import { demandeDeSuivi } from '../../lib/demandesProgrammees';
import { selectionMail } from '../../lib/mailOuvert';
import { useCalendarStore } from '../../stores/calendarStore';
import {
  hasVariableTokens,
  previewVariables,
  type VariablesPreview,
  compterVariables,
  jetonsMalFormes,
} from '../../services/api/variables';
import { FormulaireVariables } from './FormulaireVariables';
import { prochainTourEcran, useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { doitAdopterIdentiteServeur } from '../../lib/identiteConversation';
import { messageDErreurDuFlux } from '../../lib/messageDErreurDuFlux';
import { arreterLaReponse, inscrireArretDeLaReponse } from '../../lib/arretDeLaReponse';
import { attendrePersistance, assurerConversationPersistee } from '../../lib/rattachementConversation';
import { decorer, DECORATIONS, preversionMistral } from '../../lib/catalogueModeles';
import { estUneImage } from '../../lib/pieceJointeImage';
import { useFileDrop, type DroppedFile } from '../../hooks/useFileDrop';
import { SelecteurModele } from './SelecteurModele';
import { getWorkingDirectory, setWorkingDirectory, type WorkingDirectory } from '../../services/api/config';
import { copyToWorkingDirectory } from '../../services/api/files';
import { streamMessage, streamDeepResearch, indexFile, cancelGeneration, annulerTraitement, ApiError, getEmailAuthStatus, getLLMConfig, setLLMConfig, retirerMessageSansReponse, type LLMConfig, type LLMProvider } from '../../services/api';
import type { StreamChunk } from '../../services/api/chat';
import { useAutosave } from '../../hooks/useAutosave';
import { cn, isTauri } from '../../lib/utils';
import { isMacPlatform } from '../../lib/platform';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { estModeleOllamaCloud, FOURNISSEUR_OLLAMA_CLOUD, fournisseurDAccord } from '../../lib/ollamaCloud';
import { effortRetireParLesOutils } from '../../lib/effortOpenAI';
import { PLACEHOLDER_COMPOSEUR } from '../../lib/etabli';
import { FILTRES_SELECTEUR } from '../../lib/formatsIndexables';
import {
  CLOUD_CONSENT_REVOKED_EVENT,
  grantCloudConsent,
  MEMORY_CARDS_CATEGORY,
  memoryCardGrantsForRequest,
  hasCloudConsent,
  type CloudPurpose,
} from '../../lib/consent';
import { VoiceDictationButton } from './VoiceDictationButton';
import { announceToScreenReader } from '../../lib/accessibility';
import { TOUCHES_DICTEE_CHAT } from '../../lib/raccourcisAnnonces';
import { EVENEMENT_REPONDRE_QUESTIONS } from '../../lib/questionsTherese';
import { useAccessibilityStore } from '../../stores/accessibilityStore';
import { Spinner } from '../ui/Spinner';
import { DossierProjetChat, type AccordDossier } from './DossierProjetChat';

const MIN_ROWS = 2;
const MAX_ROWS = 12;

interface ChatInputProps {
  onOpenCommandPalette?: () => void;
  initialPrompt?: string;
  initialSkillId?: string;
  onInitialPromptConsumed?: () => void;
  userCommands?: import('./SlashCommandsMenu').SlashCommand[];
  /** B-1370 : chaque incrément pose le focus dans le champ (conversation choisie). */
  demandeDeFocus?: number;
}

interface RepriseFournisseur {
  id: string;
  conversationId: string;
  message: string;
  explication: string;
  disponibleÀ: number;
}

const EXPLICATION_ACCORD_FICHES =
  'Ta demande n’est pas encore partie et rien n’est enregistré dans ta mémoire : elle t’attend dans la saisie. « Autoriser et envoyer » l’envoie une seule fois ; « Annuler » la laisse dans la saisie, sans rien envoyer.';

/** 0.91 (Bruno, vague 4) : la demande est déjà partie une fois au service,
 *  dont la réponse voulait garder une fiche ; le tour s’est arrêté avant de
 *  l’écrire. « Autoriser et envoyer » la renvoie une seconde fois. */
const explicationFicheDemandeEnvoyee =(service: string) =>
  `Ta demande est déjà partie une fois chez ${service}, qui a répondu en voulant en garder une fiche dans ta mémoire. Rien n’y est enregistré, faute de ton accord, et ta demande t’attend dans la saisie. « Autoriser et envoyer » donne ton accord et la renvoie une seconde fois, pour que la fiche puisse être enregistrée ; « Annuler » la laisse dans la saisie, sans rien renvoyer.`;

/** 0.91 (Nadia) : la demande est partie (une carte en est née) ; seule la fiche
 *  attend l’accord. Rien n’est remis dans la saisie, rien n’est renvoyé. */
export const EXPLICATION_FICHE_APRES_CARTE =
  'Ta demande est bien partie : sa carte t’attend dans la conversation. Seule la fiche que THÉRÈSE voulait garder dans ta mémoire n’est pas enregistrée, faute de ton accord. « Autoriser » donne ton accord pour la suite, sans renvoyer ta demande ; « Annuler » ne change rien à ta demande.';

interface PendingCloudConsent {
  pieceRecue?: boolean;
  erreurEnregistrement?: string;
  /** Le modèle doit rester le même pendant l’accord, y compris pour un dossier sans mémoire. */
  memoryOrigin?: string;
  /** 0.91 (Bruno) : ce que devient la demande en attente de l’accord. */
  explication?: string;
  /** « accord-seul » : l’accord s’enregistre, aucune demande n’est renvoyée. */
  action: 'message' | 'deep-research' | 'accord-seul';
  /** 0.91 (Karim, vague 4) : message resté sans réponse, retiré du fil sur
   *  « Annuler » (la demande reste dans la saisie, rien n’est renvoyé). */
  retirerSiAnnule?: { conversationId: string; messageId: string; bulle?: string };
  dossier?: AccordDossier;
  // Revue Soso : la finalité fait partie de la demande. Un accord donné pour
  // les messages ne vaut pas pour l'envoi de documents.
  purpose: CloudPurpose;
  // B-1158 : destination d'accord (fournisseur, ou « ollama-cloud »).
  provider: string;
  providerLabel: string;
  dataCategories: string[];
}

type RepriseMemoire = { message: string; id: string; conversationId: string; bulle?: string; mail?: ReturnType<typeof selectionMail> };

// L’attente suit la bulle d’origine pendant la session. Ni les pièces ni
// l’accord ne sont sérialisés. Retirer la bulle libère aussi cette attente.
const accordsParMessage = new WeakMap<Message, {
  accord: PendingCloudConsent; reprise: RepriseMemoire; fichiers: AttachedFile[];
}>();

interface AttachedFile extends DroppedFile {
  indexStatus: 'indexing' | 'ready' | 'error';
  indexError?: string;
  outsideWorkspace?: boolean;
  retryable?: boolean;
}


// US-007 : Indicateur de dernière sauvegarde
function SavedIndicator({ savedAt }: { savedAt: Date }) {
  const [label, setLabel] = useState('');

  useEffect(() => {
    const update = () => {
      const seconds = Math.floor((Date.now() - savedAt.getTime()) / 1000);
      if (seconds < 5) setLabel('Sauvegardé');
      else if (seconds < 60) setLabel(`Sauvegardé il y a ${seconds}s`);
      else setLabel(`Sauvegardé il y a ${Math.floor(seconds / 60)}min`);
    };
    update();
    const interval = setInterval(update, 5000);
    return () => clearInterval(interval);
  }, [savedAt]);

  return (
    <p className="text-xs text-text-muted">
      {label}
    </p>
  );
}

/** P-156 : libellés courts de l'effort, « Auto » n'est pas affiché. */
const LIBELLES_EFFORT: Record<string, string> = {
  low: 'effort faible',
  medium: 'effort moyen',
  high: 'effort élevé',
  max: 'effort maximal',
  xhigh: 'effort très élevé',
};

const LIBELLE_EFFORT_RETIRE = 'effort désactivé avec les outils';

/** Ce que la puce dit : l'effort transmis, retiré par les outils, ou non envoyé. */
function libelleEffortPuce(
  effortDemande: string | null,
  effortResolu: string | null | undefined,
  modele: string | null,
  outilsUtilises: boolean,
): string | null {
  if (!effortDemande || effortDemande === 'auto') return null;
  if (effortResolu === undefined) return LIBELLES_EFFORT[effortDemande] ?? null;
  if (effortResolu && modele && effortRetireParLesOutils(modele, outilsUtilises)) {
    return LIBELLE_EFFORT_RETIRE;
  }
  if (!effortResolu) return 'réglage non appliqué à ce modèle';
  return LIBELLES_EFFORT[effortResolu] ?? LIBELLES_EFFORT[effortResolu.toLowerCase()] ?? null;
}

function titreEffortPuce(texte: string): string {
  if (texte === 'réglage non appliqué à ce modèle') {
    return 'Ce réglage d’effort n’est pas envoyé à ce modèle';
  }
  if (texte === LIBELLE_EFFORT_RETIRE) {
    return 'Les outils de la conversation désactivent l’effort pour ce modèle.';
  }
  return 'Effort de raisonnement envoyé à ce modèle';
}

function actualiserLaSauvegardeDuFil() {
  useChatStore.setState((etat) => etat);
}

export function ChatInput({ onOpenCommandPalette, initialPrompt, initialSkillId, onInitialPromptConsumed, userCommands, demandeDeFocus = 0 }: ChatInputProps) {
  const [input, setInput] = useState('');
  const [includeMemory, setIncludeMemory] = useState(true);
  // P-061 : calculé une fois par saisie (audit 0.74 : trois parcours par rendu).
  const jetonsRates = useMemo(() => jetonsMalFormes(input), [input]);
  const [pendingSkillId, setPendingSkillId] = useState<string | undefined>(undefined);
  const [showSlashMenu, setShowSlashMenu] = useState(false);
  const [slashMenuIndex, setSlashMenuIndex] = useState(0);
  const [inputRect, setInputRect] = useState<DOMRect | null>(null);
  const [attachedFiles, setAttachedFiles] = useState<AttachedFile[]>([]);
  const [dossierCopie, setDossierCopie] = useState<WorkingDirectory | null>(null);
  const [erreurDossier, setErreurDossier] = useState<string | null>(null);
  const attachedPathsRef = useRef(new Set<string>());
  // Reflet de la liste courante : permet à removeFile de lire le fichier retiré
  // sans effet de bord dans l'updater de setState (double appel en StrictMode).
  const attachedFilesRef = useRef<AttachedFile[]>([]);
  attachedFilesRef.current = attachedFiles;
  // Chantier 4 Variables V1 : aperçu de résolution {nom} (debounced) et
  // confirmation par double-envoi quand des variables sont inconnues.
  const [variablesPreview, setVariablesPreview] = useState<VariablesPreview | null>(null);
  const unknownConfirmedRef = useRef(false);
  // P-049 : formulaire « Renseigner les variables » sous la puce ; chaque
  // aperçu est étiqueté par un compteur de requête, une réponse périmée est
  // ignorée et la confirmation de double-envoi se réarme quand l'aperçu change
  // (revue COCO, finding 2).
  const [formulaireVariablesOuvert, setFormulaireVariablesOuvert] = useState(false);
  const apercuRequeteRef = useRef(0);
  const rafraichirApercu = useCallback(async (texte: string) => {
    const requete = ++apercuRequeteRef.current;
    try {
      const apercu = await previewVariables(texte);
      if (apercuRequeteRef.current !== requete) return;
      unknownConfirmedRef.current = false;
      setVariablesPreview(apercu);
    } catch {
      if (apercuRequeteRef.current !== requete) return;
      setVariablesPreview(null);
    }
  }, []);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  // B-1514 : la génération affichée, annoncée par le flux, et la demande
  // d'arrêt encore en vol. L'arrêt vise cette génération précise ; la file
  // attend que la demande soit traitée avant de partir.
  const envoiEnPreparationRef = useRef(false);
  // Plan 0.91, point 13 : le texte de l'envoi en cours tant qu'il reste dans
  // le champ (avant le premier octet du flux). Un second appel pour ce même
  // texte (seconde Entrée, double clic, file rejouée par un double montage)
  // ne le remet pas en file : il serait reparti à la fin de la réponse.
  const texteEnVolRef = useRef<string | null>(null);
  const generationEnCoursRef = useRef<string | null>(null);
  const annulationEnVolRef = useRef<Promise<unknown> | null>(null);
  const showKeyboardHints = useAccessibilityStore((state) => state.showKeyboardHints);

  const {
    addMessage,
    removeMessage,
    updateMessage,
    setMessageEntities,
    setMessageMetadata,
    setMessageSkillFile,
    setStreaming,
    isStreaming,
    currentConversationId,
    currentConversation,
    updateConversationId,
    deleteConversation,
    queuedPrompt,
    setQueuedPrompt,
  } = useChatStore();
  const { connectionState, lastPing, setActivity } = useStatusStore();
  const openSettings = usePanelStore((state) => state.openSettings);
  // B-202 : quand les Paramètres sont déjà ouverts, le bandeau ne propose pas
  // de les « ouvrir » une seconde fois.
  const reglagesDejaOuverts = usePanelStore((state) => state.showSettings);

  // US-007 : Autosave brouillon
  const { saveDraft, restoreDraft, clearDraft, retrySave, lastSavedAt, draftError } = useAutosave(
    currentConversation()?.ephemeral ? null : currentConversationId, actualiserLaSauvegardeDuFil,
  );

  const peutContacterLeMoteur = connectionState === 'connected' || (connectionState === 'slow' && Boolean(lastPing));
  const isOffline = !peutContacterLeMoteur;
  const hasQueuedPrompt = queuedPrompt !== null;

  // F-12 : modèle LLM actif + sélecteur rapide
  const [currentModel, setCurrentModel] = useState<string | null>(null);
  const [currentProvider, setCurrentProvider] = useState<LLMProvider | null>(null);
  const [consentProvider, setConsentProvider] = useState<string | null | undefined>(undefined);
  const [consentLabel, setConsentLabel] = useState<string | null>(null);
  const destinationAccord = consentProvider !== undefined ? consentProvider : fournisseurDAccord(currentProvider, currentModel);
  const [pendingCloudConsent, setPendingCloudConsent] = useState<PendingCloudConsent | null>(null);
  // Mémorise le FOURNISSEUR accordé dans la session : changer de fournisseur
  // redemande un accord (consentement par fournisseur, revue 0.40).
  const cloudConsentGrantedRef = useRef<string | null>(null);
  const repriseMemoireRef = useRef<RepriseMemoire | null>(null);
  const [repriseFournisseur, setRepriseFournisseur] = useState<RepriseFournisseur | null>(null);
  const repriseActive = repriseFournisseur?.conversationId === currentConversationId
    && repriseFournisseur.message === input.trim() ? repriseFournisseur : null;

  useEffect(() => {
    if (!repriseFournisseur?.disponibleÀ) return;
    const minuteur = window.setTimeout(() => {
      setRepriseFournisseur((reprise) => reprise === repriseFournisseur ? { ...reprise, disponibleÀ: 0 } : reprise);
    }, Math.max(0, repriseFournisseur.disponibleÀ - Date.now()));
    return () => window.clearTimeout(minuteur);
  }, [repriseFournisseur]);
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  // P-156 : l'effort choisi dans Paramètres se lit dans la puce du modèle.
  const [currentEffort, setCurrentEffort] = useState<string | null>(null);
  const [effortResolu, setEffortResolu] = useState<string | null | undefined>(undefined);
  const [modelAvailable, setModelAvailable] = useState<boolean | null>(null);
  const [modelChangeError, setModelChangeError] = useState<string | null>(null);
  const [failedModel, setFailedModel] = useState<string | null>(null);
  const modelChecking = modelAvailable === null;
  const modelUnavailable = modelAvailable === false;
  const composeurBloque = isOffline || hasQueuedPrompt || modelChecking;
  const isDisabled = composeurBloque || modelUnavailable;
  const dernierMessage = currentConversation()?.messages.at(-1);
  const dossierÀNommer = dernierMessage?.gesteLocal
    && dernierMessage.content.endsWith('Quel nom veux-tu donner au dossier ?');
  const dossierÀPlacer = dernierMessage?.gesteLocal && dernierMessage.content === DEMANDE_LIEU;
  const texteSeul = attachedFiles.length === 0 && !pendingSkillId;
  const envoiLocal = texteSeul && demandeLocale(input, dossierÀNommer, dossierÀPlacer);
  const cibleEcriture = texteSeul && !hasVariableTokens(input) ? cibleEcritureAbsolue(input) : null;
  const [cibleAvecModele, setCibleAvecModele] = useState<string | null>(null);
  const localPossible = envoiLocal || (cibleEcriture !== null && cibleEcriture !== cibleAvecModele);
  const montrerAbsenceDeModele = modelUnavailable && !localPossible
    && (Boolean(input.trim()) || !dernierMessage?.gesteLocal);
  // B-1174 : même règle que la bulle (B-1156) : Ollama Cloud part chez ollama.com.
  const ollamaCloud = currentProvider === 'ollama' && !!currentModel && estModeleOllamaCloud(currentModel);
  const traitementLocal = currentProvider === 'ollama' && destinationAccord === null;
  // Ce composeur envoie les outils à chaque message. Le mini-chat les coupe et n'a pas cette puce.
  const texteEffort = libelleEffortPuce(currentEffort, effortResolu, currentModel, true);

  const [choixMistralFait, setChoixMistralFait] = useState(false);
  const [attenteMistral, setAttenteMistral] = useState<{
    modele: string; brouillon: string; fil: string | null; fichiers: AttachedFile[];
    recherche?: boolean; dossier?: AccordDossier;
  } | null>(null);
  const repriseMistral = useRef<typeof attenteMistral>(null);
  const preversion = preversionMistral(currentProvider, currentModel, choixMistralFait);

  const lectureModele = useRef(0);
  const appliquerModele = useCallback((cfg: LLMConfig) => {
    setChoixMistralFait(cfg.choix_mistral_fait === true);
    setCurrentModel(cfg.model);
    setCurrentProvider(cfg.provider);
    setConsentProvider(cfg.consent_provider);
    setConsentLabel(cfg.consent_label ?? null);
    // B-1174 : un modèle Ollama Cloud ne compte pas comme local pour le fil.
    useChatStore.getState().setFournisseurCourant(
      cfg.provider === 'ollama' && (cfg.consent_provider || (cfg.model && estModeleOllamaCloud(cfg.model)))
        ? FOURNISSEUR_OLLAMA_CLOUD
        : cfg.provider ?? null,
    );
    setAvailableModels(cfg.available_models || []);
    setModelAvailable(cfg.available !== false);
    setCurrentEffort(cfg.effort ?? null);
    setEffortResolu(cfg.effort_resolu);
  }, []);

  const loadLLMConfig = useCallback((evenement?: Event) => {
    const numero = ++lectureModele.current;
    // Un retour tardif ne doit pas rétablir la préversion après le choix.
    if (evenement instanceof CustomEvent && evenement.detail?.choix_mistral_fait) {
      appliquerModele(evenement.detail);
      return;
    }
    if (evenement) setModelAvailable(null);
    getLLMConfig()
      .then((cfg) => { if (numero === lectureModele.current) appliquerModele(cfg); })
      .catch(() => { if (numero === lectureModele.current) setModelAvailable(false); });
  }, [appliquerModele]);

  useEffect(() => {
    loadLLMConfig();
  }, [loadLLMConfig]);

  // Revue Soso : le cache de session est nécessaire (le stockage local peut
  // être indisponible), mais il doit céder devant une révocation faite dans les
  // réglages pendant que le chat reste ouvert.
  useEffect(() => {
    const oublier = (event: Event) => {
      cloudConsentGrantedRef.current = null;
      const purpose = (event as CustomEvent<{ purpose?: string }>).detail?.purpose;
      if (!purpose || purpose === 'llm' || purpose === 'documents') arreterLaReponse();
    };
    window.addEventListener(CLOUD_CONSENT_REVOKED_EVENT, oublier);
    return () => window.removeEventListener(CLOUD_CONSENT_REVOKED_EVENT, oublier);
  }, []);

  // Écouter les changements de config LLM depuis Settings
  useEffect(() => {
    window.addEventListener('therese:llm-config-changed', loadLLMConfig);
    return () => window.removeEventListener('therese:llm-config-changed', loadLLMConfig);
  }, [loadLLMConfig]);

  const handleModelChange = useCallback(async (newModel: string) => {
    if (!currentProvider || newModel === currentModel) return;
    setModelChangeError(null);
    setModelAvailable(null);
    try {
      const cfg = await setLLMConfig(currentProvider, newModel);
      appliquerModele(cfg);
      setFailedModel(null);
      window.dispatchEvent(new Event('therese:llm-config-changed'));
    } catch (reason) {
      setModelAvailable(modelAvailable);
      setFailedModel(newModel);
      setModelChangeError(reason instanceof Error ? reason.message : 'Le modèle n’a pas pu être changé.');
    }
  }, [currentProvider, currentModel, appliquerModele, modelAvailable]);

  // B-113 : le texte fantôme prédictif a été retiré. Le hook s'auto-désarmait
  // par une constante depuis juillet (route /api/chat/complete inexistante) et
  // laissait quatre branches mortes dans ce composeur.

  // File drop handling (with deduplication)
  // BUG-155 : une indexation en cours doit pouvoir être interrompue. Un
  // contrôleur par chemin, annulé au retrait de la pièce jointe et au
  // démontage : sans lui, un gros document continuait de tourner côté backend
  // et le seul recours de l'utilisateur était de fermer THÉRÈSE.
  const indexControllersRef = useRef<Map<string, AbortController>>(new Map());

  const cancelIndexation = useCallback((path: string) => {
    const controller = indexControllersRef.current.get(path);
    if (controller) {
      controller.abort();
      indexControllersRef.current.delete(path);
    }
  }, []);

  useEffect(() => {
    const controllers = indexControllersRef.current;
    return () => {
      for (const controller of controllers.values()) controller.abort();
      controllers.clear();
    };
  }, []);

  const verifierDossierCopie = useCallback(async (signal?: AbortSignal) => {
    try {
      const dossier = await getWorkingDirectory();
      if (signal?.aborted) return;
      setDossierCopie(dossier);
      setErreurDossier(null);
      return dossier;
    } catch {
      if (signal?.aborted) return;
      setDossierCopie(null);
      setErreurDossier('Je n’ai pas pu vérifier où copier ce fichier.');
    }
  }, []);

  const indexAttachment = useCallback(async (path: string) => {
    const controller = new AbortController();
    indexControllersRef.current.get(path)?.abort();
    indexControllersRef.current.set(path, controller);
    setAttachedFiles((current) => current.map((file) => (
      file.path === path ? { ...file, indexStatus: 'indexing', indexError: undefined } : file
    )));
    try {
      // Le document appartient au brouillon jusqu'à l'envoi, même dans un
      // fil déjà enregistré. Le moteur applique alors le périmètre du fil.
      const indexation = await indexFile(path, controller.signal, undefined, true);
      if (controller.signal.aborted) return;
      if (indexation?.chunk_count === 0) {
        setAttachedFiles((current) => current.map((file) => file.path === path ? {
          ...file, indexStatus: 'error', retryable: false,
          indexError: 'Aucun texte exploitable. Pour un PDF scanné, joins une version avec du texte sélectionnable ou des images JPEG ou PNG avec un modèle capable de les lire.',
        } : file));
        return;
      }
      setAttachedFiles((current) => current.map((file) => (
        file.path === path ? { ...file, indexStatus: 'ready', indexError: undefined } : file
      )));
    } catch (reason) {
      // Un abandon volontaire n'est pas un échec : la pièce jointe a été
      // retirée (ou le composant démonté), il n'y a rien à signaler.
      if (controller.signal.aborted || (reason as Error)?.name === 'AbortError') return;
      const outsideWorkspace = reason instanceof Error && reason.message.includes('hors des dossiers choisis');
      if (outsideWorkspace) {
        await verifierDossierCopie(controller.signal);
        if (controller.signal.aborted) return;
      }
      setAttachedFiles((current) => current.map((file) => (
        file.path === path
          ? {
              ...file,
              indexStatus: 'error',
              indexError: reason instanceof Error ? reason.message : 'Indexation impossible.',
              outsideWorkspace,
              retryable: !(reason instanceof ApiError && [400, 403, 404, 413, 422].includes(reason.status)) && !outsideWorkspace,
            }
          : file
      )));
    } finally {
      if (indexControllersRef.current.get(path) === controller) {
        indexControllersRef.current.delete(path);
      }
    }
  }, [verifierDossierCopie]);

  const copiesEnCours = useRef(new Set<string>());
  const confirmerCopie = useCallback(async (file: AttachedFile) => {
    if (copiesEnCours.current.has(file.path)) return;
    copiesEnCours.current.add(file.path);
    try {
      if (dossierCopie?.path) {
        // Un choix fait ailleurs depuis l’affichage demande un nouvel accord.
        const actuel = await verifierDossierCopie();
        if (!attachedPathsRef.current.has(file.path) || !actuel?.exists || actuel.path !== dossierCopie.path) return;
      }
      const copie = await copyToWorkingDirectory(file.path);
      if (!attachedPathsRef.current.has(file.path)) return;
      attachedPathsRef.current.delete(file.path);
      attachedPathsRef.current.add(copie.path);
      setAttachedFiles((current) => current.map((f) => f.path === file.path
        ? { ...f, path: copie.path, name: copie.path.split(/[\\/]/).pop() || f.name, outsideWorkspace: false, indexError: undefined, indexStatus: 'indexing' } : f));
      await indexAttachment(copie.path);
    } catch (reason) {
      setAttachedFiles((current) => current.map((f) => f.path === file.path
        ? { ...f, outsideWorkspace: false, retryable: false, indexError: reason instanceof Error ? reason.message : 'Copie impossible.' } : f));
    } finally {
      copiesEnCours.current.delete(file.path);
    }
  }, [dossierCopie, indexAttachment, verifierDossierCopie]);

  const handleFilesDropped = useCallback(async (files: DroppedFile[]) => {
    const newFiles = files.filter((file) => {
      if (attachedPathsRef.current.has(file.path)) return false;
      attachedPathsRef.current.add(file.path);
      return true;
    });
    if (newFiles.length === 0) return;
    // 31/08 : une image ne part pas à l'indexation. Elle est prête tout de
    // suite, et le backend la posera sur le message pour la MONTRER au modèle.
    setAttachedFiles((current) => [
      ...current,
      ...newFiles.map((file): AttachedFile => ({
        ...file,
        indexStatus: estUneImage(file.path) ? 'ready' : 'indexing',
      })),
    ]);
    await Promise.all(
      newFiles
        .filter((file) => !estUneImage(file.path))
        .map((file) => indexAttachment(file.path)),
    );
  }, [indexAttachment]);

  const { isDragging } = useFileDrop({
    onDrop: handleFilesDropped,
    disabled: isDisabled,
  });

  // L’ouverture du micro précède l’écoute. L’envoi attend aussi la transcription.
  const [microActif, setMicroActif] = useState(false);
  const [dicteeOccupee, setDicteeOccupee] = useState(false);
  const dicteeEnCours = microActif || dicteeOccupee;
  const handleTranscript = useCallback((text: string) => {
    // La personne peut continuer à écrire pendant la transcription.
    const champ = textareaRef.current;
    if (!champ) return;
    const debut = champ.value.trim();
    const message = debut ? `${debut} ${text}` : text;
    setInput(message);
    saveDraft(message);
    champ.focus();
    announceToScreenReader('Dictée ajoutée au message.');
    setVoiceError(null);
  }, [saveDraft]);

  const [voiceError, setVoiceError] = useState<string | null>(null);
  const handleVoiceError = useCallback((error: string) => {
    setVoiceError(error);
  }, []);

  // Remove attached file
  const removeFile = useCallback((index: number) => {
    const removed = attachedFilesRef.current[index];
    if (removed) {
      attachedPathsRef.current.delete(removed.path);
      cancelIndexation(removed.path); // BUG-155 : couper le traitement en cours
    }
    setAttachedFiles((current) => current.filter((_, currentIndex) => currentIndex !== index));
  }, [cancelIndexation]);

  const [avisSelecteurFichier, setAvisSelecteurFichier] = useState<string | null>(null);
  const selecteurFichierOuvert = useRef(false);

  const choisirDossierCopie = useCallback(async (fichier: string) => {
    if (selecteurFichierOuvert.current) return;
    selecteurFichierOuvert.current = true;
    setErreurDossier(null);
    try {
      const choix = await open({ title: 'Choisir mon dossier de travail', directory: true, multiple: false });
      if (!choix || typeof choix !== 'string' || !attachedPathsRef.current.has(fichier)) return;
      setDossierCopie(await setWorkingDirectory(choix));
    } catch (erreur) {
      setErreurDossier(erreur instanceof Error ? erreur.message : 'Choisis un autre dossier de travail.');
    } finally {
      selecteurFichierOuvert.current = false;
    }
  }, []);

  const handleAttachClick = useCallback(async () => {
    if (isDisabled || selecteurFichierOuvert.current) return;
    // L’indexation du chat demande un chemin accessible au moteur.
    if (!isTauri()) {
      setAvisSelecteurFichier('Pour joindre un fichier au chat, ouvre l’application de bureau THÉRÈSE. Dans le navigateur, tu peux ajouter un fichier à un projet.');
      return;
    }

    selecteurFichierOuvert.current = true;
    setAvisSelecteurFichier(null);
    try {
      const dossier = await getWorkingDirectory().catch(() => null);
      const selected = await open({
        title: 'Joindre un fichier',
        defaultPath: dossier?.path || undefined,
        multiple: true,
        // Revue du 13/08/2026 : ces filtres étaient une TROISIÈME liste, encore
        // différente de celle du serveur et de celle de l'explorateur. Le
        // filtre « Images » était le plus trompeur : aucune image n'est
        // indexable, la pré-indexation échouait donc sans que la cause soit
        // affichée. « Tous les fichiers » reste, pour ne pas empêcher un
        // essai — le refus, lui, sera clair.
        filters: [
          ...FILTRES_SELECTEUR.map((f) => ({ name: f.name, extensions: [...f.extensions] })),
          {
            name: 'Tous les fichiers',
            extensions: ['*'],
          },
        ],
      });

      if (selected) {
        const paths = Array.isArray(selected) ? selected : [selected];
        const files: DroppedFile[] = paths.map((path) => ({
          path,
          name: path.split(/[/\\]/).pop() || path,
        }));
        handleFilesDropped(files);
      }
    } catch {
      setAvisSelecteurFichier('Impossible d’ouvrir le sélecteur de fichiers. Réessaie ou dépose le fichier dans le chat.');
    } finally {
      selecteurFichierOuvert.current = false;
    }
  }, [isDisabled, handleFilesDropped]);

  // Update input rect for menu positioning
  useEffect(() => {
    if (containerRef.current && showSlashMenu) {
      setInputRect(containerRef.current.getBoundingClientRect());
    }
  }, [showSlashMenu]);

  // Detect slash commands
  useEffect(() => {
    const shouldShow = detectSlashCommand(input);
    setShowSlashMenu(shouldShow);
    if (shouldShow) {
      setSlashMenuIndex(0);
    }
  }, [input]);

  // Auto-resize textarea
  const handleInput = useCallback((e: ChangeEvent<HTMLTextAreaElement>) => {
    const textarea = e.target;
    setInput(textarea.value);
    setCibleAvecModele(null);

    // US-007 : Autosave brouillon (debounced)
    saveDraft(textarea.value);

    // Reset height to calculate new height
    textarea.style.height = 'auto';
    const lineHeight = 24;
    const maxHeight = lineHeight * MAX_ROWS;
    const newHeight = Math.min(textarea.scrollHeight, maxHeight);
    textarea.style.height = `${newHeight}px`;
  }, [saveDraft]);

  useEffect(() => {
    unknownConfirmedRef.current = false;
    if (!hasVariableTokens(input)) {
      apercuRequeteRef.current += 1;
      setVariablesPreview(null);
      setFormulaireVariablesOuvert(false);
      return;
    }
    const handle = window.setTimeout(() => { void rafraichirApercu(input); }, 350);
    return () => window.clearTimeout(handle);
  }, [input, rafraichirApercu]);

  // B-634 : sélectionne, dans le composeur, le premier jeton {…} encore
  // inconnu (dans l'ordre du texte), pour que l'utilisateur le remplace.
  const selectionnerPremierJetonInconnu = useCallback(() => {
    const zone = textareaRef.current;
    if (!zone || !variablesPreview) return;
    let cible: { debut: number; fin: number } | null = null;
    for (const nom of variablesPreview.unknown) {
      const jeton = `{${nom}}`;
      const index = input.indexOf(jeton);
      if (index >= 0 && (!cible || index < cible.debut)) {
        cible = { debut: index, fin: index + jeton.length };
      }
    }
    zone.focus();
    if (cible) zone.setSelectionRange(cible.debut, cible.fin);
  }, [input, variablesPreview]);

  const sendMessage = useCallback(async (dossier?: AccordDossier) => {
    if (dicteeEnCours) return;
    const trimmed = input.trim();
    if (dossier && (
      isStreaming || attachedFiles.length > 0
      || dossier.conversationId !== useChatStore.getState().currentConversationId
      || (textareaRef.current?.value ?? input) !== dossier.brouillon
    )) return;
    if (!trimmed || isOffline || (modelAvailable !== true && (dossier || !localPossible))) return;
    if (attachedFiles.some((file) => file.indexStatus !== 'ready')) return;
    if (repriseActive && Date.now() < repriseActive.disponibleÀ) return;

    // Detection {{action: agent_id}} -> rediriger vers le panneau Actions
    const actionMatch = dossier ? null : trimmed.match(/\{\{action\s*:\s*([a-zA-Z0-9_-]+)\s*\}\}/i);
    if (actionMatch) {
      const agentId = actionMatch[1];
      const actionsStore = useActionsStore.getState();
      // Charger les agents si pas encore fait
      if (actionsStore.agents.length === 0) {
        await actionsStore.loadAgents();
      }
      const agent = useActionsStore.getState().agents.find((a) => a.id === agentId);
      if (agent) {
        setInput('');
        clearDraft(); // B-1525 : le texte quitte le champ (B-1509).
        // P-051 : la fiche confirme, même sans paramètre.
        useActionsStore.getState().ouvrirLaFicheAgent(agent);
        return;
      }
    }

    // Variables inconnues : premier envoi = avertissement local, second =
    // envoi tel quel (les tokens inconnus restent littéraux côté backend).
    if (
      variablesPreview &&
      variablesPreview.unknown.length > 0 &&
      !unknownConfirmedRef.current
    ) {
      unknownConfirmedRef.current = true;
      useStatusStore.getState().addNotification({
        type: 'warning',
        title: 'Variables inconnues',
        message: `${variablesPreview.unknown.map((n) => `{${n}}`).join(', ')} : `
          + 'inconnue(s), le texte partira tel quel. Renvoie pour confirmer.',
      });
      return;
    }
    unknownConfirmedRef.current = false;

    // Point 13 (0.91) : ce texte est déjà en train de partir ; le champ le
    // montre encore parce que le premier octet n'est pas arrivé.
    if (texteEnVolRef.current !== null && texteEnVolRef.current === trimmed) return;

    // Si streaming en cours, mettre en file d'attente (1 seul)
    if (isStreaming) {
      setQueuedPrompt(trimmed);
      setInput('');
      // B-1509 : le brouillon s'efface quand son texte quitte le champ.
      clearDraft();
      if (textareaRef.current) textareaRef.current.style.height = 'auto';
      return;
    }

    // B-1595 : l'aperçu des variables (B-1530) se fait AVANT de passer en
    // réponse en cours ; deux Entrée ou un double clic pendant cette attente
    // envoyaient le message deux fois. Un seul envoi en préparation à la fois.
    if (envoiEnPreparationRef.current) return;
    envoiEnPreparationRef.current = true;
    texteEnVolRef.current = trimmed;
    try {
    await (async () => {
    const mailAuDepart = selectionMail();
    let envoyerLocalement = !dossier && envoiLocal;
    if (envoyerLocalement && modelAvailable === true && demandeDeSuivi(trimmed)) {
      // La boîte peut être branchée sans que le volet Mail ait été ouvert.
      // Aucun texte envoyé pour le vérifier. Le choix manuel reste possible en cas de panne.
      const boite = await getEmailAuthStatus().catch(() => null);
      if (textareaRef.current?.value !== input || attachedFilesRef.current.length > 0
        || currentConversationId !== useChatStore.getState().currentConversationId) return;
      envoyerLocalement = !boite?.connected;
    }
    if (!dossier && cibleEcriture && !envoyerLocalement) {
      const travail = await getWorkingDirectory().catch(() => null);
      if (textareaRef.current?.value !== input || attachedFilesRef.current.length > 0
        || currentConversationId !== useChatStore.getState().currentConversationId) return;
      envoyerLocalement = Boolean(travail?.exists && travail.path && cibleHorsDossier(cibleEcriture, travail.path));
      if (!envoyerLocalement && modelAvailable !== true) {
        setCibleAvecModele(cibleEcriture);
        return;
      }
    }
    if (!envoyerLocalement && preversion) {
      setAttenteMistral({ modele: preversion, brouillon: input, fil: currentConversationId, fichiers: attachedFiles, dossier });
      return;
    }
    // Sans accord documents, le moteur retire l'historique documentaire et
    // les anciennes pièces jointes. Seule une nouvelle lecture explicite
    // demande cet accord dans le composeur.
    // B-1521 : /fichier et /analyse lisent un fichier local et l'envoient au
    // modèle (même motif que le moteur, FILE_COMMAND_PATTERN) : c'est un envoi
    // de document, pas un simple message.
    const COMMANDE_DE_FICHIER = /^\/(fichier|analyse)\s+\S/im;
    let commandeDeFichier = !dossier && COMMANDE_DE_FICHIER.test(trimmed);
    // B-1530 : le moteur remplace les variables AVANT de lire les commandes ;
    // une variable qui porte « /fichier … » contournait l'accord. On teste
    // aussi le texte tel qu'il partira ; aperçu indisponible = texte saisi.
    if (!dossier && !commandeDeFichier && hasVariableTokens(trimmed)) {
      try {
        commandeDeFichier = COMMANDE_DE_FICHIER.test((await previewVariables(trimmed)).resolved ?? '');
      } catch {
        // Aperçu indisponible : le texte saisi fait foi, comme avant.
      }
    }
    const finaliteCloud: CloudPurpose =
      dossier || attachedFiles.length > 0 || commandeDeFichier
        ? 'documents'
        : 'llm';
    // B-1158 : l'accord porte sur la destination réelle ; un modèle Ollama
    // Cloud part chez ollama.com et le demande comme un fournisseur en ligne.
    const destinationMessage = destinationAccord;
    if (
      !envoyerLocalement && destinationMessage
      && cloudConsentGrantedRef.current !== `${finaliteCloud}:${destinationMessage}`
      && !hasCloudConsent(finaliteCloud, destinationMessage)
    ) {
      setPendingCloudConsent({
        action: 'message',
        dossier,
        ...(dossier ? { memoryOrigin: `${currentProvider}:${currentModel}` } : {}),
        purpose: finaliteCloud,
        provider: destinationMessage,
        providerLabel: consentLabel || libelleDuFournisseur(destinationMessage),
        dataCategories: dossier ? [
          'ton message et les passages pertinents de cette conversation',
          'ton profil et tes consignes personnelles, s’ils sont renseignés',
          'le texte extrait des fichiers du dossier que tu as confirmés pour cet envoi',
        ] : [
          ...responseDataCategories(true),
          'tes fiches mémoire utiles, renvoyées avec chaque échange où la mémoire est activée',
          MEMORY_CARDS_CATEGORY,
          // B-1515 : ils partent avec chaque message, dans le prompt système.
          'ton profil et tes consignes personnelles, s’ils sont renseignés',
          ...(attachedFiles.length > 0 || commandeDeFichier
            ? ['texte des documents joints ou lus par /fichier et /analyse, éventuellement tronqué']
            : []),
          ...(attachedFiles.length > 0
            ? ['ces documents peuvent être renvoyés aux tours suivants tant que ton accord documents reste actif pour ce fournisseur']
            : []),
        ],
      });
      return;
    }

    const repriseMemoire = repriseMemoireRef.current?.message === trimmed
      && repriseMemoireRef.current.conversationId === useChatStore.getState().currentConversationId
      ? repriseMemoireRef.current : null;
    const reprise = dossier || envoyerLocalement ? null : repriseMemoire ?? (repriseActive?.conversationId === useChatStore.getState().currentConversationId
      ? repriseActive : null);
    // Close slash menu if open
    setShowSlashMenu(false);

    // Build message content with file attachments
    // BUG-044 : capturer les paths AVANT le clear pour les envoyer au backend
    const sentFiles = attachedFiles;
    const filePaths = sentFiles.length > 0
      ? sentFiles.map((f) => f.path)
      : undefined;
    let messageContent = trimmed;
    if (sentFiles.length > 0) {
      const filesList = sentFiles.map((f) => f.name).join(', ');
      messageContent = `${trimmed}\n\n[Fichiers joints: ${filesList}]`;
    }

    // Un échange accepté à l'écran doit déjà être acquitté par le serveur.
    // Avant le premier octet SSE, le texte reste dans le composeur.
    if (!useChatStore.getState().currentConversationId) useChatStore.getState().createConversation();
    setStreaming(true);
    setActivity('thinking', 'Envoi en cours...');
    let assistantMessageId = '';
    let filEnvoi = useChatStore.getState().currentConversationId;
    let bulleUtilisateurId = reprise && 'bulle' in reprise ? reprise.bulle ?? '' : '';
    let refusFournisseur: RepriseFournisseur | null = null;
    const accepterMessage = () => {
      if (assistantMessageId) return;
      // Point 13 : le texte quitte le champ, un nouvel envoi redevient possible.
      texteEnVolRef.current = null;
      // Le premier événement peut arriver après le passage à un autre fil.
      // Les deux bulles appartiennent au fil qui a demandé cet envoi.
      // Le drapeau des pièces permet de redemander l’accord documentaire
      // en cas de changement de fournisseur sans recharger les messages.
      if (!reprise) bulleUtilisateurId = addMessage({
        role: 'user',
        content: messageContent,
        ...(sentFiles.length > 0 ? { hasAttachments: true } : {}),
      }, filEnvoi ?? undefined);
      if (useChatStore.getState().currentConversationId === filEnvoi) {
        window.dispatchEvent(new CustomEvent('therese:scroll-chat-bottom'));
        // La première carte peut arriver après le début du brouillon suivant.
        if (textareaRef.current?.value === input) {
          setInput('');
          clearDraft();
          textareaRef.current.style.height = 'auto';
        }
        if (sentFiles.length) {
          for (const file of sentFiles) attachedPathsRef.current.delete(file.path);
          setAttachedFiles(current => current.filter(file => !sentFiles.includes(file)));
        }
      }
      assistantMessageId = addMessage({
        role: 'assistant',
        content: '',
        isStreaming: true,
        ...(envoyerLocalement && { gesteLocal: true }),
      }, filEnvoi ?? undefined);
    };

    let accumulatedContent = '';
    let backendConversationId: string | null = null;

    // Streaming phrase-par-phrase : flush sur frontière naturelle (. ! ? \n\n)
    // ou timeout 800ms - plus fluide que le setInterval 300ms
    let displayedContent = '';
    let pendingChunk = '';
    const SENTENCE_ENDINGS = /[.!?]\s|[\n]{2}/;
    let bufferTimer: ReturnType<typeof setTimeout> | null = null;

    const flushToDisplay = () => {
      if (accumulatedContent !== displayedContent) {
        displayedContent = accumulatedContent;
        // US-010 : maintenir isStreaming pendant les flushs intermédiaires.
        // updateMessage force isStreaming:false par défaut -> dès la première
        // phrase, la bulle re-parsait tout le markdown à chaque chunk et le
        // curseur de streaming disparaissait.
        updateMessage(assistantMessageId, displayedContent, { isStreaming: true });
      }
      if (bufferTimer) { clearTimeout(bufferTimer); bufferTimer = null; }
    };

    const stopBatching = () => {
      if (bufferTimer) { clearTimeout(bufferTimer); bufferTimer = null; }
    };

    // BUG-139 : navigation déterministe différée à la FIN du flux (revue
    // harmonisation F2 : déclarée hors du try pour être exécutée du finally,
    // y compris quand le flux se termine en erreur - la navigation reçue
    // reste valide).
    let pendingClientAction: StreamChunk | null = null;
    let accordMemoireEnAttente = false;
    try {
      // Un rattachement de projet peut être en train de persister CETTE
      // conversation : partir sans attendre enverrait le message sans
      // identifiant, le backend en créerait une seconde, et le projet
      // resterait sur celle que plus personne n'affiche.
      await attendrePersistance();
      // Only send conversation_id if it's synced with backend.
      // L'identifiant est relu DANS le store : celui du rendu date d'avant
      // l'attente, et le rattachement vient peut-être de le remplacer. Envoyer
      // l'ancien, c'est un identifiant que le serveur ne connaît pas.
      const conversation = currentConversation();
      if (conversation?.id !== filEnvoi && useChatStore.getState().conversations.some(c => c.id === filEnvoi)) return;
      const idCourant = conversation?.id ?? currentConversationId;
      // Revue 30/08 : si l'envoi part AVANT le rattachement, partir sans id
      // faisait créer une seconde conversation. On persiste ici, le
      // rattachement attend la même promesse.
      let syncedConversationId = conversation?.synced ? idCourant : undefined;
      if (conversation && !conversation.ephemeral && idCourant) {
        syncedConversationId = await assurerConversationPersistee(idCourant);
      }
      let idDeLaCarte = syncedConversationId ?? idCourant;
      filEnvoi = idDeLaCarte;
      // 0.90.2 : les cartes nées de cet envoi retirent celles des envois précédents.
      const tourEcran = prochainTourEcran();

      if (dossier && syncedConversationId !== dossier.conversationId) return;

      // Stream response from backend (inclure skill_id si provient des guided prompts)
      const controller = new AbortController();
      abortRef.current = controller;
      // L’accord reprend la sélection du premier envoi, même si le volet a changé entre-temps.
      const mail = repriseMemoire?.mail ?? mailAuDepart;
      const agendaEcran = useCalendarStore.getState().currentCalendarId;
      const stream = streamMessage({
        message: trimmed,
        conversation_id: syncedConversationId || undefined,
        include_memory: dossier ? false : includeMemory,
        memory_card_grants: dossier ? [] : memoryCardGrantsForRequest(),
        memory_card_purpose: finaliteCloud,
        ...(reprise ? { resume_message_id: reprise.id } : {}),
        stream: true,
        ...(envoyerLocalement && { locale_seulement: true }),
        ...(!dossier && pendingSkillId && { skill_id: pendingSkillId }),
        ...(dossier && { dossier_apercu_id: dossier.id, dossier_confirme: true }),
        ...(filePaths && { file_paths: filePaths }),
        // Finding 1-2 (30/08) : le compte / l'agenda de l'écran. Sans eux
        // le backend refuse s'il y en a plusieurs, plutôt que de parler au
        // premier de la table.
        ...mail,
        ...(agendaEcran ? { calendar_id: agendaEcran } : {}),
        // Point 17 quinquies (0.91) : le dossier ouvert dans le volet Fichiers.
        ...champsDuVoletFichiers(),
      }, controller.signal);
      // Consommer le skillId après envoi
      setPendingSkillId(undefined);

      for await (const chunk of stream) {
        accepterMessage();
        // Capture the backend conversation ID from the first chunk
        if (chunk.conversation_id && !backendConversationId) {
          backendConversationId = chunk.conversation_id;
          // Une conversation persistée entre-temps (rattachement d'un projet)
          // a DÉJÀ son identité serveur : l'écraser laisserait le projet sur
          // une conversation que plus personne n'affiche.
          const dejaEnregistree = Boolean(
            useChatStore.getState().conversations.find((c) => c.id === idCourant)?.synced
          );
          if (
            doitAdopterIdentiteServeur(idCourant, backendConversationId, dejaEnregistree)
          ) {
            updateConversationId(idCourant!, backendConversationId);
            idDeLaCarte = backendConversationId;
          }
        }

        if (chunk.type === 'generation' && chunk.generation_id) {
          generationEnCoursRef.current = chunk.generation_id;
        }

        if (chunk.type === 'text') {
          // Accumulate content et flush sur frontière de phrase
          accumulatedContent += chunk.content;
          pendingChunk += chunk.content;
          setActivity('streaming', "En train d'écrire...");

          // Flush si fin de phrase détectée dans le nouveau contenu
          if (SENTENCE_ENDINGS.test(pendingChunk)) {
            pendingChunk = '';
            flushToDisplay();
          } else if (!bufferTimer) {
            // Timeout de sécurité : flush après 800ms max sans ponctuation
            bufferTimer = setTimeout(() => {
              pendingChunk = '';
              flushToDisplay();
            }, 800);
          }
        } else if (chunk.type === 'status') {
          // Status updates (file processing, tool execution start, etc.)
          setActivity('thinking', chunk.content || 'Traitement...');
          // 0.92 : le compte des étapes exécutées s'affiche sous la réponse en cours.
          if (chunk.compte) {
            updateMessage(assistantMessageId, accumulatedContent, { isStreaming: true, compteEtapes: chunk.compte });
          }
        } else if (chunk.type === 'tool_result') {
          // Tool execution result - show in activity indicator
          setActivity('thinking', `🔧 ${chunk.content || 'Outil exécuté'}`);
        } else if (chunk.type === 'memory_consent_required' && chunk.demande_partie && chunk.provider) {
          // 0.91 (Nadia) : la demande est partie et sa carte est affichée ; le
          // fil continue, la saisie reste vide, seule la fiche attend l’accord.
          setPendingCloudConsent({ action: 'accord-seul', purpose: chunk.purpose ?? 'llm',
            provider: chunk.provider, providerLabel: libelleDuFournisseur(chunk.provider),
            memoryOrigin: `${currentProvider}:${currentModel}`,
            explication: EXPLICATION_FICHE_APRES_CARTE,
            dataCategories: [...responseDataCategories(),
              'tes fiches mémoire utiles avec chaque échange où la mémoire est activée',
              'ton profil et tes consignes personnelles, s’ils sont renseignés',
              MEMORY_CARDS_CATEGORY] });
        } else if (chunk.type === 'memory_consent_required' && chunk.provider && chunk.message_id && chunk.conversation_id) {
          accordMemoireEnAttente = true;
          const source = useChatStore.getState().conversations
            .find(c => c.id === chunk.conversation_id)?.messages.find(m => m.id === bulleUtilisateurId);
          const repriseEnAttente = { message: trimmed, id: chunk.message_id, conversationId: chunk.conversation_id,
            bulle: bulleUtilisateurId || undefined, mail };
          const service = consentLabel || libelleDuFournisseur(chunk.provider);
          const accord: PendingCloudConsent = { action: 'message', purpose: chunk.purpose ?? 'llm',
            pieceRecue: chunk.piece_recue,
            provider: chunk.provider, providerLabel: service,
            memoryOrigin: `${currentProvider}:${currentModel}`,
            retirerSiAnnule: { conversationId: chunk.conversation_id, messageId: chunk.message_id,
              bulle: bulleUtilisateurId || undefined },
            explication: chunk.piece_recue
              ? `Ta demande est déjà partie chez ${service}, sans la pièce. Avec ton accord, je la renvoie pour lire la pièce jointe sans en garder de copie. Tu peux retirer cet accord dans Paramètres. Si tu annules, ta demande reste dans la saisie.`
              : chunk.demande_envoyee
              ? explicationFicheDemandeEnvoyee(libelleDuFournisseur(chunk.provider))
              : EXPLICATION_ACCORD_FICHES,
            dataCategories: chunk.piece_recue ? [
              ...responseDataCategories(),
              'ton profil et tes consignes personnelles, s’ils sont renseignés',
              'le texte de la pièce jointe reçue par mail, éventuellement tronqué',
            ] : [...responseDataCategories(),
              'tes fiches mémoire utiles avec chaque échange où la mémoire est activée',
              'ton profil et tes consignes personnelles, s’ils sont renseignés',
              ...(chunk.purpose === 'documents'
                ? ['texte des documents joints ou relus à chaque message, éventuellement tronqué']
                : []),
              MEMORY_CARDS_CATEGORY] };
          if (source) accordsParMessage.set(source, { accord, reprise: repriseEnAttente, fichiers: sentFiles });
          if (useChatStore.getState().currentConversationId === chunk.conversation_id) {
            repriseMemoireRef.current = repriseEnAttente;
            setInput(trimmed);
            // B-1837 : remettre les pièces du premier envoi pour la reprise.
            setAttachedFiles((current) => {
              const fichiers = current.length > 0 ? current : sentFiles;
              for (const file of fichiers) attachedPathsRef.current.add(file.path);
              return fichiers;
            });
            setPendingCloudConsent(accord);
          }
          removeMessage(assistantMessageId);
        } else if (chunk.type === 'notice' && chunk.content) {
          // Tour 11 (relecture 10) : un avis système est rangé à part. Il
          // n'entre jamais dans le contenu copié, exporté ou mis en fichier.
          const message = useChatStore.getState().currentConversation()?.messages.find(m => m.id === assistantMessageId);
          updateMessage(assistantMessageId, accumulatedContent, {
            isStreaming: true,
            ...(chunk.temporaire === true
              ? { avisAttente: chunk.content }
              : { avis: [...(message?.avis ?? []), chunk.content] }),
          });
        } else if (chunk.type === 'memory_receipt' && chunk.receipt) {
          notifyMemoryChange();
          const message = useChatStore.getState().currentConversation()?.messages.find(m => m.id === assistantMessageId);
          updateMessage(assistantMessageId, accumulatedContent, {
            isStreaming: true, memoryReceipts: [...(message?.memoryReceipts ?? []), chunk.receipt],
          });
        } else if (chunk.type === 'entities_detected' && chunk.entities) {
          // Entities detected - attach to the assistant message
          setMessageEntities(assistantMessageId, chunk.entities);
        } else if (chunk.type === 'skill_file' && chunk.skill_file) {
          // BUG-093 : Fichier généré automatiquement par un skill détecté.
          // BUG-131 : on attache le fichier au message (bouton de téléchargement
          // réel via downloadSkillFile) au lieu d'un lien markdown avec une URL
          // relative `/api/skills/download/...`, morte dans l'app desktop Tauri.
          const sf = chunk.skill_file;
          setMessageSkillFile(assistantMessageId, {
            skill_id: sf.skill_id,
            file_id: sf.file_id,
            file_name: sf.file_name,
            file_size: sf.file_size,
            format: sf.format,
            gabarit_standard: sf.gabarit_standard,
            rien_ne_manque: sf.rien_ne_manque,
            avertissement: sf.avertissement,
            local_dir: sf.local_dir,
          });
        } else if (chunk.type === 'client_action') {
          // Actions déterministes (tranche 1a) : le backend a résolu un
          // message-action pur ({action: ouvrir email}) - exécution locale
          // via le registre d'actions, aucun LLM impliqué.
          // BUG-139 : STASH, exécution après la fin du flux - le chunk arrive
          // avant `done`, or la coque refuse de changer de vue pendant un
          // stream (« Arrête la réponse avant de changer de vue »).
          pendingClientAction = chunk;
        } else if (chunk.type === 'skill_file_error') {
          // Fichiers générés visibles (10/07) : un échec de génération ne
          // reste plus silencieux (avant : logs backend seulement, réponse
          // texte sans fichier ni explication).
          useStatusStore.getState().addNotification({
            type: 'error',
            title: 'Fichier non généré',
            message: chunk.content || 'La génération du fichier a échoué.',
          });
        } else if (chunk.type === 'confirmation_required' && chunk.confirmation && idDeLaCarte) {
          // US-002 : action sensible (envoi d'email) en attente de validation.
          // On affiche une carte de confirmation ; rien n'est exécuté sans clic.
          useToolConfirmationStore.getState().add({
            ...chunk.confirmation,
            conversationId: idDeLaCarte,
            tour: tourEcran,
            idMessageAvis: assistantMessageId,
          });
        } else if (chunk.type === 'done') {
          if (chunk.carte_locale) {
            const courant = useChatStore.getState().currentConversation()?.messages.find(m => m.id === assistantMessageId);
            updateMessage(assistantMessageId, courant?.content ?? accumulatedContent, { carteLocale: (chunk.carte_locale.type === 'point' || chunk.carte_locale.type === 'suivi')
              ? { ...chunk.carte_locale, message_id: chunk.message_id ?? undefined } : chunk.carte_locale, isStreaming: true });
          }
          if (chunk.memory_used?.length || chunk.references_dossier?.length) {
            const courant = useChatStore.getState().currentConversation()?.messages.find(m => m.id === assistantMessageId);
            updateMessage(assistantMessageId, courant?.content ?? accumulatedContent, {
              ...(chunk.memory_used?.length ? { memoryUsed: chunk.memory_used } : {}),
              ...(chunk.references_dossier?.length ? { referencesDossier: chunk.references_dossier } : {}),
              isStreaming: true,
            });
          }
          // Store usage and uncertainty metadata (US-ESC-02, US-ESC-01)
          if (chunk.usage || chunk.uncertainty || chunk.contexte) {
            setMessageMetadata(
              assistantMessageId,
              chunk.usage,
              chunk.uncertainty,
              chunk.contexte,
            );
          }
        } else if (chunk.type === 'warning') {
          // B-482 : avertissement de plafond (modèle hors grille, budget proche).
          useStatusStore.getState().addNotification({
            type: 'warning',
            title: 'Limite d’utilisation',
            message: chunk.content || 'Avertissement de plafond.',
          });
        } else if (chunk.type === 'error') {
          if (!dossier && chunk.message_id && chunk.conversation_id && typeof chunk.retry_after_seconds === 'number') {
            const délai = Math.min(chunk.retry_after_seconds, 2_147_483) * 1000;
            refusFournisseur = {
              id: chunk.message_id, conversationId: chunk.conversation_id, message: trimmed,
              explication: chunk.content, disponibleÀ: délai > 0 ? Date.now() + délai : 0,
            };
          }
          throw new Error(chunk.content || "Erreur lors de la génération");
        }
      }

      // Stop batching and do final update
      stopBatching();
      // Finalize the message (remove streaming flag)
      updateMessage(assistantMessageId, accumulatedContent);
      if (!accordMemoireEnAttente) repriseMemoireRef.current = null;
      setRepriseFournisseur((enAttente) => enAttente?.conversationId === backendConversationId ? null : enAttente);
    } catch (error) {
      // Stop batching on error
      stopBatching();
      // Interruption volontaire : afficher le texte déjà reçu
      if (error instanceof DOMException && error.name === 'AbortError') {
        // Revue harmonisation F2a : l'utilisateur a ARRÊTÉ la réponse - la
        // navigation reçue est annulée avec le reste, pas de vue surprise.
        // #125 : le message est déjà dans la conversation ; il ne revient pas
        // dans le composeur (ce n'est pas un échec d'envoi).
        pendingClientAction = null;
        updateMessage(assistantMessageId, accumulatedContent || '*(interrompu)*');
      } else {
        // Le message et ses pièces jointes restent modifiables/réessayables tant
        // que le backend n'a pas confirmé la fin du stream.
        // B-1510 : le message raté ne revient au champ et au brouillon que si
        // le champ est vide ; un texte tapé entre-temps n'est jamais écrasé.
        // Le champ fait foi : la conversation affichée est celle d'origine.
        const texteDuChamp = (textareaRef.current?.value ?? '').trim();
        if (!texteDuChamp || (refusFournisseur && texteDuChamp === trimmed)) {
          setInput(trimmed);
          saveDraft(trimmed);
        }
        setAttachedFiles((current) => {
          if (current.length > 0) return current;
          for (const file of sentFiles) attachedPathsRef.current.add(file.path);
          return sentFiles;
        });
        if (refusFournisseur) {
          removeMessage(assistantMessageId);
          setRepriseFournisseur(refusFournisseur);
          return;
        }
        console.error('Error sending message:', error);

        // BUG-070 : conversation fantôme → 404 persistant
        // Si le backend répond 404 "Conversation not found", la conversation locale
        // référence un ID supprimé. On la retire du store (sans appel API) pour
        // que le prochain message crée une nouvelle conversation propre.
        const isConversationGhost =
          error instanceof ApiError &&
          error.status === 404 &&
          typeof error.message === 'string' &&
          error.message.includes('Conversation not found');

        if (isConversationGhost && currentConversationId) {
          deleteConversation(currentConversationId);
        }

        // B-1395 : une coupure du flux ne montre plus le texte brut du navigateur.
        let errorMessage = messageDErreurDuFlux(error);
        if (isConversationGhost) {
          errorMessage = "La conversation n'existait plus sur le serveur. Un nouveau chat a été créé automatiquement. Tu peux renvoyer ton message.";
        } else if (dossier && error instanceof ApiError) {
          if (error.status === 409) errorMessage = error.message;
          else if (error.status >= 500) errorMessage = 'L’analyse du dossier est indisponible. Réessaie dans un instant.';
        }

        // Une réponse peut s’arrêter après les premiers mots, quel que soit le service : le texte déjà lu ne s’efface pas de l’écran.
        if (accumulatedContent.trim() && !isConversationGhost) {
          errorMessage = `${accumulatedContent}\n\n${errorMessage}`;
        }

        if (assistantMessageId) updateMessage(assistantMessageId, errorMessage);
        else useStatusStore.getState().addNotification({ type: 'error', title: 'Message non envoyé', message: errorMessage });
      }
    } finally {
      abortRef.current = null;
      generationEnCoursRef.current = null;
      setStreaming(false);
      setActivity('idle');
      // BUG-139 (revue harmonisation F2) : la navigation reçue s'exécute même
      // si le flux s'est terminé en erreur, mais PAS si un message a été mis
      // en file pendant l'action - l'auto-envoi reprend la main, et naviguer
      // démonterait ChatInput avant lui (prompt fantôme au prochain montage).
      if (pendingClientAction && !useChatStore.getState().queuedPrompt) {
        handleClientActionChunk(pendingClientAction);
      }
      pendingClientAction = null;
    }
    })();
    } finally {
      envoiEnPreparationRef.current = false;
      texteEnVolRef.current = null;
    }
  }, [preversion, dicteeEnCours, destinationAccord, consentLabel, input, envoiLocal, cibleEcriture, localPossible, isOffline, modelAvailable, isStreaming, includeMemory, currentProvider, currentModel, attachedFiles, addMessage, removeMessage, updateMessage, setMessageEntities, setMessageMetadata, setMessageSkillFile, setStreaming, setActivity, currentConversationId, currentConversation, updateConversationId, deleteConversation, setQueuedPrompt, clearDraft, saveDraft, pendingSkillId, variablesPreview, repriseActive]);

  // Recherche approfondie
  const handleDeepResearch = useCallback(async () => {
    const trimmed = input.trim();
    if (dicteeEnCours || !trimmed || isOffline || isStreaming || modelAvailable !== true) return;

    if (preversion) {
      setAttenteMistral({ modele: preversion, brouillon: input, fil: currentConversationId, fichiers: attachedFiles, recherche: true });
      return;
    }
    const destinationRecherche = destinationAccord;
    if (
      destinationRecherche
      && cloudConsentGrantedRef.current !== `llm:${destinationRecherche}`
      && !hasCloudConsent('llm', destinationRecherche)
    ) {
      setPendingCloudConsent({
        action: 'deep-research',
        purpose: 'llm',
        provider: destinationRecherche,
        providerLabel: consentLabel || libelleDuFournisseur(destinationRecherche),
        dataCategories: ['requête saisie', 'contexte de conversation', 'résultats de recherche web'],
      });
      return;
    }

    setShowSlashMenu(false);
    addMessage({ role: 'user', content: `[Recherche approfondie] ${trimmed}` });
    // F9 revue : ce second chemin d'envoi doit aussi ramener en bas
    window.dispatchEvent(new CustomEvent('therese:scroll-chat-bottom'));
    setInput('');
    clearDraft(); // B-1525 : le texte quitte le champ (B-1509).
    if (textareaRef.current) textareaRef.current.style.height = 'auto';

    setStreaming(true);
    setActivity('thinking', 'Lancement de la recherche approfondie...');

    const assistantMessageId = addMessage({
      role: 'assistant',
      content: '',
      isStreaming: true,
    });

    let accumulatedContent = '';
    let backendConversationId: string | null = null;

    try {
      await attendrePersistance();
      // Même règle que sur le chemin normal : l'identifiant est relu dans le
      // store, jamais repris de la valeur figée au rendu.
      const conversation = currentConversation();
      const idCourant = conversation?.id ?? currentConversationId;
      let syncedConversationId = conversation?.synced ? idCourant : undefined;
      if (conversation && !conversation.ephemeral && idCourant) {
        syncedConversationId = await assurerConversationPersistee(idCourant);
      }

      const controller = new AbortController();
      abortRef.current = controller;

      const stream = streamDeepResearch({
        question: trimmed,
        conversation_id: syncedConversationId || undefined,
      }, controller.signal);

      for await (const chunk of stream) {
        if (chunk.conversation_id && !backendConversationId) {
          backendConversationId = chunk.conversation_id;
          const dejaEnregistree = Boolean(
            useChatStore.getState().conversations.find((c) => c.id === idCourant)?.synced
          );
          if (
            doitAdopterIdentiteServeur(idCourant, backendConversationId, dejaEnregistree)
          ) {
            updateConversationId(idCourant!, backendConversationId);
          }
        }

        if (chunk.type === 'text') {
          accumulatedContent += chunk.content;
          updateMessage(assistantMessageId, accumulatedContent);
          setActivity('streaming', 'Rédaction du rapport...');
        } else if (chunk.type === 'decomposition' || chunk.type === 'searching' || chunk.type === 'search_done') {
          setActivity('thinking', chunk.content || 'Recherche en cours...');
        } else if (chunk.type === 'synthesizing' && !chunk.content) {
          setActivity('thinking', 'Synthèse des sources...');
        } else if (chunk.type === 'sources' && chunk.content) {
          // Revue 30/08 : l'événement tombait dans aucune branche.
          try {
            const parsed = JSON.parse(chunk.content) as unknown;
            if (Array.isArray(parsed)) {
              updateMessage(assistantMessageId, accumulatedContent, {
                webSources: parsed as NonNullable<Message['webSources']>,
              });
            }
          } catch {
            // Source mal formée : on n'invente pas de liste.
          }
        } else if (chunk.type === 'error') {
          throw new Error(chunk.content || 'Erreur lors de la recherche');
        }
      }

      updateMessage(assistantMessageId, accumulatedContent);
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        updateMessage(assistantMessageId, accumulatedContent || '*(recherche interrompue)*');
      } else {
        const errorMessage = error instanceof Error ? error.message : 'Erreur de recherche';
        updateMessage(assistantMessageId, errorMessage);
      }
    } finally {
      abortRef.current = null;
      generationEnCoursRef.current = null;
      setStreaming(false);
      setActivity('idle');
    }
  }, [preversion, modelAvailable, attachedFiles, dicteeEnCours, destinationAccord, consentLabel, input, isOffline, isStreaming, addMessage, updateMessage, setStreaming, setActivity, currentConversationId, currentConversation, updateConversationId, clearDraft]);

  // Ref stable pour sendMessage (évite dépendances circulaires dans useEffect)
  const sendMessageRef = useRef(sendMessage);
  sendMessageRef.current = sendMessage;
  const deepResearchRef = useRef(handleDeepResearch);
  deepResearchRef.current = handleDeepResearch;

  // Reprendre avec le nouveau modèle et les accords ordinaires du fil.
  // Une fermeture, un autre fil ou un brouillon modifié annulent la reprise.
  useEffect(() => {
    const depart = repriseMistral.current;
    if (!depart) return;
    repriseMistral.current = null;
    if (depart.modele !== currentModel || currentProvider !== 'mistral' || !choixMistralFait
      || depart.fil !== useChatStore.getState().currentConversationId || isStreaming
      || depart.brouillon !== textareaRef.current?.value || depart.fichiers !== attachedFilesRef.current) return;
    if (depart.recherche) void deepResearchRef.current();
    else void sendMessageRef.current(depart.dossier);
  }, [attenteMistral, currentModel, currentProvider, choixMistralFait, isStreaming]);

  const confirmCloudConsent = useCallback(() => {
    const fil = pendingCloudConsent?.retirerSiAnnule?.conversationId;
    if (fil && fil !== useChatStore.getState().currentConversationId) return;
    if (!pendingCloudConsent || (pendingCloudConsent.pieceRecue && destinationAccord !== pendingCloudConsent.provider)
      || (pendingCloudConsent.memoryOrigin
      ? pendingCloudConsent.memoryOrigin !== `${currentProvider}:${currentModel}`
      : destinationAccord !== pendingCloudConsent.provider)) {
      setPendingCloudConsent(null);
      return;
    }
    try {
      grantCloudConsent(
        pendingCloudConsent.purpose,
        pendingCloudConsent.provider,
        pendingCloudConsent.dataCategories,
      );
    } catch {
      setPendingCloudConsent({
        ...pendingCloudConsent,
        erreurEnregistrement: 'Impossible d’enregistrer ton accord sur cet appareil. Réessaie ou choisis « Annuler ».',
      });
      return;
    }
    cloudConsentGrantedRef.current =
      `${pendingCloudConsent.purpose}:${pendingCloudConsent.provider}`;
    const { action, dossier } = pendingCloudConsent;
    setPendingCloudConsent(null);
    window.setTimeout(() => {
      if (fil && fil !== useChatStore.getState().currentConversationId) return;
      if (action === 'message') void sendMessageRef.current(dossier);
      else if (action === 'deep-research') void deepResearchRef.current();
    }, 0);
  }, [destinationAccord, currentProvider, currentModel, pendingCloudConsent]);

  // 0.91 (Karim, vague 4) : « Annuler » laisse la demande dans la saisie ; le
  // message resté sans réponse quitte le fil, à l'écran et dans l'historique.
  // Le renvoi crée alors un seul message, au lieu d'un doublon.
  const annulerCloudConsent = useCallback(() => {
    const aRetirer = pendingCloudConsent?.retirerSiAnnule;
    setPendingCloudConsent(null);
    if (!aRetirer) return;
    repriseMemoireRef.current = null;
    const filDeLaBulle = aRetirer.bulle
      ? useChatStore.getState().conversations.find((c) => c.messages.some((m) => m.id === aRetirer.bulle))?.id
      : undefined;
    if (aRetirer.bulle) removeMessage(aRetirer.bulle);
    // 0.91 (Nadia, Karim, vague 5) : une conversation née de cette seule
    // demande restait vide dans « Récents », titrée par la demande, et y
    // revenait au rechargement. Vidée par « Annuler », elle disparaît, ici et
    // dans le moteur ; l'écran revient à l'accueil et la saisie garde le texte,
    // qui repartira dans une conversation neuve.
    const magasin = useChatStore.getState();
    const ouverte = magasin.currentConversation();
    // Le moteur ne la retire que s'il n'y trouve plus aucun message.
    const vide = ouverte !== null && (ouverte.id === aRetirer.conversationId || ouverte.id === filDeLaBulle)
      && ouverte.messages.length === 0 && !ouverte.anciensNonCharges;
    if (vide) magasin.retirerConversationVide(ouverte.id);
    void retirerMessageSansReponse(aRetirer.conversationId, aRetirer.messageId, vide).catch(() => undefined);
  }, [pendingCloudConsent, removeMessage]);

  // Auto-send du prompt en file d'attente quand le streaming finit
  useEffect(() => {
    // Point 13 (0.91) : la file se lit dans le store au moment de la
    // consommer, pas dans la valeur du rendu. Le double montage de React
    // (mode strict) rejouait cet effet avec la même valeur et programmait
    // deux envois de la demande posée par l'accueil.
    const enFile = useChatStore.getState().queuedPrompt;
    // 0.91 (Nadia) : la file attend que le modèle soit vérifié. Le composeur
    // monté par l'accueil la trouve pleine AVANT la réponse de getLLMConfig ;
    // consommée tout de suite, elle partait 50 ms plus tard dans un envoi qui
    // rendait la main sans rien dire (modèle encore inconnu) : la demande
    // restait dans le champ, aucun appel. Course perdue d'office en
    // développement, gagnée de 3 ms dans l'application construite.
    if (!isStreaming && queuedPrompt && enFile && modelAvailable !== null) {
      setInput(enFile);
      setQueuedPrompt(null);
      // B-1514 : un arrêt encore en vol viserait sinon la réponse du message
      // en file ; on attend qu'il soit traité.
      const attente = annulationEnVolRef.current ?? Promise.resolve();
      annulationEnVolRef.current = null;
      setTimeout(() => {
        void attente.then(() => sendMessageRef.current?.());
      }, 50);
    }
  }, [isStreaming, queuedPrompt, setQueuedPrompt, modelAvailable]);

  // Interrompre le streaming en cours
  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
    // J1b : prévenir le serveur, sinon il continue de produire (et de
    // consommer des tokens) alors que la réponse s'est arrêtée à l'écran.
    // L'arrêt local reste effectif même si cet appel échoue.
    const conversationId = useChatStore.getState().currentConversationId;
    // B-1514 : viser la génération affichée par son identifiant ; « la
    // génération courante de la conversation » pouvait être, à l'arrivée de la
    // demande, celle du message en file. Repli sur la conversation tant que le
    // flux n'a pas annoncé sa génération.
    const generationId = generationEnCoursRef.current;
    if (generationId || conversationId) {
      // `Promise.resolve` + try/catch : l'appel peut échouer de façon
      // ASYNCHRONE (serveur injoignable) comme SYNCHRONE (module d'API
      // indisponible, retour non-promesse). Dans les deux cas l'abort local a
      // déjà eu lieu — le geste de l'utilisateur ne doit jamais lever.
      try {
        const demande = generationId
          ? annulerTraitement(generationId)
          : cancelGeneration(conversationId as string);
        annulationEnVolRef.current = Promise.resolve(demande).catch(() => {});
      } catch {
        // Rien de plus à faire : la réponse est déjà arrêtée à l'écran.
      }
    }
  }, []);

  // B-1370 (Hugo, cycle 13) : choisir une conversation dans le tiroir pose le
  // focus ici. Le tiroir et l'écran fermés rendent chacun le focus à leur
  // déclencheur pendant le même rendu ; cet effet passe après eux.
  // Le champ est désactivé le temps de vérifier le modèle au montage : la
  // demande attend qu'il soit actif. Le champ accepte aussi les demandes locales.
  const focusServiRef = useRef(0);
  useEffect(() => {
    if (demandeDeFocus <= focusServiRef.current || composeurBloque) return;
    focusServiRef.current = demandeDeFocus;
    textareaRef.current?.focus();
  }, [demandeDeFocus, composeurBloque]);

  // B-1369 : le bandeau « Réponse en cours » de la coque propose cet arrêt.
  useEffect(() => inscrireArretDeLaReponse(stopStreaming), [stopStreaming]);

  // Handle slash command selection
  const handleSlashCommandSelect = useCallback((command: SlashCommand) => {
    setShowSlashMenu(false);
    // BUG-139 (suite) : une commande de navigation s'exécute immédiatement
    // (dictée, zéro aller-retour) au lieu d'insérer un message à envoyer.
    if (command.actionId) {
      setInput('');
      clearDraft(); // B-1525 : le texte quitte le champ (B-1509).
      runNavigationAction(command.actionId);
      return;
    }
    setInput(command.prefix);
    textareaRef.current?.focus();
  }, [clearDraft]);

  const handleKeyDown = useCallback(
    (e: KeyboardEvent<HTMLTextAreaElement>) => {
      // If slash menu is open, let it handle navigation
      if (showSlashMenu) {
        if (['ArrowUp', 'ArrowDown', 'Tab'].includes(e.key)) {
          // These are handled by SlashCommandsMenu
          return;
        }
        if (e.key === 'Enter' && !e.shiftKey) {
          // Enter selects the command - handled by menu
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          // B-1471 : cet Échap est consommé ici. Sans arrêt de propagation,
          // le navigateur vide les microtâches avant l'écouteur de la coque
          // (window) : le menu est déjà retiré de la pile d'Échap, et la
          // cascade quittait la conversation.
          e.stopPropagation();
          setShowSlashMenu(false);
          return;
        }
      }

      // Cmd+K opens command palette
      const isMac = isMacPlatform();
      const modKey = isMac ? e.metaKey : e.ctrlKey;

      if (modKey && e.key.toLowerCase() === 'o' && !e.shiftKey && !e.altKey
        && !e.defaultPrevented && !e.nativeEvent.isComposing
        && !document.querySelector('[role="dialog"][aria-modal="true"]')) {
        e.preventDefault();
        if (!e.repeat) void handleAttachClick();
        return;
      }

      if (modKey && e.key === 'k') {
        e.preventDefault();
        onOpenCommandPalette?.();
        return;
      }

      // Send on Enter (without Shift)
      // Point 13 (0.91) : ni la composition (méthode de saisie) ni une
      // Entrée maintenue n'envoient ; Maj+Entrée reste un retour à la ligne.
      if (entreeEnvoieLeMessage(e)) {
        e.preventDefault();
        sendMessage();
      } else if (e.key === 'Enter' && !e.shiftKey) {
        // Pas de retour à la ligne parasite non plus.
        if (e.repeat) e.preventDefault();
      }
    },
    [sendMessage, showSlashMenu, handleAttachClick, onOpenCommandPalette]
  );

  // Focus textarea on mount
  useEffect(() => {
    textareaRef.current?.focus();
  }, []);

  // US-007 : Restaurer le brouillon au chargement d'une conversation.
  // B-1377 : un brouillon appartient à SA conversation. Lors d'une vraie
  // bascule (la précédente existe toujours), le champ prend le brouillon de
  // la nouvelle, vide compris ; sinon le texte d'Orion passait dans Veille.
  // Un identifiant adopté du serveur, ou une conversation qui vient d'être
  // créée, désignent la MÊME saisie : elle est gardée.
  const conversationPrecedenteRef = useRef(currentConversationId);
  useEffect(() => {
    const precedente = conversationPrecedenteRef.current;
    conversationPrecedenteRef.current = currentConversationId;
    const derniere = useChatStore.getState().currentConversation()?.messages.at(-1);
    const attente = derniere && accordsParMessage.get(derniere);
    if (attente && attente.reprise.conversationId === currentConversationId) {
      repriseMemoireRef.current = attente.reprise;
      setPendingCloudConsent(attente.accord);
      setInput(attente.reprise.message);
      setAttachedFiles(attente.fichiers);
      attachedPathsRef.current = new Set(attente.fichiers.map(f => f.path));
      return;
    }
    const quitteAccord = repriseMemoireRef.current && repriseMemoireRef.current.conversationId !== currentConversationId;
    if (quitteAccord) {
      repriseMemoireRef.current = null;
      setPendingCloudConsent(null);
      setAttachedFiles([]);
      attachedPathsRef.current.clear();
    }
    const draft = restoreDraft();
    const vraieBascule =
      precedente !== null
      && precedente !== currentConversationId
      && useChatStore.getState().conversations.some((c) => c.id === precedente);
    if (quitteAccord || vraieBascule || (draft && !input)) {
      setInput(draft);
      // Resize textarea pour le brouillon restauré
      setTimeout(() => {
        if (textareaRef.current) {
          textareaRef.current.style.height = 'auto';
          const lineHeight = 24;
          const maxHeight = lineHeight * MAX_ROWS;
          const newHeight = Math.min(textareaRef.current.scrollHeight, maxHeight);
          textareaRef.current.style.height = `${newHeight}px`;
        }
      }, 0);
    }
  }, [currentConversationId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Consume initial prompt from guided prompts
  useEffect(() => {
    if (initialPrompt) {
      setInput(initialPrompt);
      setPendingSkillId(initialSkillId);
      onInitialPromptConsumed?.();
      // Focus and position cursor at end
      setTimeout(() => {
        if (textareaRef.current) {
          textareaRef.current.focus();
          textareaRef.current.selectionStart = textareaRef.current.value.length;
          textareaRef.current.selectionEnd = textareaRef.current.value.length;
          // Trigger resize
          textareaRef.current.style.height = 'auto';
          const lineHeight = 24;
          const maxHeight = lineHeight * MAX_ROWS;
          const newHeight = Math.min(textareaRef.current.scrollHeight, maxHeight);
          textareaRef.current.style.height = `${newHeight}px`;
        }
      }, 0);
    }
  }, [initialPrompt, onInitialPromptConsumed]);

  // 17 octies (0.91) : une réponse cliquée dans la carte des questions de
  // Thérèse part comme un message tapé. Le texte passe par le champ puis par
  // `sendMessage`, pour garder les mêmes gardes (modèle, accord, file).
  const [envoiQuestions, setEnvoiQuestions] = useState<string | null>(null);
  useEffect(() => {
    const surReponse = (evenement: Event) => {
      const texte = (evenement as CustomEvent<string>).detail;
      if (typeof texte !== 'string' || !texte.trim()) return;
      if (dicteeEnCours) {
        evenement.preventDefault();
        useStatusStore.getState().addNotification({
          type: 'info',
          title: 'Dictée en cours',
          message: 'Termine ta dictée dans la saisie avant de répondre à la question.',
        });
        return;
      }
      // Un brouillon en cours n'est jamais écrasé (B-1509) : la réponse ne
      // part pas, la carte reste active, l'utilisateur est prévenu.
      if ((textareaRef.current?.value ?? '').trim()) {
        evenement.preventDefault();
        useStatusStore.getState().addNotification({
          type: 'info',
          title: 'Brouillon en cours',
          message: 'Envoie ou efface ton brouillon, puis clique de nouveau ta réponse.',
        });
        return;
      }
      setInput(texte);
      setEnvoiQuestions(texte);
    };
    window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, surReponse as EventListener);
    return () => window.removeEventListener(EVENEMENT_REPONDRE_QUESTIONS, surReponse as EventListener);
  }, [dicteeEnCours]);
  useEffect(() => {
    if (envoiQuestions === null || input !== envoiQuestions) return;
    setEnvoiQuestions(null);
    void sendMessageRef.current();
  }, [envoiQuestions, input]);

  const conversationDossier = currentConversation();
  const carteEnAttente = useToolConfirmationStore(s =>
    s.pending.some(c => c.conversationId === currentConversationId && !c.retiree));
  const projetDossier = conversationDossier?.memoryScope === 'project'
    ? conversationDossier.projectId
    : null;

  return (
    // B-1437 : repère du bord haut du composeur, pour la carte de confirmation.
    // Fenêtre courte : un bandeau de service indisponible ne doit pas réduire
    // la carte à une seule ligne. La saisie et son bandeau défilent ensemble.
    <div className={`@container/composeur relative p-4 [@media(max-height:760px)]:py-2 ${carteEnAttente
      ? '[@media(max-height:640px)]:max-h-[max(8rem,calc(100dvh-16rem))] [@media(max-height:640px)]:overflow-y-auto'
      : ''}`} data-zone-composeur="">
      {/* Slash commands menu */}
      <SlashCommandsMenu
        isOpen={showSlashMenu}
        query={input}
        selectedIndex={slashMenuIndex}
        onSelect={handleSlashCommandSelect}
        onClose={() => setShowSlashMenu(false)}
        onIndexChange={setSlashMenuIndex}
        inputRect={inputRect}
        userCommands={userCommands}
      />

      {/* Inline drop zone */}
      <InlineDropZone isDragging={isDragging} />

      {montrerAbsenceDeModele && (
        <div
          className="mb-3 grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-3 gap-y-2 rounded-md
                     border border-warning/35 bg-[var(--color-warning-tint)] px-4 py-3
                     @min-[30rem]/composeur:grid-cols-[auto_minmax(0,1fr)_auto]"
          data-testid="chat-model-unavailable"
          role="alert"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 text-warning" />
          <div className="min-w-0">
            {/* B-1476 : un service en ligne indisponible est un service sans
                clé (config.py : `api_key and model`). Le nommer, dire la
                cause, et ne conseiller Ollama que s'il est le service choisi. */}
            {currentProvider === 'chatgpt' ? (
              <>
                <p className="text-sm font-semibold text-text">Le forfait ChatGPT est indisponible</p>
                <p className="mt-1 text-xs leading-5 text-text-muted">Reconnecte le compte dans les réglages IA ou choisis un autre service.</p>
              </>
            ) : currentProvider && currentProvider !== 'ollama' ? (
              <>
                <p className="text-sm font-semibold text-text">{libelleDuFournisseur(currentProvider)} n’a pas de clé</p>
                <p className="mt-1 text-xs leading-5 text-text-muted">Le service choisi ne peut pas répondre sans sa clé. Pose-la dans les réglages IA, ou choisis un autre service.</p>
              </>
            ) : currentProvider === 'ollama' ? (
              <>
                <p className="text-sm font-semibold text-text">Choisis d’abord un modèle</p>
                <p className="mt-1 text-xs leading-5 text-text-muted">Aucun modèle ne peut répondre avec Ollama. Vérifie qu’Ollama fonctionne et qu’un modèle y est installé. Tu n’utilises pas Ollama ? Choisis un autre service dans les réglages IA.</p>
              </>
            ) : (
              <>
                <p className="text-sm font-semibold text-text">Impossible de vérifier le modèle</p>
                <p className="mt-1 text-xs leading-5 text-text-muted">Vérifie le service choisi dans les réglages IA.</p>
              </>
            )}
          </div>
          <div className="relative col-start-2 max-w-full justify-self-start
                          @min-[30rem]/composeur:col-start-3 @min-[30rem]/composeur:max-w-56 @min-[30rem]/composeur:self-center">
            {/* B-1712 : conserver ce même noeud pendant la modale permet au
                piège de focus d'y revenir après Échap. Il est seulement retiré
                de la navigation et de l'affichage tant que les réglages sont ouverts. */}
            <button
              type="button"
              onClick={() => { if (!reglagesDejaOuverts) openSettings('ai'); }}
              aria-label="Ouvrir les réglages IA"
              aria-hidden={reglagesDejaOuverts || undefined}
              tabIndex={reglagesDejaOuverts ? -1 : undefined}
              className={`inline-flex items-center gap-1.5 rounded-md border border-text bg-surface px-3 py-2 text-sm font-semibold text-text ${reglagesDejaOuverts ? 'pointer-events-none absolute inset-0 opacity-0' : ''}`}
            >
              <Settings className="h-3.5 w-3.5" />
              Réglages IA
            </button>
            {reglagesDejaOuverts && (
              <p className="text-xs text-text-muted">Les réglages sont ouverts : choisis un modèle dans l’onglet IA.</p>
            )}
          </div>
        </div>
      )}

      {/* Tranche 1c : puces d'actions déterministes sur conversation vide -
          un clic insère la syntaxe {action: ...}, l'utilisateur complète et
          envoie (exécution locale, allowlist backend). */}
      {!modelUnavailable && !input && !isStreaming && (currentConversation()?.messages?.length ?? 0) === 0 && (
        <ActionChips onInsert={(text) => setInput(text)} />
      )}

      {/* P-061 : un jeton qui ressemble à une variable sans en respecter la
          forme partait tel quel, sans un mot. */}
      {jetonsRates.length > 0 && (
        <div
          data-testid="variables-mal-formees-chip"
          className="flex flex-wrap items-center gap-2 mb-2 px-3 py-1.5 rounded-md text-xs bg-surface-elevated/60 border border-border/40 text-warning"
        >
          <span>
            Pas une variable : {jetonsRates.join(', ')} (envoyé tel quel) · un nom de variable s’écrit en lettres minuscules, chiffres et tiret bas (ex. {'{nom_client}'})
          </span>
        </div>
      )}

      {/* Chantier 4 : aperçu de résolution des variables {nom} */}
      {variablesPreview && (
        <div
          data-testid="variables-preview-chip"
          className="flex flex-wrap items-center gap-2 mb-2 px-3 py-1.5 rounded-md text-xs
                     bg-surface-elevated/60 border border-border/40"
        >
          <span className="text-text-muted">
            {(() => {
              const total = compterVariables(input);
              const resolues = total - variablesPreview.unknown.length;
              return `${resolues} variable${resolues > 1 ? 's' : ''} résolue${resolues > 1 ? 's' : ''}`;
            })()}
          </span>
          {variablesPreview.unknown.length > 0 && (
            <>
              <span className="text-warning">
                inconnue{variablesPreview.unknown.length > 1 ? 's' : ''} :{' '}
                {variablesPreview.unknown.map((n) => `{${n}}`).join(', ')}
                {' '}· à remplacer dans le message avant l’envoi
              </span>
              {/* B-634 : le diagnostic était juste et l'action absente. */}
              <button
                type="button"
                onClick={selectionnerPremierJetonInconnu}
                className="text-accent-cyan-ink underline underline-offset-2 hover:text-text"
              >
                Compléter dans le message
              </button>
              {/* P-049 : enregistrer les valeurs comme variables, sans toucher au message. */}
              <button
                type="button"
                onClick={() => setFormulaireVariablesOuvert((ouvert) => !ouvert)}
                aria-expanded={formulaireVariablesOuvert}
                className="text-accent-cyan-ink underline underline-offset-2 hover:text-text"
              >
                Renseigner les variables
              </button>
            </>
          )}
          {/* Décision du 25/09 : le message tel qu'il partira, quand toutes
              ses variables sont connues. */}
          {variablesPreview.unknown.length === 0 && variablesPreview.resolved && (
            <span
              data-testid="variables-message-final"
              className="basis-full whitespace-pre-wrap text-text line-clamp-3"
              title={variablesPreview.resolved}
            >
              Partira ainsi : {variablesPreview.resolved}
            </span>
          )}
          {variablesPreview.errors.length > 0 && (
            <span className="text-error">{variablesPreview.errors[0]}</span>
          )}
        </div>
      )}
      {variablesPreview && formulaireVariablesOuvert && variablesPreview.unknown.length > 0 && (
        <FormulaireVariables
          inconnues={variablesPreview.unknown}
          onEnregistre={() => { void rafraichirApercu(input); }}
          onFermer={() => { setFormulaireVariablesOuvert(false); textareaRef.current?.focus(); }}
        />
      )}

      {projetDossier && currentConversationId && conversationDossier?.synced && (
        <DossierProjetChat
          key={`${projetDossier}:${currentConversationId}`}
          projectId={projetDossier}
          conversationId={currentConversationId}
          brouillon={input}
          modele={currentModel}
          destination={`${destinationAccord}:${currentModel}:${consentLabel}`}
          indisponible={dicteeEnCours || isDisabled || isStreaming || attachedFiles.length > 0}
          onConfirmer={(accord) => void sendMessage(accord)}
        />
      )}

      {/* Attached files */}
      {attachedFiles.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-2" aria-label="Pièces jointes">
          {attachedFiles.map((file, index) => (
            <div key={`${file.path}-${index}`} className="flex flex-wrap items-center gap-1 rounded-md border border-border bg-surface-elevated p-1">
              <FileChip
                name={file.name}
                mimeType={file.mimeType}
                size={file.size}
                onRemove={() => removeFile(index)}
                className="border-0 bg-transparent"
              />
              {/* BUG-158 : un badge statique passait pour un bouton. L'état actif
                  s'anime, l'état terminé ne s'anime pas, et la cause d'un échec
                  est lisible à l'écran (elle n'existait qu'en sr-only). */}
              <span
                data-testid={`index-status-${file.path}`}
                role={file.indexStatus === 'error' && !file.outsideWorkspace ? 'alert' : 'status'}
                aria-live="polite"
                className={`inline-flex items-center gap-1 rounded-sm px-2 py-1 text-xs font-semibold ${
                  file.indexStatus === 'ready'
                    ? 'bg-[var(--color-success-tint)] text-success'
                    : file.indexStatus === 'error' && !file.outsideWorkspace
                      ? 'bg-[var(--color-error-tint)] text-error'
                      : 'bg-[var(--color-info-tint)] text-info'
                }`}
              >
                {file.indexStatus === 'indexing' && (
                  <Spinner taille="ligne" data-testid="index-spinner" />
                )}
                {file.indexStatus === 'ready' ? 'Prêt' : file.outsideWorkspace ? 'À confirmer' : file.indexStatus === 'error' ? 'Échec' : 'Indexation en cours'}
              </span>
              {file.indexStatus === 'error' && file.retryable !== false && !file.outsideWorkspace && (
                <button
                  type="button"
                  onClick={() => void indexAttachment(file.path)}
                  className="min-h-11 rounded-sm px-2 text-sm font-semibold text-error hover:bg-[var(--color-error-tint)]"
                  aria-label={`Réessayer l’indexation de ${file.name}`}
                >
                  Réessayer
                </button>
              )}
              {file.indexStatus === 'error' && file.outsideWorkspace && (
                <div className="w-full text-xs text-text-muted">
                  {!dossierCopie && erreurDossier ? (
                    <>
                      <p role="alert" className="text-error">{erreurDossier}</p>
                      <button type="button" onClick={() => void verifierDossierCopie()} className="min-h-11 px-2 font-semibold text-accent-cyan-ink">Vérifier le dossier de travail</button>
                    </>
                  ) : dossierCopie?.exists === false ? (
                    <>
                      <p>Choisis un dossier de travail pour la copie. THÉRÈSE le gardera pour tes fichiers et le connecteur Fichiers.</p>
                      {erreurDossier && <p role="alert" className="text-error">{erreurDossier}</p>}
                      <button type="button" onClick={() => void choisirDossierCopie(file.path)} className="min-h-11 px-2 font-semibold text-accent-cyan-ink">Choisir mon dossier de travail</button>
                    </>
                  ) : (
                    <>
                      <p className="break-all">Pour lire le fichier, THÉRÈSE en fait une copie dans {dossierCopie?.path || 'ton dossier de travail'}. Le contenu de l’original ne bouge pas.</p>
                      {dossierCopie?.avertissement_facturation && <p role="alert" className="text-error">{dossierCopie.avertissement_facturation}</p>}
                      <button type="button" onClick={() => void confirmerCopie(file)} className="min-h-11 px-2 font-semibold text-accent-cyan-ink">Confirmer la copie dans le dossier de travail</button>
                    </>
                  )}
                  <button type="button" onClick={() => removeFile(index)} className="min-h-11 px-2">Annuler</button>
                </div>
              )}
              {/* 0.93, Plateau (passe 4) : une copie à confirmer n'est pas un échec. Le rouge
                  « Ce fichier ne sera pas utilisé » contredisait le bouton d'à côté. */}
              {file.indexStatus === 'error' && file.indexError && !file.outsideWorkspace && (
                <span className="w-full px-1 text-xs text-error">
                  {file.indexError} Ce fichier ne sera pas utilisé pour répondre.
                </span>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Bulle prompt en file d'attente */}
      <AnimatePresence>
        {queuedPrompt && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            className="flex items-center gap-2 mb-2 px-4 py-2.5 rounded-md
                       bg-surface-elevated/60 border border-accent-cyan/20"
          >
            <span className="flex-1 text-sm italic text-text-muted truncate">
              {queuedPrompt}
            </span>
            <button
              type="button"
              onClick={() => setQueuedPrompt(null)}
              aria-label="Annuler le message en file d’attente"
              className="flex-shrink-0 text-text-muted hover:text-text transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="[@media(max-height:760px)]:mb-2 [@media(max-height:760px)]:flex [@media(max-height:760px)]:flex-wrap [@media(max-height:760px)]:items-center [@media(max-height:760px)]:gap-x-3 [@media(max-height:760px)]:gap-y-1">
        {currentProvider === 'chatgpt' && !modelUnavailable && (
          <p className="mb-1 px-2 text-xs text-text-muted">Forfait ChatGPT · Texte uniquement, sans outils. <UtilisationChatGPT /></p>
        )}
        {/* F-12/F-14/F-15 : sélecteur de modèle actif (pill interactif) */}
        {currentModel && !modelUnavailable && (
          <div className="mb-2 flex items-center px-2 [@media(max-height:760px)]:mb-0 [@media(max-height:760px)]:px-0">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-sm bg-accent-cyan/10 border border-accent-cyan/20 hover:border-accent-cyan/40 transition-all [@media(max-height:760px)]:py-1">
              <Cpu className="w-3.5 h-3.5 text-accent-cyan-ink" />
              {availableModels.length > 1 ? (
                <SelecteurModele modeles={availableModels} modele={currentModel} fournisseur={currentProvider ?? undefined}
                  onChange={(modele) => void handleModelChange(modele)}
                  description={DECORATIONS[currentModel]?.badge === 'Préversion' ? 'chat-model-preview' : undefined} />
              ) : (
                <span className="text-xs font-medium text-text">{decorer([currentModel], currentProvider ?? undefined)[0].name}</span>
              )}
              {currentProvider && (
                <span
                  className={`text-xs px-1.5 py-0.5 rounded-sm ${
                    traitementLocal
                      ? 'bg-[var(--color-success-tint)] text-success'
                      : 'bg-[var(--color-warning-tint)] text-warning'
                  }`}
                  title={
                    traitementLocal
                      ? 'Modèle local (Ollama) : le traitement reste sur ta machine'
                      : consentLabel
                        ? `Le traitement part vers ${consentLabel}`
                      : ollamaCloud
                        ? 'Modèle Ollama Cloud : le traitement part chez ollama.com'
                        : 'Modèle cloud : le traitement sort vers le fournisseur'
                  }
                >
                  {traitementLocal ? 'local' : 'cloud'}
                </span>
              )}
              {DECORATIONS[currentModel]?.badge === 'Préversion' && (
                <span id="chat-model-preview" className="text-xs px-1.5 py-0.5 rounded-sm bg-[var(--color-warning-tint)] text-warning">
                  Préversion
                </span>
              )}
              {texteEffort && (
                <span
                  className="text-xs text-text-muted"
                  title={titreEffortPuce(texteEffort)}
                >
                  {texteEffort}
                </span>
              )}
            </div>
          </div>
        )}
        <label className="mb-2 flex items-center gap-2 text-sm text-text-muted [@media(max-height:760px)]:mb-0">
          <input type="checkbox" checked={includeMemory} disabled={isStreaming} onChange={event => {
            setIncludeMemory(event.target.checked);
            if (!event.target.checked && pendingCloudConsent?.memoryOrigin) setPendingCloudConsent(null);
          }} />
          Utiliser les fiches mémoire
        </label>
      </div>

      {modelChangeError && (
        <div role="alert" className="mb-2 flex items-center gap-2 rounded-md border border-error/40 bg-[var(--color-error-tint)] px-3 py-2 text-xs text-error">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="min-w-0 flex-1">Changement de modèle non enregistré. {modelChangeError}</span>
          {failedModel && (
            <button type="button" onClick={() => void handleModelChange(failedModel)} className="min-h-11 rounded-sm border border-error px-2 font-semibold">
              Réessayer
            </button>
          )}
        </div>
      )}

      {attenteMistral && <ChoixMistral modele={attenteMistral.modele}
        onFermer={() => setAttenteMistral(null)}
        onChoix={(modele) => {
          repriseMistral.current = { ...attenteMistral, modele };
          setAttenteMistral(null);
        }} />}
      {pendingCloudConsent && (
        <CloudConsentDialog
          testId="chat-cloud-consent"
          title={`${pendingCloudConsent.memoryOrigin && !pendingCloudConsent.dossier && !pendingCloudConsent.pieceRecue ? 'Autoriser l’envoi de tes fiches mémoire' : pendingCloudConsent.purpose === 'documents' ? 'Autoriser le premier envoi de documents' : pendingCloudConsent.action === 'deep-research' ? 'Autoriser cette recherche approfondie' : 'Autoriser ce premier envoi'} à ${pendingCloudConsent.providerLabel} ?`}
          dataCategories={pendingCloudConsent.dataCategories}
          explication={pendingCloudConsent.explication}
          erreur={pendingCloudConsent.erreurEnregistrement}
          libelleConfirmer={pendingCloudConsent.action === 'accord-seul' ? 'Autoriser' : undefined}
          onCancel={annulerCloudConsent}
          onConfirm={confirmCloudConsent}
        />
      )}

      <div
        ref={containerRef}
        className={cn(
          'flex items-center gap-2 p-3 rounded-md [@media(max-height:760px)]:py-1.5',
          'bg-surface-elevated/80 backdrop-blur-sm border border-border',
          'focus-within:border-accent-cyan/50 focus-within:shadow-[0_0_20px_rgba(34,211,238,0.1)]',
          'hover:border-border/80 transition-all duration-200',
          isDragging && 'border-accent-cyan/50'
        )}
      >
        {/* Attachment button */}
        <Button
          variant="ghost"
          size="icon"
          data-testid="chat-attach-btn"
          className="h-11 w-11 flex-shrink-0"
          disabled={isDisabled}
          onClick={handleAttachClick}
          title={`Joindre un fichier (${isMacPlatform() ? '⌘' : 'Ctrl+'}O dans la saisie du message)`}
          aria-label="Joindre un fichier"
        >
          <Paperclip className="w-5 h-5" />
        </Button>

        {/* Textarea + ghost text overlay */}
        <div className="flex-1 relative">
          <label htmlFor="chat-input" className="sr-only">Message à THÉRÈSE</label>
          <textarea
            id="chat-input"
            ref={textareaRef}
            data-testid="chat-message-input"
            value={input}
            onChange={handleInput}
            onKeyDown={handleKeyDown}
            placeholder={
              hasQueuedPrompt
                ? 'Un message en file d\'attente'
                : isStreaming
                  ? 'Ajouter un message à la file...'
                  : modelChecking
                    ? 'Vérification du modèle disponible...'
                    : modelUnavailable
                      ? 'Tu peux écrire une demande locale, par exemple « Rappelle-moi à 10 h »'
                      : isOffline
                        ? 'En attente de connexion...'
                        : PLACEHOLDER_COMPOSEUR
            }
            disabled={composeurBloque}
            rows={MIN_ROWS}
            className={cn(
              'w-full resize-none bg-transparent text-text placeholder:text-text-muted',
              'disabled:opacity-50 disabled:cursor-not-allowed',
              'text-sm leading-6 py-1.5 max-h-72 [@media(max-height:560px)]:max-h-[min(5rem,16vh)] [@media(max-height:560px)]:py-0.5'
            )}
          />
        </div>

        {/* Voice button */}
        <VoiceDictationButton
          key={currentConversationId}
          raccourciLocal
          onCaptureChange={setMicroActif}
          onBusyChange={setDicteeOccupee}
          onTranscript={handleTranscript}
          onError={handleVoiceError}
          disabled={isDisabled}
        />

        {/* Send / Stop buttons */}
        {isStreaming && (
          <Button
            variant="primary"
            size="icon"
            className="h-11 w-11 flex-shrink-0 bg-error-fill text-error-ink hover:bg-error-fill/80"
            onClick={stopStreaming}
            title="Arrêter la réponse"
            aria-label="Arrêter la réponse"
          >
            <Square className="w-4 h-4" />
          </Button>
        )}
        {!isStreaming && input.trim() && (
          <Button
            variant="ghost"
            size="icon"
            className="h-11 w-11 flex-shrink-0 text-accent hover:bg-accent-tint"
            onClick={handleDeepResearch}
            disabled={dicteeEnCours || isDisabled || attachedFiles.some((file) => file.indexStatus !== 'ready')}
            title="Recherche approfondie (multi-sources)"
            aria-label="Lancer une recherche approfondie"
          >
            <Globe className="w-4 h-4" aria-hidden="true" />
          </Button>
        )}
        <Button
          variant="primary"
          size="icon"
          data-testid="chat-send-btn"
          className="h-11 w-11 flex-shrink-0"
          onClick={() => void sendMessage()}
          disabled={dicteeEnCours || (modelUnavailable && !localPossible) || composeurBloque || !input.trim() || Boolean(repriseActive?.disponibleÀ) || attachedFiles.some((file) => file.indexStatus !== 'ready')}
          title={isStreaming ? 'Envoyer en file d\'attente' : 'Envoyer (↵)'}
          aria-label={isStreaming ? 'Mettre le message en file d’attente' : 'Envoyer le message'}
        >
          <ArrowUp className="w-4 h-4" aria-hidden="true" />
        </Button>
      </div>

      {repriseActive && !isStreaming && (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-border bg-surface-elevated px-3 py-2">
          <p role="status" className="min-w-0 flex-1 text-sm text-text">{repriseActive.explication}</p>
          <button type="button" onClick={() => void sendMessage()}
            disabled={dicteeEnCours || isDisabled || Boolean(repriseActive.disponibleÀ) || attachedFiles.some((file) => file.indexStatus !== 'ready')}
            className="min-h-11 rounded-sm border border-border px-2 text-sm font-semibold text-text disabled:opacity-50">
            Relancer la réponse
          </button>
        </div>
      )}

      {/* Voice error message */}
      {voiceError && (
        <div role="alert" className="mt-2 flex items-start gap-2 rounded-md border border-error/20 bg-error/10 p-2">
          <p className="flex-1 text-xs text-error">{voiceError}</p>
          <button type="button" onClick={() => setVoiceError(null)} aria-label="Fermer l’erreur de dictée" className="text-error"><X className="h-3.5 w-3.5" /></button>
        </div>
      )}

      {draftError && (
        <div role="alert" className="mt-2 flex items-center gap-2 rounded-md border border-error/40 bg-[var(--color-error-tint)] p-2 text-xs text-error">
          <p className="min-w-0 flex-1">{draftError}</p>
          <button type="button" onClick={retrySave} className="min-h-11 rounded-sm border border-error px-2 font-semibold">Réessayer</button>
        </div>
      )}

      {avisSelecteurFichier && (
        <div className="mt-2 flex items-center gap-2 rounded-md border border-border bg-surface-elevated px-3">
          <p role="status" className="flex-1 py-2 text-sm text-text">{avisSelecteurFichier}</p>
          <button
            type="button"
            onClick={() => setAvisSelecteurFichier(null)}
            aria-label="Fermer l’information sur les pièces jointes"
            className="flex size-11 shrink-0 items-center justify-center text-text-muted hover:text-text"
          >
            <X className="size-4" />
          </button>
        </div>
      )}

      {/* Hints + indicateur sauvegarde */}
      <div className="mt-2 flex flex-wrap items-center justify-center gap-x-4 gap-y-1">
        {showKeyboardHints && <p className="text-xs text-text-muted">
          <kbd className="px-1 rounded-sm bg-surface-elevated">⇧</kbd>+
          <kbd className="px-1 rounded-sm bg-surface-elevated">↵</kbd> nouvelle ligne
        </p>}
        {showKeyboardHints && <p className="text-xs text-text-muted">
          <kbd className="px-1 rounded-sm bg-surface-elevated">{/Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl'}</kbd>+
          <kbd className="px-1 rounded-sm bg-surface-elevated">K</kbd> rechercher
        </p>}
        {showKeyboardHints && <p className="text-xs text-text-muted">
          <kbd className="rounded-sm bg-surface-elevated px-1">{TOUCHES_DICTEE_CHAT}</kbd> dicter
        </p>}
        {lastSavedAt && (
          <SavedIndicator savedAt={lastSavedAt} />
        )}
      </div>
    </div>
  );
}
