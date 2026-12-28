/**
 * THÉRÈSE v2 - Conversation Sync Hook
 *
 * Syncs local conversation state with backend SQLite database.
 * Handles:
 * - Initial sync on app startup
 * - Loading messages when conversation changes
 * - Periodic refresh of conversation list
 */

import { useEffect, useCallback, useRef } from 'react';
import { activerSauvegardeChat, migrerCacheChat } from '../lib/chatPersistence';
import { useAgentMemoryStore } from '../stores/agentMemoryStore';
import { useStatusStore } from '../stores/statusStore';
import { useChatStore, type Message, type Conversation } from '../stores/chatStore';
import {
  listConversations,
  getConversationMessages,
  type ConversationResponse,
  type MessageResponse,
} from '../services/api';

/**
 * BUG-130 : reconstruit un message local depuis la réponse backend en
 * restaurant le fichier de skill généré (extra_data JSON `{skill_file: {...}}`)
 * et le provider (badge local/cloud). Sans cette restauration, au rechargement
 * d'une conversation un ancien message de génération de fichier réafficherait
 * le code brut du générateur, sans bouton de téléchargement. Le fichier lui-même
 * survit sur disque (outputs/ + download par id), seul le lien était perdu.
 */
export function formatMessageFromResponse(msg: MessageResponse): Message {
  // BUG-136 : nouveau format {skill_files: [...]} (liste), lecture du legacy
  // {skill_file: {...}} conservée pour les messages persistés avant le fix.
  let skillFiles: NonNullable<Message['skillFiles']> = [];
  let contexte: Message['contexte'];
  let coutReponse: number | undefined;
  let memoryReceipts: Message['memoryReceipts'];
  let memoryUsed: string[] | undefined;
  let referencesDossier: string[] | undefined;
  let imageId: string | undefined;
  let dossierCree: string | undefined;
  let carteLocale: Message['carteLocale'];
  // Revue Soso : le frontend doit savoir qu'un message portait des pièces
  // jointes. Sans cela, une conversation rechargée ignore que le backend va
  // rejouer ces documents, et le consentement demandé ne mentionne rien.
  let hasAttachments = false;
  let webSources: NonNullable<Message['webSources']> = [];
  let avis: string[] = [];
  if (msg.extra_data) {
    try {
      const parsed = JSON.parse(msg.extra_data);
      if (parsed && typeof parsed === 'object') {
        const cout = parsed.cout_reponse_eur;
        if (typeof cout === 'number' && Number.isFinite(cout) && cout >= 0) {
          coutReponse = cout;
        }
        if (Array.isArray(parsed.skill_files)) {
          skillFiles = parsed.skill_files as NonNullable<Message['skillFiles']>;
        } else if (parsed.skill_file) {
          skillFiles = [parsed.skill_file as NonNullable<Message['skillFile']>];
        }
        if (Array.isArray(parsed.memory_used)) memoryUsed = parsed.memory_used.filter((id: unknown) => typeof id === "string");
        if (Array.isArray(parsed.memory_receipts)) memoryReceipts = parsed.memory_receipts;
        if (typeof parsed.image_id === 'string') imageId = parsed.image_id;
        if (typeof parsed.dossier_cree === 'string') dossierCree = parsed.dossier_cree;
        if (['point', 'rappel', 'suivi'].includes(parsed.carte_locale?.type)) {
          carteLocale = (parsed.carte_locale.type === 'point' || parsed.carte_locale.type === 'suivi') ? { ...parsed.carte_locale, message_id: msg.id } : parsed.carte_locale;
        }
        hasAttachments = Array.isArray(parsed.attachments) && parsed.attachments.length > 0;
        // Tour 11 : avis système conservés à part, jamais dans le contenu.
        if (Array.isArray(parsed.avis)) avis = parsed.avis.filter((a: unknown): a is string => typeof a === 'string');
        if (Array.isArray(parsed.references_dossier)) {
          referencesDossier = parsed.references_dossier.filter((chemin: unknown): chemin is string => typeof chemin === 'string');
        }
        if (Array.isArray(parsed.sources)) {
          webSources = parsed.sources as NonNullable<Message['webSources']>;
        }
        const brut = parsed.contexte;
        if (
          brut
          && typeof brut === 'object'
          && typeof brut.messages_relus === 'number'
          && typeof brut.messages_transmis === 'number'
        ) {
          contexte = {
            messages_relus: brut.messages_relus,
            messages_transmis: brut.messages_transmis,
            ...(typeof brut.caracteres_retires === 'number' && brut.caracteres_retires > 0
              ? { caracteres_retires: brut.caracteres_retires }
              : {}),
          };
        }
      }
    } catch {
      // extra_data non-JSON ou corrompu : on ignore, le message reste affichable.
    }
  }
  const usage: Message['usage'] = msg.role === 'assistant' && msg.model
    && typeof msg.tokens_in === 'number' && typeof msg.tokens_out === 'number'
    ? {
        input_tokens: msg.tokens_in,
        output_tokens: msg.tokens_out,
        cost_eur: coutReponse,
        model: msg.model,
        provider: msg.provider ?? undefined,
      }
    : undefined;
  return {
    id: msg.id,
    role: msg.role as 'user' | 'assistant' | 'system',
    content: msg.content,
    hasAttachments,
    ...(msg.role === 'assistant' && msg.model === 'action-deterministe' ? { gesteLocal: true, dossierCree } : {}),
    ...(carteLocale ? { carteLocale } : {}),
    ...(memoryReceipts ? { memoryReceipts } : {}),
    ...(memoryUsed ? { memoryUsed } : {}),
    ...(imageId ? { imageId } : {}),
    timestamp: new Date(msg.created_at),
    ...(msg.provider ? { provider: msg.provider } : {}),
    ...(usage ? { usage } : {}),
    ...(skillFiles.length > 0
      ? { skillFile: skillFiles[0], skillFiles }
      : {}),
    ...(webSources.length > 0 ? { webSources } : {}),
    ...(referencesDossier?.length ? { referencesDossier } : {}),
    ...(contexte ? { contexte } : {}),
    ...(avis.length > 0 ? { avis } : {}),
  };
}

/**
 * Hook to sync conversations from backend on app startup.
 * Loads conversation list and optionally restores last active conversation.
 */
/**
 * Traduit une conversation du backend vers le format local.
 *
 * Extrait du hook (0.43) pour être testable : le mapping perdait `project_id`,
 * si bien que l'en-tête du chat annonçait « Toute la mémoire » alors que le
 * backend cloisonnait réellement sur un projet. Un affichage qui ment sur la
 * cloison est pire que pas de cloison du tout.
 */
/** Lot F : le GET /conversations est paginé (50). Une seule page laissait
 *  les plus anciennes injoignables. On enchaîne les pages jusqu'à épuisement
 *  ou un plafond de sécurité — au-delà, on avoue la troncature. */
export const PAGE_CONVERSATIONS = 50;
export const PLAFOND_CONVERSATIONS = 500;
export const PAGE_MESSAGES = 100;

export async function lireMessagesAvant(conversationId: string, ancre: string): Promise<Message[]> {
  // La route inclut le message demandé en dernière position.
  const page = await getConversationMessages(conversationId, PAGE_MESSAGES + 1, ancre);
  if (page.at(-1)?.id !== ancre) throw new Error('Ancre absente de la page');
  return page.slice(0, -1).map(formatMessageFromResponse);
}

export async function chargerConversationsPaginees(
  lister: (limit: number, offset: number) => Promise<ConversationResponse[]>,
  pageSize = PAGE_CONVERSATIONS,
  plafond = PLAFOND_CONVERSATIONS,
): Promise<{ conversations: ConversationResponse[]; truncated: boolean }> {
  const conversations: ConversationResponse[] = [];
  let offset = 0;
  while (offset < plafond) {
    const page = await lister(pageSize, offset);
    conversations.push(...page);
    if (page.length < pageSize) {
      return { conversations, truncated: false };
    }
    offset += pageSize;
  }
  return { conversations, truncated: true };
}

export function formatConversationFromResponse(conv: ConversationResponse) {
  return {
    id: conv.id,
    title: conv.title || 'Nouvelle conversation',
    messages: [] as Message[], // Messages loaded on demand
    createdAt: new Date(conv.created_at),
    updatedAt: new Date(conv.updated_at),
    messageCount: conv.message_count,
    synced: true,
    projectId: conv.project_id ?? null,
    memoryScope: conv.memory_scope ?? 'global',
    pinnedAt: conv.pinned_at ?? null,
  };
}

export function useConversationSync() {
  const { setConversations, setConversationMessages, currentConversationId, conversations } = useChatStore();
  const initialSyncDone = useRef(false);
  const lastLoadedConversationId = useRef<string | null>(null);

  // Load conversations from backend and merge with local
  const syncConversations = useCallback(async (): Promise<Conversation[]> => {
    try {
      await migrerCacheChat();
      activerSauvegardeChat();
      const { conversations: backendConversations, truncated } =
        await chargerConversationsPaginees(listConversations);

      // Convert backend format to local format
      const syncedConversations = backendConversations.map(formatConversationFromResponse);

      // Get current local conversations (from Zustand state)
      const localConversations = useChatStore.getState().conversations;

      // Préserver les messages locaux non encore synchronisés (BUG-068)
      // Ex: messages de génération d'image stockés uniquement en local
      const mergedSynced = syncedConversations.map((synced) => {
        const local = localConversations.find((l) => l.id === synced.id);
        if (local && local.messages.length > 0) {
          // Toujours préserver les messages locaux existants plutôt qu'un tableau vide du backend
          return {
            ...synced,
            messages: local.messages,
            messageCount: Math.max(local.messages.length, synced.messageCount || 0),
            anciensNonCharges: local.anciensNonCharges,
            messagesAjoutesAuDebut: local.messagesAjoutesAuDebut,
          };
        }
        return synced;
      });

      // Find local-only conversations (not synced to backend)
      const localOnlyConversations = localConversations.filter(
        (local) => !local.synced && !mergedSynced.some((synced) => synced.id === local.id)
      );

      // Merge: backend conversations first (sorted by date), then local-only
      const mergedConversations = [...mergedSynced, ...localOnlyConversations];

      setConversations(mergedConversations);
      useChatStore.getState().setConversationsTruncated(truncated);

      return syncedConversations;
    } catch {
      useStatusStore.getState().addNotification({ type: 'error', title: 'Reprise des échanges interrompue', message: 'Le cache reste conservé. Réessaie la synchronisation quand la base sera disponible.', duration: 0,
        action: { label: 'Réessayer', onClick: () => { void syncConversations(); } } });
      return [];
    }
  }, [setConversations]);

  // Load messages for a specific conversation
  const loadConversationMessages = useCallback(async (conversationId: string) => {
    try {
      const source = useAgentMemoryStore.getState();
      const cible = source.sourceConversationId === conversationId ? source.sourceMessageId : null;
      const filLocal = () => useChatStore.getState().conversations.find(c => c.id === conversationId);
      const videAuDepart = !filLocal()?.messages.length;
      const messages = cible ? await getConversationMessages(conversationId, PAGE_MESSAGES, cible) : await getConversationMessages(conversationId);

      // La première lecture peut finir après la première réponse. Un fil
      // encore vide au départ ne doit pas effacer l’échange arrivé entre-temps.
      if (videAuDepart && messages.length === 0 && filLocal()?.messages.length) return [];

      // Convert backend format to local format (restaure fichier de skill + provider)
      const formattedMessages = messages.map(formatMessageFromResponse);

      // Update store with loaded messages
      // Près d’un message source, le total du fil comprend aussi des messages plus récents.
      if (cible) setConversationMessages(conversationId, formattedMessages, messages.length < PAGE_MESSAGES ? 0 : null);
      else setConversationMessages(conversationId, formattedMessages);

      return formattedMessages;
    } catch (error) {
      console.error('Failed to load conversation messages:', error);
      return [];
    }
  }, [setConversationMessages]);

  useEffect(() => {
    const erreur = (evenement: Event) => useStatusStore.getState().addNotification({ type: 'error',
      title: 'Échange en attente de sauvegarde',
      message: (evenement as CustomEvent<{ message?: string }>).detail?.message
        || 'Garde cette fenêtre ouverte et réessaie la synchronisation.', duration: 0,
      action: { label: 'Réessayer', onClick: () => { void syncConversations(); } } });
    window.addEventListener('therese:chat-save-error', erreur);
    return () => window.removeEventListener('therese:chat-save-error', erreur);
  }, [syncConversations]);

  const sourceMessageId = useAgentMemoryStore(s => s.sourceMessageId);
  const sourceConversationId = useAgentMemoryStore(s => s.sourceConversationId);
  useEffect(() => {
    if (sourceMessageId && sourceConversationId) void loadConversationMessages(sourceConversationId);
  }, [sourceMessageId, sourceConversationId, loadConversationMessages]);

  // Initial sync on mount
  useEffect(() => {
    if (initialSyncDone.current) return;
    initialSyncDone.current = true;

    syncConversations().then((syncedConversations) => {
      // If there's a current conversation ID, load its messages
      if (currentConversationId && syncedConversations.length > 0) {
        const conv = syncedConversations.find((c: { id: string }) => c.id === currentConversationId);
        if (conv) {
          loadConversationMessages(currentConversationId);
          lastLoadedConversationId.current = currentConversationId;
        }
      }
    });
  }, [syncConversations, currentConversationId, loadConversationMessages]);

  // Load messages when conversation changes
  useEffect(() => {
    if (!currentConversationId) return;
    if (currentConversationId === lastLoadedConversationId.current) return;

    // Charger les messages depuis le backend seulement si la conversation est vide localement (BUG-068)
    const conv = conversations.find((c) => c.id === currentConversationId);
    if (conv && conv.synced && (!conv.messages || conv.messages.length === 0)) {
      loadConversationMessages(currentConversationId);
    }
    lastLoadedConversationId.current = currentConversationId;
  }, [currentConversationId, conversations, loadConversationMessages]);

  return {
    syncConversations,
    loadConversationMessages,
  };
}
