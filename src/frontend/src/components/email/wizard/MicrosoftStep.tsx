import { useEffect, useRef, useState, type FormEvent } from 'react';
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
import { CopierDiagnosticMicrosoft } from '../CopierDiagnosticMicrosoft';

const URI_MICROSOFT = 'http://127.0.0.1:17293/api/email/microsoft/callback';
const GUIDE_ENTRA = 'https://learn.microsoft.com/fr-fr/entra/identity-platform/reference-microsoft-graph-app-manifest#publicclient-attribute';
const FORMAT_IDENTIFIANT = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

function messageErreur(erreur: unknown): string {
  return erreur instanceof Error ? erreur.message : 'La connexion Microsoft a échoué. Réessaie dans un instant.';
}

export function MicrosoftStep({ onBack, onSuccess }: { onBack: () => void; onSuccess: () => void }) {
  const [clientId, setClientId] = useState('');
  const [tenantId, setTenantId] = useState('');
  const [comptes, setComptes] = useState<CompteMicrosoft[]>([]);
  const [flux, setFlux] = useState<OAuthFlowData | null>(null);
  const [occupe, setOccupe] = useState(false);
  const [adresse, setAdresse] = useState<string | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [compteARetirer, setCompteARetirer] = useState<string | null>(null);
  const identifiantRef = useRef<HTMLInputElement>(null);
  const erreurRef = useRef<HTMLParagraphElement>(null);
  const attendreRef = useRef<HTMLParagraphElement>(null);
  const terminerRef = useRef<HTMLButtonElement>(null);
  const sansOrganisationCiblee = flux?.auth_url.includes('/common/oauth2/');

  useEffect(() => {
    if (erreur) erreurRef.current?.focus();
    else if (adresse) terminerRef.current?.focus();
    else if (flux) attendreRef.current?.focus();
    else {
      // À l’ouverture directe, le dialogue doit mémoriser le bouton
      // Reconnecter avant que cette étape déplace le focus.
      const champ = identifiantRef.current;
      queueMicrotask(() => {
        if (champ?.isConnected && document.activeElement !== champ) champ.focus();
      });
    }
  }, [adresse, erreur, flux]);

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
    const organisation = tenantId.trim();
    if (!FORMAT_IDENTIFIANT.test(id)) {
      setErreur('Saisis l’ID d’application (client) copié dans Microsoft Entra.');
      return;
    }
    if (organisation && !FORMAT_IDENTIFIANT.test(organisation)) {
      setErreur('Vérifie l’identifiant d’organisation. Copie l’ID de l’annuaire (locataire) depuis Microsoft Entra.');
      return;
    }
    void commencer(() => connecterMicrosoft(id, organisation || undefined));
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
          <p ref={attendreRef} role="status" tabIndex={-1} className="text-sm text-text">
            Termine l’autorisation dans ton navigateur, puis reviens ici.
          </p>
          {sansOrganisationCiblee && (
            <p className="text-sm text-text-muted">
              Si Microsoft affiche AADSTS50194 dans le navigateur, utilise « Modifier les identifiants » pour ajouter l’identifiant d’organisation.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => void ouvrirNavigateur(flux.auth_url)}>
              Rouvrir la page Microsoft
            </Button>
            {sansOrganisationCiblee && (
              <Button variant="ghost" onClick={() => setFlux(null)}>Modifier les identifiants</Button>
            )}
          </div>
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
              description="Sur la fiche de l’application THÉRÈSE dans Microsoft Entra, ouvre Vue d’ensemble et copie l’ID d’application (client). La personne qui gère Microsoft 365 peut te le donner."
              required
            >
              <Input ref={identifiantRef} id="microsoft-client-id" data-dialog-autofocus value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" />
            </FormField>
            <FormField
              label="Identifiant d’organisation (facultatif)"
              htmlFor="microsoft-tenant-id"
              description="Remplis ce champ si l’application est réservée à ton entreprise. Sur la même fiche, copie l’ID de l’annuaire (locataire). Pour Outlook.com, laisse le champ vide."
            >
              <Input id="microsoft-tenant-id" value={tenantId} onChange={(e) => setTenantId(e.target.value)} autoComplete="off" />
            </FormField>
            <details className="text-sm text-text-muted">
              <summary className="cursor-pointer">Préparer l’application dans Microsoft Entra</summary>
              <p className="mt-2">
                Dans le manifeste Microsoft Graph de l’application Entra, ajoute cette URI de retour à publicClient.redirectUris.
                Pour Outlook.com, l’application doit accepter les comptes Microsoft personnels.
                <code className="mt-1 block break-all text-text">{URI_MICROSOFT}</code>
              </p>
              <Button type="button" variant="ghost" size="sm" onClick={() => void ouvrirNavigateur(GUIDE_ENTRA)}>Ouvrir le guide Microsoft Entra</Button>
            </details>
            <Button type="submit" disabled={occupe || !clientId.trim()}>Ouvrir la connexion Microsoft</Button>
          </form>
        </>
      )}

      {erreur && (
        <div className="space-y-2">
          <p ref={erreurRef} role="alert" tabIndex={-1} className="text-sm text-error">{erreur}</p>
          <CopierDiagnosticMicrosoft key={erreur} message={erreur} />
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" onClick={onBack}>Retour</Button>
        {adresse && <Button ref={terminerRef} onClick={onSuccess}>Terminer</Button>}
      </div>
    </section>
  );
}
