/**
 * 0.91, point 17 ter : la poignée qui règle la largeur d'un cadre, sur le bord
 * gauche du volet de droite et sur le bord droit de la barre de gauche.
 *
 * Un séparateur vertical (motif « window splitter » de l'APG) : glisser à la
 * souris, flèches au clavier (aller vers l'extérieur du cadre élargit, Maj
 * pour un grand pas), Début et Fin pour les bornes, double clic pour revenir
 * à la largeur de la 0.90. Invisible au repos (la DA de la 0.90 ne bouge pas) :
 * un trait d'accent au survol, au glissement et au focus clavier.
 *
 * Elle se place dans un cadre `relative` (trouvé par `selecteurDuCadre`) et
 * mesure ce cadre et la rangée qui le porte au début de chaque geste.
 */
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import {
  appliquerLargeur,
  bornerLargeur,
  ecrireLargeur,
  largeurMax,
  lireLargeur,
  PAS_DU_CLAVIER,
  REGLAGE_DE_LA_BARRE,
  REGLAGE_DU_VOLET,
  type ReglageDeLargeur,
} from '../../lib/largeurReglable';

interface Mesure {
  largeur: number;
  rangee: number;
  cadre: HTMLElement | null;
}

export function PoigneeDeLargeur({ reglage }: { reglage: ReglageDeLargeur }) {
  const ref = useRef<HTMLDivElement>(null);
  const [largeur, setLargeur] = useState<number | null>(() => lireLargeur(reglage));
  const [max, setMax] = useState<number | null>(null);
  const glissement = useRef<{ depart: number; mesure: Mesure } | null>(null);
  const sens = reglage.bord === 'gauche' ? -1 : 1;

  // La largeur de la session précédente, posée avant le premier affichage.
  useLayoutEffect(() => {
    appliquerLargeur(reglage, lireLargeur(reglage));
  }, [reglage]);

  const mesurer = (): Mesure => {
    const cadre = ref.current?.parentElement?.closest<HTMLElement>(reglage.selecteurDuCadre) ?? ref.current?.parentElement ?? null;
    const rangee = cadre?.parentElement ?? null;
    const largeurDuCadre = cadre?.getBoundingClientRect().width ?? 0;
    return {
      largeur: largeur ?? (largeurDuCadre > 0 ? largeurDuCadre : reglage.min),
      rangee: rangee?.getBoundingClientRect().width ?? 0,
      cadre,
    };
  };

  const regler = (voulue: number, rangee: number, garder: boolean) => {
    const bornee = bornerLargeur(reglage, voulue, rangee);
    setLargeur(bornee);
    setMax(largeurMax(reglage, rangee));
    appliquerLargeur(reglage, bornee);
    if (garder) ecrireLargeur(reglage, bornee);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const mesure = mesurer();
    const pas = PAS_DU_CLAVIER * (event.shiftKey ? 4 : 1);
    let voulue: number | null = null;
    if (event.key === 'ArrowLeft') voulue = mesure.largeur - sens * pas;
    else if (event.key === 'ArrowRight') voulue = mesure.largeur + sens * pas;
    else if (event.key === 'Home') voulue = reglage.min;
    else if (event.key === 'End') voulue = largeurMax(reglage, mesure.rangee);
    if (voulue === null) return;
    event.preventDefault();
    regler(voulue, mesure.rangee, true);
  };

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const mesure = mesurer();
    glissement.current = { depart: event.clientX, mesure };
    // La barre anime sa largeur (repli, 200 ms) : coupée le temps du geste,
    // sinon le bord suit la souris avec un temps de retard.
    if (mesure.cadre) mesure.cadre.style.transition = 'none';
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const g = glissement.current;
    if (!g) return;
    regler(g.mesure.largeur + sens * (event.clientX - g.depart), g.mesure.rangee, false);
  };

  const finirLeGlissement = (event: PointerEvent<HTMLDivElement>) => {
    const g = glissement.current;
    if (!g) return;
    glissement.current = null;
    if (g.mesure.cadre) g.mesure.cadre.style.transition = '';
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    regler(g.mesure.largeur + sens * (event.clientX - g.depart), g.mesure.rangee, true);
  };

  const revenirALaLargeurParDefaut = () => {
    setLargeur(null);
    appliquerLargeur(reglage, null);
    ecrireLargeur(reglage, null);
  };

  return (
    <div
      ref={ref}
      role="separator"
      aria-orientation="vertical"
      aria-label={reglage.libelle}
      aria-valuemin={reglage.min}
      aria-valuemax={max ?? undefined}
      aria-valuenow={largeur ?? undefined}
      aria-valuetext={largeur === null ? 'Largeur par défaut' : `${largeur} pixels`}
      title="Glisser pour régler la largeur, double clic pour revenir à la largeur par défaut"
      tabIndex={0}
      data-poignee-de-largeur={reglage.bord}
      onKeyDown={onKeyDown}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={finirLeGlissement}
      onPointerCancel={finirLeGlissement}
      onDoubleClick={revenirALaLargeurParDefaut}
      className={`group absolute inset-y-0 ${reglage.bord === 'gauche' ? 'left-0' : 'right-0'} z-30 w-1.5 cursor-col-resize touch-none select-none outline-none`}
    >
      <span
        aria-hidden="true"
        className={`pointer-events-none absolute inset-y-0 ${reglage.bord === 'gauche' ? 'left-0' : 'right-0'} w-0.5 bg-transparent transition-colors group-hover:bg-accent group-focus-visible:bg-accent group-active:bg-accent`}
      />
    </div>
  );
}

/** Sur le bord gauche du volet de droite. */
export function PoigneeDuVolet() {
  return <PoigneeDeLargeur reglage={REGLAGE_DU_VOLET} />;
}

/** Sur le bord droit de la barre de gauche dépliée. */
export function PoigneeDeLaBarre() {
  return <PoigneeDeLargeur reglage={REGLAGE_DE_LA_BARRE} />;
}
