import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from './EmailCompose';

// 0.91, point 17 septies (Ludo, 06/12) : depuis « Nouveau message », on dit en
// une phrase ce qu'on veut écrire et Thérèse remplit l'objet et le corps.
// Rien ne part sans le geste de l'utilisateur.

const { generateNewEmail, sendEmail, createDraft } = vi.hoisted(() => ({
  generateNewEmail: vi.fn(), sendEmail: vi.fn(), createDraft: vi.fn(),
}));

vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  generateNewEmail, sendEmail, createDraft,
  getVoiceLocalStatus: vi.fn().mockResolvedValue({ ready: false }),
}));

beforeEach(() => {
  vi.resetAllMocks();
  generateNewEmail.mockResolvedValue({
    subject: 'Visite de jeudi', body: 'Bonjour Hélène,\n\nJe vous propose une visite jeudi.',
    ai_generation_id: 'gen-1', tone: 'formal', length: 'medium',
  });
  useEmailStore.getState().clearDraft();
  useEmailStore.setState({
    currentAccountId: 'compte', isComposing: true, draftRecipients: ['helene@example.test'],
  });
});

function ouvrir() {
  render(<PrototypeExternalActionConfirmationProvider><EmailCompose /></PrototypeExternalActionConfirmationProvider>);
}

describe('Nouveau message rédigé avec Thérèse', () => {
  it('une phrase remplit l’objet et le corps, sans rien envoyer', async () => {
    ouvrir();
    fireEvent.click(screen.getByRole('button', { name: 'Rédiger avec Thérèse' }));
    const fenetre = screen.getByRole('dialog', { name: 'Rédaction du mail' });
    fireEvent.change(within(fenetre).getByLabelText('Ce que je veux écrire'), {
      target: { value: 'Propose une visite jeudi à Hélène.' },
    });
    fireEvent.click(within(fenetre).getByRole('button', { name: 'Générer' }));
    await waitFor(() => expect(generateNewEmail).toHaveBeenCalledWith('compte', expect.objectContaining({
      intent: 'Propose une visite jeudi à Hélène.', to: ['helene@example.test'], tone: 'formal', length: 'medium',
    })));
    const corps = await within(fenetre).findByLabelText('Brouillon du mail');
    expect(corps).toHaveValue('Bonjour Hélène,\n\nJe vous propose une visite jeudi.');
    fireEvent.click(within(fenetre).getByRole('button', { name: 'Utiliser' }));

    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Rédaction du mail' })).toBeNull());
    expect(screen.getByLabelText('Objet')).toHaveValue('Visite de jeudi');
    expect(screen.getByLabelText('Corps du message')).toHaveValue('Bonjour Hélène,\n\nJe vous propose une visite jeudi.');
    expect(useEmailStore.getState().draftGenerationId).toBe('gen-1');
    expect(sendEmail).not.toHaveBeenCalled();
    expect(createDraft).not.toHaveBeenCalled();
  });

  it('garde l’objet déjà saisi et le transmet au moteur', async () => {
    useEmailStore.setState({ draftSubject: 'Devis 2026-12' });
    generateNewEmail.mockResolvedValue({ subject: 'Devis 2026-12', body: 'Bonjour,', ai_generation_id: null });
    ouvrir();
    fireEvent.click(screen.getByRole('button', { name: 'Rédiger avec Thérèse' }));
    const fenetre = screen.getByRole('dialog', { name: 'Rédaction du mail' });
    fireEvent.change(within(fenetre).getByLabelText('Ce que je veux écrire'), { target: { value: 'Relance le devis.' } });
    fireEvent.click(within(fenetre).getByRole('button', { name: 'Générer' }));
    await waitFor(() => expect(generateNewEmail).toHaveBeenCalledWith('compte', expect.objectContaining({
      subject: 'Devis 2026-12',
    })));
    fireEvent.click(await within(fenetre).findByRole('button', { name: 'Utiliser' }));
    await waitFor(() => expect(screen.getByLabelText('Corps du message')).toHaveValue('Bonjour,'));
    expect(screen.getByLabelText('Objet')).toHaveValue('Devis 2026-12');
  });

  it('ne génère pas sans consigne', () => {
    ouvrir();
    fireEvent.click(screen.getByRole('button', { name: 'Rédiger avec Thérèse' }));
    const fenetre = screen.getByRole('dialog', { name: 'Rédaction du mail' });
    expect(within(fenetre).getByRole('button', { name: 'Générer' })).toBeDisabled();
  });
});
