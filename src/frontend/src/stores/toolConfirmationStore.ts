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

export interface PendingConfirmation {
  confirmation_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  conversationId: string;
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
   * 0.91 (Camille, vague 4) : cartes dont l'accord est parti et dont le moteur
   * n'a pas encore répondu. L'état vivait dans la carte : en quittant la
   * conversation puis en y revenant, la carte remontait avec « Confirmer »
   * actif pendant que la reprise tournait encore. Il vit ici, hors du rendu.
   */
  enCours: Record<string, 'approve' | 'cancel'>;
  marquerEnCours: (confirmationId: string, geste: 'approve' | 'cancel' | null) => void;
  add: (confirmation: PendingConfirmation) => void;
  remove: (confirmationId: string) => void;
  clear: () => void;
  setHauteurCalque: (hauteur: number) => void;
}

export const useToolConfirmationStore = create<ToolConfirmationStore>((set) => ({
  pending: [],
  hauteurCalque: 0,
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
      return { pending: [...state.pending.filter((p) => !remplace(p)), confirmation] };
    }),
  remove: (confirmationId) =>
    set((state) => ({
      pending: state.pending.filter((p) => p.confirmation_id !== confirmationId),
    })),
  clear: () => set({ pending: [], enCours: {} }),
  // Une mesure identique ne doit pas réveiller les abonnés : le fil se
  // réabonnerait à chaque passage du ResizeObserver.
  setHauteurCalque: (hauteur) =>
    set((state) => (state.hauteurCalque === hauteur ? state : { hauteurCalque: hauteur })),
}));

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
