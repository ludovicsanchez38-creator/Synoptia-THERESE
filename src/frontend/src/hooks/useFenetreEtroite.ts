/**
 * 0.90, lot 6 : la fenêtre étroite (moins de 768 px).
 *
 * Le rail de la 0.89 faisait 56 px ; la barre de la 0.90 en fait 240.
 * Dépliée dans une fenêtre de 375 ou 540 px, elle écrasait la conversation
 * (un mot par ligne, essais `chat-modele-indisponible`, `titre-chat-etroit`,
 * `parcours-06-navigation`). Sous ce seuil, la barre se replie d'elle-même,
 * comme en pleine page : la préférence n'est pas touchée.
 *
 * Requête en `max-width` : le simulacre de `matchMedia` des essais répond
 * « faux » à tout, une fenêtre de jsdom reste donc large.
 */
import { useEffect, useState } from 'react';

export const SEUIL_FENETRE_ETROITE = 768;

const REQUETE = `(max-width: ${SEUIL_FENETRE_ETROITE - 0.02}px)`;

function lire(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia(REQUETE).matches;
}

export function useFenetreEtroite(): boolean {
  const [etroite, setEtroite] = useState(lire);
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia(REQUETE);
    const surChangement = () => setEtroite(mq.matches);
    surChangement();
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', surChangement);
      return () => mq.removeEventListener('change', surChangement);
    }
    mq.addListener?.(surChangement);
    return () => mq.removeListener?.(surChangement);
  }, []);
  return etroite;
}
