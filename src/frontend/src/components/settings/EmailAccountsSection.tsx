import { useEffect, useState } from 'react';

import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { libelleCompteEmail } from '../../lib/libelleCompteEmail';
import { ApiError } from '../../services/api/core';
import { getEmailAuthStatus, listEmailLabels, type EmailAccount } from '../../services/api/email';
import { usePanelStore } from '../../stores/panelStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { Button } from '../ui/Button';
import { FicheConnecteur } from './FicheConnecteur';

function CompteConnecteur({ compte, fournisseur = false }: { compte: EmailAccount; fournisseur?: boolean }) {
  const [etat, setEtat] = useState('Accès à vérifier');
  const [verification, setVerification] = useState(false);

  async function verifier() {
    setEtat('Vérification…');
    setVerification(true);
    try {
      await listEmailLabels(compte.id);
      setEtat('Lecture du courrier vérifiée');
    } catch (erreur) {
      switch (erreur instanceof ApiError ? erreur.status : null) {
        case 401:
        case 404:
          setEtat('À reconnecter');
          break;
        case 403:
          setEtat('Accès au courrier refusé');
          break;
        default:
          setEtat('Accès au courrier non vérifié');
      }
    } finally {
      setVerification(false);
    }
  }

  return (
    <li className="space-y-1">
      <p className="break-all text-sm text-text">
        {compte.email}
        {fournisseur && <span className="ml-2 text-xs text-text-muted">{libelleCompteEmail(compte.provider)}</span>}
      </p>
      <p role="status" className="text-xs text-text-muted">{etat}</p>
      <Button variant="ghost" size="sm" onClick={verifier} disabled={verification}>Vérifier l’accès</Button>
    </li>
  );
}

export function EmailAccountsSection() {
  const [comptes, setComptes] = useState<EmailAccount[] | null>(null);
  const [illisible, setIllisible] = useState(false);

  useEffect(() => {
    let vivant = true;
    getEmailAuthStatus()
      .then((statut) => {
        if (vivant) setComptes(statut.accounts ?? []);
      })
      .catch(() => {
        if (vivant) {
          setComptes([]);
          setIllisible(true);
        }
      });
    return () => {
      vivant = false;
    };
  }, []);

  function ouvrirConfiguration(outlook = false) {
    if (outlook) demanderLaConnexionEmail('microsoft');
    usePanelStore.getState().closeSettings();
    useNavigationStore.getState().setView('email');
  }

  const outlook = comptes?.filter((compte) => compte.provider === 'microsoft');
  const autres = comptes?.filter((compte) => compte.provider !== 'microsoft');

  function afficherComptes(liste: EmailAccount[] | undefined, fournisseur = false) {
    if (!liste) return <p role="status" className="text-sm text-text-muted">Lecture des comptes…</p>;
    if (liste.length === 0) {
      return <p className="text-sm text-text-muted">
        {illisible ? 'Impossible de lire les comptes pour le moment.' : 'Aucun compte configuré.'}
      </p>;
    }
    return <ul className="space-y-2">
      {liste.map((compte) => <CompteConnecteur key={compte.id} compte={compte} fournisseur={fournisseur} />)}
    </ul>;
  }

  return (
    <>
      <FicheConnecteur nom="Outlook">
        <p className="text-sm text-text-muted">Courrier et agenda Microsoft 365 ou Outlook.com.</p>
        {afficherComptes(outlook)}
        <Button variant="secondary" size="sm" onClick={() => ouvrirConfiguration(true)}>Configurer Outlook</Button>
      </FicheConnecteur>
      <FicheConnecteur nom={outlook?.length ? 'Autres comptes email' : 'Comptes email'}>
        <p className="text-sm text-text-muted">Gmail et les autres fournisseurs de courrier.</p>
        {afficherComptes(autres, true)}
        <button
          type="button"
          data-testid="email-accounts-open"
          onClick={() => ouvrirConfiguration()}
          className="text-sm font-semibold text-text underline underline-offset-2"
        >
          Ouvrir la configuration email
        </button>
      </FicheConnecteur>
    </>
  );
}
