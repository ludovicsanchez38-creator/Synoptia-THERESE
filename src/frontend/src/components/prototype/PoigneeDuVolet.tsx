/**
 * 0.91, point 17 ter : la poignée du bord gauche du volet de droite.
 *
 * Un séparateur vertical (motif « window splitter » de l'APG) : glisser à la
 * souris, flèches gauche et droite au clavier (Maj pour un grand pas), Début
 * et Fin pour les bornes, double clic pour revenir à la largeur de la 0.90.
 * Invisible au repos (la DA de la 0.90 ne bouge pas) : un trait d'accent au
 * survol, au glissement et au focus clavier.
 *
 * Elle se place dans un cadre `relative` (celui de `classeDuCadre`) et mesure
 * ce cadre et la rangée qui le porte au début de chaque geste.
 */
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import {
  appliquerLargeurDuVolet,
  bornerLargeurDuVolet,
  ecrireLargeurDuVolet,
  largeurMaxDuVolet,
  LARGEUR_MIN_DU_VOLET,
  lireLargeurDuVolet,
  PAS_DU_CLAVIER,
} from '../../lib/largeurDuVolet';

interface Mesure {
  largeur: number;
  rangee: number;
}

export function PoigneeDuVolet() {
  const ref = useRef<HTMLDivElement>(null);
  const [largeur, setLargeur] = useState<number | null>(() => lireLargeurDuVolet());
  const [max, setMax] = useState<number | null>(null);
  const glissement = useRef<{ depart: number; mesure: Mesure } | null>(null);

  // La largeur de la session précédente, posée avant le premier affichage.
  useLayoutEffect(() => {
    appliquerLargeurDuVolet(lireLargeurDuVolet());
  }, []);

  const mesurer = (): Mesure => {
    const cadre = ref.current?.parentElement?.closest('aside, [data-cadre-du-volet]') ?? ref.current?.parentElement ?? null;
    const rangee = cadre?.parentElement ?? null;
    const largeurDuCadre = cadre?.getBoundingClientRect().width ?? 0;
    return {
      largeur: largeur ?? (largeurDuCadre > 0 ? largeurDuCadre : LARGEUR_MIN_DU_VOLET),
      rangee: rangee?.getBoundingClientRect().width ?? 0,
    };
  };

  const regler = (voulue: number, rangee: number, garder: boolean) => {
    const bornee = bornerLargeurDuVolet(voulue, rangee);
    setLargeur(bornee);
    setMax(largeurMaxDuVolet(rangee));
    appliquerLargeurDuVolet(bornee);
    if (garder) ecrireLargeurDuVolet(bornee);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const mesure = mesurer();
    const pas = PAS_DU_CLAVIER * (event.shiftKey ? 4 : 1);
    let voulue: number | null = null;
    // La poignée est sur le bord gauche : aller à gauche élargit le volet.
    if (event.key === 'ArrowLeft') voulue = mesure.largeur + pas;
    else if (event.key === 'ArrowRight') voulue = mesure.largeur - pas;
    else if (event.key === 'Home') voulue = LARGEUR_MIN_DU_VOLET;
    else if (event.key === 'End') voulue = largeurMaxDuVolet(mesure.rangee);
    if (voulue === null) return;
    event.preventDefault();
    regler(voulue, mesure.rangee, true);
  };

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    glissement.current = { depart: event.clientX, mesure: mesurer() };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const g = glissement.current;
    if (!g) return;
    regler(g.mesure.largeur + (g.depart - event.clientX), g.mesure.rangee, false);
  };

  const finirLeGlissement = (event: PointerEvent<HTMLDivElement>) => {
    const g = glissement.current;
    if (!g) return;
    glissement.current = null;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    regler(g.mesure.largeur + (g.depart - event.clientX), g.mesure.rangee, true);
  };

  const revenirALaLargeurParDefaut = () => {
    setLargeur(null);
    appliquerLargeurDuVolet(null);
    ecrireLargeurDuVolet(null);
  };

  return (
    <div
      ref={ref}
      role="separator"
      aria-orientation="vertical"
      aria-label="Largeur du volet"
      aria-valuemin={LARGEUR_MIN_DU_VOLET}
      aria-valuemax={max ?? undefined}
      aria-valuenow={largeur ?? undefined}
      aria-valuetext={largeur === null ? 'Largeur par défaut' : `${largeur} pixels`}
      title="Glisser pour régler la largeur, double clic pour revenir à la largeur par défaut"
      tabIndex={0}
      data-poignee-du-volet
      onKeyDown={onKeyDown}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={finirLeGlissement}
      onPointerCancel={finirLeGlissement}
      onDoubleClick={revenirALaLargeurParDefaut}
      className="group absolute inset-y-0 left-0 z-30 w-1.5 cursor-col-resize touch-none select-none outline-none"
    >
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-transparent transition-colors group-hover:bg-accent group-focus-visible:bg-accent group-active:bg-accent"
      />
    </div>
  );
}
