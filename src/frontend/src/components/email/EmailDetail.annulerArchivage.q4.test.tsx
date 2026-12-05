/**
 * Q4 de la carte des personas (Ludo, 05/12 à 19h10), étendue à tout
 * archivage pour la publication de la 0.90 : « Archiver » depuis un message
 * ouvert passe par le même délai que la sélection. Le message quitte la
 * liste et le suivant s'ouvre tout de suite ; le message qui confirme
 * l'archivage porte « Annuler » quelques secondes ; le serveur n'est appelé
 * qu'après, ou dès qu'on quitte la liste.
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
import { _oublierLeModeleDuService } from '../../lib/modeleDuService';
import { _oublierLArchivageDeLaLecture, _reglerLeDelaiPourAnnuler } from '../../lib/archivageDiffere';
import { EmailDetail } from './EmailDetail';
import { EmailList } from './EmailList';

function message(id: string, nom: string, objet: string) {
  return {
    id, thread_id: id, subject: objet, from_email: `${id}@exemple.invalid`, from_name: nom,
    reply_to_emails: [], to_emails: ['camille@atelier-exemple.invalid'], date: '2026-12-05T09:00:00Z',
    snippet: 'Aperçu', is_read: true, is_starred: false, is_draft: false, has_attachments: false,
    body_plain: `Corps ${id}`, body_html: null, labels: ['INBOX'], priority: null, priority_score: null,
  };
}

const PAUL = message('paul', 'Paul Fictif', 'Re: Devis site vitrine');
const INES = message('ines', 'Inès Modèle', 'Audit : dates possibles');
const HUGO = message('hugo', 'Garage Essai', 'Facture d’acompte');

/** La Boîte telle que le volet la monte : la liste, et la lecture du message ouvert. */
function Boite() {
  const ouvert = useEmailStore((etat) => etat.currentMessageId);
  return (
    <>
      <EmailList accountId="compte" />
      {ouvert && <EmailDetail accountId="compte" messageId={ouvert} />}
    </>
  );
}

const ids = () => useEmailStore.getState().messages.map((m) => m.id);
const lecture = () => screen.getByRole('button', { name: 'Archiver' }).closest('div.border-b') as HTMLElement;

beforeEach(() => {
  vi.clearAllMocks();
  _oublierLeModeleDuService();
  _oublierLArchivageDeLaLecture();
  api.getLLMConfig.mockResolvedValue({ provider: 'mistral', model: 'mistral-large-3', available_models: [] });
  api.modifyEmailMessage.mockResolvedValue({});
  api.archiverEmailMessage.mockResolvedValue(undefined);
  // La liste garde les messages du store (cache), sans recharger.
  api.listEmailMessages.mockReturnValue(new Promise(() => {}));
  useEmailStore.setState({
    accounts: [{ id: 'compte', email: 'camille@atelier-exemple.invalid', provider: 'gmail', scopes: [], created_at: '', last_sync: null }],
    currentAccountId: 'compte', messages: [PAUL, INES, HUGO], currentMessageId: 'ines', currentLabelId: 'INBOX',
    isComposing: false, searchQuery: '', refreshCounter: 0, needsReauth: false, hasMore: false, pageToken: null,
  } as never);
  _reglerLeDelaiPourAnnuler(60_000);
});

afterEach(() => {
  _oublierLArchivageDeLaLecture();
  _reglerLeDelaiPourAnnuler(6000);
});

describe('Q4 pour tout archivage : « Annuler » depuis un message ouvert', () => {
  it('le message part, le suivant s’ouvre, « Annuler » est proposé ; rien n’est encore parti', () => {
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    expect(ids()).toEqual(['paul', 'hugo']);
    expect(useEmailStore.getState().currentMessageId).toBe('hugo');
    const zone = lecture();
    expect(within(zone).getByRole('status')).toHaveTextContent('Message archivé.');
    expect(within(zone).getByRole('button', { name: 'Annuler' })).toBeInTheDocument();
    expect(api.archiverEmailMessage).not.toHaveBeenCalled();
    // Un seul « Annuler » à l'écran : la liste ne le répète pas pendant la lecture.
    expect(screen.getAllByRole('button', { name: 'Annuler' })).toHaveLength(1);
  });

  it('« Annuler » remet le message à sa place et le rouvre, sans appel au serveur', async () => {
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(ids()).toEqual(['paul', 'ines', 'hugo']);
    expect(useEmailStore.getState().currentMessageId).toBe('ines');
    const zone = lecture();
    expect(within(zone).getByRole('status')).toHaveTextContent('Archivage annulé : le message reste dans la boîte.');
    expect(screen.queryByRole('button', { name: 'Annuler' })).toBeNull();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Archiver' })).toHaveFocus());
    expect(api.archiverEmailMessage).not.toHaveBeenCalled();
  });

  it('le délai passé, l’archivage part et le message qui confirme s’efface', async () => {
    _reglerLeDelaiPourAnnuler(20);
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    await waitFor(() => expect(api.archiverEmailMessage).toHaveBeenCalledWith('compte', 'ines'));
    expect(api.archiverEmailMessage).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Annuler' })).toBeNull());
    expect(within(lecture()).getByRole('status').textContent).toBe('');
    expect(ids()).toEqual(['paul', 'hugo']);
  });

  it('le dernier message : la lecture se ferme et la barre de la liste porte « Annuler »', () => {
    useEmailStore.setState({ currentMessageId: 'hugo' } as never);
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    expect(useEmailStore.getState().currentMessageId).toBeNull();
    const barre = screen.getByRole('toolbar', { name: 'Sélection des messages' });
    expect(within(barre).getByRole('status')).toHaveTextContent('Message archivé.');
    fireEvent.click(within(barre).getByRole('button', { name: 'Annuler' }));
    expect(ids()).toEqual(['paul', 'ines', 'hugo']);
    expect(useEmailStore.getState().currentMessageId).toBe('hugo');
    expect(api.archiverEmailMessage).not.toHaveBeenCalled();
  });

  it('quitter la liste confirme l’archivage en attente : rien ne se perd', async () => {
    const vue = render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    vue.unmount();
    await waitFor(() => expect(api.archiverEmailMessage).toHaveBeenCalledWith('compte', 'ines'));
  });

  it('changer de rubrique confirme l’archivage en attente', async () => {
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    act(() => useEmailStore.setState({ currentLabelId: 'STARRED' } as never));
    await waitFor(() => expect(api.archiverEmailMessage).toHaveBeenCalledWith('compte', 'ines'));
  });

  it('archiver un second message envoie le premier aussitôt ; « Annuler » ne vaut que pour le second', async () => {
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    await waitFor(() => expect(useEmailStore.getState().currentMessageId).toBe('hugo'));
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    await waitFor(() => expect(api.archiverEmailMessage).toHaveBeenCalledWith('compte', 'ines'));
    expect(api.archiverEmailMessage).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(ids()).toEqual(['paul', 'hugo']);
    expect(useEmailStore.getState().currentMessageId).toBe('hugo');
  });

  it('un refus du serveur, le délai passé : le message revient, se rouvre, et le refus est dit', async () => {
    _reglerLeDelaiPourAnnuler(20);
    api.archiverEmailMessage.mockRejectedValue(new ApiError(409, 'Conflict', 'Ce compte n’a pas de dossier d’archives.'));
    render(<Boite />);
    fireEvent.click(screen.getByRole('button', { name: 'Archiver' }));
    expect(await screen.findByText('Ce compte n’a pas de dossier d’archives.')).toBeInTheDocument();
    expect(ids()).toEqual(['paul', 'ines', 'hugo']);
    expect(useEmailStore.getState().currentMessageId).toBe('ines');
  });
});
