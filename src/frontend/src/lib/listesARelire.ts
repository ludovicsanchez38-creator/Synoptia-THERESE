import { useEffect, useRef } from 'react';

/** 0.93 : une carte acceptée a changé une tâche ou un rendez-vous ; les vues ouvertes relisent leur liste. */
export const LISTES_A_RELIRE = 'therese:listes-a-relire';

/** Relit la liste de la vue tant qu'elle est ouverte, avec ses filtres du moment. */
export function useRelireApresUnGeste(ouverte: boolean, relire: () => void): void {
  const derniere = useRef(relire);
  useEffect(() => { derniere.current = relire; });
  useEffect(() => {
    if (!ouverte) return;
    const ecouter = () => derniere.current();
    window.addEventListener(LISTES_A_RELIRE, ecouter);
    return () => window.removeEventListener(LISTES_A_RELIRE, ecouter);
  }, [ouverte]);
}
