/**
 * Calendrier CalDAV — la porte manquante (B-129).
 *
 * Le serveur expose `caldav-test` et `caldav-setup` depuis longtemps, et la
 * création d'un calendrier `provider_type=caldav` répond un 400 qui RENVOIE
 * l'utilisateur vers `caldav-setup`. Aucun fichier de l'interface ne
 * mentionnait ces routes : le message désignait une porte inexistante, et
 * brancher Nextcloud, iCloud ou Radicale était impossible depuis
 * l'application.
 *
 * Cette section ne fait que ça : les identifiants, un essai qui montre ce
 * qu'il a trouvé, un enregistrement qui importe les calendriers découverts.
 * Un échec se voit — il n'est jamais converti en liste vide.
 */
import { useRef, useState } from 'react';
import { CalendarCheck } from '../../lib/icones';

import { setupCaldavCalendars, testCaldavConnection } from '../../services/api/calendar';
import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';

interface CalendrierTrouve {
  id: string;
  name: string;
}

export function CalDAVSection({ apresImport }: { apresImport?: () => void }) {
  const [url, setUrl] = useState('');
  const [identifiant, setIdentifiant] = useState('');
  const [motDePasse, setMotDePasse] = useState('');
  const [enCours, setEnCours] = useState<'test' | 'enregistrement' | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [trouves, setTrouves] = useState<CalendrierTrouve[] | null>(null);
  const [importes, setImportes] = useState<number | null>(null);
  const revisionParametres = useRef(0);

  const identifiantsManquants = !url.trim() || !identifiant.trim() || !motDePasse;
  const demandeEnCours = enCours !== null;

  const credentials = () => ({
    url: url.trim(),
    username: identifiant.trim(),
    password: motDePasse,
  });

  function modifierParametre(modifier: (valeur: string) => void, valeur: string) {
    revisionParametres.current += 1;
    modifier(valeur);
    setTrouves(null);
    setErreur(null);
  }

  const tester = async () => {
    if (demandeEnCours) return;
    const revisionTestee = revisionParametres.current;
    setEnCours('test');
    setErreur(null);
    setTrouves(null);
    setImportes(null);
    try {
      const resultat = await testCaldavConnection(credentials());
      if (revisionTestee !== revisionParametres.current) return;
      if (!resultat.success) {
        setErreur(resultat.message || 'La connexion a échoué.');
        return;
      }
      setTrouves(resultat.calendars);
    } catch (e) {
      if (revisionTestee === revisionParametres.current) {
        setErreur(e instanceof Error ? e.message : 'La connexion a échoué.');
      }
    } finally {
      setEnCours(null);
    }
  };

  const enregistrer = async () => {
    if (demandeEnCours) return;
    setEnCours('enregistrement');
    setErreur(null);
    setTrouves(null);
    setImportes(null);
    try {
      const calendriers = await setupCaldavCalendars(credentials());
      setImportes(calendriers.length);
      if (calendriers.length > 0) apresImport?.();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "L'enregistrement a échoué.");
    } finally {
      setEnCours(null);
    }
  };

  return (
    <div className="pt-4 border-t border-border/30">
      <div className="flex items-center gap-3 mb-3">
        <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
          <CalendarCheck className="w-5 h-5 text-accent" />
        </div>
        <div className="flex-1">
          <h4 className="font-medium text-text">Calendrier CalDAV</h4>
          <p className="text-xs text-text-muted">
            Nextcloud, iCloud, Fastmail, cal.com, Radicale, Baikal, Synology…
          </p>
        </div>
      </div>

      <div className="space-y-2">
        <label className="block">
          <span className="text-xs text-text-muted">Adresse du serveur</span>
          <input
            type="url"
            value={url}
            onChange={(e) => modifierParametre(setUrl, e.target.value)}
            placeholder="https://cloud.exemple.fr/remote.php/dav"
            autoComplete="off"
            className="mt-1 w-full rounded-sm border border-border bg-surface px-2 py-1.5 text-sm text-text"
          />
        </label>

        <label className="block">
          <span className="text-xs text-text-muted">Identifiant</span>
          <input
            type="text"
            value={identifiant}
            onChange={(e) => modifierParametre(setIdentifiant, e.target.value)}
            autoComplete="off"
            className="mt-1 w-full rounded-sm border border-border bg-surface px-2 py-1.5 text-sm text-text"
          />
        </label>

        <label className="block">
          <span className="text-xs text-text-muted">
            Mot de passe (un mot de passe d’application, jamais celui du compte)
          </span>
          <input
            type="password"
            value={motDePasse}
            onChange={(e) => modifierParametre(setMotDePasse, e.target.value)}
            autoComplete="off"
            className="mt-1 w-full rounded-sm border border-border bg-surface px-2 py-1.5 text-sm text-text"
          />
        </label>
      </div>

      <div className="mt-3 flex items-center gap-2">
        <Button
          variant="ghost"
          onClick={() => void tester()}
          disabled={identifiantsManquants}
          aria-disabled={demandeEnCours}
          className="aria-disabled:opacity-50 aria-disabled:cursor-wait"
        >
          {enCours === 'test' ? <Spinner taille="bouton" /> : null}
          Tester la connexion
        </Button>
        <Button
          onClick={() => void enregistrer()}
          disabled={identifiantsManquants}
          aria-disabled={demandeEnCours}
          className="aria-disabled:opacity-50 aria-disabled:cursor-wait"
        >
          {enCours === 'enregistrement' ? <Spinner taille="bouton" /> : null}
          Enregistrer
        </Button>
      </div>

      {erreur && (
        <p role="alert" className="mt-2 text-xs text-error">
          {erreur}
        </p>
      )}

      <div role="status" aria-atomic="true" className="text-xs text-text-muted">
        {enCours === 'test' && <p className="mt-2">Vérification de la connexion…</p>}
        {trouves && (
          trouves.length === 0 ? (
            <p className="mt-2">Connexion établie, mais ce serveur n’expose aucun calendrier.</p>
          ) : (
            <p className="mt-2 mb-1">
              Connexion établie. {trouves.length} calendrier
              {trouves.length > 1 ? 's' : ''} trouvé{trouves.length > 1 ? 's' : ''}.
            </p>
          )
        )}
      </div>
      {trouves && trouves.length > 0 && (
        <ul className="list-disc pl-4 text-xs text-text">
          {trouves.map((calendrier) => <li key={calendrier.id}>{calendrier.name}</li>)}
        </ul>
      )}

      <div role="status" aria-atomic="true" className="text-xs">
        {enCours === 'enregistrement' && <p className="mt-2 text-text-muted">Import des calendriers…</p>}
        {importes === 0 && (
          <p className="mt-2 text-warning">
            Connexion établie, mais aucun calendrier n’a été importé : ce serveur n’en expose aucun.
          </p>
        )}
        {importes !== null && importes > 0 && (
          <p className="mt-2 text-success">
            {importes} calendrier{importes > 1 ? 's' : ''} importé{importes > 1 ? 's' : ''}.
          </p>
        )}
      </div>
    </div>
  );
}
