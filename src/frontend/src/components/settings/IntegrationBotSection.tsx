import { useEffect, useState } from 'react';
import { Button } from '../ui/Button';
import { request } from '../../services/api/core';

const chemin = '/api/config/integration-bot';

export function IntegrationBotSection() {
  const [ouvert, setOuvert] = useState(false);

  return (
    <section aria-labelledby="integration-bot" className="space-y-3 rounded-md border border-border/50 p-4">
      <h4 id="integration-bot" className="text-sm font-semibold text-text">THÉRÈSE Bot</h4>
      <p className="text-sm text-text-muted">
        Un jeton donne au Bot accès en lecture aux fiches de ton carnet général sur cet ordinateur.
      </p>
      <Button type="button" variant="ghost" size="sm" aria-expanded={ouvert} onClick={() => setOuvert(!ouvert)}>
        Gérer l’accès du Bot
      </Button>
      {ouvert && <AccesBot />}
    </section>
  );
}

function AccesBot() {
  const [actif, setActif] = useState<boolean | null>(null);
  const [operation, setOperation] = useState(false);
  const [jeton, setJeton] = useState<string | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    let ouvert = true;
    request<{ actif: boolean }>(chemin)
      .then((etat) => { if (ouvert) setActif(etat.actif); })
      .catch(() => { if (ouvert) setErreur('Le statut du pont Bot est indisponible.'); });
    return () => { ouvert = false; };
  }, []);

  async function gerer(geste: 'creer' | 'renouveler' | 'revoquer') {
    setOperation(true);
    setErreur(null);
    setJeton(null);
    try {
      if (geste === 'revoquer') {
        await request<void>(chemin, { method: 'DELETE' });
        setActif(false);
      } else {
        const resultat = await request<{ jeton: string }>(
          geste === 'creer' ? chemin : chemin + '/renouveler',
          geste === 'creer'
            ? { method: 'POST', body: JSON.stringify({ portees: ['contacts:lire'] }) }
            : { method: 'POST' },
        );
        setJeton(resultat.jeton);
        setActif(true);
      }
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'Le réglage du pont Bot a échoué.');
      try {
        setActif((await request<{ actif: boolean }>(chemin)).actif);
      } catch {
        setActif(null);
      }
    } finally {
      setOperation(false);
    }
  }

  return (
    <div className="space-y-3">
      {actif !== null && <p role="status" className="text-sm text-text">{actif ? 'Accès actif' : 'Accès désactivé'}</p>}
      {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
      {actif === false && (
        <Button type="button" variant="ghost" size="sm" disabled={operation} onClick={() => void gerer('creer')}>
          Autoriser la lecture des contacts
        </Button>
      )}
      {actif === true && (
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="ghost" size="sm" disabled={operation} onClick={() => void gerer('renouveler')}>
            Renouveler le jeton
          </Button>
          <Button type="button" variant="ghost" size="sm" disabled={operation} onClick={() => void gerer('revoquer')}>
            Révoquer l’accès
          </Button>
        </div>
      )}
      {jeton && (
        <div className="space-y-2">
          <label htmlFor="jeton-bot" className="block text-sm text-text">Jeton affiché une seule fois</label>
          <input
            className="w-full rounded-md border border-border bg-surface px-2 py-1 text-sm text-text"
            id="jeton-bot"
            value={jeton}
            autoComplete="off"
            spellCheck={false}
            readOnly
            onFocus={(event) => event.currentTarget.select()}
          />
          <Button type="button" variant="ghost" size="sm" onClick={() => setJeton(null)}>Masquer le jeton</Button>
        </div>
      )}
    </div>
  );
}
