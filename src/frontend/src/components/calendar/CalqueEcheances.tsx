import { useEffect, useState } from 'react';
import { localDateKey, parseLocalDateKey } from '../../lib/civilDate';
import {
  lireLesEcheancesAgenda,
  type EcheanceAgenda,
  type OrigineEcheance,
} from '../../services/api/calendarEcheances';
import { plageAffichee, type ModeDeVueAgenda } from './plageAffichee';

export type OuvrirOrigineEcheance = (type: OrigineEcheance, id: string) => void;

type Lecture =
  | { cle: string; echeances: EcheanceAgenda[] }
  | { cle: string; erreur: true };

export function useCalqueEcheances(actif: boolean, date: Date, vue: ModeDeVueAgenda) {
  const { debut, fin } = plageAffichee(date, vue);
  const premierJour = localDateKey(debut);
  const finExclusive = localDateKey(fin);
  const [revision, setRevision] = useState(0);
  const [lecture, setLecture] = useState<Lecture | null>(null);
  const cle = `${premierJour}/${finExclusive}/${revision}`;

  useEffect(() => {
    if (!actif) {
      setLecture(null);
      return;
    }
    let enCours = true;
    lireLesEcheancesAgenda(premierJour, finExclusive).then(
      (echeances) => { if (enCours) setLecture({ cle, echeances }); },
      () => { if (enCours) setLecture({ cle, erreur: true }); },
    );
    return () => { enCours = false; };
  }, [actif, cle, premierJour, finExclusive]);

  const courante = actif && lecture?.cle === cle ? lecture : null;
  return {
    echeances: courante && 'echeances' in courante ? courante.echeances : undefined,
    chargement: actif && !courante,
    erreur: Boolean(courante && 'erreur' in courante),
    relire: () => setRevision((n) => n + 1),
  };
}

export interface CalqueEcheances {
  parJour: ReadonlyMap<string, EcheanceAgenda[]>;
  ouvrirOrigine: OuvrirOrigineEcheance;
  ouvrirJour: (jour: Date) => void;
  demonstration: boolean;
}

const LIBELLES = {
  tache: { ouverte: 'Échéance', terminee: 'Échéance terminée' },
  'relance-email': { ouverte: 'Relance e-mail', terminee: 'Relance e-mail terminée' },
  'relance-contact': { ouverte: 'Relance de fiche', terminee: 'Relance de fiche terminée' },
};

export function EcheancesDuJour({ calque, jour, limite }: {
  calque?: CalqueEcheances;
  jour: string;
  limite?: number;
}) {
  const echeances = calque?.parJour.get(jour);
  if (!calque || !echeances?.length) return null;
  const visibles = echeances.slice(0, limite ?? echeances.length);
  const reste = echeances.length - visibles.length;

  return (
    <ul className="min-w-0 space-y-0.5">
      {visibles.map(({ type, id, titre, terminee }) => {
        const libelle = LIBELLES[type][terminee ? 'terminee' : 'ouverte'];
        const texte = `${libelle} : ${calque.demonstration ? 'Donnée masquée' : titre}`;
        return (
          <li key={`${type}/${id}`}>
            <button type="button" className="block w-full truncate rounded-sm border-l-2 border-accent bg-accent-tint px-1.5 py-0.5 text-left text-sm font-medium text-text hover:bg-surface-2 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
              title={texte} disabled={calque.demonstration} onClick={() => calque.ouvrirOrigine(type, id)}>
              {texte}
            </button>
          </li>
        );
      })}
      {reste > 0 && (
        <li>
          <button type="button" className="block w-full truncate rounded-sm px-1.5 py-0.5 text-left text-sm font-medium text-accent hover:bg-surface-2"
            onClick={() => calque.ouvrirJour(parseLocalDateKey(jour))}>
            +{reste} {reste === 1 ? 'autre échéance ou relance' : 'autres échéances ou relances'}
          </button>
        </li>
      )}
    </ul>
  );
}
