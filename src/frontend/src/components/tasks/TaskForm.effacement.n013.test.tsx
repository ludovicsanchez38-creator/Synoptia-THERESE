import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { Task, UpdateTaskRequest } from '../../services/api';
import { useTaskStore } from '../../stores/taskStore';
import { TaskForm } from './TaskForm';

const { updateTask } = vi.hoisted(() => ({ updateTask: vi.fn() }));
vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  listProjects: vi.fn().mockResolvedValue([]),
  listContacts: vi.fn().mockResolvedValue([]),
  updateTask,
}));

const tâche: Task = {
  id: 't1',
  title: 'Vérifier la maquette',
  description: 'Remettre la version papier',
  status: 'todo',
  priority: 'medium',
  due_date: '2026-12-09T00:00:00',
  project_id: null,
  contact_id: null,
  tags: ['maquette', 'client'],
  completed_at: null,
  created_at: '2026-11-27T13:00:00',
  updated_at: '2026-11-27T13:00:00',
};

beforeEach(() => {
  updateTask.mockReset();
  updateTask.mockImplementation(async (_id: string, modification: UpdateTaskRequest) => ({
    ...tâche,
    ...modification,
  }));
  useTaskStore.setState({ tasks: [tâche], currentTaskId: tâche.id, isTaskFormOpen: true });
});

it.each([
  ['Description', 'description', 'Remettre la version papier'],
  ['Date limite', 'due_date', '2026-12-09'],
  ['Tags', 'tags', 'maquette, client'],
] as const)('efface le champ %s en modification', async (libellé, champ, ancienneValeur) => {
  render(<TaskForm />);
  const saisie = screen.getByLabelText(libellé);
  expect(saisie).toHaveValue(ancienneValeur);
  fireEvent.change(saisie, { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(updateTask).toHaveBeenCalledOnce());
  expect(updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({ [champ]: null }));
  await waitFor(() => expect(useTaskStore.getState().tasks[0][champ]).toBeNull());
});

it('transmet encore les valeurs conservées dans le formulaire', async () => {
  render(<TaskForm />);
  fireEvent.change(screen.getByPlaceholderText('Titre de la tâche'), { target: { value: 'Vérifier la maquette finale' } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    title: 'Vérifier la maquette finale',
    description: tâche.description,
    due_date: '2026-12-09T00:00:00Z',
    tags: tâche.tags,
  })));
});

it.each([
  '2026-12-09T09:15:00',
  '2026-12-09T00:00:00.450',
])('préserve l’échéance horaire %s quand seul le titre change', async (échéance) => {
  const tâcheHoraire = { ...tâche, due_date: échéance };
  updateTask.mockImplementation(async (_: string, modification: UpdateTaskRequest) => ({
    ...tâcheHoraire,
    ...modification,
  }));
  useTaskStore.setState({ tasks: [tâcheHoraire] });

  render(<TaskForm />);
  expect(screen.getByLabelText('Date limite')).toHaveValue('2026-12-09');
  fireEvent.change(screen.getByPlaceholderText('Titre de la tâche'), {
    target: { value: 'Vérifier la maquette finale' },
  });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(useTaskStore.getState().tasks[0].title).toBe('Vérifier la maquette finale'));
  expect(useTaskStore.getState().tasks[0].due_date).toBe(échéance);
});

it.each([
  ['', null],
  ['2026-12-11', '2026-12-11T00:00:00Z'],
])('applique la modification explicite de la date limite « %s »', async (valeur, dueDate) => {
  useTaskStore.setState({ tasks: [{ ...tâche, due_date: '2026-12-09T09:15:00' }] });

  render(<TaskForm />);
  const saisie = screen.getByLabelText('Date limite');
  expect(saisie).toHaveValue('2026-12-09');
  fireEvent.change(saisie, { target: { value: valeur } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    due_date: dueDate,
  })));
});
