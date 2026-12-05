/**
 * Q2 de la carte des personas (Ludo, 05/12 à 19h10) : dans un message
 * ouvert, Échap revient d'abord à la liste, puis ferme le volet au second
 * appui. Jean-Marc (clavier seul, zoom 200 %) voyait tout le volet se fermer.
 *
 * La coque appelle d'abord la pile Échap (`consommeEchapUnifie`) ; le panneau
 * Mail y inscrit le retour à la liste tant qu'un message est ouvert.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers, runTopEscapeHandler } from '../../lib/escapeStack';
import { useEmailStore } from '../../stores/emailStore';
import { EmailPanel } from './EmailPanel';

const { apiFetch } = vi.hoisted(() => ({ apiFetch: vi.fn<(url: string) => Promise<Response>>() }));
vi.mock('../../services/api/core', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/core')>()),
  API_BASE: 'http://127.0.0.1:18101',
  apiFetch,
}));

const compte = { id: 'boite-fictive', email: 'boite@example.test', provider: 'imap', scopes: [], created_at: '2026-11-29', last_sync: null };

function simulerMoteur() {
  apiFetch.mockImplementation(async (adresse) => {
    const url = new URL(adresse);
    if (url.pathname === '/api/email/auth/status') return Response.json({ connected: true, accounts: [compte] });
    if (url.pathname === '/api/email/labels') return Response.json([]);
    if (url.pathname.endsWith('/classify')) return Response.json({ priority: 'medium', score: 0.5, reason: 'Simulation' });
    if (url.pathname === '/api/email/messages/INBOX%3A%3A41') {
      return Response.json({ id: 'INBOX::41', body_plain: 'Détail de la facture', reply_to_emails: [] });
    }
    if (url.pathname === '/api/email/messages') {
      return Response.json({ nextPageToken: null, messages: [{
        id: 'INBOX::41', subject: 'Facture reçue', from: 'Camille <camille@example.test>',
        date: '2026-11-29T08:00:00Z', labelIds: ['INBOX'], is_read: true, is_starred: false,
      }] });
    }
    return new Response(null, { status: 404 });
  });
}

const ligne = () => screen.getByRole('button', { name: (nom) => nom.includes('Facture reçue') && !nom.startsWith('Supprimer') });

async function ouvrirLeMessage() {
  simulerMoteur();
  render(<EmailPanel standalone />);
  await screen.findByText('Facture reçue');
  ligne().focus();
  fireEvent.click(ligne());
  expect(await screen.findByText('Détail de la facture')).toBeVisible();
}

beforeEach(() => {
  apiFetch.mockReset();
  _clearEscapeHandlers();
  useEmailStore.setState(useEmailStore.getInitialState(), true);
});

describe('Q2 : Échap dans un message ouvert', () => {
  it('le premier Échap revient à la liste et rend le focus au message', async () => {
    await ouvrirLeMessage();
    expect(screen.getByRole('button', { name: 'Revenir à la liste des messages' })).toHaveFocus();
    let consomme = false;
    act(() => { consomme = runTopEscapeHandler(); });
    expect(consomme).toBe(true);
    expect(useEmailStore.getState().currentMessageId).toBeNull();
    expect(screen.queryByText('Détail de la facture')).toBeNull();
    expect(ligne()).toHaveFocus();
  });

  it('le second Échap n’est plus retenu : la coque ferme le volet', async () => {
    await ouvrirLeMessage();
    act(() => { runTopEscapeHandler(); });
    let consomme = true;
    act(() => { consomme = runTopEscapeHandler(); });
    expect(consomme).toBe(false);
  });

  it('sans message ouvert, Échap n’est pas retenu', async () => {
    simulerMoteur();
    render(<EmailPanel standalone />);
    await screen.findByText('Facture reçue');
    expect(runTopEscapeHandler()).toBe(false);
  });

  it('une fenêtre posée par-dessus garde son Échap : le retour décline', async () => {
    await ouvrirLeMessage();
    const fenetre = document.createElement('div');
    fenetre.setAttribute('role', 'dialog');
    const champ = document.createElement('input');
    fenetre.append(champ);
    document.body.append(fenetre);
    champ.focus();
    let consomme = true;
    act(() => { consomme = runTopEscapeHandler(); });
    expect(consomme).toBe(false);
    expect(useEmailStore.getState().currentMessageId).toBe('INBOX::41');
    fenetre.remove();
  });
});
