import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from './EmailCompose';

const { sendEmailMock } = vi.hoisted(() => ({ sendEmailMock: vi.fn() }));

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...actual,
    sendEmail: sendEmailMock,
    createDraft: vi.fn(),
  };
});

function seedDraft() {
  useEmailStore.getState().clearDraft();
  useEmailStore.setState({
    accounts: [
      { id: 'account-1', email: 'moi@cabinet.fr', provider: 'gmail', scopes: [], created_at: '', last_sync: null },
    ],
    currentAccountId: 'account-1',
    isComposing: true,
    draftRecipients: ['client@example.fr'],
    draftCc: [],
    draftBcc: [],
    draftSubject: 'Point de suivi',
    draftBody: 'Bonjour, voici le point demandé.',
    draftIsHtml: false,
  });
}

describe('EmailCompose - confirmation 0.40', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sendEmailMock.mockResolvedValue({ success: true });
    seedDraft();
  });

  it('affiche l’aperçu et attend la confirmation dans la coque prototype', async () => {
    render(
      <PrototypeExternalActionConfirmationProvider>
        <EmailCompose />
      </PrototypeExternalActionConfirmationProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));

    const preview = screen.getByTestId('external-action-confirmation');
    expect(preview).toHaveTextContent('client@example.fr');
    expect(preview).toHaveTextContent('Point de suivi');
    expect(preview).toHaveTextContent('Bonjour, voici le point demandé.');
    // Finding 4 (30/08) : la confirmation affichait l'UUID du compte.
    expect(preview).toHaveTextContent('moi@cabinet.fr');
    expect(preview).not.toHaveTextContent('account-1');
    expect(sendEmailMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et envoyer' }));

    await waitFor(() => {
      expect(sendEmailMock).toHaveBeenCalledWith('account-1', {
        to: ['client@example.fr'],
        cc: undefined,
        bcc: undefined,
        subject: 'Point de suivi',
        body: 'Bonjour, voici le point demandé.',
        html: false,
      }, expect.any(AbortSignal));
    });
  });

  it('Le composeur propose l’envoi, le brouillon et les pièces jointes', () => {
    render(<EmailCompose />);

    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Sauvegarder brouillon' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Joindre des fichiers' })).toBeEnabled();
  });

  it('fait lire le refus d’envoi depuis le bouton de reprise et efface sa description au nouvel essai', async () => {
    const refus = 'L’envoi du message a échoué';
    sendEmailMock.mockRejectedValueOnce(new Error(refus));
    render(
      <PrototypeExternalActionConfirmationProvider>
        <EmailCompose />
      </PrototypeExternalActionConfirmationProvider>,
    );

    const envoyer = screen.getByRole('button', { name: 'Envoyer' });
    expect(envoyer).not.toHaveAccessibleDescription();
    fireEvent.click(envoyer);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et envoyer' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(refus);
    expect(envoyer).toHaveAccessibleDescription(refus);
    fireEvent.click(envoyer);
    expect(envoyer).not.toHaveAccessibleDescription();
  });

  it('place le clavier sur la confirmation d’abandon et rend le focus en revenant au brouillon', () => {
    render(<EmailCompose />);
    const fermer = screen.getByRole('button', { name: 'Fermer la composition' });
    fermer.focus();
    fireEvent.click(fermer);

    const dialogue = screen.getByRole('dialog', { name: 'Abandonner ce brouillon ?' });
    expect(screen.getByRole('button', { name: 'Non, continuer' })).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Escape' });

    expect(dialogue).not.toBeInTheDocument();
    expect(fermer).toHaveFocus();
    expect(screen.getByRole('textbox', { name: 'Corps du message' })).toHaveValue('Bonjour, voici le point demandé.');
  });

  const compositions: Array<[string, Partial<ReturnType<typeof useEmailStore.getState>>]> = [
    ['message vide', { draftRecipients: [], draftSubject: '', draftBody: '' }],
    ['deux destinataires', { draftRecipients: ['contact@example.fr', 'equipe@example.fr'] }],
    ['adresse en copie', { draftCc: ['copie@example.fr'] }],
    ['adresse en copie cachée', { draftBcc: ['archive@example.fr'] }],
    ['copie et copie cachée', { draftCc: ['copie@example.fr'], draftBcc: ['archive@example.fr'] }],
    ['adresse de réponse', { draftReplyTo: ['reponse@example.fr'] }],
    ['texte mis en forme', { draftIsHtml: true, draftBody: '<p>À bientôt</p>' }],
    ['brouillon repris', { editingDraftId: 'brouillon-test' }],
    ['texte rédigé avec l’assistant', { draftGenerationId: 'generation-fictive' }],
    ['objet accentué', { draftSubject: 'Préparation du devis de février' }],
  ];

  it.each(compositions)('garde les pièces jointes accessibles pour %s', (_nom, brouillon) => {
    useEmailStore.setState({
      draftReplyTo: [],
      draftGenerationId: undefined,
      editingDraftId: null,
      ...brouillon,
    });
    render(<EmailCompose />);

    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Sauvegarder brouillon' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Joindre des fichiers' })).toBeEnabled();
  });

  it('conserve l’envoi direct en mode classique', async () => {
    render(<EmailCompose />);

    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));

    await waitFor(() => expect(sendEmailMock).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('external-action-confirmation')).not.toBeInTheDocument();
  });

  it('demande aussi une confirmation pour un brouillon repris et refuse si son compte disparaît', async () => {
    useEmailStore.setState({ editingDraftId: 'brouillon-test' });
    render(<EmailCompose />);

    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    expect(await screen.findByRole('dialog')).toHaveTextContent('moi@cabinet.fr');
    expect(sendEmailMock).not.toHaveBeenCalled();

    act(() => useEmailStore.getState().removeAccount('account-1'));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et envoyer' }));
    expect(await screen.findByText('Le compte de ce brouillon n’est plus connecté. Reconnecte-le avant de l’envoyer.')).toBeVisible();
    expect(sendEmailMock).not.toHaveBeenCalled();
    expect(screen.getByRole('textbox', { name: 'Corps du message' })).toHaveValue('Bonjour, voici le point demandé.');
  });
});
