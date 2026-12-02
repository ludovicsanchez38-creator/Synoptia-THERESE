import { useEffect, useState } from 'react';
import { Button } from '../ui/Button';
import { request } from '../../services/api/core';
import { listCalendars, type Calendar } from '../../services/api/calendar';

const chemin = '/api/config/integration-bot';
const porteesDisponibles = [
  { valeur: 'contacts:lire', libelle: 'Consulter les fiches du carnet général' },
  { valeur: 'taches:creer', libelle: 'Créer des tâches' },
  { valeur: 'agenda:lire', libelle: 'Consulter l’agenda en cache' },
  { valeur: 'brouillons:creer', libelle: 'Préparer des brouillons de mail locaux' },
  { valeur: 'notes:creer', libelle: 'Créer des notes datées sur les fiches' },
] as const;
type Portee = (typeof porteesDisponibles)[number]['valeur'];
type EtatAcces = { actif: boolean; portees: Portee[]; calendriers?: string[]; jetons_separes?: boolean };
type JetonsAcces = { principal: string; lecture?: string };

export function IntegrationBotSection() {
  const [ouvert, setOuvert] = useState(false);

  return (
    <section aria-labelledby="integration-bot" className="space-y-3 rounded-md border border-border/50 p-4">
      <h4 id="integration-bot" className="text-sm font-semibold text-text">THÉRÈSE Bot</h4>
      <p className="text-sm text-text-muted">
        Choisis les accès du Bot sur cet ordinateur. Chaque création demande ton accord dans le Bot.
      </p>
      <Button type="button" variant="ghost" size="sm" aria-expanded={ouvert} onClick={() => setOuvert(!ouvert)}>
        Gérer l’accès du Bot
      </Button>
      {ouvert && <AccesBot />}
    </section>
  );
}

function AccesBot() {
  const [etat, setEtat] = useState<EtatAcces | null>(null);
  const [selection, setSelection] = useState<Portee[]>(['contacts:lire']);
  const [operation, setOperation] = useState(false);
  const [separerJetons, setSeparerJetons] = useState(false);
  const [jetons, setJetons] = useState<JetonsAcces | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [disponibles, setDisponibles] = useState<Calendar[] | null>(null);
  const [calendriers, setCalendriers] = useState<string[]>([]);
  const [erreurAgenda, setErreurAgenda] = useState(false);
  const agendaDemande = selection.includes('agenda:lire');
  const accesMixtes = selection.some((portee) => portee.endsWith(':lire'))
    && selection.some((portee) => portee.endsWith(':creer'));

  useEffect(() => {
    let ouvert = true;
    request<EtatAcces>(chemin)
      .then((resultat) => { if (ouvert) setEtat(resultat); })
      .catch(() => { if (ouvert) setErreur('Le statut du pont Bot est indisponible.'); });
    return () => { ouvert = false; };
  }, []);

  useEffect(() => {
    if (!agendaDemande) return;
    let ouvert = true;
    listCalendars(undefined, { createDefault: false })
      .then((agenda) => { if (ouvert) setDisponibles(agenda); })
      .catch(() => { if (ouvert) setErreurAgenda(true); });
    return () => { ouvert = false; };
  }, [agendaDemande]);

  async function gerer(geste: 'creer' | 'renouveler' | 'revoquer') {
    setOperation(true);
    setErreur(null);
    setJetons(null);
    try {
      if (geste === 'revoquer') {
        setEtat(await request<EtatAcces>(chemin, { method: 'DELETE' }));
        setSelection(['contacts:lire']);
        setSeparerJetons(false);
        setCalendriers([]);
      } else {
        const { jeton, jeton_lecture, ...etatAcces } = await request<EtatAcces & { jeton: string; jeton_lecture?: string }>(
          geste === 'creer' ? chemin : chemin + '/renouveler',
          geste === 'creer'
            ? { method: 'POST', body: JSON.stringify({
              portees: selection, ...(agendaDemande ? { calendriers } : {}),
              ...(accesMixtes && separerJetons ? { separer_jetons: true } : {}),
            }) }
            : { method: 'POST' },
        );
        setJetons({ principal: jeton, lecture: jeton_lecture });
        setEtat(etatAcces);
      }
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'Le réglage du pont Bot a échoué.');
      try {
        setEtat(await request<EtatAcces>(chemin));
      } catch {
        setEtat(null);
      }
    } finally {
      setOperation(false);
    }
  }

  return (
    <div className="space-y-3">
      {etat && <p role="status" className="text-sm text-text">{etat.actif ? 'Accès actif' : 'Accès désactivé'}</p>}
      {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
      {etat?.actif === false && (
        <>
          <fieldset className="space-y-2 text-sm text-text" disabled={operation}>
            <legend className="sr-only">Accès du Bot</legend>
            {porteesDisponibles.map(({ valeur, libelle }) => (
              <label className="flex items-center gap-2" key={valeur}>
                <input
                  type="checkbox"
                  checked={selection.includes(valeur)}
                  onChange={({ currentTarget }) => {
                    const cochee = currentTarget.checked;
                    setSelection((portees) => cochee ? [...portees, valeur] : portees.filter((p) => p !== valeur));
                    if (valeur === 'agenda:lire') {
                      setCalendriers([]);
                      setDisponibles(null);
                      setErreurAgenda(false);
                    }
                  }}
                />
                {libelle}
              </label>
            ))}
          </fieldset>
          {accesMixtes && (
            <label className="flex items-center gap-2 text-sm text-text">
              <input type="checkbox" checked={separerJetons} disabled={operation}
                onChange={(event) => setSeparerJetons(event.currentTarget.checked)} />
              Séparer les jetons de lecture et d’écriture pour Hermes
            </label>
          )}
          {agendaDemande && (
            <fieldset className="space-y-2 pl-4 text-sm text-text" disabled={operation}>
              <legend>Calendriers à partager</legend>
              <p className="text-text-muted">Le Bot lit les événements sans dossier déjà présents sur cet ordinateur.</p>
              {erreurAgenda ? <p role="alert">Impossible de lire la liste des calendriers.</p>
                : disponibles === null ? <p role="status">Lecture des calendriers…</p>
                : disponibles.length === 0 ? <p>Aucun calendrier disponible.</p>
                : disponibles.map((calendrier) => (
                  <label className="flex items-center gap-2" key={calendrier.id}>
                    <input
                      type="checkbox"
                      checked={calendriers.includes(calendrier.id)}
                      disabled={calendriers.length === 50 && !calendriers.includes(calendrier.id)}
                      onChange={({ currentTarget }) => {
                        const coche = currentTarget.checked;
                        setCalendriers((ids) => coche ? [...ids, calendrier.id] : ids.filter((id) => id !== calendrier.id));
                      }}
                    />
                    {calendrier.summary}
                  </label>
                ))}
            </fieldset>
          )}
          <Button type="button" variant="ghost" size="sm"
            disabled={operation || selection.length === 0 || (agendaDemande && (calendriers.length === 0 || erreurAgenda))}
            onClick={() => void gerer('creer')}>
            {selection.length === 1 && selection.includes('contacts:lire')
              ? 'Autoriser la lecture des contacts' : 'Autoriser les accès sélectionnés'}
          </Button>
        </>
      )}
      {etat?.actif === true && (
        <>
          <ul aria-label="Accès autorisés" className="text-sm text-text">
            {porteesDisponibles.filter(({ valeur }) => etat.portees.includes(valeur)).map(({ valeur, libelle }) => (
              <li key={valeur}>
                {libelle}
                {valeur === 'agenda:lire' && etat.calendriers &&
                  ` · ${etat.calendriers.length} calendrier${etat.calendriers.length === 1 ? '' : 's'}`}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="ghost" size="sm" disabled={operation} onClick={() => void gerer('renouveler')}>
              {etat.jetons_separes ? 'Renouveler les jetons' : 'Renouveler le jeton'}
            </Button>
            <Button type="button" variant="ghost" size="sm" disabled={operation} onClick={() => void gerer('revoquer')}>
              Révoquer l’accès
            </Button>
          </div>
        </>
      )}
      {jetons && (
        <div className="space-y-2">
          {jetons.lecture && (
            <p className="text-sm text-text-muted">
              Ces jetons sont affichés une seule fois. Remets le jeton d’écriture au guichet du Bot.
            </p>
          )}
          {(jetons.lecture ? [
            { id: 'jeton-bot-lecture', libelle: 'Jeton de lecture', valeur: jetons.lecture },
            { id: 'jeton-bot-ecriture', libelle: 'Jeton d’écriture', valeur: jetons.principal },
          ] : [
            { id: 'jeton-bot', libelle: 'Jeton affiché une seule fois', valeur: jetons.principal },
          ]).map(({ id, libelle, valeur }) => (
            <div key={id} className="space-y-1">
              <label htmlFor={id} className="block text-sm text-text">{libelle}</label>
              <input
                className="w-full rounded-md border border-border bg-surface px-2 py-1 text-sm text-text"
                id={id}
                value={valeur}
                autoComplete="off"
                spellCheck={false}
                readOnly
                onFocus={(event) => event.currentTarget.select()}
              />
            </div>
          ))}
          <Button type="button" variant="ghost" size="sm" onClick={() => setJetons(null)}>
            {jetons.lecture ? 'Masquer les jetons' : 'Masquer le jeton'}
          </Button>
        </div>
      )}
    </div>
  );
}
