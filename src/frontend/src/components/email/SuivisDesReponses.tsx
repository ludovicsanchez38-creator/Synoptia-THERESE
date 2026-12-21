/**
 * 0.93 : « Tu attends une réponse ». Les mails suivis un par un, avec leur
 * date, ce que THÉRÈSE a vu dans la boîte, et la relance à relire.
 */
import { useEffect, useRef, useState } from 'react';
import {
  arreterSuivi, lireDerniersEnvois, listerSuivis, preparerRelanceDuSuivi, reporterSuivi, suivreReponse,
  type DerniersEnvois, type EnvoiRetrouve, type SuiviReponse,
} from '../../services/api/suiviReponses';
import type { BrouillonRelance } from '../../services/api/courrierEnAttente';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { Button } from '../ui/Button';
import { Etiquette } from '../ui/Etiquette';
import { ChoixDeLaDate } from './ChoixDeLaDate';

function etatEnClair(suivi: SuiviReponse): { libelle: string; ton: 'neutre' | 'attention' | 'succes'; phrase: string } {
  switch (suivi.issue) {
    case 'sans_reponse': return { libelle: 'Pas de réponse', ton: 'attention', phrase: suivi.detail ?? 'Rien n’est arrivé dans ta boîte.' };
    case 'non_remis': return { libelle: 'Non remis', ton: 'attention', phrase: suivi.detail ?? 'Le serveur a renvoyé ce mail.' };
    case 'indisponible': return { libelle: 'Boîte injoignable', ton: 'attention', phrase: suivi.detail ?? 'Je réessaie tant que THÉRÈSE est ouverte.' };
    case 'repondu': return { libelle: 'Réponse reçue', ton: 'succes', phrase: suivi.detail ?? '' };
    case 'relance': return { libelle: 'Relancé', ton: 'succes', phrase: suivi.detail ?? '' };
    default: return { libelle: 'En attente', ton: 'neutre', phrase: `Je regarde ta boîte ${suivi.echeance_en_clair}.` };
  }
}

export function SuivisDesReponses({ suiviDemande, onOuvrirBrouillon }: {
  /** Suivi désigné par une alerte : sa ligne reçoit le focus. */
  suiviDemande?: string | null;
  onOuvrirBrouillon: (brouillon: BrouillonRelance) => boolean;
}) {
  const [suivis, setSuivis] = useState<SuiviReponse[] | null>(null);
  const [report, setReport] = useState<string | null>(null);
  const [recents, setRecents] = useState<DerniersEnvois | null>(null);
  const [choix, setChoix] = useState<EnvoiRetrouve | null>(null);
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState('');
  const ligneDemandee = useRef<HTMLLIElement>(null);

  async function relire(signal?: AbortSignal) {
    const liste = await listerSuivis(signal);
    if (!signal?.aborted) setSuivis(Array.isArray(liste) ? liste : []);
  }

  useEffect(() => {
    if (gesteBloqueEnDemo()) return;
    const lecture = new AbortController();
    void relire(lecture.signal).catch(() => {
      if (!lecture.signal.aborted) setErreur('Impossible de lire tes suivis de réponse.');
    });
    return () => lecture.abort();
  }, []);

  useEffect(() => {
    if (suiviDemande && suivis) ligneDemandee.current?.focus();
  }, [suiviDemande, suivis]);

  async function effectuer(geste: () => Promise<void>) {
    if (operation || gesteBloqueEnDemo()) return;
    setOperation(true);
    setErreur('');
    try {
      await geste();
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'L’opération a échoué.');
      await relire().catch(() => undefined);
    } finally {
      setOperation(false);
    }
  }

  return (
    <section aria-label="Tu attends une réponse" className="space-y-3">
      <h3 className="font-semibold text-text">Tu attends une réponse</h3>
      {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
      {suivis?.length === 0 && (
        <p className="text-sm text-text-muted">
          Aucun mail suivi. Choisis un mail envoyé et une date : sans réponse ce jour-là, je te préviens et je prépare une relance.
        </p>
      )}
      {!!suivis?.length && (
        <ul className="divide-y divide-border rounded-md border border-border px-3">
          {suivis.map((suivi) => {
            const { libelle, ton, phrase } = etatEnClair(suivi);
            const ouvert = suivi.statut === 'pending';
            const aRelancer = ouvert && suivi.issue === 'sans_reponse';
            return (
              <li key={suivi.id} ref={suivi.id === suiviDemande ? ligneDemandee : undefined} tabIndex={suivi.id === suiviDemande ? -1 : undefined}
                data-testid="suivi-reponse" className="space-y-2 py-3 text-sm outline-none [overflow-wrap:anywhere] focus-visible:ring-2 focus-visible:ring-ring">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="min-w-0 flex-1 font-medium">{suivi.objet}</p>
                  <Etiquette ton={ton}>{libelle}</Etiquette>
                </div>
                <p className="text-text-muted">À {suivi.destinataires.join(', ')}</p>
                {phrase && <p>{phrase}</p>}
                {ouvert && report !== suivi.id && (
                  <div className="flex flex-wrap gap-2">
                    {aRelancer && (
                      <Button size="sm" disabled={operation} onClick={() => void effectuer(async () => {
                        const brouillon = await preparerRelanceDuSuivi(suivi.id);
                        if (!onOuvrirBrouillon(brouillon)) {
                          throw new Error('Termine le brouillon en cours ou reconnecte le compte de cette relance.');
                        }
                      })}>Relire la relance</Button>
                    )}
                    <Button size="sm" variant={aRelancer ? 'secondary' : 'ghost'} disabled={operation} onClick={() => setReport(suivi.id)}>
                      {aRelancer ? 'Attendre encore' : 'Changer la date'}
                    </Button>
                    <Button size="sm" variant="ghost" disabled={operation} onClick={() => void effectuer(async () => {
                      await arreterSuivi(suivi.id);
                      await relire();
                    })}>Ne plus suivre</Button>
                  </div>
                )}
                {report === suivi.id && (
                  <ChoixDeLaDate libelle="Regarder de nouveau" disabled={operation} onChoisir={(cle) => void effectuer(async () => {
                    await reporterSuivi(suivi.id, cle);
                    setReport(null);
                    await relire();
                  })} />
                )}
              </li>
            );
          })}
        </ul>
      )}
      {recents === null ? (
        <Button size="sm" variant="secondary" disabled={operation} onClick={() => void effectuer(async () => {
          setRecents(await lireDerniersEnvois());
        })}>{operation ? 'Lecture de tes messages envoyés…' : 'Suivre un mail envoyé'}</Button>
      ) : choix ? (
        <div className="space-y-2 rounded-md border border-border p-3 text-sm">
          <p className="[overflow-wrap:anywhere]"><strong>{choix.objet}</strong>, envoyé à {choix.destinataires.join(', ')}</p>
          <ChoixDeLaDate libelle="Me prévenir si je n’ai pas de réponse avant" disabled={operation} onChoisir={(cle) => void effectuer(async () => {
            await suivreReponse(choix, cle);
            setChoix(null);
            setRecents(null);
            await relire();
          })} />
          <Button size="sm" variant="ghost" onClick={() => setChoix(null)}>Choisir un autre mail</Button>
        </div>
      ) : (
        <ListeDesEnvois recents={recents} onChoisir={setChoix} onFermer={() => setRecents(null)} />
      )}
    </section>
  );
}

export function ListeDesEnvois({ recents, onChoisir, onFermer }: {
  recents: DerniersEnvois;
  onChoisir: (envoi: EnvoiRetrouve) => void;
  onFermer?: () => void;
}) {
  return (
    <div className="space-y-2 rounded-md border border-border p-3 text-sm">
      <p className="font-medium text-text">Quel mail attend une réponse ?</p>
      {recents.indisponibles.length > 0 && <p className="text-text-muted">Je n’ai pas pu lire {recents.indisponibles.join(', ')}.</p>}
      {recents.envois.length === 0 ? <p className="text-text-muted">Aucun mail envoyé ces trente derniers jours.</p> : (
        <ul className="space-y-1">
          {recents.envois.map((envoi) => (
            <li key={`${envoi.account_id}:${envoi.message_id}`}>
              <button type="button" onClick={() => onChoisir(envoi)}
                className="w-full rounded-md px-2 py-2 text-left transition-colors hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [overflow-wrap:anywhere]">
                <span className="block font-medium text-text">{envoi.objet}</span>
                <span className="block text-text-muted">{envoi.destinataires.join(', ')}{envoi.quand ? ` · ${envoi.quand}` : ''}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {onFermer && <Button size="sm" variant="ghost" onClick={onFermer}>Annuler</Button>}
    </div>
  );
}
