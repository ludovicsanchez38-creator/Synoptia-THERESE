/**
 * Q5 de la carte des personas (Ludo, 05/12 à 19h10) : dans le volet, le nom
 * de l'expéditeur ouvre la fiche en lecture du Pipeline (Clients, onglet
 * Activités), avec Modifier dedans ; plus l'édition d'emblée. Hors du volet
 * (fenêtre classique), l'édition reste (essais du lot 4).
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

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
import { EmailDetail } from './EmailDetail';
import { DansLeVolet } from '../../lib/dansLeVolet';
import { useDemandeDeFicheClient } from '../../lib/demandeDeFicheClient';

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

describe('Q5 : dans le volet, le nom ouvre la fiche en lecture', () => {
  beforeEach(() => useDemandeDeFicheClient.setState({ contactId: null }));

  it('une fiche : la demande part vers Clients, aucune édition ne s’ouvre', async () => {
    const fiche = { id: 'c-ines', first_name: 'Inès', last_name: 'Modèle', email: 'ines@exemple.invalid' };
    api.fichesParAdresse.mockResolvedValue({ contacts: [fiche], plus: false });
    render(<DansLeVolet.Provider value><EmailDetail accountId="compte" messageId="ines" /></DansLeVolet.Provider>);
    fireEvent.click(await screen.findByRole('button', { name: /^Inès Modèle\s*:\s*ouvrir la fiche du client$/ }));
    await waitFor(() => expect(useDemandeDeFicheClient.getState().contactId).toBe('c-ines'));
    expect(usePanelStore.getState().showContactModal).toBe(false);
  });

  it('aucune fiche : « Créer la fiche » reste, rien n’est demandé à Clients', async () => {
    api.fichesParAdresse.mockResolvedValue({ contacts: [], plus: false });
    render(<DansLeVolet.Provider value><EmailDetail accountId="compte" messageId="ines" /></DansLeVolet.Provider>);
    fireEvent.click(await screen.findByRole('button', { name: /ouvrir la fiche du client/ }));
    expect(await screen.findByText('Aucune fiche n’a cette adresse.')).toBeInTheDocument();
    expect(useDemandeDeFicheClient.getState().contactId).toBeNull();
  });
});
