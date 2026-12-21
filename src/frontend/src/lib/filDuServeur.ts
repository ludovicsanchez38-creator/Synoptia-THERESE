import { getConversation, getConversationMessages } from '../services/api/chat';
import { formatConversationFromResponse, formatMessageFromResponse } from '../hooks/useConversationSync';
import { useChatStore } from '../stores/chatStore';

/**
 * 0.93 : un fil écrit par le moteur (le point du matin) n'est pas dans la liste
 * locale, ou y est resté à la veille. On le relit en entier avant de l'ouvrir.
 */
export async function relireLeFil(id: string): Promise<void> {
  const [reponse, messages] = await Promise.all([getConversation(id), getConversationMessages(id)]);
  const { conversations, setConversations } = useChatStore.getState();
  // Une réponse en cours d'écriture dans ce fil garde la main.
  if (conversations.find((fil) => fil.id === id)?.messages.some((message) => message.isStreaming)) return;
  const fil = { ...formatConversationFromResponse(reponse), messages: messages.map(formatMessageFromResponse) };
  setConversations([fil, ...conversations.filter((autre) => autre.id !== id)]);
}

export async function ouvrirLeFil(id: string): Promise<void> {
  await relireLeFil(id).catch(() => undefined);
  useChatStore.getState().loadConversation(id);
}
