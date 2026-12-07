/**
 * 0.90, lot B : qui reçoit la question, conseiller par conseiller.
 *
 * En mode Cloud, l'écran Décision montre AVANT le lancement le fournisseur
 * de chaque conseiller, parmi ceux dont la clé est saisie, et le modèle qu'il
 * recevra. Le choix fait à la main est gardé (lib/fournisseursDuBoard.ts).
 * Sans aucune clé, l'écran le dit et mène à Paramètres > Service d'IA.
 * 0.91 (point 17 quindecies) : le même menu propose chaque modèle de chaque
 * fournisseur, pour régler un couple fournisseur et modèle par conseiller.
 * Partagé par le panneau Décision et le formulaire du parcours « Décider ».
 */
import { useId } from 'react';

import { usePanelStore } from '../../stores/panelStore';
import {
  AUCUNE_CLE,
  NOMS_DES_CONSEILLERS,
  libelleDuChoix,
  modelesDuFournisseur,
  phraseDuModeleRetire,
  valeurDuCouple,
  type ChoixDuConseiller,
} from '../../lib/fournisseursDuBoard';
import type { FournisseursDuBoardEtat } from './useFournisseursDuBoard';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';

export function ChoixDesFournisseurs({ fournisseurs }: { fournisseurs: FournisseursDuBoardEtat }) {
  const { etat, info, choix, choisir, recharger } = fournisseurs;
  const id = useId();
  const ouvrirLesParametres = () => usePanelStore.getState().openSettings('ai');

  return (
    <section aria-labelledby={`${id}-titre`} className="space-y-2" data-testid="board-fournisseurs">
      <h4 id={`${id}-titre`} className="text-sm font-semibold text-text">Qui reçoit la question</h4>

      {!info && etat === 'chargement' && (
        <p className="text-sm text-text-muted">Lecture des clés saisies…</p>
      )}

      {etat === 'echec' && (
        <Alerte
          ton="attention"
          action={<Button variant="secondary" size="sm" onClick={() => void recharger()}>Réessayer</Button>}
        >
          Les clés saisies n’ont pas pu être lues. Au lancement, le moteur choisira lui-même et refusera toute clé absente.
        </Alerte>
      )}

      {info && info.disponibles.length === 0 && (
        <Alerte
          ton="attention"
          action={(
            <Button variant="secondary" size="sm" onClick={ouvrirLesParametres}>
              Ouvrir Paramètres &gt; Service d’IA
            </Button>
          )}
        >
          {AUCUNE_CLE}
        </Alerte>
      )}

      {info && info.disponibles.length > 0 && choix && (
        <>
          <p className="text-sm text-text-muted">
            Chaque conseiller interroge le fournisseur et le modèle choisis. Le premier modèle de chaque fournisseur est le plus avancé. Ton choix est gardé pour la prochaine délibération.
          </p>
          <ul className="space-y-2">
            {choix.map((c) => {
              const idChamp = `${id}-${c.role}`;
              const valeur = c.fournisseur ? valeurDuCouple(c.fournisseur, c.modeleChoisi ?? null, null) : '';
              const modeleRetire = c.disponible && c.modeleDisponible === false;
              const options = info.disponibles.flatMap((d) => {
                const modeles = modelesDuFournisseur(info, d.fournisseur);
                if (modeles.length === 0) return [{ value: d.fournisseur, label: libelleDuChoix(d.fournisseur, null) }];
                return modeles.map((m) => ({
                  value: valeurDuCouple(d.fournisseur, m.id, d.modele),
                  label: libelleDuChoix(d.fournisseur, m.nom),
                }));
              });
              if (!c.disponible && c.fournisseur) {
                options.unshift({ value: valeur, label: `${libelleDuFournisseur(c.fournisseur)}, clé absente` });
              } else if (modeleRetire && c.fournisseur) {
                options.unshift({ value: valeur, label: `${libelleDuChoix(c.fournisseur, c.modeleChoisi ?? null)}, plus proposé` });
              }
              const enErreur = !c.disponible || modeleRetire;
              return (
                <li key={c.role} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                  <label htmlFor={idChamp} className="text-sm text-text">{NOMS_DES_CONSEILLERS[c.role]}</label>
                  <div className="min-w-0 max-w-full flex-1 basis-56">
                    <Select
                      id={idChamp}
                      value={valeur}
                      error={enErreur}
                      aria-describedby={enErreur ? `${idChamp}-manque` : undefined}
                      options={options}
                      onChange={(e) => choisir(c.role, e.target.value)}
                    />
                  </div>
                  {!c.disponible && c.fournisseur && (
                    <p id={`${idChamp}-manque`} className="w-full text-sm text-error-ink">
                      La clé {libelleDuFournisseur(c.fournisseur)} n’est plus saisie : choisis un autre fournisseur.
                    </p>
                  )}
                  {modeleRetire && (
                    <p id={`${idChamp}-manque`} className="w-full text-sm text-error-ink">
                      {phraseDuModeleRetire(c)} : choisis un autre modèle.
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
          {info.synthese && (
            <p className="text-sm text-text-muted">
              La synthèse est rédigée par ton service principal : {libelleDuFournisseur(info.synthese)}.
            </p>
          )}
        </>
      )}
    </section>
  );
}

/** Le rappel de la confirmation : « L'Analyste : Mistral · modèle ». */
export function RappelDesFournisseurs({ choix }: { choix: ChoixDuConseiller[] | null }) {
  if (!choix) return <p className="mt-1">Fournisseurs : choisis par le moteur au lancement.</p>;
  return (
    <ul className="mt-1 space-y-0.5" aria-label="Fournisseurs des conseillers">
      {choix.map((c) => (
        <li key={c.role}>
          {NOMS_DES_CONSEILLERS[c.role]} : {c.fournisseur ? libelleDuChoix(c.fournisseur, c.nomDuModele ?? c.modele) : 'aucun'}
        </li>
      ))}
    </ul>
  );
}
