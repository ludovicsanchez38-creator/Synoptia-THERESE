/** 0.93 : après un envoi, l'écran dit ce qu'il a constaté et propose d'attendre la réponse. */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import { useEmailStore, type DernierEnvoi } from '../../stores/emailStore';
import { RecuDuDernierEnvoi } from './RecuDuDernierEnvoi';

vi.mock('../../services/api/core', async (original) => ({
  ...(await original<typeof import('../../services/api/core')>()), request: vi.fn(),
}));

const envoi: DernierEnvoi = {
  cle: 'e1', accountId: 'atelier', destinataires: ['client@example.test'], objet: 'Devis', messageId: 'Sent::1',
  depuis: '2026-12-21T21:00:00.000Z',
};
const message = {
  account_id: 'atelier', compte: 'atelier@example.test', message_id: 'Sent::1', message_rfc: '<a@example.test>',
  objet: 'Devis', destinataires: ['client@example.test'], date: '2026-12-21T21:02:00Z', quand: 'lundi 21 décembre à 22 h 02',
};
const corps = (rang: number) => JSON.parse(String(vi.mocked(request).mock.calls[rang][1]?.body));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date('2026-12-21T21:03:00Z') });
  vi.mocked(request).mockReset();
  useEmailStore.setState(useEmailStore.getInitialState(), true);
  useEmailStore.setState({ dernierEnvoi: envoi, accounts: [
    { id: 'atelier', email: 'atelier@example.test', provider: 'imap', scopes: [], created_at: '', last_sync: null },
  ] });
});
afterEach(() => vi.useRealTimers());

it('dit le mail retrouvé puis suit sa réponse jusqu’au vendredi en un clic', async () => {
  vi.mocked(request).mockResolvedValueOnce({ etat: 'retrouve', message }).mockResolvedValueOnce({
    id: 's1', echeance_en_clair: 'vendredi 25 décembre à 9 h',
  });
  render(<RecuDuDernierEnvoi envoi={envoi} />);
  expect(await screen.findByText('Retrouvé dans tes messages envoyés, lundi 21 décembre à 22 h 02.')).toBeVisible();
  expect(corps(0)).toMatchObject({ account_id: 'atelier', message_id: 'Sent::1', depuis: envoi.depuis });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'vendredi 25 décembre' })); });
  expect(corps(1)).toEqual({
    account_id: 'atelier', message_id: 'Sent::1', message_rfc: '<a@example.test>', echeance: '2026-12-25',
  });
  expect(screen.getByText(/je regarde ta boîte vendredi 25 décembre à 9 h/)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Annuler le suivi' })).toBeEnabled();
});

it('insiste deux fois avant de dire que la copie manque, sans prétendre que le mail est parti', async () => {
  vi.mocked(request).mockResolvedValue({ etat: 'absent', message: null });
  render(<RecuDuDernierEnvoi envoi={envoi} />);
  await act(async () => { await vi.advanceTimersByTimeAsync(8_000); });
  expect(request).toHaveBeenCalledTimes(3);
  expect(screen.getByText(/je n’en trouve pas de copie/)).toBeVisible();
  expect(screen.queryByText(/Me prévenir/)).toBeNull();
  expect(screen.getByRole('button', { name: 'Vérifier de nouveau' })).toBeEnabled();
});

it('un mail renvoyé par le serveur se lit « non remis »', async () => {
  vi.mocked(request).mockResolvedValue({ etat: 'non_remis', message });
  render(<RecuDuDernierEnvoi envoi={envoi} />);
  expect(await screen.findByText(/n’a pas été remis/)).toBeVisible();
});

it('se ferme d’un geste', async () => {
  vi.mocked(request).mockResolvedValue({ etat: 'retrouve', message });
  render(<RecuDuDernierEnvoi envoi={envoi} />);
  await screen.findByText(/Retrouvé/);
  fireEvent.click(screen.getByRole('button', { name: 'Fermer le reçu de l’envoi' }));
  await waitFor(() => expect(useEmailStore.getState().dernierEnvoi).toBeNull());
});

it.each([
  { destinataires: ['karim@example.test', 'paul@example.inconnu'], titre: 'Mail envoyé à karim@example.test' },
  { destinataires: ['paul@example.inconnu'], titre: 'Mail envoyé en copie seulement' },
])('nomme l’adresse que le serveur a refusée ($titre)', async ({ destinataires, titre }) => {
  vi.mocked(request).mockResolvedValue({ etat: 'retrouve', message });
  render(<RecuDuDernierEnvoi envoi={{ ...envoi, destinataires, refusees: ['paul@example.inconnu'] }} />);
  expect(await screen.findByText(titre)).toBeVisible();
  expect(screen.getByRole('alert')).toHaveTextContent('Refusé par le serveur : paul@example.inconnu. Cette personne n’a rien reçu.');
  expect(screen.queryByRole('button', { name: 'Vérifier de nouveau' })).toBeNull();
});
