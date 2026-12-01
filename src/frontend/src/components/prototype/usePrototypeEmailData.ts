import { useCallback, useEffect, useRef, useState } from 'react';
import {
  createDraft,
  generateEmailResponse,
  getEmailAuthStatus,
  getEmailMessage,
  listEmailMessages,
  type EmailAccount,
  type EmailMessage,
  type SendEmailRequest,
} from '../../services/api/email';
import { useEmailStore } from '../../stores/emailStore';
import { mapEmailList } from './emailReadModels';
import type { ReadResource } from './usePrototypeReadData';

export interface EmailInboxData {
  accounts: EmailAccount[];
  currentAccount: EmailAccount | null;
  messages: EmailMessage[];
  failedMessages: number;
  /** True si la page demandée (30) est saturée : le compteur n'est pas celui de la boîte. */
  listeIncomplete?: boolean;
}

export type EmailTone = 'formal' | 'friendly' | 'neutral';
export type EmailLength = 'short' | 'medium' | 'detailed';

const boiteEnChargement = { status: 'loading', data: null, error: null } as const;

export function usePrototypeEmailData(enabled = true) {
  const [inboxResource, setInboxResource] = useState<ReadResource<EmailInboxData>>(boiteEnChargement);
  const [messageResource, setMessageResource] = useState<ReadResource<EmailMessage> | null>(null);
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null);
  const inboxRequestId = useRef(0);
  const messageRequestId = useRef(0);

  const refreshInbox = useCallback(async () => {
    const requestId = ++inboxRequestId.current;
    setInboxResource(boiteEnChargement);
    let comptesVerifies = false;
    try {
      const status = await getEmailAuthStatus();
      if (requestId !== inboxRequestId.current) return;
      comptesVerifies = true;

      useEmailStore.getState().setAccounts(status.accounts);
      if (status.accounts.length === 0) {
        useEmailStore.getState().setCurrentAccount(null);
        useEmailStore.getState().setMessages([]);
        setInboxResource({
          status: 'ready',
          data: { accounts: [], currentAccount: null, messages: [], failedMessages: 0, listeIncomplete: false },
          error: null,
        });
        return;
      }

      const store = useEmailStore.getState();
      const currentAccount = status.accounts.find((account) => account.id === store.currentAccountId) ?? status.accounts[0];
      store.setCurrentAccount(currentAccount.id);

      const response = await listEmailMessages(currentAccount.id, {
        maxResults: 30,
        labelIds: ['INBOX'],
      });
      if (requestId !== inboxRequestId.current) return;

      const messages = mapEmailList(response.messages, useEmailStore.getState().messages);
      useEmailStore.getState().setMessages(messages);
      setInboxResource({
        status: 'ready',
        data: {
          accounts: status.accounts,
          currentAccount,
          messages,
          failedMessages: response.messages.length - messages.length,
          listeIncomplete: Boolean(response.nextPageToken) || response.messages.length >= 30,
        },
        error: null,
      });
    } catch {
      if (requestId !== inboxRequestId.current) return;
      setInboxResource({
        status: 'error',
        data: null,
        error: comptesVerifies
          ? 'Impossible de charger les messages pour le moment.'
          : 'Impossible de vérifier la connexion de tes comptes e-mail pour le moment. Réessaie.',
      });
    }
  }, []);

  const openMessage = useCallback(async (messageId: string) => {
    const currentAccountId = useEmailStore.getState().currentAccountId;
    if (!currentAccountId) {
      setMessageResource({ status: 'error', data: null, error: 'Aucun compte email actif.' });
      return;
    }

    setSelectedMessageId(messageId);
    const requestId = ++messageRequestId.current;
    setMessageResource({ status: 'loading', data: null, error: null });
    try {
      const message = await getEmailMessage(currentAccountId, messageId);
      if (requestId !== messageRequestId.current) return;
      useEmailStore.getState().updateMessage(messageId, message);
      setMessageResource({ status: 'ready', data: message, error: null });
    } catch {
      if (requestId !== messageRequestId.current) return;
      setMessageResource({
        status: 'error',
        data: null,
        error: 'Impossible de charger le contenu complet de ce message.',
      });
    }
  }, []);

  const retryMessage = useCallback(async () => {
    if (selectedMessageId) await openMessage(selectedMessageId);
  }, [openMessage, selectedMessageId]);

  const generateDraft = useCallback(async (
    messageId: string,
    tone: EmailTone,
    length: EmailLength,
    ...intention: [string?]
  ) => {
    const accountId = useEmailStore.getState().currentAccountId;
    if (!accountId) throw new Error('Aucun compte email actif.');
    const result = await generateEmailResponse(messageId, accountId, tone, length, ...intention);
    return result.ai_generation_id ? { draft: result.draft, ai_generation_id: result.ai_generation_id } : result.draft;
  }, []);

  // B-060 : `draftId` porte le brouillon deja pose chez le fournisseur. Sans
  // lui on cree, avec lui on remplace. Il n'est transmis que lorsqu'il existe,
  // pour que la creation reste une creation et non un remplacement de rien.
  const saveDraft = useCallback(async (request: SendEmailRequest, draftId?: string | null) => {
    const accountId = useEmailStore.getState().currentAccountId;
    if (!accountId) throw new Error('Aucun compte email actif.');
    if (!draftId) return createDraft(accountId, request);
    return createDraft(accountId, request, draftId);
  }, []);

  useEffect(() => {
    if (!enabled) {
      // Une vue complète peut changer la boîte active pendant que la carte est masquée.
      setInboxResource(boiteEnChargement);
      return undefined;
    }
    void refreshInbox();
    return () => {
      inboxRequestId.current += 1;
      messageRequestId.current += 1;
    };
  }, [enabled, refreshInbox]);

  return {
    inboxResource,
    messageResource,
    selectedMessageId,
    refreshInbox,
    openMessage,
    retryMessage,
    generateDraft,
    saveDraft,
  };
}
