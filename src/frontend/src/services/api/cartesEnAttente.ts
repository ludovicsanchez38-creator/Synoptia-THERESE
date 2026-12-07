import { request } from './core';
import type { PendingConfirmation } from '../../stores/toolConfirmationStore';

/** 0.91 (lot cartes) : les cartes que le moteur garde en attente pour ce fil. */
export async function lireLesCartesEnAttente(
  conversationId: string,
): Promise<Array<Omit<PendingConfirmation, 'conversationId'>>> {
  const reponse = await request<{ confirmations?: Array<Omit<PendingConfirmation, 'conversationId'>> }>(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/confirmations`,
  );
  return reponse.confirmations ?? [];
}
