/** Les points du jour, depuis l’accueil ou une demande dans le fil. */
import { useState } from 'react';
import { joursEnClair } from '../../lib/joursEnClair';
import { reglerLePoint } from '../../services/api/programmations';
import type { CarteLocale } from '../../stores/chatStore';
import { Button } from '../ui/Button';
import { FormulaireDuPoint } from './FormulaireDuPoint';
import { useProgrammations } from './usePointProgramme';

export const SI_FERMEE = 'THÉRÈSE doit être ouverte à cette heure-là. Fermée, elle prépare le point à la prochaine ouverture, une seule fois.';

function heureEnClair(heure: string) {
  const [h, m] = heure.split(':');
  return `${Number(h)} h${m === '00' ? '' : ' ' + m}`;
}

export function PointProgramme({ demande }: { demande?: CarteLocale }) {
  const { lu, points, operation, erreur, effectuer, arreter, voirMaintenant } = useProgrammations();
  const [choix, setChoix] = useState<string | null>(null);
  // Un point peut être arrêté depuis une autre carte pendant que le formulaire est ouvert.
  const edition = choix === 'ajout' || points.some((p) => p.id === choix) ? choix : null;
  const [lie, setLie] = useState(demande?.point_id);
  const heure = demande?.heure ?? '08:00';
  const jours = demande?.jours ?? '1234567';
  const dejaRegle = points.some((p) => p.heure === heure && p.jours === jours);
  const arrete = lie && !points.some((p) => p.id === lie);
  const proposition = demande && !dejaRegle && !lie;
  const ajout = edition === 'ajout' || (!edition && (points.length === 0 || proposition));

  const enregistrer = (h: string, j: string, id?: string, depuisLaDemande = false) => {
    void effectuer(async () => {
      const point = await reglerLePoint(h, j, id, depuisLaDemande ? demande?.message_id : undefined);
      if (depuisLaDemande) setLie(point.id);
      setChoix(null);
    });
  };

  if (!lu) return erreur ? <p role="alert" className="text-sm text-error">{erreur}</p> : null;
  return (
    <div className="space-y-3 text-sm text-text">
      {arrete && <p role="status">Ce point a été arrêté.</p>}
      {ajout && (
        <FormulaireDuPoint heure={heure} jours={jours} disabled={operation} valider="Programmer ce point"
          onValider={(h, j) => enregistrer(h, j, undefined, Boolean(demande && !edition))}
          onAnnuler={edition === 'ajout' ? () => setChoix(null) : undefined} />
      )}
      {points.map((point) => {
        const horaire = `${point.jours_en_clair} à ${heureEnClair(point.heure)}`;
        const modifie = edition === point.id;
        return (
          <div key={point.id} role="group" aria-label={`Point ${horaire}`} className="space-y-2 border-t border-border pt-3">
            <p role="status">
              <strong>Point {horaire}</strong>. Prochain passage <strong>{point.prochaine_en_clair}</strong>.
            </p>
            {modifie ? (
              <FormulaireDuPoint heure={point.heure} jours={point.jours ?? ''} disabled={operation} valider="Enregistrer"
                onAnnuler={() => setChoix(null)} onValider={(h, j) => enregistrer(h, j, point.id)} />
            ) : !edition && (
              <div className="flex flex-wrap gap-2">
                {proposition && points.length === 1 && (
                  <div className="flex w-full flex-wrap items-center gap-2">
                    <span>Modifier ce point existant</span>
                    <Button type="button" size="sm" variant="secondary" disabled={operation} onClick={() => enregistrer(heure, jours, point.id, true)}>
                      Passer à {heureEnClair(heure)}, {joursEnClair(jours)}
                    </Button>
                  </div>
                )}
                <Button type="button" size="sm" variant="secondary" disabled={operation} onClick={() => void voirMaintenant(point.id)}>
                  Voir le point maintenant
                </Button>
                <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => setChoix(point.id)}>Changer l’heure ou les jours</Button>
                <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => void arreter(point.id)}>Arrêter</Button>
              </div>
            )}
          </div>
        );
      })}
      {!ajout && !edition && (
        <Button type="button" size="sm" disabled={operation} onClick={() => setChoix('ajout')}>Ajouter un point</Button>
      )}
      {operation && <p role="status">Un instant…</p>}
      {erreur && <p role="alert" className="text-error">{erreur}</p>}
      <p className="text-text-muted">{SI_FERMEE}</p>
    </div>
  );
}
