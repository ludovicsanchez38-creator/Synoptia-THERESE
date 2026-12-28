import { useState } from 'react';
import { poserUnRappel } from '../../services/api/programmations';
import type { CarteLocale } from '../../stores/chatStore';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { localDateKey } from '../../lib/civilDate';
import { jourEnClair } from '../../lib/datesDeSuivi';
import { useProgrammations } from './usePointProgramme';

/** « Rappelle-moi demain à 10 h d'appeler Mme Garcia » : relire, corriger, programmer. */
export function CarteRappel({ carte }: { carte: CarteLocale }) {
  const { lu, rappels, operation, erreur, effectuer, arreter } = useProgrammations();
  const [texte, setTexte] = useState(carte.texte ?? '');
  const [le, setLe] = useState(carte.le ?? '');
  const [heure, setHeure] = useState(carte.heure ?? '09:00');
  const [pose, setPose] = useState<string | null>(null);
  const [termine, setTermine] = useState(false);
  // Au retour dans la conversation, la carte retrouve le rappel qu'elle a posé.
  const rappel = rappels.find((r) => r.id === pose)
    ?? rappels.find((r) => r.le === carte.le && r.heure === carte.heure && r.texte === carte.texte);
  if (!lu) return null;
  if (rappel) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-text">
        <p role="status">Rappel programmé <strong>{rappel.prochaine_en_clair}</strong> : {rappel.texte}</p>
        <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => void arreter(rappel.id).then((fait) => { if (fait) { setPose(null); setTermine(true); } })}>
          Annuler ce rappel
        </Button>
      </div>
    );
  }
  if (termine) return <p role="status" className="text-sm text-text-muted">Rappel annulé.</p>;
  return (
    <form className="space-y-3 text-sm text-text" onSubmit={(event) => {
      event.preventDefault();
      void effectuer(async () => setPose((await poserUnRappel({ texte, le, heure })).id));
    }}>
      <FormField label="Me rappeler de" htmlFor="rappel-texte">
        <Input id="rappel-texte" required maxLength={500} value={texte} disabled={operation} onChange={(event) => setTexte(event.target.value)}
          placeholder="Appeler Mme Garcia" />
      </FormField>
      <div className="flex flex-wrap gap-4">
        {/* La personne a pensé « mardi » : un champ de date ne le dit pas. */}
        <FormField label="Jour" htmlFor="rappel-jour" description={le ? jourEnClair(le) : 'Choisis le jour.'}>
          <Input id="rappel-jour" type="date" required min={localDateKey(new Date())} value={le} disabled={operation} onChange={(event) => setLe(event.target.value)} className="w-44" />
        </FormField>
        <FormField label="Heure" htmlFor="rappel-heure">
          <Input id="rappel-heure" type="time" required value={heure} disabled={operation} onChange={(event) => setHeure(event.target.value)} className="w-32" />
        </FormField>
      </div>
      <Button type="submit" size="sm" disabled={operation || !texte.trim() || !le || !heure}>Programmer ce rappel</Button>
      {erreur && <p role="alert" className="text-error">{erreur}</p>}
    </form>
  );
}
