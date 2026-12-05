/**
 * Q1 de la carte des personas (Ludo, 05/12 à 19h10) : un seul endroit pour
 * écrire. L'onglet Rédaction du volet Mail porte le formulaire de la 0.89
 * (`EmailCompose`) : compte d'envoi, modèles de réponse, À, Cc et Cci,
 * variables de contact, objet, corps, pièces jointes, Sauvegarder brouillon,
 * et Envoyer, toujours derrière la carte de confirmation. « Nouveau message »,
 * Répondre, Transférer, une relance ou le verbe Écrire y mènent tous.
 *
 * Nathalie (persona du 05/12) trouvait deux formulaires : celui de la Boîte,
 * qui envoyait, et celui de l'onglet, qui ne faisait qu'un brouillon.
 */
import { useContext, useEffect } from 'react';

import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { ExternalActionConfirmationContext } from '../app/useExternalActionConfirmation';
import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import * as api from '../../services/api';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from '../email/EmailCompose';
import { Button } from '../ui/Button';
import { EtatVide } from '../ui/EtatVide';

export function RedactionDuMail({ aucuneBoite, onBoite }: { aucuneBoite: boolean; onBoite?: () => void }) {
  const comptes = useEmailStore((etat) => etat.accounts);
  const enComposition = useEmailStore((etat) => etat.isComposing);
  const confirmation = useContext(ExternalActionConfirmationContext);

  // Ouvrir la Rédaction reprend la composition en cours, sinon en commence une.
  useEffect(() => {
    const store = useEmailStore.getState();
    if (!store.isComposing) store.startComposing([], '', '');
    // Déclarée tout de suite : le compte lu entre-temps ne la jette pas.
    useEmailStore.setState({ compositionDansLaRedaction: true });
  }, []);

  // La Boîte n'a peut-être jamais été ouverte : le compte d'envoi se lit ici.
  useEffect(() => {
    if (useEmailStore.getState().accounts.length) return;
    let vivant = true;
    api.getEmailAuthStatus().then((etat) => {
      if (!vivant || !etat?.accounts?.length) return;
      const store = useEmailStore.getState();
      store.setAccounts(etat.accounts);
      if (!store.currentAccountId) store.setCurrentAccount(etat.accounts[0].id);
    }).catch(() => undefined);
    return () => { vivant = false; };
  }, []);

  if (aucuneBoite && comptes.length === 0) {
    return (
      <EtatVide
        className="flex-1 self-center"
        titre="Aucune boîte n’est branchée"
        action={(
          <Button variant="primary" size="sm" onClick={() => { demanderLaConnexionEmail('choix'); onBoite?.(); }}>
            Brancher mes mails
          </Button>
        )}
      >
        Pour écrire et envoyer, branche d’abord Gmail, Outlook ou une boîte IMAP.
      </EtatVide>
    );
  }
  if (!enComposition) return null;
  const formulaire = <EmailCompose dansLaRedaction />;
  return (
    <div data-redaction-du-mail="" className="flex h-full min-h-0 flex-col overflow-y-auto">
      {confirmation ? formulaire : <PrototypeExternalActionConfirmationProvider>{formulaire}</PrototypeExternalActionConfirmationProvider>}
    </div>
  );
}
