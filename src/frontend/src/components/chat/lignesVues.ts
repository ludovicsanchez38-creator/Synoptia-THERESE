import { useEffect, useState, type RefObject } from 'react';

const POSE_MS = 400;

/**
 * 0.93 : les lignes d'une carte que la personne a eues sous les yeux.
 *
 * « Tout est vérifié » accepte la carte d'un seul geste : il ne vaut que sur ce
 * qui est passé à l'écran. Une ligne compte quand son bas s'est montré dans la
 * pile, au-dessus des boutons qui restent en vue. Sauter d'un coup à la fin ne
 * fait pas lire le milieu ; un contenu qui change remet le compte à zéro.
 *
 * La pile naît plus haute que sa place, puis se réduit : une ligne montrée le
 * temps d'une image n'a été lue par personne. Le premier relevé, et celui qui
 * suit un changement de taille, attendent donc que la carte soit posée.
 */
export function useLignesVues(liste: RefObject<HTMLElement | null>, contenu: string): (ligne: string) => boolean {
  const [etat, setEtat] = useState<{ contenu: string; vues: string[] }>({ contenu, vues: [] });

  useEffect(() => {
    const bloc = liste.current;
    if (!bloc) return;
    const pile = bloc.closest<HTMLElement>('[data-testid="pile-de-cartes"]');
    const pied = bloc.closest<HTMLElement>('[data-testid="tool-confirmation"]')
      ?.querySelector<HTMLElement>('[data-testid="choix-de-la-carte"]');
    let minuterie: ReturnType<typeof setTimeout> | undefined;
    let posee = false;
    const relever = () => {
      posee = true;
      const cadre = pile?.getBoundingClientRect();
      // Une autre page couvre la conversation : la pile n'a plus de surface, rien n'est vu.
      if (cadre && cadre.width === 0) return;
      const haut = cadre ? Math.max(0, cadre.top) : -1;
      const bas = Math.min(window.innerHeight, cadre?.bottom ?? Infinity, pied?.getBoundingClientRect().top || Infinity);
      const passees = [...bloc.querySelectorAll<HTMLElement>('[data-ligne]')].filter((ligne) => {
        const fin = ligne.getBoundingClientRect().bottom;
        return fin > haut && fin <= bas + 1;
      }).map((ligne) => ligne.dataset.ligne ?? '');
      setEtat((avant) => {
        const deja = avant.contenu === contenu ? avant.vues : [];
        const neuves = passees.filter((ligne) => !deja.includes(ligne));
        return neuves.length === 0 && avant.contenu === contenu ? avant : { contenu, vues: [...deja, ...neuves] };
      });
    };
    const auDefilement = () => { if (posee) relever(); };
    const apresLaPose = () => {
      posee = false;
      clearTimeout(minuterie);
      minuterie = setTimeout(relever, POSE_MS);
    };
    apresLaPose();
    pile?.addEventListener('scroll', auDefilement, { passive: true });
    window.addEventListener('resize', apresLaPose);
    const observateur = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(apresLaPose);
    if (pile) observateur?.observe(pile);
    observateur?.observe(bloc);
    return () => {
      clearTimeout(minuterie);
      pile?.removeEventListener('scroll', auDefilement);
      window.removeEventListener('resize', apresLaPose);
      observateur?.disconnect();
    };
  }, [liste, contenu]);

  return (ligne) => etat.contenu === contenu && etat.vues.includes(ligne);
}
