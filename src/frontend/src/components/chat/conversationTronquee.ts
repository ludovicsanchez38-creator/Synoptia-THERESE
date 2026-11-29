/**
 * Lot F (revue 30/08) : une conversation dont le listing annonce plus de
 * messages que l'écran n'en a chargé. Sans ça, rouvrir un fil de 110
 * messages masquait les 10 plus anciens.
 */
export function nombreMessagesManquants(conv: {
  messageCount?: number;
  messages: { length: number };
} | null): number {
  if (!conv) return 0;
  return Math.max(0, (conv.messageCount ?? 0) - conv.messages.length);
}
