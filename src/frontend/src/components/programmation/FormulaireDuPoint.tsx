import { useId, useState } from 'react';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';

const JOURS = [
  ['1', 'L', 'lundi'], ['2', 'M', 'mardi'], ['3', 'M', 'mercredi'], ['4', 'J', 'jeudi'], ['5', 'V', 'vendredi'],
  ['6', 'S', 'samedi'], ['7', 'D', 'dimanche'],
] as const;

/** L'heure et les jours : les deux seuls choix d'un point qui revient. */
export function FormulaireDuPoint({ heure: heureInitiale, jours: joursInitiaux, disabled, valider, onValider, onAnnuler }: {
  heure: string;
  jours: string;
  disabled: boolean;
  valider: string;
  onAnnuler?: () => void;
  onValider: (heure: string, jours: string) => void;
}) {
  const id = useId();
  const [heure, setHeure] = useState(heureInitiale);
  const [jours, setJours] = useState(joursInitiaux);
  return (
    <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); onValider(heure, jours); }}>
      <div className="flex flex-wrap items-end gap-4">
        <FormField label="Heure" htmlFor={`${id}-heure`}>
          <Input id={`${id}-heure`} type="time" required value={heure} disabled={disabled} className="w-32"
            onChange={(event) => setHeure(event.target.value)} />
        </FormField>
        <fieldset disabled={disabled}>
          <legend className="mb-1.5 text-sm font-medium text-text">Jours</legend>
          <div className="flex flex-wrap gap-1">
            {JOURS.map(([cle, initiale, nom]) => {
              const choisi = jours.includes(cle);
              return (
                <button key={cle} type="button" aria-label={nom} aria-pressed={choisi} title={nom}
                  onClick={() => setJours(choisi ? jours.replace(cle, '') : [...jours, cle].sort().join(''))}
                  className={`h-9 w-9 rounded-full border text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    choisi ? 'border-accent bg-accent-tint text-accent-cyan-ink' : 'border-border text-text-muted hover:bg-surface-2'
                  }`}>
                  {initiale}
                </button>
              );
            })}
          </div>
        </fieldset>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={disabled || !heure || !jours}>{valider}</Button>
        {onAnnuler && <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={onAnnuler}>Annuler</Button>}
      </div>
    </form>
  );
}
