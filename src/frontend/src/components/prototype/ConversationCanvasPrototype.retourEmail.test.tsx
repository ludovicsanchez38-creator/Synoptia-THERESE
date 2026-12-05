import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeAll, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { getEmailAuthStatus, listEmailLabels, listEmailMessages, type EmailMessageListResponse } from '../../services/api/email';
import { useChatStore } from '../../stores/chatStore';
import { useEmailStore } from '../../stores/emailStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

vi.mock('../../services/api/email', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/email')>()),
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
  listEmailMessages: vi.fn(),
  classifyEmail: vi.fn().mockResolvedValue({ priority: 'low' }),
}));

beforeAll(async () => {
  // Attendre le vrai module avant de mesurer le parcours de retour et de changement de boîte.
  await import('../email');
});

it('recharge la carte de réception pour la boîte sélectionnée dans la vue Email', async () => {
  _clearEscapeHandlers();
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useEmailStore.setState({ accounts: [], currentAccountId: null, currentLabelId: null, messages: [] });
  useNavigationStore.setState({ activeView: null, history: [] });
  window.history.replaceState({}, '', '/?interface=conversation-canvas&scenario=email');

  const comptes = ['atelier', 'agence'].map(id => ({
    id, email: `${id}@example.test`, provider: 'imap', scopes: [],
    created_at: '2026-07-13', last_sync: null,
  }));
  const premiereBoite = { messages: [{ id: 'INBOX::42', subject: 'Catalogue du premier compte' }] };
  const secondeBoite = { messages: [{ id: 'INBOX::42', subject: 'Catalogue du deuxième compte' }] };
  let repondreALaCarte!: (reponse: EmailMessageListResponse) => void;
  const reponseDifferee = new Promise<EmailMessageListResponse>(resolve => { repondreALaCarte = resolve; });
  vi.mocked(getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: comptes });
  vi.mocked(listEmailLabels).mockResolvedValue([]);
  vi.mocked(listEmailMessages).mockImplementation(async (compte, options) => {
    if (compte === comptes[0].id) return premiereBoite;
    return options?.maxResults === 30 ? reponseDifferee : secondeBoite;
  });

  const application = render(<ConversationCanvasPrototype />);
  try {
    const carte = within(screen.getByTestId('email-inbox-card'));
    await carte.findByText('Catalogue du premier compte');
    // 0.90 : le parcours puis la vue Email vivent dans le volet Mail.
    fireEvent.click(screen.getByRole('button', { name: /fermer Mail/i }));
    fireEvent.click(carte.getByRole('button', { name: 'Ouvrir Email' }));
    const panneau = within(await screen.findByTestId('email-panel'));
    fireEvent.click(await panneau.findByRole('button', { name: comptes[0].email }));
    fireEvent.click(panneau.getByRole('button', { name: comptes[1].email }));
    await panneau.findByText('Catalogue du deuxième compte');

    await act(async () => fireEvent.click(screen.getByRole('button', { name: /fermer Mail/i })));
    const carteAuRetour = within(screen.getByTestId('email-inbox-card'));
    expect(carteAuRetour.queryByText('Catalogue du premier compte')).not.toBeInTheDocument();
    expect(carteAuRetour.getByRole('status')).toHaveTextContent('Je consulte tes messages');
    expect(listEmailMessages).toHaveBeenCalledWith(comptes[1].id, { maxResults: 30, labelIds: ['INBOX'] });

    repondreALaCarte(secondeBoite);
    expect(await carteAuRetour.findByText('Catalogue du deuxième compte')).toBeInTheDocument();
  } finally {
    repondreALaCarte(secondeBoite);
    application.unmount();
  }
});
