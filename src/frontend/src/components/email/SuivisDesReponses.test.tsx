/** 0.93 : retrouver ce qui attend une réponse, reporter, arrêter, relire la relance. */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import type { SuiviReponse } from '../../services/api/suiviReponses';
import { SuivisDesReponses } from './SuivisDesReponses';

vi.mock('../../services/api/core', async (original) => ({
  ...(await original<typeof import('../../services/api/core')>()), request: vi.fn(),
}));

const base: SuiviReponse = {
  id: 's1', statut: 'pending', issue: null, detail: null, echeance: '2026-12-25',
  echeance_en_clair: 'vendredi 25 décembre à 9 h', objet: 'Devis buffet', destinataires: ['client@example.test'],
  account_id: 'atelier', message_id: 'Sent::1',
};
let suivis: SuiviReponse[];
let relance: () => unknown;

beforeEach(() => {
  suivis = [base];
  relance = () => ({ id: 'relance-locale:x' });
  vi.mocked(request).mockReset();
  vi.mocked(request).mockImplementation(async (route, options) => {
    if (route === '/api/email/suivis') return suivis;
    if (route === '/api/email/suivis/s1/relance') return relance();
    if (route === '/api/email/suivis/s1' && options?.method === 'DELETE') { suivis = []; return { arrete: true }; }
    if (route === '/api/email/suivis/s1' && options?.method === 'PUT') return base;
    if (route === '/api/email/envois/recents') return { branche: true, indisponibles: [], envois: [{
      account_id: 'atelier', compte: 'a', message_id: 'Sent::9', message_rfc: '<z@example.test>', objet: 'Planning',
      destinataires: ['equipe@example.test'], date: null, quand: 'lundi 21 décembre à 10 h',
    }] };
    throw new Error(`Route inattendue ${String(route)}`);
  });
});

it('dit quand la boîte sera regardée et arrête d’un geste', async () => {
  render(<SuivisDesReponses onOuvrirBrouillon={() => true} />);
  const ligne = within(await screen.findByTestId('suivi-reponse'));
  expect(ligne.getByText('Je regarde ta boîte vendredi 25 décembre à 9 h.')).toBeVisible();
  expect(ligne.queryByRole('button', { name: 'Relire la relance' })).toBeNull();
  await act(async () => { fireEvent.click(ligne.getByRole('button', { name: 'Ne plus suivre' })); });
  expect(await screen.findByText(/Aucun mail suivi/)).toBeVisible();
});

it('sans réponse, ouvre la relance à relire et n’envoie rien', async () => {
  suivis = [{ ...base, issue: 'sans_reponse' }];
  const ouvrir = vi.fn(() => true);
  render(<SuivisDesReponses suiviDemande="s1" onOuvrirBrouillon={ouvrir} />);
  const bouton = await screen.findByRole('button', { name: 'Relire la relance' });
  // Le focus se pose après l'affichage : sur une machine chargée, le bouton arrive avant lui.
  await waitFor(() => expect(screen.getByTestId('suivi-reponse')).toHaveFocus());
  await act(async () => { fireEvent.click(bouton); });
  expect(ouvrir).toHaveBeenCalledWith({ id: 'relance-locale:x' });
  expect(vi.mocked(request).mock.calls.some(([route]) => String(route).includes('/messages'))).toBe(false);
});

it('une réponse arrivée entre-temps se dit et la liste se relit', async () => {
  suivis = [{ ...base, issue: 'sans_reponse' }];
  relance = () => {
    suivis = [{ ...base, statut: 'done', issue: 'repondu', detail: 'Mme Garcia t’a répondu ce matin.' }];
    throw new Error('Mme Garcia t’a répondu ce matin.');
  };
  render(<SuivisDesReponses onOuvrirBrouillon={() => true} />);
  const bouton = await screen.findByRole('button', { name: 'Relire la relance' });
  await act(async () => { fireEvent.click(bouton); });
  expect(screen.getByRole('alert')).toHaveTextContent('t’a répondu');
  expect(await screen.findByText('Réponse reçue')).toBeVisible();
});

it('suit un mail choisi parmi les derniers envoyés', async () => {
  suivis = [];
  render(<SuivisDesReponses onOuvrirBrouillon={() => true} />);
  const suivre = await screen.findByRole('button', { name: 'Suivre un mail envoyé' });
  await act(async () => { fireEvent.click(suivre); });
  fireEvent.click(screen.getByRole('button', { name: /Planning/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Autre date' }));
  fireEvent.change(screen.getByLabelText('Autre date'), { target: { value: '2027-01-15' } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Valider' })); });
  await waitFor(() => expect(request).toHaveBeenCalledWith('/api/email/suivis', expect.objectContaining({ method: 'POST' })));
  const pose = vi.mocked(request).mock.calls.find(([, options]) => options?.method === 'POST');
  expect(JSON.parse(String(pose?.[1]?.body))).toMatchObject({ message_id: 'Sent::9', echeance: '2027-01-15' });
});
