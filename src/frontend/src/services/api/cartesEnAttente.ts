import { request } from './core';
import type { PendingConfirmation } from '../../stores/toolConfirmationStore';

/** 0.91 (lot cartes) : les cartes que le moteur garde en attente pour ce fil. */
export async function lireLesCartesEnAttente(
  conversationId: string,
): Promise<Array<Omit<PendingConfirmation, 'conversationId'>>> {
  type CarteReprise = Omit<PendingConfirmation, 'conversationId' | 'idMessageAvis'> & { message_id?: string };
  const reponse = await request<{ confirmations?: CarteReprise[] }>(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/confirmations`,
  );
  return (reponse.confirmations ?? []).map(({ message_id, ...carte }) =>
    message_id ? { ...carte, idMessageAvis: message_id } : carte);
}
