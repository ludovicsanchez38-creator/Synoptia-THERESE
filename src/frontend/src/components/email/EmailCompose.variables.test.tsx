import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from './EmailCompose';

const { listContacts, sendEmail, createDraft } = vi.hoisted(() => ({
  listContacts: vi.fn(), sendEmail: vi.fn(), createDraft: vi.fn(),
}));

vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  listContacts, sendEmail, createDraft,
}));

const fiche = {
  id: 'fiche', first_name: 'Éva', last_name: 'Le Goff', company: 'Atelier & Associés', email: 'eva@example.test',
};

function ouvrirComposeur() {
  render(<PrototypeExternalActionConfirmationProvider><EmailCompose /></PrototypeExternalActionConfirmationProvider>);
  fireEvent.click(screen.getByRole('button', { name: 'Variables de contact' }));
}

async function choisirFiche() {
  await screen.findByRole('option', { name: /Éva Le Goff/ });
  fireEvent.change(screen.getByRole('combobox', { name: 'Fiche de contact' }), { target: { value: fiche.id } });
}

beforeEach(() => {
  vi.resetAllMocks();
  listContacts.mockResolvedValue([fiche]);
  sendEmail.mockResolvedValue({ id: 'envoyé' });
  createDraft.mockResolvedValue({ id: 'brouillon' });
  useEmailStore.getState().clearDraft();
  useEmailStore.setState({
    currentAccountId: 'compte', isComposing: true, draftRecipients: ['{{email}}', 'equipe@example.test'],
    draftSubject: 'Suivi {{ entreprise }}', draftBody: 'Bonjour {{prenom}} {{nom}}',
  });
});

describe('Les variables de contact du composeur', () => {
  it('présente les trois champs résolus et attend la confirmation pour transmettre les mêmes valeurs', async () => {
    ouvrirComposeur();
    await choisirFiche();
    const aperçuDirect = screen.getByRole('region', { name: 'Aperçu des variables de contact' });
    expect(aperçuDirect).toHaveTextContent('Bonjour Éva Le Goff');
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    const aperçu = screen.getByTestId('external-action-confirmation');
    expect(aperçu).toHaveTextContent('eva@example.test, equipe@example.test');
    expect(aperçu).toHaveTextContent('Suivi Atelier & Associés');
    expect(aperçu).toHaveTextContent('Bonjour Éva Le Goff');
    expect(sendEmail).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et envoyer' }));
    await waitFor(() => expect(sendEmail).toHaveBeenCalledWith('compte', expect.objectContaining({
      to: ['eva@example.test', 'equipe@example.test'], subject: 'Suivi Atelier & Associés', body: 'Bonjour Éva Le Goff',
    }), expect.any(AbortSignal)));
  });

  it('nomme le champ absent de la fiche et permet de reprendre en corrigeant le message', async () => {
    listContacts.mockResolvedValue([{ ...fiche, company: null }]);
    ouvrirComposeur();
    await choisirFiche();
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    expect(screen.getByRole('alert')).toHaveTextContent('entreprise');
    expect(screen.queryByTestId('external-action-confirmation')).not.toBeInTheDocument();
    expect(sendEmail).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Objet'), { target: { value: 'Suivi {{nom}}' } });
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('Suivi Le Goff');
  });

  it('sauvegarde une copie lisible des trois champs dans le brouillon du compte', async () => {
    ouvrirComposeur();
    await choisirFiche();
    fireEvent.click(screen.getByRole('button', { name: 'Sauvegarder brouillon' }));
    await waitFor(() => expect(createDraft).toHaveBeenCalledWith('compte', expect.objectContaining({
      to: ['eva@example.test', 'equipe@example.test'], subject: 'Suivi Atelier & Associés', body: 'Bonjour Éva Le Goff',
    })));
  });

  it('offre le même aperçu dans le composeur classique', async () => {
    render(<EmailCompose />);
    fireEvent.click(screen.getByRole('button', { name: 'Variables de contact' }));
    await choisirFiche();
    const aperçu = screen.getByRole('region', { name: 'Aperçu des variables de contact' });
    expect(aperçu).toHaveTextContent('eva@example.test, equipe@example.test');
    expect(aperçu).toHaveTextContent('Suivi Atelier & Associés');
    expect(aperçu).toHaveTextContent('Bonjour Éva Le Goff');
    expect(sendEmail).not.toHaveBeenCalled();
  });

  it('retrouve une fiche après la première page du carnet', async () => {
    listContacts.mockResolvedValueOnce(Array.from({ length: 50 }, (_, index) => ({
      ...fiche, id: `fiche-${index}`, first_name: `Contact ${index}`,
    }))).mockResolvedValueOnce([fiche]);
    ouvrirComposeur();
    fireEvent.click(await screen.findByRole('button', { name: 'Afficher d’autres contacts' }));
    await choisirFiche();
    expect(listContacts.mock.calls).toEqual([[0, 50], [50, 50]]);
    expect(screen.getByRole('region', { name: 'Aperçu des variables de contact' })).toHaveTextContent('Bonjour Éva Le Goff');
  });

});
