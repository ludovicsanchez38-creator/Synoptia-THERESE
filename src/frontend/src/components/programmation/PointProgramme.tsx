/** 0.93 : le point qui revient. État en une phrase, réglages au besoin, arrêt d'un geste. */
import { useState } from 'react';
import { joursEnClair } from '../../lib/joursEnClair';
import { Button } from '../ui/Button';
import { FormulaireDuPoint } from './FormulaireDuPoint';
import { useProgrammations } from './usePointProgramme';

export const SI_FERMEE = 'THÉRÈSE doit être ouverte à cette heure-là. Fermée, elle prépare le point à la prochaine ouverture, une seule fois.';

export function PointProgramme({ heure = '08:00', jours = '1234567', demande = false }: {
  heure?: string;
  jours?: string;
  /** L'heure et les jours viennent d'une phrase de la personne. */
  demande?: boolean;
}) {
  const { lu, point, operation, erreur, regler, arreter, voirMaintenant } = useProgrammations();
  const [modifie, setModifie] = useState(false);
  const formulaire = !point || modifie;
  // Redemandé avec une autre heure : un bouton propose le changement, l'ancien réglage reste lisible.
  const change = demande && point !== null && (point.heure !== heure || point.jours !== jours);
  if (!lu) return erreur ? <p role="alert" className="text-sm text-error">{erreur}</p> : null;
  return (
    <div className="space-y-3 text-sm text-text">
      {point && (
        <p role="status">
          Ton point arrive <strong>{point.jours_en_clair}</strong>. Prochain passage : <strong>{point.prochaine_en_clair}</strong>.
        </p>
      )}
      {formulaire && (
        <FormulaireDuPoint key={point?.id ?? 'neuf'} heure={modifie && point ? point.heure : heure} jours={modifie && point?.jours ? point.jours : jours}
          disabled={operation} valider={point ? 'Enregistrer' : 'Programmer ce point'}
          onValider={(h, j) => void regler(h, j).then((fait) => { if (fait) setModifie(false); })} />
      )}
      <p className="text-text-muted">{SI_FERMEE}</p>
      {point && !modifie && (
        <div className="flex flex-wrap gap-2">
          {change && (
            <Button type="button" size="sm" disabled={operation} onClick={() => void regler(heure, jours)}>
              Passer à {heure.replace(/^0/, '').replace(':00', ' h').replace(':', ' h ')}, {joursEnClair(jours)}
            </Button>
          )}
          <Button type="button" size="sm" variant="secondary" disabled={operation} onClick={() => void voirMaintenant()}>
            {operation ? 'Un instant…' : 'Voir le point maintenant'}
          </Button>
          <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => setModifie(true)}>Changer l’heure ou les jours</Button>
          <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => void arreter(point.id)}>Arrêter</Button>
        </div>
      )}
      {erreur && <p role="alert" className="text-error">{erreur}</p>}
    </div>
  );
}
