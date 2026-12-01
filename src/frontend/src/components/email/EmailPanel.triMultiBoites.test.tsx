import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import type { EmailAccount, EmailMessage } from '../../services/api';
import { request } from '../../services/api/core';
import { useEmailStore } from '../../stores/emailStore';
import { EmailPanel } from './EmailPanel';

vi.mock('../../services/api', () => ({
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
  getEmailMessage: vi.fn(),
  updateEmailPriority: vi.fn(),
  sendEmail: vi.fn(),
}));
vi.mock('../../services/api/core', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/core')>()),
  request: vi.fn(),
}));
vi.mock('./EmailList', () => ({ EmailList: () => null }));
vi.mock('./EmailDetail', () => ({ EmailDetail: () => null }));
vi.mock('./EmailCompose', () => ({ EmailCompose: () => null }));

const atelier: EmailAccount = {
  id: 'atelier', email: 'atelier@example.test', provider: 'imap',
  scopes: [], created_at: '2026-11-29', last_sync: null,
};
const bureau = { ...atelier, id: 'bureau', email: 'bureau@example.test' };
const messageId = 'INBOX::42';

beforeEach(() => {
  vi.resetAllMocks();
  useEmailStore.setState(useEmailStore.getInitialState(), true);
  useEmailStore.setState({ accounts: [atelier, bureau], currentAccountId: atelier.id });
  vi.mocked(api.getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: [atelier, bureau] });
  vi.mocked(api.listEmailLabels).mockResolvedValue([]);
  vi.mocked(api.getEmailMessage).mockResolvedValue({
    id: messageId, subject: 'Échange bureau', from_email: 'client@example.test', from_name: 'Client',
    reply_to_emails: ['reponse@example.test'], date: '2026-11-30T08:00:00Z', body_plain: 'Corps bureau',
  } as EmailMessage);
  vi.mocked(api.updateEmailPriority).mockResolvedValue({ message_id: messageId, priority: 'high', score: 75, reason: 'Validée' });
  vi.mocked(request).mockResolvedValue({ boites: [atelier, bureau].map((compte) => ({
    account_id: compte.id, email: compte.email, suggestions: [{
      message_id: messageId, sujet: `Échange ${compte.id}`, priorite: 'high', raison: `Motif ${compte.id}`,
      compte_envoi: { account_id: compte.id, email: compte.email },
    }],
  })) });
});

async function ouvrirLesSuggestions() {
  render(<EmailPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: 'Suggestions de tri' }));
  return within(screen.getByRole('dialog', { name: 'Suggestions de tri' }));
}

async function afficherLaSuggestionBureau() {
  const dialogue = await ouvrirLesSuggestions();
  fireEvent.click(dialogue.getByRole('button', { name: 'Afficher les suggestions' }));
  return within(await dialogue.findByRole('region', { name: bureau.email }));
}

it('explique les suggestions et attend le geste explicite sur la boîte correspondante', async () => {
  const dialogue = await ouvrirLesSuggestions();
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(dialogue.getByRole('button', { name: 'Afficher les suggestions' }));
  expect(await dialogue.findByText('Motif bureau')).toBeVisible();
  const suggestionsBureau = within(dialogue.getByRole('region', { name: bureau.email }));
  expect(suggestionsBureau.getByText(`Compte d’envoi : ${bureau.email}`)).toBeVisible();
  expect(api.getEmailMessage).not.toHaveBeenCalled();
  expect(api.updateEmailPriority).not.toHaveBeenCalled();
  expect(api.sendEmail).not.toHaveBeenCalled();

  fireEvent.click(suggestionsBureau.getByRole('button', { name: 'Valider la priorité' }));
  expect(await suggestionsBureau.findByText('Priorité validée.')).toBeVisible();
  expect(api.getEmailMessage).toHaveBeenCalledExactlyOnceWith(bureau.id, messageId);
  expect(api.updateEmailPriority).toHaveBeenCalledExactlyOnceWith(messageId, bureau.id, 'high');
  fireEvent.click(suggestionsBureau.getByRole('button', { name: 'Ouvrir pour répondre' }));
  await waitFor(() => expect(useEmailStore.getState().isComposing).toBe(true));
  expect(useEmailStore.getState()).toMatchObject({
    currentAccountId: bureau.id, draftRecipients: ['reponse@example.test'], draftSubject: 'Re: Échange bureau',
    draftBody: expect.stringContaining('> Corps bureau'),
  });
  expect(api.getEmailMessage).toHaveBeenNthCalledWith(2, bureau.id, messageId);
  expect(api.sendEmail).not.toHaveBeenCalled();
});

it('garde le dialogue ouvert pendant une validation et ne confirme qu’une fois', async () => {
  let terminer!: (valeur: Awaited<ReturnType<typeof api.updateEmailPriority>>) => void;
  vi.mocked(api.updateEmailPriority).mockReturnValue(new Promise((resolve) => { terminer = resolve; }));
  const suggestions = await afficherLaSuggestionBureau();
  const confirmer = suggestions.getByRole('button', { name: 'Valider la priorité' });
  fireEvent.click(confirmer);
  fireEvent.click(confirmer);
  await waitFor(() => expect(api.updateEmailPriority).toHaveBeenCalledTimes(1));

  fireEvent.keyDown(document, { key: 'Escape' });
  const dialogue = screen.getByRole('dialog', { name: 'Suggestions de tri' });
  expect(within(dialogue).getByRole('button', { name: 'Fermer les suggestions' })).toBeDisabled();
  terminer({ message_id: messageId, priority: 'high', score: 75, reason: 'Validée' });
  expect(await suggestions.findByText('Priorité validée.')).toBeVisible();
  fireEvent.keyDown(document, { key: 'Escape' });
  expect(dialogue).not.toBeInTheDocument();
});

it('explique une validation incertaine sans afficher l’exception réseau', async () => {
  vi.mocked(api.updateEmailPriority).mockRejectedValue(new TypeError('Failed to fetch'));
  const suggestions = await afficherLaSuggestionBureau();
  fireEvent.click(suggestions.getByRole('button', { name: 'Valider la priorité' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Impossible de confirmer la priorité. Vérifie le message avant de réessayer.',
  );
  expect(suggestions.queryByText('Priorité validée.')).not.toBeInTheDocument();
});
