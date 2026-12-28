import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ToolConfirmationCard } from '../chat/ToolConfirmationCard';
import {
  ANCRE_CALQUE_CONFIRMATION_PX,
  hauteurMaxDeLaPile,
  PILE_MAX_PX,
  reprendreLesCartesDuFil,
  useConfirmationsDeLaConversation,
  useToolConfirmationStore,
} from '../../stores/toolConfirmationStore';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { lireLesCartesEnAttente } from '../../services/api/cartesEnAttente';
import { Z_LAYER } from '../../styles/z-layers';

/**
 * Couche commune aux interfaces classique et 0.40.
 *
 * La confirmation reste visible avec un canevas ou un volet. Une page qui
 * remplace le fil doit rester utilisable. On y masque la pile sans démonter
 * les cartes, pour retrouver les demandes intactes au retour dans le fil.
 *
 * B-248 : ce calque est en position fixe et au-dessus du contenu, ce qui
 * recouvrait la fin du message qu'il demande de valider. Le déplacer dans le
 * fil casserait l'exigence ci-dessus ; il publie donc sa hauteur réelle, et
 * c'est le fil qui réserve la bande correspondante.
 */
export function CommonToolConfirmationLayer() {
  const pending = useConfirmationsDeLaConversation();
  const setHauteurCalque = useToolConfirmationStore((state) => state.setHauteurCalque);
  const setAncreCalque = useToolConfirmationStore((state) => state.setAncreCalque);
  // 0.91 (lot ecran6) : borne de la pile calculée sur la place libre entre le
  // haut du fil et le composeur ; null tant qu'il n'y a pas de fil mesurable
  // (canevas, accueil) : la borne de la classe s'applique alors seule.
  const [hauteurMax, setHauteurMax] = useState<number | null>(null);
  const carteRef = useRef<HTMLDivElement>(null);
  const filActif = useChatStore((state) => state.currentConversationId);
  const pageOuverte = useNavigationStore(({ activeView }) =>
    activeView === 'agent_memory' || activeView === 'projects' || activeView === 'tasks'
    || activeView === 'invoices' || activeView === 'documents',
  );

  // 0.91 (lot cartes) : au retour dans un fil, ses cartes encore en attente.
  useEffect(() => {
    if (filActif) void reprendreLesCartesDuFil(filActif, lireLesCartesEnAttente);
  }, [filActif]);

  useEffect(() => {
    const carte = carteRef.current;
    if (pageOuverte || !carte || pending.length === 0) {
      setHauteurCalque(0);
      return;
    }
    const mesurer = () => {
      // En pleine page, le volet masque le fil et ses cartes sans les démonter.
      // Publier une hauteur nulle ferait défiler le fil au retour du volet.
      const { width, height } = carte.getBoundingClientRect();
      if (width || height) setHauteurCalque(height);
    };
    mesurer();
    // Le corps d'un e-mail long fait grandir la carte après coup. jsdom
    // n'implémente pas ResizeObserver : la mesure au changement d'attente y
    // suffit, faute de mise en page à observer.
    if (typeof ResizeObserver === 'undefined') return;
    const observateur = new ResizeObserver(mesurer);
    observateur.observe(carte);
    return () => observateur.disconnect();
  }, [pageOuverte, pending, setHauteurCalque, hauteurMax]);

  // 0.94 : une carte tranchée laisse voir la suivante depuis son titre, pas depuis l'endroit où l'on lisait.
  const premiere = pending.find((carte) => !carte.retiree)?.confirmation_id;
  useLayoutEffect(() => {
    if (carteRef.current) carteRef.current.scrollTop = 0;
  }, [premiere]);

  // B-1437 : fixée à 96 px du bas, la carte recouvrait de 14 à 27 px le
  // composeur, plus haut. Elle se pose 8 px au-dessus de son bord haut réel,
  // suivi au redimensionnement ; sans composeur, le repli reste 96 px.
  // 0.91 (lot dossier2, personas Camille, Bruno, Hélène) : centrée sur la
  // fenêtre, la pile débordait sur le volet de droite (Fichiers, Mail) et
  // masquait un champ du Pont Odoo. Elle suit aussi la largeur du composeur,
  // donc la colonne de la conversation.
  const [basDuCalque, setBasDuCalque] = useState<number | null>(null);
  const [colonne, setColonne] = useState<{ gauche: number; largeur: number } | null>(null);
  // Banc du lot dossier2 : passer par l'Accueil puis revenir au fil laissait
  // la pile calée sur le composeur démonté (bord haut 0), donc hors de
  // l'écran ; la carte en attente était invisible. Le calque se rebranche sur
  // le composeur vivant ; sans composeur, repli à 96 px, et il guette le
  // retour d'un composeur.
  useEffect(() => {
    if (pageOuverte || pending.length === 0) return;
    let composeur: HTMLElement | null = null;
    let observateur: ResizeObserver | null = null;
    let observateurContenu: ResizeObserver | null = null;
    let image: number | undefined;
    let guetteur: MutationObserver | null = null;
    const placer = () => {
      if (!composeur?.isConnected) {
        brancher();
        return;
      }
      const zone = composeur.getBoundingClientRect();
      // Garder aussi l’ancrage tant que le composeur est masqué.
      if (!zone.width && !zone.height) return;
      setBasDuCalque(Math.max(0, window.innerHeight - zone.top + 8));
      setColonne(zone.width > 0 ? { gauche: zone.left, largeur: zone.width } : null);
      const fil = document.querySelector<HTMLElement>('[data-testid="chat-message-list"]')?.getBoundingClientRect();
      const basDeLaPile = zone.top - 8;
      if (fil && fil.height > 0) {
        setHauteurMax(hauteurMaxDeLaPile(basDeLaPile - fil.top, carteRef.current?.scrollHeight));
        setAncreCalque(Math.max(0, Math.round(fil.bottom - basDeLaPile)));
      } else {
        // 0.92 (N-05, 800 x 600) : un bandeau d'accord écrasait le fil à
        // 0 px ; bornée sur la fenêtre seule, la pile montait au-dessus du
        // bord haut et son premier bouton Confirmer devenait inatteignable.
        // Elle ne dépasse plus la place qui reste au-dessus du composeur.
        const place = Math.max(0, Math.floor(basDeLaPile - 8));
        setHauteurMax(place < Math.min(PILE_MAX_PX, window.innerHeight - 256) ? place : null);
        setAncreCalque(ANCRE_CALQUE_CONFIRMATION_PX);
      }
    };
    function brancher() {
      observateur?.disconnect();
      observateurContenu?.disconnect();
      observateur = null;
      composeur = document.querySelector<HTMLElement>('[data-zone-composeur]');
      if (!composeur) {
        setBasDuCalque(null);
        setColonne(null);
        setHauteurMax(null);
        setAncreCalque(ANCRE_CALQUE_CONFIRMATION_PX);
        if (!guetteur && typeof MutationObserver !== 'undefined') {
          guetteur = new MutationObserver(() => {
            if (document.querySelector('[data-zone-composeur]')) brancher();
          });
          guetteur.observe(document.body, { childList: true, subtree: true });
        }
        return;
      }
      guetteur?.disconnect();
      guetteur = null;
      observateur = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(placer);
      observateur?.observe(composeur);
      // Agrandir la pile en pleine mesure de son contenu change la largeur
      // du texte et interrompt les notifications de taille sous WebKit.
      const contenu = carteRef.current?.firstElementChild;
      if (contenu && typeof ResizeObserver !== 'undefined') {
        observateurContenu = new ResizeObserver(() => {
          if (image !== undefined) return;
          image = requestAnimationFrame(() => {
            image = undefined;
            placer();
          });
        });
        observateurContenu.observe(contenu);
      }
      placer();
    }
    brancher();
    window.addEventListener('resize', placer);
    return () => {
      window.removeEventListener('resize', placer);
      if (image !== undefined) cancelAnimationFrame(image);
      observateurContenu?.disconnect();
      observateur?.disconnect();
      guetteur?.disconnect();
    };
  }, [pageOuverte, pending, setAncreCalque]);

  return (
    <div
      className={`pointer-events-none fixed ${colonne ? '' : 'inset-x-0'} bottom-24 ${Z_LAYER.CONFIRMATIONS} flex justify-center ${colonne ? '' : 'px-4'}`}
      style={{
        display: pageOuverte ? 'none' : undefined,
        ...(basDuCalque === null ? {} : { bottom: `${basDuCalque}px` }),
        ...(colonne ? { left: `${colonne.gauche}px`, width: `${colonne.largeur}px` } : {}),
      }}
      data-testid="common-tool-confirmation-layer"
    >
      {/* 0.91 (cartes empilées) : six cartes sortaient de la fenêtre, sans
          barre de défilement. La pile est bornée et défile ; la hauteur
          publiée au fil est celle du bloc borné. La marge de défilement
          dégage les cases sous le pied, sauf si le focus est dans le pied
          lui-même. Sinon, aller à « Lire la suite » saute déjà une ligne. */}
      <div
        ref={carteRef}
        data-testid="pile-de-cartes"
        className="pointer-events-auto max-h-[min(32rem,calc(100vh-16rem))] w-full max-w-2xl scroll-pb-14 has-[[data-testid=choix-de-la-carte]:focus-within]:scroll-pb-0 overflow-y-auto overscroll-contain"
        style={hauteurMax === null ? undefined : { maxHeight: `${hauteurMax}px` }}
      >
        <ToolConfirmationCard />
      </div>
    </div>
  );
}
