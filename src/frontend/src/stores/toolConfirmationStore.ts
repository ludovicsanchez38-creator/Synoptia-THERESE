/**
 * THÉRÈSE v2 - Tool Confirmation Store (US-002)
 *
 * Actions sensibles (ex. send_email) mises en attente par le backend : elles
 * ne s'exécutent qu'après validation explicite de l'utilisateur via une carte
 * de confirmation affichée dans le chat.
 */
import { create } from 'zustand';
import { useShallow } from 'zustand/react/shallow';
import { useChatStore } from './chatStore';

/**
 * B-248 : ancrage du calque de confirmation, `bottom-24` soit 96 px du bas de
 * la fenêtre. Vit ici avec la hauteur mesurée : le calque le pose, le fil s'en
 * sert pour dimensionner sa réserve.
 */
export const ANCRE_CALQUE_CONFIRMATION_PX = 96;

/** Jumeau de OUTILS_DOSSIER_LOCAL (src/backend/app/services/tool_confirmations.py). */
export const OUTILS_DOSSIER_LOCAL: ReadonlySet<string> = new Set([
  'autoriser_dossier_local', 'creer_dossier_local', 'ouvrir_dossier_volet',
]);

/** Jumeau de CARTE_REMPLACEE (src/backend/app/services/tool_confirmations.py). */
export const CARTE_REMPLACEE = 'Cette demande a été remplacée par ta demande plus récente. '
  + 'Rien n’a été fait ; confirme la nouvelle carte.';

export interface PendingConfirmation {
  confirmation_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  conversationId: string;
  /**
   * 0.90.2 (décision de Ludo du 08/12) : l'envoi qui a fait naître la carte.
   * Absent pour une carte reprise au rechargement (elle est plus ancienne
   * que tout envoi qui suit).
   */
  tour?: number;
  /** Lien local vers les avis du message, sans les ajouter aux arguments de l'outil. */
  idMessageAvis?: string;
  /** Retirée par une demande plus récente : elle ne se confirme plus. */
  retiree?: boolean;
  /** La carte dont la naissance l'a retirée (absent si le moteur l'a dit seul). */
  remplaceePar?: string;
  /** 0.92 : la carte propose « Autoriser toute la tâche » (posé par le moteur). */
  accord_tache_possible?: boolean;
}

let dernierTourEcran = 0;

/** Numéro de l'envoi qui commence (croissant, partagé entre les fils). */
export function prochainTourEcran(): number {
  dernierTourEcran += 1;
  return dernierTourEcran;
}

interface ToolConfirmationStore {
  pending: PendingConfirmation[];
  /**
   * B-248 : hauteur en pixels réellement occupée par la pile de cartes, mesurée
   * par la couche qui les rend. Le fil de conversation s'en sert pour réserver
   * la bande que le calque recouvre. Le calque étant en position fixe à la
   * racine de l'application (il doit survivre au remplacement du contenu
   * principal), il n'existe pas d'autre voie pour que le fil connaisse son
   * encombrement.
   */
  hauteurCalque: number;
  /**
   * 0.91 (lot ecran6, Nadia) : distance mesurée entre le bas de la pile et le
   * bas du fil. Sans mesure, l'ancrage historique de 96 px ; mesurée, la
   * réserve colle à la pile et ne laisse plus de bande vide au-dessus d'elle.
   */
  ancreCalque: number;
  /**
   * 0.91 (Camille, vague 4) : cartes dont l'accord est parti et dont le moteur
   * n'a pas encore répondu. L'état vivait dans la carte : en quittant la
   * conversation puis en y revenant, la carte remontait avec « Confirmer »
   * actif pendant que la reprise tournait encore. Il vit ici, hors du rendu.
   */
  enCours: Record<string, 'approve' | 'cancel'>;
  marquerEnCours: (confirmationId: string, geste: 'approve' | 'cancel' | null) => void;
  add: (confirmation: PendingConfirmation) => void;
  /** Le moteur a refusé l'accord : une demande plus récente a retiré la carte. */
  marquerRetiree: (confirmationId: string) => void;
  remove: (confirmationId: string) => void;
  clear: () => void;
  setHauteurCalque: (hauteur: number) => void;
  setAncreCalque: (ancre: number) => void;
}

export const useToolConfirmationStore = create<ToolConfirmationStore>((set) => ({
  pending: [],
  hauteurCalque: 0,
  ancreCalque: ANCRE_CALQUE_CONFIRMATION_PX,
  enCours: {},
  marquerEnCours: (confirmationId, geste) =>
    set((state) => {
      const enCours = { ...state.enCours };
      if (geste) enCours[confirmationId] = geste;
      else delete enCours[confirmationId];
      return { enCours };
    }),
  add: (confirmation) =>
    set((state) => {
      if (state.pending.some((p) => p.confirmation_id === confirmation.confirmation_id)) return state;
      // 0.91 (lot dossier2, personas Bruno et Hélène) : les cartes de dossier
      // restées sans réponse s'empilaient, cliquables, au-dessus de la
      // nouvelle. La nouvelle les remplace dans son fil (le moteur les a
      // retirées aussi) ; les cartes d'un autre genre ne bougent pas.
      const remplace = (p: PendingConfirmation) => OUTILS_DOSSIER_LOCAL.has(confirmation.tool_name)
        && OUTILS_DOSSIER_LOCAL.has(p.tool_name) && p.conversationId === confirmation.conversationId;
      // 0.90.2 (décision de Ludo du 08/12) : une carte née d'un envoi plus
      // récent retire les cartes encore en attente des envois précédents du
      // même fil, comme le moteur. Elles restent visibles et disent pourquoi ;
      // celles du même envoi, et celle dont l'accord est déjà parti, restent.
      const tour = confirmation.tour;
      const retiree = (p: PendingConfirmation) => tour !== undefined
        && p.conversationId === confirmation.conversationId
        && (p.tour ?? 0) < tour && !state.enCours[p.confirmation_id];
      return {
        pending: [
          ...state.pending.filter((p) => !remplace(p))
            .map((p) => (!p.retiree && retiree(p)
              ? { ...p, retiree: true, remplaceePar: confirmation.confirmation_id } : p)),
          confirmation,
        ],
      };
    }),
  marquerRetiree: (confirmationId) =>
    set((state) => ({
      pending: state.pending.map((p) => (p.confirmation_id === confirmationId ? { ...p, retiree: true } : p)),
    })),
  remove: (confirmationId) =>
    set((state) => {
      const fil = state.pending.find((p) => p.confirmation_id === confirmationId)?.conversationId;
      // 0.90.2 (Hélène, défaut 1) : une carte retirée qui restait après la
      // confirmation de la nouvelle disait encore « confirme la nouvelle
      // carte ». Elle s'en va quand la carte qui l'a remplacée est tranchée,
      // ou quand il ne reste plus rien à confirmer dans son fil.
      const restantes = state.pending.filter((p) => p.confirmation_id !== confirmationId
        && !(p.retiree && p.remplaceePar === confirmationId));
      const rienAConfirmer = !restantes.some((p) => p.conversationId === fil && !p.retiree);
      return {
        pending: rienAConfirmer
          ? restantes.filter((p) => !(p.retiree && p.conversationId === fil))
          : restantes,
      };
    }),
  clear: () => set({ pending: [], enCours: {} }),
  // Une mesure identique ne doit pas réveiller les abonnés : le fil se
  // réabonnerait à chaque passage du ResizeObserver.
  setHauteurCalque: (hauteur) =>
    set((state) => (state.hauteurCalque === hauteur ? state : { hauteurCalque: hauteur })),
  setAncreCalque: (ancre) =>
    set((state) => (state.ancreCalque === ancre ? state : { ancreCalque: ancre })),
}));

/**
 * 0.91 (lot ecran6, persona Nadia, 1366 x 768) : une grande carte en attente,
 * plus la bannière d'accord mémoire, réduisait le fil à 100 px, voire à rien.
 * La pile était bornée sur la fenêtre (32rem ou 100vh - 16rem), sans regarder
 * la place réellement libre entre le haut du fil et le composeur. Elle l'est
 * désormais sur cette place : le fil en garde au moins FIL_MIN_PX (ou 40 %),
 * la pile défile dans le reste, avec un plancher qui montre le titre de la
 * carte et le début de son contenu.
 */
export const FIL_MIN_PX = 200;
export const PILE_MIN_PX = 140;
export const PILE_MAX_PX = 512;

/**
 * 0.94 : une fenêtre basse (1 366 x 768 agrandi à 125 % ou 150 %) ne laisse pas les deux lisibles. À 150 %, la pile
 * tombait à 78 px : ses boutons, et le titre coupé. Sous cette place, la carte passe avant le fil, qui garde une bande.
 */
export const PLACE_BASSE_PX = 300;
export const BANDE_DU_FIL_PX = 40;
/** Une carte qui tient presque se montre entière, tant que le fil garde de quoi lire la dernière phrase. */
export const FIL_COURT_PX = 110;

export function hauteurMaxDeLaPile(espace: number, contenu = 0): number {
  if (espace < PLACE_BASSE_PX) return Math.max(Math.floor(espace / 2), Math.floor(espace - BANDE_DU_FIL_PX));
  const entiere = contenu > 0 ? Math.ceil(contenu) + 1 : 0;
  if (entiere > 0 && entiere <= Math.min(PILE_MAX_PX, espace - FIL_COURT_PX)) return Math.max(PILE_MIN_PX, entiere);
  const fil = Math.max(FIL_MIN_PX, Math.ceil(espace * 0.4));
  // Place trop courte pour les deux planchers (deux bannières, petit écran) :
  // le plancher de la pile descend jusqu'à la moitié de la place.
  const plancher = Math.min(PILE_MIN_PX, Math.floor(espace / 2));
  return Math.max(plancher, Math.min(PILE_MAX_PX, Math.floor(espace - fil)));
}

export function useConfirmationsDeLaConversation() {
  const active = useChatStore((state) => state.currentConversationId);
  return useToolConfirmationStore(useShallow((state) =>
    state.pending.filter((confirmation) =>
      confirmation.conversationId === active)));
}

/**
 * 0.91 (lot cartes, persona Camille) : la carte « générer le PowerPoint »
 * annoncée par THÉRÈSE n'existait que dans la mémoire de l'écran ; après un
 * rechargement ou un retour dans la conversation, elle avait disparu alors
 * que le moteur l'attendait encore. Au retour dans un fil, l'écran reprend
 * les cartes que le moteur garde en attente pour ce fil (une carte déjà
 * affichée n'est pas doublée). Une lecture qui échoue ne retire rien.
 */
export async function reprendreLesCartesDuFil(
  conversationId: string,
  lire: (id: string) => Promise<Array<Omit<PendingConfirmation, 'conversationId'>>>,
): Promise<void> {
  let cartes: Array<Omit<PendingConfirmation, 'conversationId'>>;
  try {
    cartes = await lire(conversationId);
  } catch {
    return;
  }
  const { add } = useToolConfirmationStore.getState();
  for (const carte of cartes) add({ ...carte, conversationId });
}
