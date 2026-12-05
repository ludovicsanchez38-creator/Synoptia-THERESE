/**
 * THÉRÈSE 0.90, lot 4 : le volet Mail (audit des personas du 05/12).
 *
 * - le nom de l'expéditeur ouvre la fiche du client (aucune : on la crée,
 *   remplie ; plusieurs : on choisit dans Contacts, jamais au hasard) ;
 * - Archiver, puis le message suivant ; un refus du serveur est dit, et le
 *   message reste ;
 * - message précédent et suivant sans revenir à la liste ;
 * - « Générer un brouillon de réponse » dit ce qu'il fait, et avec quel modèle ;
 * - « Répondre » reste lisible pendant la lecture de l'adresse de réponse ;
 * - la liste : sélection multiple, Archiver, Marquer comme lu.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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

import { ApiError } from '../../services/api/core';
import { useEmailStore } from '../../stores/emailStore';
import { usePanelStore } from '../../stores/panelStore';
import { _oublierLeModeleDuService } from '../../lib/modeleDuService';
import { _oublierLArchivageDeLaLecture, _reglerLeDelaiPourAnnuler } from '../../lib/archivageDiffere';
import { EmailDetail } from './EmailDetail';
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

function lire(id = 'ines') {
  return render(<EmailDetail accountId="compte" messageId={id} />);
}

describe('Le nom de l’expéditeur ouvre la fiche du client', () => {
  it('une fiche : elle s’ouvre', async () => {
    const fiche = { id: 'c-ines', first_name: 'Inès', last_name: 'Modèle', email: 'ines@exemple.invalid' };
    api.fichesParAdresse.mockResolvedValue({ contacts: [fiche], plus: false });
    lire();
    fireEvent.click(screen.getByRole('button', { name: /^Inès Modèle\s*:\s*ouvrir la fiche du client$/ }));
    await waitFor(() => expect(usePanelStore.getState().editingContact).toEqual(fiche));
    expect(api.fichesParAdresse).toHaveBeenCalledWith('ines@exemple.invalid');
    expect(usePanelStore.getState().showContactModal).toBe(true);
  });

  it('aucune fiche : on la crée, déjà remplie du nom et de l’adresse', async () => {
    api.fichesParAdresse.mockResolvedValue({ contacts: [], plus: false });
    lire();
    fireEvent.click(screen.getByRole('button', { name: /ouvrir la fiche du client/ }));
    expect(await screen.findByText('Aucune fiche n’a cette adresse.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Créer la fiche' }));
    expect(usePanelStore.getState()).toMatchObject({
      showContactModal: true, editingContact: null,
      contactPrerempli: { first_name: 'Inès', last_name: 'Modèle', email: 'ines@exemple.invalid' },
    });
  });

  it('plusieurs fiches : aucune n’est prise au hasard, Contacts pour choisir', async () => {
    api.fichesParAdresse.mockResolvedValue({ contacts: [{ id: 'a' }, { id: 'b' }], plus: false });
    lire();
    fireEvent.click(screen.getByRole('button', { name: /ouvrir la fiche du client/ }));
    expect(await screen.findByText(/2 fiches ont cette adresse/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ouvrir Contacts' })).toBeInTheDocument();
    expect(usePanelStore.getState().showContactModal).toBe(false);
  });
});

describe('Archiver, et passer au suivant', () => {
  // Q4, étendue à la lecture : l'archivage attend quelques secondes « Annuler » ; ici, aucune.
  beforeEach(() => {
    _oublierLArchivageDeLaLecture();
    _reglerLeDelaiPourAnnuler(0);
  });
  afterEach(() => {
    _oublierLArchivageDeLaLecture();
    _reglerLeDelaiPourAnnuler(6000);
  });

  it('archive puis ouvre le message suivant', async () => {
    api.archiverEmailMessage.mockResolvedValue(undefined);
    lire();
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    await waitFor(() => expect(api.archiverEmailMessage).toHaveBeenCalledWith('compte', 'ines'));
    await waitFor(() => expect(useEmailStore.getState().currentMessageId).toBe('hugo'));
    expect(useEmailStore.getState().messages.map((m) => m.id)).toEqual(['paul', 'hugo']);
  });

  it('un refus du serveur est dit tel quel, et le message reste', async () => {
    api.archiverEmailMessage.mockRejectedValue(new ApiError(409, 'Conflict', 'Ce compte n’a pas de dossier d’archives.'));
    lire();
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    expect(await screen.findByText('Ce compte n’a pas de dossier d’archives.')).toBeInTheDocument();
    expect(useEmailStore.getState().messages.map((m) => m.id)).toEqual(['paul', 'ines', 'hugo']);
    expect(useEmailStore.getState().currentMessageId).toBe('ines');
  });

  it('précédent et suivant, sans revenir à la liste ; aux deux bouts, le bouton manque', () => {
    const { rerender } = lire();
    fireEvent.click(screen.getByRole('button', { name: 'Message suivant : Facture d’acompte' }));
    expect(useEmailStore.getState().currentMessageId).toBe('hugo');
    fireEvent.click(screen.getByRole('button', { name: 'Message précédent : Re: Devis site vitrine' }));
    expect(useEmailStore.getState().currentMessageId).toBe('paul');
    rerender(<EmailDetail accountId="compte" messageId="hugo" />);
    expect(screen.queryByRole('button', { name: /^Message suivant/ })).toBeNull();
  });
});

describe('Ce que font les boutons de réponse', () => {
  it('« Générer un brouillon de réponse » porte le modèle qui rédige', async () => {
    lire();
    const bouton = screen.getByRole('button', { name: 'Générer un brouillon de réponse' });
    await waitFor(() => expect(bouton).toHaveAccessibleDescription('avec Mistral · mistral-large-3'));
    fireEvent.click(bouton);
    expect(screen.getByText('Thérèse prépare un brouillon : tu le relis, rien ne part sans toi.')).toBeInTheDocument();
    expect(await within(screen.getByRole('dialog')).findByText('avec Mistral · mistral-large-3')).toBeInTheDocument();
  });

  it('sans configuration lisible, aucun nom de modèle n’est deviné', async () => {
    api.getLLMConfig.mockRejectedValue(new Error('moteur injoignable'));
    lire();
    await act(async () => { await Promise.resolve(); });
    expect(screen.queryByText(/^avec /)).toBeNull();
  });

  it('Répondre, Répondre à tous et Transférer sont des boutons lisibles (secondaires), pas des liens pâles', () => {
    lire();
    for (const nom of ['Répondre', 'Répondre à tous', 'Transférer']) {
      const bouton = screen.getByRole('button', { name: nom });
      expect(bouton.className).toContain('text-text');
      expect(bouton).not.toBeDisabled();
    }
  });
});

const LISTE = [
  { id: 'paul', threadId: 'paul', subject: 'Re: Devis site vitrine', from: 'Paul Fictif <paul@exemple.invalid>', date: '2026-12-05T10:42:00Z', labelIds: ['INBOX', 'UNREAD'], snippet: 'Merci', is_read: false, is_starred: false },
  { id: 'ines', threadId: 'ines', subject: 'Audit : dates possibles', from: 'Inès Modèle <ines@exemple.invalid>', date: '2026-12-05T09:15:00Z', labelIds: ['INBOX', 'UNREAD'], snippet: 'Bonjour', is_read: false, is_starred: false },
  { id: 'hugo', threadId: 'hugo', subject: 'Facture d’acompte', from: 'Garage Essai <hugo@exemple.invalid>', date: '2026-12-04T16:20:00Z', labelIds: ['INBOX'], snippet: 'Ci-joint', is_read: true, is_starred: false },
];

describe('La liste : sélection multiple, Archiver, Marquer comme lu', () => {
  beforeEach(() => {
    useEmailStore.setState({ messages: [], currentMessageId: null } as never);
    api.listEmailMessages.mockResolvedValue({ messages: LISTE });
    // Q4 : l'archivage attend quelques secondes « Annuler » ; ici, aucune.
    _reglerLeDelaiPourAnnuler(0);
  });
  afterEach(() => _reglerLeDelaiPourAnnuler(6000));

  async function monterLaListe() {
    render(<EmailList accountId="compte" />);
    await screen.findByText('Audit : dates possibles');
    return screen.getByRole('toolbar', { name: 'Sélection des messages' });
  }

  it('cocher deux messages, les archiver : ils quittent la liste', async () => {
    api.archiverEmailMessage.mockResolvedValue(undefined);
    const barre = await monterLaListe();
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Re: Devis site vitrine »/ }));
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Facture d’acompte »/ }));
    expect(within(barre).getByText('2 sélectionnés')).toBeInTheDocument();
    expect((within(barre).getByRole('checkbox') as HTMLInputElement).indeterminate).toBe(true);
    fireEvent.click(within(barre).getByRole('button', { name: 'Archiver' }));
    await waitFor(() => expect(within(barre).getByRole('status')).toHaveTextContent('2 messages archivés.'));
    await waitFor(() => expect(api.archiverEmailMessage.mock.calls).toEqual([['compte', 'paul'], ['compte', 'hugo']]));
    expect(useEmailStore.getState().messages.map((m) => m.id)).toEqual(['ines']);
  });

  it('sans dossier d’archives : le refus est dit une fois, rien ne part, la sélection reste', async () => {
    api.archiverEmailMessage.mockRejectedValue(new ApiError(409, 'Conflict', 'Ce compte n’a pas de dossier d’archives.'));
    const barre = await monterLaListe();
    fireEvent.click(within(barre).getByRole('checkbox'));
    expect(within(barre).getByText('3 sélectionnés')).toBeInTheDocument();
    fireEvent.click(within(barre).getByRole('button', { name: 'Archiver' }));
    await waitFor(() => expect(within(barre).getByRole('status')).toHaveTextContent('Ce compte n’a pas de dossier d’archives.'));
    expect(api.archiverEmailMessage).toHaveBeenCalledTimes(1);
    expect(useEmailStore.getState().messages).toHaveLength(3);
    expect(within(barre).getByText('3 sélectionnés')).toBeInTheDocument();
  });

  it('Marquer comme lu : la sélection passe en lu', async () => {
    const barre = await monterLaListe();
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Re: Devis site vitrine »/ }));
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Audit : dates possibles »/ }));
    fireEvent.click(within(barre).getByRole('button', { name: 'Marquer comme lu' }));
    await waitFor(() => expect(within(barre).getByRole('status')).toHaveTextContent('2 messages marqués comme lus.'));
    expect(api.modifyEmailMessage).toHaveBeenCalledWith('compte', 'paul', { removeLabelIds: ['UNREAD'] });
    expect(useEmailStore.getState().messages.filter((m) => m.is_read).map((m) => m.id).sort()).toEqual(['hugo', 'ines', 'paul']);
  });

  it('la case est sœur du bouton de la ligne : cocher n’ouvre pas le message', async () => {
    await monterLaListe();
    fireEvent.click(screen.getByRole('checkbox', { name: /Sélectionner « Audit : dates possibles »/ }));
    expect(useEmailStore.getState().currentMessageId).toBeNull();
  });
});
