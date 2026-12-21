import { useId, useState } from 'react';
import { lendemain, propositionsDeSuivi } from '../../lib/datesDeSuivi';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';

/** Choisir quand regarder s'il y a une réponse : trois dates en toutes lettres, ou une autre. */
export function ChoixDeLaDate({ libelle, disabled = false, onChoisir }: {
  libelle: string;
  disabled?: boolean;
  onChoisir: (cle: string) => void;
}) {
  const id = useId();
  const [autre, setAutre] = useState<string | null>(null);
  return (
    <div className="space-y-2">
      <p id={id} className="text-sm text-text">{libelle}</p>
      <div role="group" aria-labelledby={id} className="flex flex-wrap items-center gap-2">
        {propositionsDeSuivi().map(({ cle, libelle: jour }) => (
          <Button key={cle} type="button" size="sm" variant="secondary" disabled={disabled} onClick={() => onChoisir(cle)}>
            {jour}
          </Button>
        ))}
        {autre === null ? (
          <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={() => setAutre('')}>Autre date</Button>
        ) : (
          <span className="flex items-center gap-2">
            <Input type="date" aria-label="Autre date" min={lendemain()} value={autre} disabled={disabled}
              onChange={(event) => setAutre(event.target.value)} className="w-40" />
            <Button type="button" size="sm" disabled={disabled || !autre} onClick={() => onChoisir(autre)}>Valider</Button>
          </span>
        )}
      </div>
    </div>
  );
}
