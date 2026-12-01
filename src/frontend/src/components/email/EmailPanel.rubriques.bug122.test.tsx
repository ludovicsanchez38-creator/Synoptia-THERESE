import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useEmailStore } from '../../stores/emailStore';
import { EmailPanel } from './EmailPanel';

const { apiFetch } = vi.hoisted(() => ({ apiFetch: vi.fn<(url: string) => Promise<Response>>() }));
vi.mock('../../services/api/core', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/core')>()),
  API_BASE: 'http://127.0.0.1:18101',
  apiFetch,
}));

const compte = {
  id: 'boite-fictive', email: 'boite@example.test', provider: 'imap',
  scopes: [], created_at: '2026-11-29', last_sync: null,
};

const rubriques = [
  ['Boîte de réception', 'INBOX', 'INBOX', 'Facture reçue'],
  ['Envoyés', 'SENT', 'INBOX.Sent', 'Devis transmis'],
  ['Brouillons', 'DRAFT', 'INBOX.Drafts', 'Réponse à préparer'],
  ['Favoris', 'STARRED', 'INBOX', 'Message épinglé'],
  ['Corbeille', 'TRASH', 'INBOX.Trash', 'Copie écartée'],
] as const;

function courrier(rubrique: (typeof rubriques)[number]) {
  const [, label, dossier, sujet] = rubrique;
  return Response.json({ nextPageToken: label === 'INBOX' ? 'suite-recus' : null, messages: [{
    id: `${dossier}::${label === 'STARRED' ? '42' : '41'}`,
    subject: sujet, from: 'Camille <camille@example.test>', date: '2026-11-29T08:00:00Z',
    labelIds: [label], is_read: true, is_starred: label === 'STARRED',
  }] });
}

function destinations() {
  return apiFetch.mock.calls.map(([adresse]) => new URL(adresse)).filter(
    (url) => url.pathname === '/api/email/messages',
  );
}

describe('BUG-122 : rubriques du panneau Courrier avec un compte IMAP', () => {
  beforeEach(() => {
    apiFetch.mockReset();
    useEmailStore.setState(useEmailStore.getInitialState(), true);
  });

  function simulerMoteur(envoyesEnAttente?: Promise<Response>) {
    apiFetch.mockImplementation(async (adresse) => {
      const url = new URL(adresse);
      if (url.pathname === '/api/email/auth/status') {
        return Response.json({ connected: true, accounts: [compte] });
      }
      if (url.searchParams.get('account_id') !== compte.id) return new Response(null, { status: 404 });
      if (url.pathname === '/api/email/labels') return Response.json([]);
      if (url.pathname.endsWith('/classify')) {
        return Response.json({ priority: 'medium', score: 0.5, reason: 'Simulation' });
      }
      if (url.pathname === '/api/email/messages/INBOX%3A%3A41') {
        return Response.json({ id: 'INBOX::41', body_plain: 'Détail de la facture', reply_to_emails: [] });
      }
      if (url.pathname !== '/api/email/messages') return new Response(null, { status: 404 });
      const label = url.searchParams.get('label_ids') ?? 'INBOX';
      if (label === 'SENT' && envoyesEnAttente) return envoyesEnAttente;
      const rubrique = rubriques.find(([, identifiant]) => identifiant === label);
      return rubrique ? courrier(rubrique) : new Response(null, { status: 404 });
    });
  }

  it('demande au moteur chaque rubrique et n’affiche que ses messages après réponse', async () => {
    simulerMoteur();
    render(<EmailPanel standalone />);
    await screen.findByText('Facture reçue');

    for (const [bouton, label, , sujet] of rubriques) {
      fireEvent.click(screen.getByRole('button', { name: bouton }));
      await waitFor(() => expect(destinations().at(-1)?.searchParams.get('label_ids')).toBe(label));
      expect(await screen.findByText(sujet, { exact: true })).toBeVisible();
      for (const [, autreLabel, , autreSujet] of rubriques) {
        if (autreLabel !== label) expect(screen.queryByText(autreSujet, { exact: true })).toBeNull();
      }
    }
  });

  it('retire la liste, la sélection et la pagination des reçus pendant l’attente d’Envoyés', async () => {
    let livrerEnvoyes!: (reponse: Response) => void;
    const envoyesEnAttente = new Promise<Response>((resolve) => { livrerEnvoyes = resolve; });
    simulerMoteur(envoyesEnAttente);
    render(<EmailPanel standalone />);
    fireEvent.click(await screen.findByText('Facture reçue'));
    expect(await screen.findByText('Détail de la facture')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Charger la suite' })).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Envoyés' }));
    await waitFor(() => expect(destinations().at(-1)?.searchParams.get('label_ids')).toBe('SENT'));
    const restesSousEnvoyes = {
      recu: screen.queryAllByText('Facture reçue', { exact: true }).length,
      detail: useEmailStore.getState().currentMessageId,
      page: useEmailStore.getState().pageToken,
      suite: useEmailStore.getState().hasMore,
    };

    await act(async () => livrerEnvoyes(courrier(rubriques[1])));
    expect(await screen.findByText('Devis transmis', { exact: true })).toBeVisible();
    expect(restesSousEnvoyes).toEqual({ recu: 0, detail: null, page: null, suite: false });
  });

  it('rend le focus à la recherche si le message ouvert a disparu de la liste', async () => {
    simulerMoteur();
    render(<EmailPanel standalone />);
    const ligne = await screen.findByRole('button', {
      name: (nom) => nom.includes('Facture reçue') && !nom.startsWith('Supprimer'),
    });
    ligne.focus();
    fireEvent.click(ligne);
    expect(await screen.findByText('Détail de la facture')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Revenir à la liste des messages' })).toHaveFocus();

    act(() => useEmailStore.getState().setMessages([]));
    expect(screen.getByText('Message introuvable')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Revenir à la liste des messages' }));

    expect(screen.getByRole('textbox', { name: 'Rechercher dans les messages' })).toHaveFocus();
    expect(useEmailStore.getState().currentMessageId).toBeNull();
  });
});
