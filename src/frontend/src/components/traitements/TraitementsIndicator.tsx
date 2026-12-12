/**
 * Le badge des traitements dans la coque (0.46).
 */
import { useEffect, useRef } from 'react';
import { Activity } from '../../lib/icones';

import { useProcessingTasksStore } from '../../stores/processingTasksStore';
import { TraitementsPanel } from './TraitementsPanel';

/**
 * `variante` (0.90) : `entete` garde le badge de la 0.89 ; `barre` en fait une
 * ligne de la barre de gauche (libellé visible quand la barre est dépliée),
 * choix q6 de Ludo : Travaux passe en bas de la barre de gauche.
 */
export function TraitementsIndicator({ variante = 'entete', libelleVisible = false }: { variante?: 'entete' | 'barre'; libelleVisible?: boolean } = {}) {
  const traitements = useProcessingTasksStore((s) => s.traitements);
  const panneauOuvert = useProcessingTasksStore((s) => s.panneauOuvert);
  const ouvrir = useProcessingTasksStore((s) => s.ouvrirPanneau);
  const fermer = useProcessingTasksStore((s) => s.fermerPanneau);
  const demarrerSondage = useProcessingTasksStore((s) => s.demarrerSondage);
  const arreterSondage = useProcessingTasksStore((s) => s.arreterSondage);

  useEffect(() => {
    demarrerSondage();
    return arreterSondage;
  }, [demarrerSondage, arreterSondage]);

  // B-1029 : fermé de l'intérieur (Échap, « Fermer les travaux »), le panneau
  // démontait l'élément qui avait le focus, qui tombait sur BODY. Le focus
  // revient au déclencheur, sauf s'il est déjà parti ailleurs.
  const boutonRef = useRef<HTMLButtonElement>(null);
  const etaitOuvert = useRef(panneauOuvert);
  useEffect(() => {
    const vientDeFermer = etaitOuvert.current && !panneauOuvert;
    etaitOuvert.current = panneauOuvert;
    if (!vientDeFermer) return;
    const actif = document.activeElement;
    if (!actif || actif === document.body || !actif.isConnected) boutonRef.current?.focus();
  }, [panneauOuvert]);

  const actives = traitements.filter(
    (t) =>
      t.state === 'running' || t.state === 'queued' || t.state === 'cancel_requested',
  ).length;

  if (variante === 'barre') {
    const libelle = `Travaux (${actives} en cours)`;
    return (
      <div className="relative">
        <button
          ref={boutonRef}
          type="button"
          onClick={() => (panneauOuvert ? fermer() : ouvrir())}
          aria-label={libelle}
          title={libelle}
          aria-expanded={panneauOuvert}
          aria-controls={panneauOuvert ? 'traitements-panneau' : undefined}
          data-entree="travaux"
          className={`relative flex h-8 shrink-0 items-center gap-2.5 rounded-sm text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
            libelleVisible ? 'w-full px-2.5 text-left' : 'w-10 justify-center'
          } ${panneauOuvert ? 'bg-accent-tint text-accent' : 'text-text-muted hover:bg-surface-2 hover:text-text'}`}
        >
          <Activity className="h-[17px] w-[17px] shrink-0" />
          {libelleVisible && <span className="min-w-0 flex-1 truncate">Travaux</span>}
          {actives > 0 && (
            <span
              className={`${libelleVisible ? '' : 'absolute -right-1 -top-1 '}flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-xs font-semibold text-ink-on-fill`}
              data-testid="traitements-actifs"
            >
              {actives}
            </span>
          )}
        </button>
        {/* Quand la barre entière défile, un panneau absolu à droite est rogné. */}
        {panneauOuvert && (
          <TraitementsPanel position="bottom-0 left-full ml-2
            [@media(max-height:400px)]:fixed [@media(max-height:400px)]:bottom-2
            [@media(max-height:400px)]:left-1/2 [@media(max-height:400px)]:-translate-x-1/2
            [@media(max-height:400px)]:ml-0 [@media(max-height:400px)]:max-h-[calc(100dvh-1rem)]
            [@media(max-height:400px)]:overflow-y-auto"
          />
        )}
      </div>
    );
  }

  return (
    <div className="relative">
      <button
        ref={boutonRef}
        type="button"
        onClick={() => (panneauOuvert ? fermer() : ouvrir())}
        aria-label={`Travaux (${actives} en cours)`}
        aria-expanded={panneauOuvert}
        aria-controls={panneauOuvert ? 'traitements-panneau' : undefined}
        className="relative flex items-center rounded-md border border-border bg-surface p-1.5 text-text-muted hover:bg-surface-2"
      >
        <Activity className="h-3.5 w-3.5" />
        {actives > 0 && (
          <span
            className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-xs font-semibold text-ink-on-fill"
            data-testid="traitements-actifs"
          >
            {actives}
          </span>
        )}
      </button>
      {panneauOuvert && <TraitementsPanel />}
    </div>
  );
}
