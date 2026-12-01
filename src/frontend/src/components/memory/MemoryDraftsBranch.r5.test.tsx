import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { MemoryDraftsBranch } from './MemoryDraftsBranch';
import * as api from '../../services/api/memoryDrafts';
import { getEmailAuthStatus } from '../../services/api/email';
import { useEmailStore } from '../../stores/emailStore';
import { useDemoStore } from '../../stores/demoStore';
vi.mock('../../services/api/memoryDrafts', () => ({
  listMemoryDrafts: vi.fn(), getLocalEmailDraft: vi.fn(), lireBrouillonLocal: vi.fn(), modifierBrouillonLocal: vi.fn(),
}));
vi.mock('../../services/api/email', () => ({ getEmailAuthStatus: vi.fn(), getDraftAttachments: vi.fn() }));
vi.mock('../../services/api/invoices', () => ({ getInvoice: vi.fn().mockResolvedValue({ id: 'facture', status: 'draft' }) }));
vi.mock('../invoices/InvoiceForm', () => ({ InvoiceForm: ({ invoice }: { invoice: { id: string } }) => <p>Éditeur facture {invoice.id}</p> }));
vi.mock('../documents/DocumentWorkspace', () => ({ DocumentWorkspace: ({ documentId }: { documentId: string }) => <p>Éditeur document {documentId}</p> }));
vi.mock('../email/EmailCompose', () => ({ EmailCompose: ({ sourceMessageId }: { sourceMessageId?: string }) => <p>Éditeur mail {sourceMessageId || 'temporaire'}</p> }));
const compteDuBrouillon = {
  id: 'compte', email: 'commercial@example.test', provider: 'imap', scopes: [], created_at: '', last_sync: null,
};
beforeEach(() => {
  vi.clearAllMocks(); useDemoStore.setState({ enabled: false });
  useEmailStore.getState().clearDraft();
  useEmailStore.setState({ accounts: [], currentAccountId: null });
  vi.mocked(getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: [compteDuBrouillon] });
  vi.mocked(api.listMemoryDrafts).mockResolvedValue({ total: 4, items: [
    { id: 'facture', kind: 'facture', title: 'Facture fictive', status: 'draft' },
    { id: 'devis', kind: 'devis', title: 'Devis fictif', status: 'draft' },
    { id: 'document', kind: 'document', title: 'Document fictif', status: 'en_cours' },
    { id: 'mail', kind: 'email', title: 'Mail fictif', account_id: 'compte', status: 'draft' },
  ] });
  vi.mocked(api.getLocalEmailDraft).mockResolvedValue({ id: 'mail', account_id: 'compte', subject: 'Mail fictif',
    to_emails: ['fictif@example.test'], cc_emails: [], bcc_emails: [], body_plain: 'Texte fictif', body_html: null });
});
it.each(['Facture fictive', 'Devis fictif', 'Document fictif', 'Mail fictif'])('ouvre le véritable éditeur : %s', async title => {
  render(<MemoryDraftsBranch />);
  fireEvent.click(await screen.findByRole('button', { name: title }));
  expect(await screen.findByText(/Éditeur/)).toBeVisible();
  expect(api.listMemoryDrafts).toHaveBeenCalledTimes(1);
  if (title === 'Mail fictif') expect(api.getLocalEmailDraft).toHaveBeenCalledWith('mail', 'compte');
});
it('charge l’adresse du compte du brouillon même si Courrier n’a pas été ouvert', async () => {
  render(<MemoryDraftsBranch />);
  fireEvent.click(await screen.findByRole('button', { name: 'Mail fictif' }));
  expect(await screen.findByText('Éditeur mail mail')).toBeVisible();
  expect(useEmailStore.getState().accounts).toEqual([compteDuBrouillon]);
  expect(useEmailStore.getState().currentAccountId).toBe(compteDuBrouillon.id);
});
it('garde le brouillon dans la liste si son compte a été déconnecté', async () => {
  const autre = { ...compteDuBrouillon, id: 'autre', email: 'contact@example.test' };
  vi.mocked(getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: [autre] });
  useEmailStore.setState({ accounts: [compteDuBrouillon, autre], currentAccountId: autre.id });
  render(<MemoryDraftsBranch />);
  fireEvent.click(await screen.findByRole('button', { name: 'Mail fictif' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Reconnecte le compte de ce brouillon pour l’ouvrir.');
  expect(screen.getByRole('button', { name: 'Mail fictif' })).toBeVisible();
  expect(useEmailStore.getState().isComposing).toBe(false);
  expect(useEmailStore.getState().currentAccountId).toBe(autre.id);
});
it('sépare la saisie temporaire et ne l’écrase pas en ouvrant un mail sauvegardé', async () => {
  useEmailStore.getState().startComposing([], 'Saisie temporaire', 'Ne pas perdre');
  render(<MemoryDraftsBranch />);
  expect(screen.getByRole('button', { name: 'En cours de saisie' })).toBeVisible();
  expect(await screen.findByRole('button', { name: 'Mail fictif' })).toBeDisabled();
  expect(api.getLocalEmailDraft).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'En cours de saisie' }));
  expect(screen.getByText('Éditeur mail temporaire')).toBeVisible();
  expect(useEmailStore.getState().draftBody).toBe('Ne pas perdre');
});
it('masque tous les titres en démonstration', async () => {
  useDemoStore.setState({ enabled: true }); render(<MemoryDraftsBranch />);
  await waitFor(() => expect(api.listMemoryDrafts).toHaveBeenCalled());
  expect(screen.queryByText('Mail fictif')).not.toBeInTheDocument();
});

it('ouvre et modifie un brouillon du Bot sans ouvrir un compte de messagerie', async () => {
  vi.mocked(api.listMemoryDrafts).mockResolvedValue({ total: 1, items: [
    { id: 'local', kind: 'email_local', title: 'Créneau fictif', status: 'draft' },
  ] });
  const brouillon = { destinataires: ['fictif@example.invalid'], objet: 'Créneau fictif', texte: 'Bonjour.', revision: 1 };
  vi.mocked(api.lireBrouillonLocal).mockResolvedValue(brouillon);
  vi.mocked(api.modifierBrouillonLocal).mockResolvedValue({ ...brouillon, texte: 'Message relu.', revision: 2 });
  render(<MemoryDraftsBranch />);

  fireEvent.click(await screen.findByRole('button', { name: 'Créneau fictif' }));
  expect(await screen.findByLabelText('Destinataires')).toHaveValue('fictif@example.invalid');
  const message = screen.getByLabelText('Message');
  expect(message).toHaveValue('Bonjour.');
  fireEvent.change(message, { target: { value: 'Message relu.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le brouillon' }));
  await waitFor(() => expect(api.modifierBrouillonLocal).toHaveBeenCalledWith('local', { ...brouillon, texte: 'Message relu.' }));
  expect(await screen.findByRole('status')).toHaveTextContent('Brouillon enregistré.');
  expect(api.getLocalEmailDraft).not.toHaveBeenCalled();
  expect(useEmailStore.getState().isComposing).toBe(false);
});
