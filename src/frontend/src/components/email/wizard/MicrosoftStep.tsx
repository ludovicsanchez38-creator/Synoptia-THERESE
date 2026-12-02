import { useEffect, useState, type FormEvent } from 'react';
import { open } from '@tauri-apps/plugin-shell';
import {
  connecterMicrosoft,
  disconnectEmailAccount,
  listerComptesMicrosoft,
  reconnecterMicrosoft,
  verifierCompteMicrosoft,
  voirStatutMicrosoft,
  type CompteMicrosoft,
  type OAuthFlowData,
} from '../../../services/api/email';
import { ApiError } from '../../../services/api/core';
import { Button } from '../../ui/Button';
import { FormField } from '../../ui/FormField';
import { Input } from '../../ui/Input';

const URI_MICROSOFT = 'http://127.0.0.1:17293/api/email/microsoft/callback';
const GUIDE_ENTRA = 'https://learn.microsoft.com/fr-fr/entra/identity-platform/reference-microsoft-graph-app-manifest#publicclient-attribute';
const ID_APPLICATION = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

function messageErreur(erreur: unknown): string {
  return erreur instanceof Error ? erreur.message : 'La connexion Microsoft a échoué. Réessaie dans un instant.';
}

export function MicrosoftStep({ onBack, onSuccess }: { onBack: () => void; onSuccess: () => void }) {
  const [clientId, setClientId] = useState('');
  const [comptes, setComptes] = useState<CompteMicrosoft[]>([]);
  const [flux, setFlux] = useState<OAuthFlowData | null>(null);
  const [occupe, setOccupe] = useState(false);
  const [adresse, setAdresse] = useState<string | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [compteARetirer, setCompteARetirer] = useState<string | null>(null);

  useEffect(() => {
    const controle = new AbortController();
    listerComptesMicrosoft(controle.signal)
      .then(setComptes)
      .catch((cause: unknown) => {
        if (!controle.signal.aborted) setErreur(messageErreur(cause));
      });
    return () => controle.abort();
  }, []);

  useEffect(() => {
    if (!flux) return;
    const controle = new AbortController();
    const echeance = Date.now() + 10 * 60_000;
    let minuterie: ReturnType<typeof setTimeout>;

    const lire = async () => {
      try {
        const resultat = await voirStatutMicrosoft(flux.state, controle.signal);
        if (controle.signal.aborted) return;
        if (resultat.status === 'connected') {
          setAdresse(resultat.email);
          setFlux(null);
          return;
        }
        if (resultat.status === 'failed') {
          setErreur(resultat.message);
          setFlux(null);
          return;
        }
      } catch (cause) {
        if (controle.signal.aborted) return;
        if (cause instanceof ApiError && cause.status === 404) {
          setErreur(cause.message);
          setFlux(null);
          return;
        }
      }
      if (Date.now() >= echeance) {
        setErreur('La connexion Microsoft a expiré. Tu peux la relancer.');
        setFlux(null);
        return;
      }
      minuterie = setTimeout(lire, 2_000);
    };
    minuterie = setTimeout(lire, 2_000);
    return () => {
      controle.abort();
      clearTimeout(minuterie);
    };
  }, [flux]);

  async function ouvrirNavigateur(url: string) {
    try {
      await open(url);
    } catch {
      window.open(url, '_blank', 'noopener,noreferrer');
    }
  }

  async function effectuer(action: () => Promise<void>) {
    setOccupe(true);
    setErreur(null);
    try {
      await action();
    } catch (cause) {
      setErreur(messageErreur(cause));
    } finally {
      setOccupe(false);
    }
  }

  function lancerConnexion(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const id = clientId.trim();
    if (!ID_APPLICATION.test(id)) {
      setErreur('Saisis l’ID d’application (client) copié dans Microsoft Entra.');
      return;
    }
    void commencer(() => connecterMicrosoft(id));
  }

  function commencer(lancer: () => Promise<OAuthFlowData>) {
    return effectuer(async () => {
      const enCours = await lancer();
      setFlux(enCours);
      await ouvrirNavigateur(enCours.auth_url);
    });
  }

  return (
    <section className="space-y-4">
      <div className="space-y-1">
        <h3 className="text-lg font-semibold text-text">Connexion Microsoft</h3>
        <p className="text-sm text-text-muted">Courrier et agenda Microsoft 365 ou Outlook.com</p>
      </div>

      {adresse ? (
        <p role="status" className="text-sm text-success">Compte connecté. <strong className="break-all">{adresse}</strong></p>
      ) : flux ? (
        <div className="space-y-2">
          <p role="status" className="text-sm text-text">Termine l’autorisation dans ton navigateur, puis reviens ici.</p>
          <Button variant="secondary" onClick={() => void ouvrirNavigateur(flux.auth_url)}>
            Rouvrir la page Microsoft
          </Button>
        </div>
      ) : (
        <>
          {comptes.length > 0 && (
            <ul className="space-y-2">
              {comptes.map((compte) => (
                <li key={compte.id} className="space-y-1 rounded-md border border-border p-2 text-sm text-text">
                  <p className="break-all font-medium">{compte.email}</p>
                  {compteARetirer === compte.id ? (
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" variant="danger" disabled={occupe} onClick={() => void effectuer(async () => {
                        await disconnectEmailAccount(compte.id);
                        setComptes((liste) => liste.filter((element) => element.id !== compte.id));
                        setCompteARetirer(null);
                      })}>
                        Confirmer la déconnexion
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setCompteARetirer(null)}>Annuler</Button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" variant="secondary" disabled={occupe} onClick={() => void effectuer(async () => {
                        const profil = await verifierCompteMicrosoft(compte.id);
                        setAdresse(profil.email);
                      })}>Vérifier</Button>
                      <Button size="sm" variant="secondary" disabled={occupe} onClick={() => void commencer(() => reconnecterMicrosoft(compte.id))}>
                        Reconnecter
                      </Button>
                      <Button size="sm" variant="ghost" disabled={occupe} onClick={() => setCompteARetirer(compte.id)}>
                        Déconnecter
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          <form className="space-y-3" onSubmit={lancerConnexion}>
            <FormField
              label="ID d’application (client)"
              htmlFor="microsoft-client-id"
              description="Microsoft Entra affiche cet identifiant dans Vue d’ensemble, sur la fiche de l’application inscrite pour THÉRÈSE. Pour un compte professionnel, demande-le à ton administrateur Microsoft 365. Pour Outlook.com, il faut une inscription qui accepte les comptes Microsoft personnels."
              required
            >
              <Input id="microsoft-client-id" data-dialog-autofocus value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" />
            </FormField>
            <p className="text-sm text-text-muted">
              Dans le manifeste Microsoft Graph de ton application Entra, ajoute cette URI de retour à publicClient.redirectUris.
              <code className="mt-1 block break-all text-text">{URI_MICROSOFT}</code>
            </p>
            <Button type="button" variant="ghost" size="sm" onClick={() => void ouvrirNavigateur(GUIDE_ENTRA)}>Ouvrir le guide Microsoft Entra</Button>
            <Button type="submit" disabled={occupe || !clientId.trim()}>Ouvrir la connexion Microsoft</Button>
          </form>
        </>
      )}

      {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" onClick={onBack}>Retour</Button>
        {adresse && <Button onClick={onSuccess}>Terminer</Button>}
      </div>
    </section>
  );
}
