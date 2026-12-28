import { useId, useLayoutEffect, useRef } from 'react';
import { formaterPlafondDebat } from '../../lib/coutAffiche';
import { estModeleOllamaCloud } from '../../lib/ollamaCloud';
import { ORDRE_DES_CONSEILLERS } from '../../lib/fournisseursDuBoard';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import type { BoardRequest, PreparationDebat } from '../../services/api/board';
import { Button } from '../ui/Button';
import { CharacterPortrait } from './DecisionMissionPrototype';
import { categoriesDebat } from './filDebat';

function carteValide(demande: BoardRequest, carte: PreparationDebat) {
  const local = carte.mode === 'sovereign';
  const attendus = ['therese', ...ORDRE_DES_CONSEILLERS];
  const categories = local ? [] : categoriesDebat;
  return carte.mode === demande.mode && carte.appels_max === (local ? 11 : 25)
    && (!local || !carte.recherche_web) && Boolean(carte.empreinte)
    && carte.categories.length === categories.length
    && categories.every(c => carte.categories.includes(c))
    && carte.participants.length === attendus.length
    && attendus.every(id => {
      const place = carte.participants.find(p => p.id === id);
      if (!place?.personnage || !place.modele || !place.fournisseur || place.fournisseur === 'chatgpt') return false;
      if (local && estModeleOllamaCloud(place.modele)) return false;
      const fournisseur = local ? 'ollama' : demande.fournisseurs?.[id];
      const modele = local ? demande.ollama_models?.[id === 'therese' ? 'synthesis' : id] : demande.modeles?.[id];
      return (!fournisseur || fournisseur === place.fournisseur) && (!modele || modele === place.modele);
    });
}

function soldeDuPlafond({ periode, reste_usd }: NonNullable<PreparationDebat['plafond_proche']>) {
  const deux = periode === 'jour_mois';
  if (!reste_usd) return deux ? 'Plafonds du jour et du mois atteints.' : `Plafond du ${periode} atteint.`;
  const cible = deux ? 'les plafonds du jour et du mois' : `le plafond du ${periode}`;
  return `Il reste ${formaterPlafondDebat(reste_usd)} sur ${cible}.`;
}

export function AccordDebat({ demande, carte, tarifLarge, confirmer, annuler, enCours = false }: {
  demande: BoardRequest;
  carte: PreparationDebat;
  tarifLarge?: string;
  enCours?: boolean;
  confirmer: () => void;
  annuler: () => void;
}) {
  const titre = useId();
  const bloc = useRef<HTMLDivElement>(null);
  const retour = useRef<HTMLButtonElement>(null);
  const local = carte.mode === 'sovereign';
  const valide = carteValide(demande, carte);
  const proche = !local && carte.plafond_proche;
  const inconnu = !local && carte.participants.some(p => !p.tarif_connu);

  useLayoutEffect(() => {
    // L’accord commence par la question, y compris si Annuler est tout en bas.
    bloc.current?.scrollIntoView?.({ block: 'start' });
    retour.current?.focus({ preventScroll: true });
  }, []);

  return (
    <div role="group" aria-labelledby={titre} ref={bloc} data-testid="debat-confirmation"
      className="@container flex max-h-[min(100cqh,calc(100dvh-10rem))] min-h-44 flex-col rounded-md border border-border bg-surface text-sm text-text [overflow-wrap:anywhere]">
      {!valide ? (
        <p role="alert" id={titre} className="p-3 text-error">
          Impossible de vérifier les destinataires et les données de ce débat. Annule et prépare à nouveau le débat.
        </p>
      ) : (
        <div className="min-h-0 space-y-1 overflow-y-auto px-3 py-2" tabIndex={0} role="region" aria-label="Détail du débat">
          <p id={titre} className="font-semibold text-accent">Confirmer le débat {local ? 'souverain' : 'Cloud'}</p>
          <p className="font-semibold">{demande.question}</p>
          {demande.context && <p className="whitespace-pre-wrap">{demande.context}</p>}
          <p>
            <strong>{carte.appels_max} appels au plus</strong>, secondes chances comprises.
            {local
              ? ' Un tour de table puis une relance en local, sans coût. Tout reste sur cette machine, sans recherche web ni repli Cloud.'
              : ' Deux relances. Plafond de ' + formaterPlafondDebat(carte.plafond_usd) + '.'}
          </p>
          {tarifLarge && <p>{tarifLarge}</p>}
          {proche && <p className="font-semibold">{soldeDuPlafond(proche)}</p>}
          {inconnu && (
            <p className="font-semibold text-warning">
              Les plafonds du débat, du jour et du mois ne comptent pas les places à tarif inconnu.
            </p>
          )}
          {!local && (
            <>
              <p>
                Pour ce seul débat, chacun peut lire ta question, le contexte utile,
                le profil local utile, les résultats web, les avis des autres conseillers et les interventions du dirigeant.
              </p>
              <p>{carte.recherche_web
                ? 'Une recherche web avant le tour de table sera partagée avec tous.'
                : 'La recherche web est désactivée.'}</p>
            </>
          )}
          <ul aria-label="Destinataires du débat" className="grid gap-1 @[36rem]:grid-cols-2">
            {carte.participants.map(p => (
              <li key={p.id} className="flex items-center gap-2 rounded-sm bg-surface-2 px-2 py-1 leading-4">
                <CharacterPortrait index={p.place} className="h-7 w-7 rounded-full" />
                <div className="min-w-0">
                  <strong>{p.personnage}{p.id === 'therese' && ', animatrice'}</strong>
                  <p className="text-text-muted">{libelleDuFournisseur(p.fournisseur)} · {p.modele}</p>
                  {!local && !p.tarif_connu && <strong className="text-warning">tarif inconnu</strong>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex shrink-0 flex-wrap justify-end gap-2 border-t border-border p-2">
        <Button ref={retour} variant="secondary" disabled={enCours} onClick={annuler}>Annuler</Button>
        {valide && <Button aria-disabled={enCours} onClick={enCours ? undefined : confirmer}>
          {enCours ? 'Lancement…' : 'Confirmer et lancer'}
        </Button>}
      </div>
    </div>
  );
}
