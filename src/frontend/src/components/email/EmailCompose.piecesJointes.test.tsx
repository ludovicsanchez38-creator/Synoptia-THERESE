import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from './EmailCompose';

const { sendEmailMock, createDraftMock } = vi.hoisted(() => ({
  sendEmailMock: vi.fn(),
  createDraftMock: vi.fn(),
}));

vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  sendEmail: sendEmailMock,
  createDraft: createDraftMock,
}));

beforeEach(() => {
  vi.resetAllMocks();
  sendEmailMock.mockResolvedValue({ id: 'envoye' });
  createDraftMock.mockResolvedValue({ id: 'sauve' });
  useEmailStore.getState().clearDraft();
  useEmailStore.setState({
    currentAccountId: 'compte-fictif',
    isComposing: true,
    draftRecipients: ['client@example.test'],
    draftSubject: 'Devis',
    draftBody: 'Bonjour',
  });
});

function joindre(...files: File[]) {
  fireEvent.change(screen.getByLabelText('Joindre des fichiers'), { target: { files } });
}

describe('Les pièces jointes du composeur', () => {
  it('affiche le poids, permet de retirer un fichier et soumet exactement le fichier confirmé', async () => {
    render(<PrototypeExternalActionConfirmationProvider><EmailCompose /></PrototypeExternalActionConfirmationProvider>);
    joindre(new File(['abc'], 'devis été.txt', { type: 'text/plain' }), new File(['12345'], 'annexe.txt'));
    expect(screen.getByRole('status', { name: 'Poids total des pièces jointes' })).toHaveTextContent('8 o');
    fireEvent.click(screen.getByRole('button', { name: 'Retirer annexe.txt' }));
    expect(screen.getByRole('status', { name: 'Poids total des pièces jointes' })).toHaveTextContent('3 o');
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    const aperçu = screen.getByTestId('external-action-confirmation');
    expect(aperçu).toHaveTextContent('devis été.txt');
    expect(aperçu).toHaveTextContent('3 o');
    expect(sendEmailMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et envoyer' }));
    await waitFor(() => expect(sendEmailMock).toHaveBeenCalledWith('compte-fictif', expect.objectContaining({
      attachments: [{ filename: 'devis été.txt', content_type: 'text/plain', content_base64: 'YWJj' }],
    }), expect.any(AbortSignal)));
  });

  it('bloque un total excessif et laisse retirer un fichier pour reprendre', () => {
    render(<EmailCompose />);
    const grande = new File(['fictif'], 'grande.pdf');
    Object.defineProperty(grande, 'size', { value: 25_000_000 });
    joindre(grande, new File(['a'], 'annexe.txt'));
    expect(screen.getByRole('alert')).toHaveTextContent('25 Mo');
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Sauvegarder brouillon' })).toBeDisabled();
    expect(sendEmailMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Retirer grande.pdf' }));
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeEnabled();
    expect(screen.getByLabelText('Corps du message')).toHaveValue('Bonjour');
  });

  it('conserve les pièces dans la demande de sauvegarde du brouillon', async () => {
    render(<EmailCompose />);
    joindre(new File(['abc'], 'devis.txt'));
    fireEvent.click(screen.getByRole('button', { name: 'Sauvegarder brouillon' }));
    await waitFor(() => expect(createDraftMock).toHaveBeenCalledWith('compte-fictif', expect.objectContaining({
      attachments: [{ filename: 'devis.txt', content_type: 'application/octet-stream', content_base64: 'YWJj' }],
    })));
  });
});
