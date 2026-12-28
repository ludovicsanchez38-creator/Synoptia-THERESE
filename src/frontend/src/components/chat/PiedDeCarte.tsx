import { useEffect, useRef, type ReactNode } from 'react';
import { ChevronDown } from '../../lib/icones';
import { Button } from '../ui/Button';
import type { LectureDeCarte } from './lectureDeCarte';

/**
 * Le pied d'une carte à confirmer : ses boutons restent en vue pendant que la
 * pile défile, et disent quand le texte continue plus bas. « Envoyer » sous la
 * première phrase d'un mail laissait croire que le mail s'arrêtait là.
 * 0.94 : tant que la fin n'est pas passée à l'écran, le geste principal est de
 * la lire ; le bouton qui engage attend (`useLectureDeCarte`).
 */
export function PiedDeCarte({ lecture, children }: { lecture: LectureDeCarte; children: ReactNode }) {
  const { fin, pied, suite, prete } = lecture;
  const lireAuClavier = useRef(false);

  // Au bout, « Lire la suite » s'en va : le focus reste au pied de la carte, jamais sur le bouton qui engage.
  useEffect(() => {
    if (suite || !lireAuClavier.current) return;
    lireAuClavier.current = false;
    if (document.activeElement === document.body) pied.current?.focus({ preventScroll: true });
  }, [suite, pied]);

  const avancer = () => {
    const pile = pied.current?.closest<HTMLElement>('[data-testid="pile-de-cartes"]');
    lireAuClavier.current = true;
    pile?.scrollBy({ top: Math.max(40, pile.clientHeight - (pied.current?.offsetHeight ?? 0) - 24), behavior: 'smooth' });
  };

  return (
    <>
      <div ref={fin} aria-hidden="true" />
      <div
        ref={pied}
        tabIndex={-1}
        data-testid="choix-de-la-carte"
        className={`sticky bottom-0 -mx-3 -mb-3 flex flex-wrap items-center justify-between gap-2 rounded-b-md bg-surface px-3 py-2 outline-none ${suite ? 'border-t border-border' : ''}`}
      >
        {children}
        {suite && (
          <Button variant={prete ? 'ghost' : 'primary'} size="sm" onClick={avancer}>
            <ChevronDown aria-hidden="true" className="mr-1 h-4 w-4" />
            Lire la suite
          </Button>
        )}
        {suite && !prete && <p className="sr-only">Le bouton qui valide s’allume quand la carte a été montrée jusqu’en bas.</p>}
      </div>
    </>
  );
}
