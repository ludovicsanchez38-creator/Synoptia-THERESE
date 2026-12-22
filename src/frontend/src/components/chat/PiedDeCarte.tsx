import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ChevronDown } from '../../lib/icones';
import { Button } from '../ui/Button';

/**
 * Le pied d'une carte à confirmer : ses boutons restent en vue pendant que la
 * pile défile, et disent quand le texte continue plus bas. « Envoyer » sous la
 * première phrase d'un mail laissait croire que le mail s'arrêtait là.
 */
export function PiedDeCarte({ children }: { children: ReactNode }) {
  const fin = useRef<HTMLDivElement>(null);
  const pied = useRef<HTMLDivElement>(null);
  const [suite, setSuite] = useState(false);

  useEffect(() => {
    const barre = pied.current;
    const pile = barre?.closest<HTMLElement>('[data-testid="pile-de-cartes"]');
    if (!barre || !pile) return;
    const mesurer = () => {
      if (fin.current) setSuite(fin.current.getBoundingClientRect().top > barre.getBoundingClientRect().top + 4);
    };
    mesurer();
    pile.addEventListener('scroll', mesurer, { passive: true });
    const observateur = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(mesurer);
    observateur?.observe(pile);
    if (barre.parentElement) observateur?.observe(barre.parentElement);
    return () => {
      pile.removeEventListener('scroll', mesurer);
      observateur?.disconnect();
    };
  }, []);

  const avancer = () => {
    const pile = pied.current?.closest<HTMLElement>('[data-testid="pile-de-cartes"]');
    pile?.scrollBy({ top: Math.max(40, pile.clientHeight - (pied.current?.offsetHeight ?? 0) - 24), behavior: 'smooth' });
  };

  return (
    <>
      <div ref={fin} aria-hidden="true" />
      <div
        ref={pied}
        data-testid="choix-de-la-carte"
        className={`sticky bottom-0 -mx-3 -mb-3 flex flex-wrap items-center justify-between gap-2 rounded-b-md bg-surface px-3 py-2 ${suite ? 'border-t border-border' : ''}`}
      >
        {children}
        {suite && (
          <Button variant="ghost" size="sm" onClick={avancer}>
            <ChevronDown aria-hidden="true" className="mr-1 h-4 w-4" />
            Lire la suite
          </Button>
        )}
      </div>
    </>
  );
}
