import { useEmailStore } from '../stores/emailStore';

interface Message { compte: string; id: string }
let visible: Message | null = null;

/** Le volet conserve sa sélection à la fermeture. Seul le message encore affiché
 *  avec ses pièces peut servir de référence à « la pièce jointe ». */
export function montrerPiecesDuMail(compte: string, id: string) {
  const message = { compte, id };
  visible = message;
  return () => { if (visible === message) visible = null; };
}

export function selectionMail() {
  const { currentAccountId, currentMessageId, isComposing } = useEmailStore.getState();
  const ouvert = visible && !isComposing && visible.compte === currentAccountId && visible.id === currentMessageId;
  return {
    ...(currentAccountId ? { email_account_id: currentAccountId } : {}),
    ...(ouvert && currentMessageId ? { email_message_id: currentMessageId } : {}),
  };
}
