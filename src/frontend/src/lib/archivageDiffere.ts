import type { EmailMessage } from '../services/api';
import { useEmailStore } from '../stores/emailStore';

/**
 * Q4 de la carte des personas (Ludo, 05/12 à 19h10) : « Annuler » dans le
 * message qui confirme l'archivage, quelques secondes. L'archivage d'un lot
 * attend ce délai avant d'appeler le serveur ; aucun désarchivage n'est
 * demandé au moteur (un message IMAP déplacé change d'identifiant).
 */
export interface LotDArchivage {
  accountId: string;
  labelId: string | null;
  ids: string[];
  retires: { message: EmailMessage; index: number }[];
}

let delai = 6000;

export function delaiPourAnnulerLArchivage(): number {
  return delai;
}

/** Essais seulement. */
export function _reglerLeDelaiPourAnnuler(ms: number): void {
  delai = ms;
}

/** Remet des messages à leur place, si la liste affichée est encore celle du lot. */
export function remettreLesMessages(
  lot: LotDArchivage,
  retires: LotDArchivage['retires'],
  affichee: { accountId: string | null; labelId: string | null },
): void {
  if (!retires.length) return;
  if (affichee.accountId !== lot.accountId || affichee.labelId !== lot.labelId) return;
  const etat = useEmailStore.getState();
  const liste = [...etat.messages];
  for (const { message, index } of [...retires].sort((a, b) => a.index - b.index)) {
    if (liste.some((m) => m.id === message.id)) continue;
    liste.splice(Math.min(index, liste.length), 0, message);
  }
  etat.setMessages(liste);
}
