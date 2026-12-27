/**
 * 0.93 : le point qui revient, sur la carte « Ta journée ». Une ligne ; la fenêtre porte l'heure, les jours et les rappels à venir.
 */
import { useState } from 'react';
import { useDemoMask } from '../../hooks';
import { X } from '../../lib/icones';
import { useDemoStore } from '../../stores/demoStore';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { PointProgramme } from './PointProgramme';
import { useProgrammations } from './usePointProgramme';

/** `programme` : sous le titre, visible d'emblée. `propose` : au pied, tant que rien n'est programmé. */
export function LigneDuPoint({ montrer }: { montrer: 'programme' | 'propose' }) {
  const { lu, points, rappels } = useProgrammations();
  const demonstration = useDemoStore((etat) => etat.enabled);
  const { maskText } = useDemoMask();
  const [ouvert, setOuvert] = useState(false);
  const programme = points.length > 0 || rappels.length > 0;
  // Un rappel du jour se lit ici : « 1 rappel à venir » laissait croire à une journée vide.
  const duJour = rappels.filter((rappel) => rappel.prochaine_en_clair?.startsWith('aujourd'));
  const plusTard = rappels.length - duJour.length;
  if (!lu || demonstration || (!ouvert && programme !== (montrer === 'programme'))) return null;
  return (
    <div data-testid="ligne-du-point" className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5">
      <span className="text-sm text-text-muted">
        {points.length === 0 && montrer === 'propose' && 'Ce résumé peut arriver tout seul, chaque matin.'}
        {points.length === 1 && <>Ton point arrive {points[0].prochaine_en_clair}.</>}
        {points.length > 1 && points.map((point) => (
          <span key={point.id} className="block">Point {point.jours_en_clair}, prochain passage {point.prochaine_en_clair}.</span>
        ))}
        {plusTard > 0 && ` ${plusTard > 1 ? `${plusTard} ${duJour.length ? 'autres ' : ''}rappels` : duJour.length ? 'Un autre rappel' : 'Un rappel'} à venir.`}
        {duJour.map((rappel) => (
          <span key={rappel.id} className="block text-text [overflow-wrap:anywhere]">Rappel {rappel.prochaine_en_clair} : {maskText(rappel.texte ?? '')}</span>
        ))}
      </span>
      <Button variant="ghost" size="sm" onClick={() => setOuvert(true)}>{programme ? 'Régler' : 'Recevoir le point du matin'}</Button>
      {ouvert && <FenetreDuPoint onClose={() => setOuvert(false)} />}
    </div>
  );
}

export function FenetreDuPoint({ onClose }: { onClose: () => void }) {
  const { rappels, operation, erreur, arreter } = useProgrammations();
  return (
    <DialogShell open onClose={onClose} ariaLabel="Point du matin et rappels"
      className="mx-4 max-h-[90dvh] w-full max-w-xl space-y-4 overflow-y-auto rounded-md border border-border bg-surface p-5 text-text shadow-2xl">
      <header className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Points et rappels</h2>
        <Button type="button" variant="ghost" size="icon" aria-label="Fermer" onClick={onClose}><X size={18} /></Button>
      </header>
      <p className="text-sm text-text-muted">
        Rendez-vous, tâches, relances, factures en retard et mails sans réponse, dans une conversation. Écrit sur ton ordinateur, sans service d’IA.
      </p>
      <PointProgramme />
      {rappels.length > 0 && (
        <section aria-label="Rappels à venir" className="space-y-2 border-t border-border pt-4">
          <h3 className="font-semibold">Rappels à venir</h3>
          <ul className="divide-y divide-border rounded-md border border-border px-3">
            {rappels.map((rappel) => (
              <li key={rappel.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span className="min-w-0 flex-1 [overflow-wrap:anywhere]"><strong>{rappel.texte?.replace(/[\s.]+$/, '')}</strong>, {rappel.prochaine_en_clair}</span>
                <Button size="sm" variant="ghost" disabled={operation} onClick={() => void arreter(rappel.id)}>Annuler</Button>
              </li>
            ))}
          </ul>
          {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
        </section>
      )}
    </DialogShell>
  );
}
