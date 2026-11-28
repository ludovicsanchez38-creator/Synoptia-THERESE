import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { Task } from '../../services/api';
import { sortieRetenueParUneSaisie } from '../../lib/saisieEnCours';
import { useContactsStore } from '../../stores/contactsStore';
import { useTaskStore } from '../../stores/taskStore';
import { TaskForm } from './TaskForm';

const api = vi.hoisted(() => ({
  createTask: vi.fn(),
  listProjects: vi.fn().mockResolvedValue([]),
  updateTask: vi.fn(),
}));

vi.mock('../../services/api', async (original) => ({
  ...(await original<object>()),
  ...api,
}));

const tâche: Task = {
  id: 'tache-1',
  title: 'Relire le devis',
  description: 'Vérifier les conditions',
  status: 'todo',
  priority: 'medium',
  due_date: null,
  project_id: null,
  contact_id: null,
  tags: [],
  completed_at: null,
  created_at: '2026-11-28T12:00:00',
  updated_at: '2026-11-28T12:00:00',
};

beforeEach(() => {
  api.createTask.mockReset();
  api.updateTask.mockReset();
  useTaskStore.setState({ tasks: [tâche], currentTaskId: tâche.id, isTaskFormOpen: true });
  useContactsStore.setState({ contacts: [], loaded: true, error: null });
});

it('retient la saisie et sa sortie jusqu’à la confirmation de la modification', async () => {
  let confirmer!: (valeur: Task) => void;
  api.updateTask.mockReturnValue(new Promise<Task>((résoudre) => { confirmer = résoudre; }));
  render(<TaskForm />);
  const titre = screen.getByPlaceholderText('Titre de la tâche');
  const nouveauTitre = 'Transmettre le devis';
  fireEvent.change(titre, { target: { value: nouveauTitre } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  expect(api.updateTask).toHaveBeenCalledTimes(1);
  expect(titre).toBeDisabled();
  expect(screen.getByRole('textbox', { name: 'Description' })).toBeDisabled();
  expect(screen.getByRole('combobox', { name: 'Priorité' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Retour' })).toBeDisabled();
  expect(sortieRetenueParUneSaisie()).toBe(true);
  expect(screen.queryByText('Abandonner les modifications ?')).not.toBeInTheDocument();

  confirmer({ ...tâche, title: nouveauTitre });
  await screen.findByRole('button', { name: /^Enregistrer$/ });
  expect(useTaskStore.getState().isTaskFormOpen).toBe(false);
});

it('réactive la création après un refus et conserve les valeurs soumises', async () => {
  useTaskStore.setState({ currentTaskId: null });
  let refuser!: (erreur: Error) => void;
  api.createTask.mockReturnValueOnce(new Promise<Task>((_résoudre, rejeter) => { refuser = rejeter; }));
  api.createTask.mockResolvedValueOnce({ ...tâche, id: 'tache-2', title: 'Vérifier le bon à tirer' });
  render(<TaskForm />);
  const titre = screen.getByPlaceholderText('Titre de la tâche');
  fireEvent.change(titre, { target: { value: 'Vérifier le bon à tirer' } });
  fireEvent.keyDown(titre, { key: 'Enter' });

  expect(titre).toBeDisabled();
  refuser(new Error('Le moteur de test a refusé la création.'));
  await screen.findByText('Le moteur de test a refusé la création.');
  expect(titre).toBeEnabled();
  expect(titre).toHaveValue('Vérifier le bon à tirer');
  expect(useTaskStore.getState().isTaskFormOpen).toBe(true);

  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));
  await screen.findByRole('button', { name: /^Enregistrer$/ });
  expect(api.createTask).toHaveBeenCalledTimes(2);
  expect(api.createTask).toHaveBeenLastCalledWith(expect.objectContaining({ title: 'Vérifier le bon à tirer' }));
  expect(useTaskStore.getState().isTaskFormOpen).toBe(false);
});
