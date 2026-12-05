import { create } from 'zustand';
import * as api from '../services/api';
import type { EmailMessage } from '../services/api';
import { ApiError } from '../services/api/core';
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
  lot: { accountId: string | null; labelId: string | null },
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

/**
 * Q4 vaut pour tout archivage (consigne de la publication 0.90, 05/12) :
 * « Archiver » depuis un message ouvert passe par le même délai. Le message
 * quitte la liste et la lecture passe au suivant tout de suite ; le message
 * qui confirme l'archivage porte « Annuler » le temps du délai, dans la
 * lecture si un message est ouvert, dans la barre de la liste sinon. Le
 * serveur n'est appelé qu'à la fin du délai, ou dès qu'on quitte la liste,
 * qu'on change de boîte ou de rubrique, ou qu'on archive un autre message.
 * L'état vit hors des composants : la lecture se ferme quand il n'y a pas de
 * message suivant, et la liste prend alors le relais.
 */
export interface LotDeLaLecture extends LotDArchivage {
  /** La liste affichée au moment du geste (compte et rubrique du store). */
  liste: { accountId: string | null; labelId: string | null };
  /** Le message ouvert à la place de l'archivé (le suivant), ou aucun. */
  apres: string | null;
  fournisseur?: string;
}

export interface ArchivageDeLaLecture {
  /** Le message archivé, encore annulable ; null hors du délai. */
  lot: LotDeLaLecture | null;
  /**
   * Le message qui confirme l'archivage, son annulation ou le refus du
   * serveur ; `pour` est le message ouvert à ce moment (null : la liste).
   * Pendant le délai, il se montre quel que soit le message ouvert.
   */
  annonce: { texte: string; erreur: boolean; pour: string | null } | null;
  /** Le message rouvert par « Annuler » (ou un refus), pour y rendre le focus. */
  aFocaliser: string | null;
}

export const useArchivageDeLaLecture = create<ArchivageDeLaLecture>(() => ({
  lot: null,
  annonce: null,
  aFocaliser: null,
}));

export const ANNONCE_MESSAGE_ARCHIVE = 'Message archivé.';
export const ANNONCE_ARCHIVAGE_ANNULE = 'Archivage annulé : le message reste dans la boîte.';

let minuterieDeLaLecture: ReturnType<typeof setTimeout> | null = null;

function listeDuStore(): { accountId: string | null; labelId: string | null } {
  const { currentAccountId, currentLabelId } = useEmailStore.getState();
  return { accountId: currentAccountId, labelId: currentLabelId };
}

function arreterLaMinuterie(): void {
  if (minuterieDeLaLecture) clearTimeout(minuterieDeLaLecture);
  minuterieDeLaLecture = null;
}

/** « Archiver » depuis la lecture : le message part de la liste, le suivant s'ouvre, « Annuler » reste le temps du délai. */
export function archiverLeMessageLu(message: EmailMessage, accountId: string, apres: string | null, fournisseur?: string): void {
  // Un archivage encore en attente part avant le suivant.
  void validerLArchivageDeLaLecture();
  const email = useEmailStore.getState();
  const index = email.messages.findIndex((m) => m.id === message.id);
  const lot: LotDeLaLecture = {
    accountId,
    labelId: email.currentLabelId,
    ids: [message.id],
    retires: [{ message, index: index === -1 ? email.messages.length : index }],
    liste: listeDuStore(),
    apres,
    fournisseur,
  };
  email.removeMessage(message.id);
  email.setCurrentMessage(apres);
  useArchivageDeLaLecture.setState({ lot, annonce: { texte: ANNONCE_MESSAGE_ARCHIVE, erreur: false, pour: apres }, aFocaliser: null });
  minuterieDeLaLecture = setTimeout(() => {
    minuterieDeLaLecture = null;
    void validerLArchivageDeLaLecture();
  }, delai);
}

/** « Annuler » : le message revient à sa place et se rouvre ; rien n'est parti. */
export function annulerLArchivageDeLaLecture(): void {
  const { lot } = useArchivageDeLaLecture.getState();
  if (!lot) return;
  arreterLaMinuterie();
  remettreLesMessages({ ...lot, ...lot.liste }, lot.retires, listeDuStore());
  useEmailStore.getState().setCurrentMessage(lot.ids[0]);
  useArchivageDeLaLecture.setState({
    lot: null,
    annonce: { texte: ANNONCE_ARCHIVAGE_ANNULE, erreur: false, pour: lot.ids[0] },
    aFocaliser: lot.ids[0],
  });
}

/**
 * Le délai passé (ou la liste quittée) : le serveur archive. Réussi, le
 * message qui confirme s'efface. Refusé, le message revient dans la liste
 * et le refus est dit ; si la lecture montre encore le message ouvert à sa
 * place, l'archivé s'y rouvre, comme si rien n'était parti.
 */
export async function validerLArchivageDeLaLecture(): Promise<void> {
  const { lot } = useArchivageDeLaLecture.getState();
  if (!lot) return;
  arreterLaMinuterie();
  useArchivageDeLaLecture.setState({ lot: null });
  const estLaDerniereAnnonce = () => useArchivageDeLaLecture.getState().lot === null
    && useArchivageDeLaLecture.getState().annonce?.texte === ANNONCE_MESSAGE_ARCHIVE;
  try {
    for (const id of lot.ids) {
      await api.archiverEmailMessage(lot.accountId, id);
      // Une mise à jour de la liste pendant le délai a pu le ramener.
      useEmailStore.getState().removeMessage(id);
    }
    if (estLaDerniereAnnonce()) useArchivageDeLaLecture.setState({ annonce: null });
  } catch (err) {
    const email = useEmailStore.getState();
    remettreLesMessages({ ...lot, ...lot.liste }, lot.retires, listeDuStore());
    const surLeSuivant = email.currentMessageId === lot.apres;
    if (surLeSuivant) email.setCurrentMessage(lot.ids[0]);
    let texte: string;
    if (err instanceof ApiError && err.status === 401 && (lot.fournisseur === 'gmail' || lot.fournisseur === 'microsoft')) {
      texte = lot.fournisseur === 'microsoft'
        ? 'Reconnecte ton compte Microsoft via la bannière en haut.'
        : 'Connexion Gmail expirée. Reconnecte-toi via la bannière en haut.';
      email.setNeedsReauth(true);
    } else {
      // Le refus du serveur (dossier d'archives absent…) est écrit pour l'écran.
      texte = err instanceof ApiError && err.status === 409 && err.message
        ? err.message
        : 'L’archivage n’a pas été confirmé par le serveur. Le message reste dans la boîte de réception.';
    }
    const ouvert = useEmailStore.getState().currentMessageId;
    useArchivageDeLaLecture.setState({ annonce: { texte, erreur: true, pour: ouvert }, aFocaliser: surLeSuivant ? lot.ids[0] : null });
  }
}

/** Le message qui confirme n'a plus lieu d'être (autre boîte, autre rubrique). */
export function oublierLAnnonceDeLaLecture(): void {
  if (useArchivageDeLaLecture.getState().lot) return;
  useArchivageDeLaLecture.setState({ annonce: null, aFocaliser: null });
}

/** Essais seulement : repartir d'un état vide. */
export function _oublierLArchivageDeLaLecture(): void {
  arreterLaMinuterie();
  useArchivageDeLaLecture.setState({ lot: null, annonce: null, aFocaliser: null });
}

/** Ce que la lecture du message `messageId` montre (null : aucune ligne). */
export function annonceVisibleDansLaLecture(etat: ArchivageDeLaLecture, messageId: string | null) {
  if (!etat.annonce) return null;
  return etat.lot || etat.annonce.pour === messageId ? etat.annonce : null;
}
