import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import type { Task } from '../../services/api';
import { useTaskStore } from '../../stores/taskStore';
import { TasksPanel } from './TasksPanel';

const api = vi.hoisted(() => ({
  createTask: vi.fn(),
  listProjects: vi.fn(),
  listTasks: vi.fn(),
  listContacts: vi.fn(),
  updateTask: vi.fn(),
}));

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...api,
}));

const dossier = { id: 'p-maquette', name: 'Maquette' };
const tache: Task = {
  id: 't-maquette',
  title: 'Envoyer la maquette',
  description: null,
  status: 'todo',
  priority: 'high',
  due_date: null,
  project_id: dossier.id,
  contact_id: null,
  tags: ['client'],
  completed_at: null,
  created_at: '2026-11-27T13:00:00',
  updated_at: '2026-11-27T13:00:00',
};

beforeEach(() => {
  Object.values(api).forEach((mock) => mock.mockReset());
  useTaskStore.setState({
    tasks: [], currentTaskId: null, isTaskFormOpen: false, viewMode: 'list', draftTask: {},
    filterStatus: null, filterPriority: null, filterProjectId: null, filterTag: null,
    searchQuery: '', filtresRetires: null,
  });
  let enregistrees = [tache];
  api.listProjects.mockResolvedValue([dossier]);
  api.listContacts.mockResolvedValue([]);
  api.listTasks.mockImplementation(async (filtres: Partial<Task>) =>
    enregistrees.filter((t) => Object.entries(filtres).every(([champ, valeur]) =>
      t[champ as keyof Task] === valeur)),
  );
  api.updateTask.mockImplementation(async (_id: string, modification: Partial<Task>) => {
    const modifiee = { ...tache, ...modification };
    enregistrees = [modifiee];
    return modifiee;
  });
  api.createTask.mockImplementation(async (creation: Partial<Task>) => {
    const creee = { ...tache, project_id: null, ...creation, id: 't-nouvelle' };
    enregistrees = [...enregistrees, creee];
    return creee;
  });
});

const afficherLesFiltres = () =>
  fireEvent.click(screen.getByRole('button', { name: 'Filtrer les tâches' }));
const boutonEnregistrer = { name: /^Enregistrer$/ };

it.each([
  ['étiquette', 'client', 'Tags', ''],
  ['statut', 'todo', 'Statut', 'in_progress'],
  ['priorité', 'high', 'Priorité', 'low'],
  ['projet', dossier.id, 'Projet lié', ''],
])('retire une tâche modifiée qui ne correspond plus au filtre par %s', async (filtre, valeur, champ, nouvelleValeur) => {
  render(<TasksPanel standalone />);
  const ouvrir = () => screen.getByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  afficherLesFiltres();
  const selecteur = await screen.findByRole('combobox', { name: `Filtrer par ${filtre}` });
  fireEvent.change(selecteur, { target: { value: valeur } });
  await waitFor(() => expect(api.listTasks).toHaveBeenCalledTimes(2));

  fireEvent.click(ouvrir());
  fireEvent.change(await screen.findByLabelText(champ, { exact: true }), { target: { value: nouvelleValeur } });
  fireEvent.click(screen.getByRole('button', boutonEnregistrer));

  await waitFor(() => expect(screen.queryByRole('button', boutonEnregistrer)).toBeNull());
  expect(api.updateTask).toHaveBeenCalledOnce();
  expect(selecteur).toHaveValue(valeur);
  expect(screen.queryByTestId('task-item')).toBeNull();

  fireEvent.change(selecteur, { target: { value: '' } });
  expect(await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' })).toBeInTheDocument();
});

it('une création hors filtre reste accessible en retirant le filtre', async () => {
  render(<TasksPanel standalone />);
  await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  afficherLesFiltres();
  const selecteur = await screen.findByRole('combobox', { name: 'Filtrer par étiquette' });
  fireEvent.change(selecteur, { target: { value: 'client' } });
  await waitFor(() => expect(api.listTasks).toHaveBeenCalledTimes(2));

  fireEvent.click(screen.getByRole('button', { name: 'Nouvelle tâche' }));
  fireEvent.change(screen.getByPlaceholderText('Titre de la tâche'), { target: { value: 'Vérifier le stock' } });
  fireEvent.click(screen.getByRole('button', boutonEnregistrer));

  await waitFor(() => expect(screen.queryByRole('button', boutonEnregistrer)).toBeNull());
  expect(api.createTask).toHaveBeenCalledOnce();
  expect(screen.queryByRole('button', { name: 'Ouvrir la tâche Vérifier le stock' })).toBeNull();
  expect(screen.getByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' })).toBeInTheDocument();

  fireEvent.change(selecteur, { target: { value: '' } });
  expect(await screen.findByRole('button', { name: 'Ouvrir la tâche Vérifier le stock' })).toBeInTheDocument();
});
