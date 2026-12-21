/**
 * 0.93 : le point qui revient, sur la carte « Ta journée ». Une ligne ; la fenêtre porte l'heure, les jours et les rappels à venir.
 */
import { useState } from 'react';
import { X } from '../../lib/icones';
import { useDemoStore } from '../../stores/demoStore';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { PointProgramme } from './PointProgramme';
import { useProgrammations } from './usePointProgramme';

/** `programme` : sous le titre, visible d'emblée. `propose` : au pied, tant que rien n'est programmé. */
export function LigneDuPoint({ montrer }: { montrer: 'programme' | 'propose' }) {
  const { lu, point, rappels } = useProgrammations();
  const demonstration = useDemoStore((etat) => etat.enabled);
  const [ouvert, setOuvert] = useState(false);
  const programme = point !== null || rappels.length > 0;
  if (!lu || demonstration || (!ouvert && programme !== (montrer === 'programme'))) return null;
  return (
    <div data-testid="ligne-du-point" className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5">
      <span className="text-sm text-text-muted">
        {point ? <>Ton point arrive {point.prochaine_en_clair}.</> : montrer === 'propose' && 'Ce résumé peut arriver tout seul, chaque matin.'}
        {rappels.length > 0 && ` ${rappels.length > 1 ? `${rappels.length} rappels` : 'Un rappel'} à venir.`}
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
        <h2 className="text-lg font-semibold">Point du matin</h2>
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
                <span className="min-w-0 flex-1 [overflow-wrap:anywhere]"><strong>{rappel.texte}</strong>, {rappel.prochaine_en_clair}</span>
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
