import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { listActivities, type ActivityResponse } from '../../services/api';
import { useCRMStore } from '../../stores/crmStore';
import { useContactsStore } from '../../stores/contactsStore';
import { CRMPanel } from './CRMPanel';

vi.mock('../../services/api', async (importOriginal) => {
  const api = await importOriginal<typeof import('../../services/api')>();
  return { ...api, listProjects: vi.fn().mockResolvedValue([]), listActivities: vi.fn() };
});

vi.mock('../../services/api/memory', async (importOriginal) => {
  const api = await importOriginal<typeof import('../../services/api/memory')>();
  return { ...api, listContacts: vi.fn().mockResolvedValue([]) };
});

const lectures = vi.mocked(listActivities);

function activité(type: string, title: string): ActivityResponse {
  return {
    id: title, type, title, contact_id: null, description: null, extra_data: null,
    created_at: '2026-11-28T09:00:00Z',
  };
}

function cliquer(nom: string) {
  fireEvent.click(screen.getByRole('button', { name: nom }));
}

beforeEach(() => {
  lectures.mockReset();
  useCRMStore.setState({ activeTab: 'activities', projects: [] });
  useContactsStore.setState({ contacts: [], selectedContactId: null, truncated: false });
});

it('retrouve un appel plus ancien que les cent dernières activités du fil commun', async () => {
  const récent = 'Note de suivi récente 1';
  const ancien = 'Appel de validation de la semaine dernière';
  const historique = [
    ...Array.from({ length: 100 }, (_, index) => activité('note', 'Note de suivi récente ' + (index + 1))),
    activité('call', ancien),
  ];
  lectures.mockImplementation(async ({ type, limit }) =>
    historique.filter(entrée => !type || entrée.type === type).slice(0, limit));

  render(<CRMPanel standalone />);
  await screen.findByRole('heading', { name: récent });
  expect(screen.queryByRole('heading', { name: ancien })).toBeNull();

  cliquer('Appel');
  expect(await screen.findByRole('heading', { name: ancien })).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: récent })).toBeNull();
  expect(lectures).toHaveBeenLastCalledWith({ limit: 100, type: 'call' });

  cliquer('Tous');
  expect(await screen.findByRole('heading', { name: récent })).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: ancien })).toBeNull();
  expect(lectures).toHaveBeenLastCalledWith({ limit: 100 });
});

it('relit le filtre sélectionné après une erreur et écarte le résultat précédent arrivé hors ordre', async () => {
  let livrerAppels!: (résultat: ActivityResponse[]) => void;
  const appels = new Promise<ActivityResponse[]>(resolve => { livrerAppels = resolve; });
  lectures
    .mockResolvedValueOnce([activité('call', 'Appel dans le fil initial')])
    .mockReturnValueOnce(appels)
    .mockRejectedValueOnce(new Error('Service indisponible'))
    .mockResolvedValueOnce([activité('email', 'E-mail de confirmation')]);

  render(<CRMPanel standalone />);
  await screen.findByRole('heading', { name: 'Appel dans le fil initial' });
  cliquer('Appel');
  await waitFor(() => expect(lectures).toHaveBeenLastCalledWith({ limit: 100, type: 'call' }));
  expect(screen.getByRole('status')).toHaveTextContent('Chargement des activités');
  expect(screen.queryByRole('heading', { name: 'Appel dans le fil initial' })).toBeNull();

  cliquer('E-mail');
  expect(await screen.findByRole('alert')).toHaveTextContent('Les activités n’ont pas pu être lues');
  expect(screen.queryByTestId('crm-activites-vide')).toBeNull();
  cliquer('Réessayer');
  expect(await screen.findByRole('heading', { name: 'E-mail de confirmation' })).toBeInTheDocument();
  expect(lectures).toHaveBeenLastCalledWith({ limit: 100, type: 'email' });

  await act(async () => livrerAppels([activité('call', 'Appel livré en retard')]));
  expect(screen.queryByRole('heading', { name: 'Appel livré en retard' })).toBeNull();
  expect(screen.getByRole('heading', { name: 'E-mail de confirmation' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'E-mail' })).toHaveAttribute('aria-pressed', 'true');
});
