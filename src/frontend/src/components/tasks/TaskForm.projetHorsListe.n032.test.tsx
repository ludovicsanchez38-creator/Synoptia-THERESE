import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { maskProject } from '../../lib/demoMask';
import type { Task, UpdateTaskRequest } from '../../services/api';
import { useContactsStore } from '../../stores/contactsStore';
import { useDemoStore } from '../../stores/demoStore';
import { useTaskStore } from '../../stores/taskStore';
import { TaskForm } from './TaskForm';

const api = vi.hoisted(() => ({
  getProject: vi.fn(),
  listProjects: vi.fn(),
  updateTask: vi.fn(),
}));

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...api,
}));

const projetAncien = { id: 'p-ancien', name: 'Maquettes du marché' };
const projetRécent = { id: 'p-recent', name: 'Nouvelle vitrine' };
const tâche: Task = {
  id: 't1',
  title: 'Relire la maquette',
  description: null,
  status: 'todo',
  priority: 'medium',
  due_date: null,
  project_id: projetAncien.id,
  contact_id: null,
  tags: null,
  completed_at: null,
  created_at: '2026-11-27T13:00:00',
  updated_at: '2026-11-27T13:00:00',
};

beforeEach(() => {
  Object.values(api).forEach((mock) => mock.mockReset());
  api.listProjects.mockResolvedValue([projetRécent]);
  api.getProject.mockResolvedValue(projetAncien);
  api.updateTask.mockImplementation(async (_id: string, modification: UpdateTaskRequest) => ({
    ...tâche,
    ...modification,
  }));
  useContactsStore.setState({ loaded: true, contacts: [] });
  useTaskStore.setState({ tasks: [tâche], currentTaskId: tâche.id, isTaskFormOpen: true });
});

it('affiche le projet lié hors de la première page et permet de revenir à ce choix', async () => {
  render(<TaskForm />);
  const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Projet lié' });
  await screen.findByRole('option', { name: projetAncien.name });

  expect(api.getProject).toHaveBeenCalledWith(projetAncien.id);
  expect(champ).toHaveValue(projetAncien.id);
  fireEvent.change(champ, { target: { value: projetRécent.id } });
  expect(champ).toHaveValue(projetRécent.id);
  fireEvent.change(champ, { target: { value: projetAncien.id } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(api.updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    project_id: projetAncien.id,
  })));
});

it('signale un nom illisible tout en permettant de détacher le projet', async () => {
  api.listProjects.mockRejectedValue(new Error('Liste indisponible'));
  api.getProject.mockRejectedValue(new Error('Projet indisponible'));
  render(<TaskForm />);
  const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Projet lié' });

  await waitFor(() => expect(api.getProject).toHaveBeenCalledWith(projetAncien.id));
  expect(champ.selectedOptions[0]).toHaveTextContent('Projet lié (nom indisponible)');
  expect(champ).toHaveValue(projetAncien.id);
  fireEvent.change(champ, { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(api.updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    project_id: null,
  })));
});

it('utilise la première page quand elle contient le projet lié', async () => {
  api.listProjects.mockResolvedValue([projetAncien, projetRécent]);
  render(<TaskForm />);
  const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Projet lié' });
  await screen.findByRole('option', { name: projetAncien.name });

  expect(champ.selectedOptions[0]).toHaveTextContent(projetAncien.name);
  expect(api.getProject).not.toHaveBeenCalled();
});

it('masque aussi le nom du projet lu séparément pendant une démonstration', async () => {
  useDemoStore.setState({ enabled: true, replacementMap: new Map() });
  try {
    render(<TaskForm />);
    const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Projet lié' });
    const pseudonyme = maskProject(projetAncien).name;
    await screen.findByRole('option', { name: pseudonyme });
    expect(champ.selectedOptions[0]).toHaveTextContent(pseudonyme);
    expect(screen.queryByRole('option', { name: projetAncien.name })).toBeNull();
  } finally {
    useDemoStore.setState({ enabled: false, replacementMap: new Map() });
  }
});
