/**
 * Détail de la carte des personas (Ludo, 05/12 à 19h10) : l'assistant de
 * connexion prend le nom du bouton qui l'a ouvert. Sonia cliquait « Brancher
 * mes mails » et tombait sur une fenêtre « Configuration Email ».
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';

vi.mock('../../services/api', () => ({
  getEmailAuthStatus: vi.fn().mockResolvedValue({ accounts: [] }),
  listEmailLabels: vi.fn(),
}));
vi.mock('../../stores/emailStore', () => ({
  useEmailStore: () => ({
    isEmailPanelOpen: true, toggleEmailPanel: vi.fn(), accounts: [], currentAccountId: null,
    setAccounts: vi.fn(), setCurrentAccount: vi.fn(), isComposing: false, setIsComposing: vi.fn(),
    currentMessageId: null, labels: [], setLabels: vi.fn(), currentLabelId: 'INBOX', setCurrentLabel: vi.fn(),
    needsReauth: false, setNeedsReauth: vi.fn(), triggerRefresh: vi.fn(),
  }),
}));
vi.mock('./wizard', () => ({
  EmailSetupWizard: ({ titre }: { titre?: string }) => <div role="dialog" aria-label={titre} data-testid="email-setup-wizard" />,
}));
vi.mock('@tauri-apps/plugin-shell', () => ({ open: vi.fn() }));
vi.mock('./EmailList', () => ({ EmailList: () => <div>EmailList</div> }));
vi.mock('./EmailDetail', () => ({ EmailDetail: () => <div>EmailDetail</div> }));
vi.mock('./EmailCompose', () => ({ EmailCompose: () => <div>EmailCompose</div> }));

import { EmailPanel } from './EmailPanel';

describe('l’assistant de connexion porte le nom du bouton', () => {
  beforeEach(() => vi.clearAllMocks());

  it.each([
    [undefined, 'Brancher mes mails'],
    ['gmail', 'Connecter Gmail'],
    ['microsoft', 'Connecter Outlook'],
  ] as const)('demande %s : « %s »', async (service, titre) => {
    render(<EmailPanel standalone />);
    await screen.findByText('Configurer un compte');
    act(() => demanderLaConnexionEmail(service));
    expect(await screen.findByRole('dialog', { name: titre })).toBeInTheDocument();
  });

  it('« Configurer un compte » ouvre « Configurer un compte »', async () => {
    render(<EmailPanel standalone />);
    fireEvent.click(await screen.findByRole('button', { name: 'Configurer un compte' }));
    await waitFor(() => expect(screen.getByRole('dialog', { name: 'Configurer un compte' })).toBeInTheDocument());
  });
});
