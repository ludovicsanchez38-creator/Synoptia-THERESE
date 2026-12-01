import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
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

it('explique les suggestions et attend le geste explicite sur la boîte correspondante', async () => {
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

  render(<EmailPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: 'Suggestions de tri' }));
  const dialogue = within(screen.getByRole('dialog', { name: 'Suggestions de tri' }));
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
