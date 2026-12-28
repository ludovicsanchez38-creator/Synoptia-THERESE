import { useEffect, useRef, useState, type RefObject } from 'react';

/** Le temps d'un double clic : au-dessous, un clic visait encore ce qui était là avant. */
export const POSE_DE_LA_CARTE_MS = 500;

export interface LectureDeCarte {
  carte: RefObject<HTMLDivElement | null>;
  pied: RefObject<HTMLDivElement | null>;
  fin: RefObject<HTMLDivElement | null>;
  /** Le texte continue sous les boutons. */
  suite: boolean;
  /** Le début a pu sortir du cadre pendant la lecture de cette carte. */
  longue: boolean;
  /** La carte est posée à sa place et sa fin est passée à l'écran : son bouton peut engager. */
  prete: boolean;
}

/**
 * 0.94 : l'accord ne vaut que pour ce qui a été montré.
 *
 * Sur un portable de 1 366 x 768, un devis de dix lignes ne montrait que son client et le début de la première ligne, « Confirmer »
 * allumé. Et quand une carte s'en allait, la suivante remontait sous le pointeur : le second clic d'un double clic l'acceptait, un mail
 * partait sans avoir été lu. La règle de « Tout est vérifié » (Ludo, 22/12) vaut donc pour toutes les cartes : le bouton s'allume quand
 * la fin de la carte s'est montrée, une fois la carte immobile. Un contenu qui change remet tout à lire.
 */
export function useLectureDeCarte(contenu: string, rang: number): LectureDeCarte {
  const carte = useRef<HTMLDivElement>(null);
  const pied = useRef<HTMLDivElement>(null);
  const fin = useRef<HTMLDivElement>(null);
  const [suite, setSuite] = useState(false);
  const [contenuLong, setContenuLong] = useState<string | null>(null);
  const [posee, setPosee] = useState(false);
  const [lue, setLue] = useState<string | null>(null);

  useEffect(() => {
    const element = carte.current;
    const pile = element?.closest<HTMLElement>('[data-testid="pile-de-cartes"]') ?? null;
    let minuterie: ReturnType<typeof setTimeout> | undefined;
    let enPlace = false;
    let cachee = false;
    const mesurer = () => {
      const bas = pied.current?.getBoundingClientRect().top;
      const bout = fin.current?.getBoundingClientRect().top;
      const reste = bas !== undefined && bout !== undefined && bout > bas + 4;
      setSuite(reste);
      if (reste) setContenuLong(contenu);
      if (enPlace && !reste) setLue(contenu);
    };
    const poser = () => {
      enPlace = true;
      setPosee(true);
      mesurer();
    };
    const detailDeplie = (event: Event) => {
      // La liste des destinataires peut repousser le bas sous le bouton.
      if (event.target instanceof HTMLDetailsElement && event.target.open) {
        setLue(null);
        mesurer();
      }
    };
    const attendreLaPose = () => {
      enPlace = false;
      setPosee(false);
      mesurer();
      clearTimeout(minuterie);
      minuterie = setTimeout(poser, POSE_DE_LA_CARTE_MS);
    };
    const auRedimensionnement = () => {
      // Une autre page couvre la conversation : rien n'est vu, et la carte se posera au retour.
      if (pile?.getBoundingClientRect().width === 0) {
        cachee = true;
        return;
      }
      if (cachee) attendreLaPose();
      else mesurer();
      cachee = false;
    };
    // Sans mise en page (essais sans navigateur), rien ne peut avoir bougé sous le pointeur.
    if (pile && pile.getBoundingClientRect().height > 0) attendreLaPose();
    else if (typeof ResizeObserver === 'undefined' || !pile) poser();
    else cachee = true;
    pile?.addEventListener('scroll', mesurer, { passive: true });
    element?.addEventListener('toggle', detailDeplie, true);
    const observateur = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(auRedimensionnement);
    if (pile) observateur?.observe(pile);
    if (carte.current) observateur?.observe(carte.current);
    return () => {
      clearTimeout(minuterie);
      pile?.removeEventListener('scroll', mesurer);
      element?.removeEventListener('toggle', detailDeplie, true);
      observateur?.disconnect();
    };
  }, [contenu, rang]);

  return { carte, pied, fin, suite, longue: contenuLong === contenu, prete: posee && lue === contenu };
}
