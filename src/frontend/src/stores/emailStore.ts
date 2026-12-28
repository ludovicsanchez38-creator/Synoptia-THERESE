/**
 * THÉRÈSE v2 - Email Store
 *
 * Zustand store for email management.
 * Phase 1 Frontend - Email
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { EmailAccount, EmailMessage, EmailLabel } from '../services/api';
import type { VerificationEnvoi } from '../services/api/suiviReponses';

/** 0.93 : le mail qui vient de partir, à retrouver dans les messages envoyés. En mémoire vive seulement. */
export interface DernierEnvoi {
  /** Unique par envoi : deux mails identiques ont chacun leur reçu. */
  cle: string;
  accountId: string;
  destinataires: string[];
  objet: string;
  messageId?: string;
  /** Adresses que le serveur a refusées alors qu'il a servi les autres. */
  refusees?: string[];
  depuis: string;
  /** Déjà constaté par la Rédaction, quand l'accusé du serveur s'était perdu. */
  verification?: VerificationEnvoi;
}

interface EmailStore {
  // Accounts
  accounts: EmailAccount[];
  currentAccountId: string | null;
  setAccounts: (accounts: EmailAccount[]) => void;
  addAccount: (account: EmailAccount) => void;
  removeAccount: (accountId: string) => void;
  setCurrentAccount: (accountId: string | null) => void;

  // Messages
  messages: EmailMessage[];
  currentMessageId: string | null;
  setMessages: (messages: EmailMessage[]) => void;
  addMessage: (message: EmailMessage) => void;
  updateMessage: (messageId: string, updates: Partial<EmailMessage>) => void;
  removeMessage: (messageId: string) => void;
  setCurrentMessage: (messageId: string | null) => void;

  // Labels
  labels: EmailLabel[];
  currentLabelId: string | null;
  setLabels: (labels: EmailLabel[]) => void;
  addLabel: (label: EmailLabel) => void;
  updateLabel: (labelId: string, updates: Partial<EmailLabel>) => void;
  removeLabel: (labelId: string) => void;
  setCurrentLabel: (labelId: string | null) => void;

  // UI State
  isEmailPanelOpen: boolean;
  enAttenteDemandee: boolean;
  /** 0.93 : le suivi désigné par une alerte, à montrer dans « En attente ». */
  suiviDemande: string | null;
  isComposing: boolean;
  /**
   * Q1 de la carte des personas (Ludo, 05/12 à 19h10) : dans le volet, la
   * composition vit dans l'onglet Rédaction, gardée quand on passe à la
   * Boîte. Tant qu'elle y est, une nouvelle demande (Nouveau message,
   * Répondre…) ne l'écrase pas : elle est refusée et compte ici, pour que
   * le volet ramène à la Rédaction en cours.
   */
  compositionDansLaRedaction: boolean;
  compositionRefusee: number;
  /** État de l’envoi du brouillon courant, conservé si le panneau est remonté. */
  envoiBrouillon: { etat: 'en cours' | 'incertain' } | null;
  /** Identifiant du brouillon sauvegardé en cours de correction, en mémoire vive uniquement. */
  editingDraftId: string | null;
  /** `messageId` : le message auquel on répond, pour que la réponse reste dans son fil. */
  draftReply: { compteReceptionId: string; compteEnvoiId: string; messageId?: string } | null;
  dernierEnvoi: DernierEnvoi | null;
  draftRecipients: string[];
  draftReplyTo: string[];
  draftCc: string[];
  draftBcc: string[];
  draftSubject: string;
  draftBody: string;
  draftGenerationId?: string;
  draftIsHtml: boolean;
  toggleEmailPanel: () => void;
  setIsComposing: (isComposing: boolean) => void;
  setDraftRecipients: (recipients: string[]) => void;
  setDraftCc: (cc: string[]) => void;
  setDraftBcc: (bcc: string[]) => void;
  setDraftSubject: (subject: string) => void;
  setDraftBody: (body: string) => void;
  setDraftIsHtml: (isHtml: boolean) => void;
  setCompteEnvoiReponse: (accountId: string) => void;
  clearDraft: () => void;
  startComposing: (recipients: string[], subject: string, body: string, replyTo?: string[], generationId?: string,
    compteReceptionId?: string, messageId?: string) => void;

  // Auth
  needsReauth: boolean;
  setNeedsReauth: (needsReauth: boolean) => void;

  // Filters & Search
  searchQuery: string;
  selectedLabels: string[];
  setSearchQuery: (query: string) => void;
  setSelectedLabels: (labels: string[]) => void;
  toggleLabel: (labelId: string) => void;

  // Refresh
  refreshCounter: number;
  triggerRefresh: () => void;

  // Pagination
  pageToken: string | null;
  hasMore: boolean;
  setPageToken: (token: string | null) => void;
  setHasMore: (hasMore: boolean) => void;
}

export const useEmailStore = create<EmailStore>()(
  persist(
    (set, get) => ({
      // Accounts
      accounts: [],
      currentAccountId: null,
      setAccounts: (accounts) => set({ accounts }),
      addAccount: (account) => set({ accounts: [...get().accounts, account] }),
      removeAccount: (accountId) =>
        set({
          accounts: get().accounts.filter((a) => a.id !== accountId),
          currentAccountId: get().currentAccountId === accountId ? null : get().currentAccountId,
        }),
      setCurrentAccount: (accountId) => {
        // Finding 4 (30/08) : poser l'id sans vider laissait la liste, les
        // labels Gmail et le brouillon de A sous le nom de B.
        if (get().currentAccountId === accountId) {
          set({ currentAccountId: accountId });
          return;
        }
        // Q1 des personas (05/12) : la Rédaction peut s'ouvrir avant que la
        // boîte soit lue ; le premier compte posé ne jette pas sa composition
        // (aucun compte précédent dont elle serait le brouillon).
        if (get().currentAccountId === null && get().compositionDansLaRedaction) {
          set({ currentAccountId: accountId });
          return;
        }
        set({
          currentAccountId: accountId,
          envoiBrouillon: null,
          editingDraftId: null,
          messages: [],
          currentMessageId: null,
          labels: [],
          currentLabelId: null,
          selectedLabels: [],
          needsReauth: false,
          pageToken: null,
          hasMore: false,
          draftReply: null,
          draftRecipients: [],
          draftReplyTo: [],
          draftCc: [],
          draftBcc: [],
          draftSubject: '',
          draftBody: '',
          draftGenerationId: undefined,
          draftIsHtml: false,
          isComposing: false,
        });
      },

      // Messages
      messages: [],
      currentMessageId: null,
      setMessages: (messages) => set({ messages }),
      addMessage: (message) => set({ messages: [message, ...get().messages] }),
      updateMessage: (messageId, updates) =>
        set({
          messages: get().messages.map((m) => (m.id === messageId ? { ...m, ...updates } : m)),
        }),
      removeMessage: (messageId) =>
        set({
          messages: get().messages.filter((m) => m.id !== messageId),
          currentMessageId: get().currentMessageId === messageId ? null : get().currentMessageId,
        }),
      setCurrentMessage: (messageId) => set({ currentMessageId: messageId }),

      // Labels
      labels: [],
      currentLabelId: null,
      setLabels: (labels) => set({ labels }),
      addLabel: (label) => set({ labels: [...get().labels, label] }),
      updateLabel: (labelId, updates) =>
        set({
          labels: get().labels.map((l) => (l.id === labelId ? { ...l, ...updates } : l)),
        }),
      removeLabel: (labelId) =>
        set({
          labels: get().labels.filter((l) => l.id !== labelId),
          currentLabelId: get().currentLabelId === labelId ? null : get().currentLabelId,
        }),
      setCurrentLabel: (labelId) => {
        if (get().currentLabelId === labelId) return;
        set({
          currentLabelId: labelId,
          messages: [],
          currentMessageId: null,
          pageToken: null,
          hasMore: false,
        });
      },

      // UI State
      editingDraftId: null,
      isEmailPanelOpen: false,
      enAttenteDemandee: false,
      suiviDemande: null,
      isComposing: false,
      compositionDansLaRedaction: false,
      compositionRefusee: 0,
      envoiBrouillon: null,
      draftReply: null,
      dernierEnvoi: null,
      draftRecipients: [],
      draftReplyTo: [],
      draftCc: [],
      draftBcc: [],
      draftSubject: '',
      draftBody: '',
          draftGenerationId: undefined,
      draftIsHtml: false,
      toggleEmailPanel: () => set({ isEmailPanelOpen: !get().isEmailPanelOpen }),
      setIsComposing: (isComposing) => {
        if (isComposing && get().isComposing && get().compositionDansLaRedaction) {
          set({ compositionRefusee: get().compositionRefusee + 1 });
          return;
        }
        set(isComposing ? { isComposing } : { isComposing, compositionDansLaRedaction: false });
      },
      setDraftRecipients: (recipients) => set({ draftRecipients: recipients }),
      setDraftCc: (cc) => set({ draftCc: cc }),
      setDraftBcc: (bcc) => set({ draftBcc: bcc }),
      setDraftSubject: (subject) => set({ draftSubject: subject }),
      setDraftBody: (body) => set({ draftBody: body }),
      setDraftIsHtml: (isHtml) => set({ draftIsHtml: isHtml }),
      setCompteEnvoiReponse: (compteEnvoiId) => {
        const { draftReply, accounts } = get();
        if (draftReply && accounts.some((compte) => compte.id === compteEnvoiId)) {
          set({ draftReply: { ...draftReply, compteEnvoiId } });
        }
      },
      clearDraft: () =>
        set({
          envoiBrouillon: null,
          editingDraftId: null,
          draftReply: null,
          draftRecipients: [],
          draftReplyTo: [],
          draftCc: [],
          draftBcc: [],
          draftSubject: '',
          draftBody: '',
      draftGenerationId: undefined,
          draftIsHtml: false,
          isComposing: false,
          compositionDansLaRedaction: false,
        }),
      startComposing: (recipients, subject, body, replyTo = [], generationId, compteReceptionId, messageId) => {
        if (get().isComposing && get().compositionDansLaRedaction) {
          set({ compositionRefusee: get().compositionRefusee + 1 });
          return;
        }
        set({
          envoiBrouillon: null,
          editingDraftId: null,
          draftReply: compteReceptionId
            ? { compteReceptionId, compteEnvoiId: compteReceptionId, ...(messageId ? { messageId } : {}) }
            : null,
          draftRecipients: recipients,
          draftReplyTo: replyTo,
          draftCc: [],
          draftBcc: [],
          draftSubject: subject,
          draftBody: body,
          draftGenerationId: generationId,
          draftIsHtml: false,
          isComposing: true,
        });
      },

      // Auth
      needsReauth: false,
      setNeedsReauth: (needsReauth) => set({ needsReauth }),

      // Filters & Search
      searchQuery: '',
      selectedLabels: [],
      setSearchQuery: (query) => set({ searchQuery: query }),
      setSelectedLabels: (labels) => set({ selectedLabels: labels }),
      toggleLabel: (labelId) => {
        const { selectedLabels } = get();
        if (selectedLabels.includes(labelId)) {
          set({ selectedLabels: selectedLabels.filter((l) => l !== labelId) });
        } else {
          set({ selectedLabels: [...selectedLabels, labelId] });
        }
      },

      // Refresh
      refreshCounter: 0,
      triggerRefresh: () => set((state) => ({ refreshCounter: state.refreshCounter + 1 })),

      // Pagination
      pageToken: null,
      hasMore: false,
      setPageToken: (token) => set({ pageToken: token }),
      setHasMore: (hasMore) => set({ hasMore }),
    }),
    {
      name: 'therese-email-store',
      partialize: (state) => ({
        accounts: state.accounts,
        currentAccountId: state.currentAccountId,
      }),
    }
  )
);
