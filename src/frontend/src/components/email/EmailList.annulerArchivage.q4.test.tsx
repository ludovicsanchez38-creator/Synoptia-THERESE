/**
 * Q4 de la carte des personas (Ludo, 05/12 à 19h10) : « Annuler » dans le
 * message qui confirme l'archivage, quelques secondes. Nathalie archivait
 * sans retour possible. Les messages quittent la liste tout de suite ; le
 * serveur n'est appelé qu'à la fin du délai, ou quand on quitte la liste.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  archiverEmailMessage: vi.fn(),
  fichesParAdresse: vi.fn(),
  getEmailMessage: vi.fn(),
  modifyEmailMessage: vi.fn(),
  listEmailMessages: vi.fn(),
  getLLMConfig: vi.fn(),
}));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, ...api, classifyEmail: vi.fn().mockResolvedValue({}) };
});

import { useEmailStore } from '../../stores/emailStore';
import { usePanelStore } from '../../stores/panelStore';
import { _oublierLeModeleDuService } from '../../lib/modeleDuService';
import { _reglerLeDelaiPourAnnuler } from '../../lib/archivageDiffere';
import { EmailList } from './EmailList';

function message(id: string, nom: string, objet: string, autres: Record<string, unknown> = {}) {
  return {
    id, thread_id: id, subject: objet, from_email: `${id}@exemple.invalid`, from_name: nom,
    reply_to_emails: [], to_emails: ['camille@atelier-exemple.invalid'], date: '2026-12-05T09:00:00Z',
    snippet: 'Aperçu', is_read: false, is_starred: false, is_draft: false, has_attachments: false,
    body_plain: `Corps ${id}`, body_html: null, labels: ['INBOX'], priority: null, priority_score: null, ...autres,
  };
}

const PAUL = message('paul', 'Paul Fictif', 'Re: Devis site vitrine');
const INES = message('ines', 'Inès Modèle', 'Audit : dates possibles');
const HUGO = message('hugo', 'Garage Essai', 'Facture d’acompte');

beforeEach(() => {
  vi.clearAllMocks();
  _oublierLeModeleDuService();
  api.getLLMConfig.mockResolvedValue({ provider: 'mistral', model: 'mistral-large-3', available_models: [] });
  api.modifyEmailMessage.mockResolvedValue({});
  useEmailStore.setState({
    accounts: [{ id: 'compte', email: 'camille@atelier-exemple.invalid', provider: 'gmail', scopes: [], created_at: '', last_sync: null }],
    messages: [PAUL, INES, HUGO], currentMessageId: 'ines', currentLabelId: 'INBOX', isComposing: false,
    searchQuery: '', refreshCounter: 0, needsReauth: false, hasMore: false, pageToken: null,
  } as never);
  usePanelStore.setState({ showContactModal: false, editingContact: null, contactPrerempli: null });
});

const LISTE = [
  { id: 'paul', threadId: 'paul', subject: 'Re: Devis site vitrine', from: 'Paul Fictif <paul@exemple.invalid>', date: '2026-12-05T10:42:00Z', labelIds: ['INBOX', 'UNREAD'], snippet: 'Merci', is_read: false, is_starred: false },
  { id: 'ines', threadId: 'ines', subject: 'Audit : dates possibles', from: 'Inès Modèle <ines@exemple.invalid>', date: '2026-12-05T09:15:00Z', labelIds: ['INBOX', 'UNREAD'], snippet: 'Bonjour', is_read: false, is_starred: false },
  { id: 'hugo', threadId: 'hugo', subject: 'Facture d’acompte', from: 'Garage Essai <hugo@exemple.invalid>', date: '2026-12-04T16:20:00Z', labelIds: ['INBOX'], snippet: 'Ci-joint', is_read: true, is_starred: false },
];

describe('Q4 : « Annuler » après l’archivage', () => {
  beforeEach(() => {
    useEmailStore.setState({ messages: [], currentMessageId: null } as never);
    api.listEmailMessages.mockResolvedValue({ messages: LISTE });
    api.archiverEmailMessage.mockResolvedValue(undefined);
    _reglerLeDelaiPourAnnuler(60_000);
  });
  afterEach(() => _reglerLeDelaiPourAnnuler(6000));

  async function archiverPaulEtHugo() {
    const vue = render(<EmailList accountId="compte" />);
    await screen.findByText('Audit : dates possibles');
    const barre = screen.getByRole('toolbar', { name: 'Sélection des messages' });
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Re: Devis site vitrine »/ }));
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Facture d’acompte »/ }));
    fireEvent.click(within(barre).getByRole('button', { name: 'Archiver' }));
    return { vue, barre };
  }

  it('le message confirme et propose « Annuler » ; rien n’est encore parti', async () => {
    const { barre } = await archiverPaulEtHugo();
    expect(within(barre).getByRole('status')).toHaveTextContent('2 messages archivés.');
    expect(within(barre).getByRole('button', { name: 'Annuler' })).toBeInTheDocument();
    expect(useEmailStore.getState().messages.map((m) => m.id)).toEqual(['ines']);
    expect(api.archiverEmailMessage).not.toHaveBeenCalled();
  });

  it('« Annuler » remet les messages à leur place, sélectionnés, sans appel au serveur', async () => {
    const { barre } = await archiverPaulEtHugo();
    fireEvent.click(within(barre).getByRole('button', { name: 'Annuler' }));
    expect(useEmailStore.getState().messages.map((m) => m.id)).toEqual(['paul', 'ines', 'hugo']);
    expect(within(barre).getByRole('status')).toHaveTextContent('Archivage annulé : 2 messages restent dans la boîte.');
    expect(within(barre).getByText('2 sélectionnés')).toBeInTheDocument();
    expect(within(barre).queryByRole('button', { name: 'Annuler' })).toBeNull();
    expect(within(barre).getByRole('checkbox')).toHaveFocus();
    expect(api.archiverEmailMessage).not.toHaveBeenCalled();
  });

  it('le délai passé, l’archivage part et « Annuler » s’efface', async () => {
    _reglerLeDelaiPourAnnuler(20);
    const { barre } = await archiverPaulEtHugo();
    await waitFor(() => expect(api.archiverEmailMessage.mock.calls).toEqual([['compte', 'paul'], ['compte', 'hugo']]));
    await waitFor(() => expect(within(barre).queryByRole('button', { name: 'Annuler' })).toBeNull());
    expect(within(barre).getByRole('status')).toHaveTextContent('2 messages archivés.');
  });

  it('quitter la liste confirme l’archivage en attente : rien ne se perd', async () => {
    const { vue } = await archiverPaulEtHugo();
    vue.unmount();
    await waitFor(() => expect(api.archiverEmailMessage).toHaveBeenCalledTimes(2));
  });

  it('archiver toute la liste garde le message et « Annuler » visibles', async () => {
    render(<EmailList accountId="compte" />);
    await screen.findByText('Audit : dates possibles');
    const barre = screen.getByRole('toolbar', { name: 'Sélection des messages' });
    fireEvent.click(within(barre).getByRole('checkbox'));
    fireEvent.click(within(barre).getByRole('button', { name: 'Archiver' }));
    expect(useEmailStore.getState().messages).toHaveLength(0);
    const barreApres = screen.getByRole('toolbar', { name: 'Sélection des messages' });
    expect(within(barreApres).getByRole('status')).toHaveTextContent('3 messages archivés.');
    fireEvent.click(within(barreApres).getByRole('button', { name: 'Annuler' }));
    expect(useEmailStore.getState().messages.map((m) => m.id)).toEqual(['paul', 'ines', 'hugo']);
  });
});
