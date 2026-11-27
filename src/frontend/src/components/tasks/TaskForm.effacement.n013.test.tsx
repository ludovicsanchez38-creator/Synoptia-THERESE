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
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer', exact: true }));

  await waitFor(() => expect(updateTask).toHaveBeenCalledOnce());
  expect(updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({ [champ]: null }));
  await waitFor(() => expect(useTaskStore.getState().tasks[0][champ]).toBeNull());
});

it('transmet encore les valeurs conservées dans le formulaire', async () => {
  render(<TaskForm />);
  fireEvent.change(screen.getByPlaceholderText('Titre de la tâche'), { target: { value: 'Vérifier la maquette finale' } });
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer', exact: true }));

  await waitFor(() => expect(updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    title: 'Vérifier la maquette finale',
    description: tâche.description,
    due_date: '2026-12-09T00:00:00Z',
    tags: tâche.tags,
  })));
});
