import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import { request } from '../../services/api/core';
import { useEmailStore } from '../../stores/emailStore';
import { EmailPanel } from './EmailPanel';

vi.mock('../../services/api', () => ({ getEmailAuthStatus: vi.fn(), listEmailLabels: vi.fn(), sendEmail: vi.fn() }));
vi.mock('../../services/api/core', async (original) => ({
  ...(await original<typeof import('../../services/api/core')>()), request: vi.fn(),
}));
vi.mock('./EmailList', () => ({ EmailList: () => null }));
vi.mock('./EmailDetail', () => ({ EmailDetail: () => null }));
vi.mock('./EmailCompose', () => ({ EmailCompose: () => <h3>Composeur de courrier</h3> }));

const comptes: api.EmailAccount[] = ['atelier', 'bureau'].map((id) => ({
  id, email: `${id}@example.test`, provider: 'imap', scopes: [],
  created_at: '2026-11-29', last_sync: null,
}));
const chemin = '/api/email/en-attente';
const brouillon = {
  id: `relance-locale:${'a'.repeat(64)}`, account_id: 'bureau', subject: 'Re: Visite client',
  to_emails: ['client@example.test'], cc_emails: [], bcc_emails: [], body_plain: 'Bonjour,', body_html: null,
};
let actif: boolean;

beforeEach(() => {
  vi.resetAllMocks();
  actif = false;
  useEmailStore.setState(useEmailStore.getInitialState(), true);
  useEmailStore.setState({ accounts: comptes, currentAccountId: 'atelier' });
  vi.mocked(api.getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: comptes });
  vi.mocked(api.listEmailLabels).mockResolvedValue([]);
  vi.mocked(request).mockImplementation(async (route, options) => {
    if (route === `${chemin}/reglages`) {
      if (options?.method === 'PUT') actif = JSON.parse(String(options.body)).actif;
      return { actif, heure: '09:00', delai_jours: 3, alias: [] };
    }
    if (route === `${chemin}/brouillons`) return [];
    if (route === `${chemin}/traiter`) return null;
    if (route === `${chemin}/brouillon`) return brouillon;
    if (route !== chemin || !actif) throw new Error('Relève inattendue');
    const commun = { compte_id: 'bureau', compte: comptes[1].email, correspondants: ['client@example.test'], date: '2026-11-27T09:00:00Z' };
    return {
      envoyes: [{ ...commun, id: 'suivi-1', message_id: 'Sent::42', objet: 'Visite client' }],
      recus: [{ ...commun, id: 'suivi-2', message_id: '42', objet: 'Retour de l’atelier' }],
      comptes_incomplets: [], comptes_indisponibles: [], limite_par_dossier: 50, horizon_jours: 90,
    };
  });
});

async function ouvrir() {
  render(<EmailPanel standalone />);
  const bouton = await screen.findByRole('button', { name: 'En attente' });
  await act(async () => { fireEvent.click(bouton); });
  return within(screen.getByRole('dialog', { name: 'En attente' }));
}

it('attend l’activation avant toute relève, puis montre les deux listes et le geste Traité', async () => {
  const dialogue = await ouvrir();
  const activation = await dialogue.findByRole('checkbox', { name: 'Activer le rendez-vous courrier' });
  expect(activation).not.toBeChecked();
  expect(vi.mocked(request).mock.calls.some(([route]) => route === chemin)).toBe(false);
  fireEvent.click(activation);
  await act(async () => { fireEvent.click(dialogue.getByRole('button', { name: 'Enregistrer les paramètres' })); });
  const recus = within(await dialogue.findByRole('region', { name: 'Reçus auxquels répondre' }));
  expect(recus.getByText('Retour de l’atelier')).toBeVisible();
  expect(within(dialogue.getByRole('region', { name: 'Envoyés sans réponse' })).getByText('Visite client')).toBeVisible();
  await act(async () => { fireEvent.click(recus.getByRole('button', { name: 'Traité' })); });
  await waitFor(() => expect(recus.queryByText('Retour de l’atelier')).not.toBeInTheDocument());
  expect(request).toHaveBeenCalledWith(`${chemin}/traiter`, expect.objectContaining({ method: 'POST' }));
  expect(api.sendEmail).not.toHaveBeenCalled();
});

it('ouvre le brouillon local dans le composeur du bon compte sans appeler Envoyer', async () => {
  actif = true;
  const dialogue = await ouvrir();
  const sortants = within(await dialogue.findByRole('region', { name: 'Envoyés sans réponse' }));
  await act(async () => { fireEvent.click(sortants.getByRole('button', { name: 'Préparer la relance' })); });
  expect(await screen.findByRole('heading', { name: 'Composeur de courrier' })).toBeVisible();
  expect(useEmailStore.getState()).toMatchObject({
    currentAccountId: 'bureau', editingDraftId: brouillon.id, draftRecipients: ['client@example.test'],
    draftSubject: 'Re: Visite client', draftBody: 'Bonjour,',
  });
  expect(api.sendEmail).not.toHaveBeenCalled();
});
