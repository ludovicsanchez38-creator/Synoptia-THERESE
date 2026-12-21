import type { CarteLocale } from '../../stores/chatStore';
import { CarteRappel } from './CarteRappel';
import { CarteSuivi } from './CarteSuivi';
import { PointProgramme } from './PointProgramme';

const TITRES: Record<CarteLocale['type'], string> = {
  point: 'Point qui revient', rappel: 'Rappel à l’heure dite', suivi: 'Réponse attendue',
};

/** 0.93 : la carte posée sous une réponse du poste. Rien n'est programmé avant son bouton. */
export function CarteLocaleDuMessage({ carte }: { carte: CarteLocale }) {
  return (
    <section aria-label={TITRES[carte.type]} data-testid={`carte-${carte.type}`} className="mt-3 space-y-3 rounded-md border border-border bg-surface p-4">
      <h4 className="text-sm font-semibold text-text">{TITRES[carte.type]}</h4>
      {carte.type === 'point' ? <PointProgramme demande heure={carte.heure ?? undefined} jours={carte.jours ?? undefined} />
        : carte.type === 'rappel' ? <CarteRappel carte={carte} /> : <CarteSuivi carte={carte} />}
    </section>
  );
}
