import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { maskContact } from '../../lib/demoMask';
import type { Contact, Task, UpdateTaskRequest } from '../../services/api';
import { useContactsStore } from '../../stores/contactsStore';
import { useDemoStore } from '../../stores/demoStore';
import { useTaskStore } from '../../stores/taskStore';
import { TaskForm } from './TaskForm';

const api = vi.hoisted(() => ({
  getContact: vi.fn(),
  listProjects: vi.fn(),
  updateTask: vi.fn(),
}));

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...api,
}));

const contactLié: Contact = {
  id: 'c-ancien',
  first_name: 'Camille',
  last_name: 'des Épreuves',
  company: null,
  email: null,
  phone: null,
  address: null,
  notes: null,
  tags: null,
  stage: 'discovery',
  score: 0,
  source: null,
  last_interaction: null,
  created_at: '2026-11-15T08:00:00',
  updated_at: '2026-11-15T08:00:00',
};
const contactRécent: Contact = {
  ...contactLié,
  id: 'c-recent',
  first_name: 'Dominique',
  last_name: 'du Banc',
  updated_at: '2026-11-28T08:00:00',
};
const tâche: Task = {
  id: 't1',
  title: 'Relancer les épreuves',
  description: null,
  status: 'todo',
  priority: 'medium',
  due_date: null,
  project_id: null,
  contact_id: contactLié.id,
  tags: null,
  completed_at: null,
  created_at: '2026-11-28T13:00:00',
  updated_at: '2026-11-28T13:00:00',
};

beforeEach(() => {
  Object.values(api).forEach((mock) => mock.mockReset());
  api.listProjects.mockResolvedValue([]);
  api.getContact.mockResolvedValue(contactLié);
  api.updateTask.mockImplementation(async (_id: string, modification: UpdateTaskRequest) => ({
    ...tâche,
    ...modification,
  }));
  useContactsStore.setState({ loaded: true, error: null, contacts: [contactRécent] });
  useTaskStore.setState({ tasks: [tâche], currentTaskId: tâche.id, isTaskFormOpen: true });
});

it('retrouve la personne liée et permet de revenir à ce choix', async () => {
  render(<TaskForm />);
  const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Contact' });
  const option = await screen.findByRole('option', { name: 'Camille des Épreuves' });

  expect(api.getContact).toHaveBeenCalledWith(contactLié.id);
  expect(champ.selectedOptions[0]).toBe(option);
  fireEvent.change(champ, { target: { value: contactRécent.id } });
  expect(champ).toHaveValue(contactRécent.id);
  fireEvent.change(champ, { target: { value: contactLié.id } });
  expect(champ).toHaveValue(contactLié.id);
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(api.updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    contact_id: contactLié.id,
  })));
});

it('affiche le lien quand la lecture échoue et permet de le détacher', async () => {
  api.getContact.mockRejectedValue(new Error('Fiche momentanément inaccessible'));
  render(<TaskForm />);
  const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Contact' });
  const option = await screen.findByRole('option', { name: 'Contact lié (nom indisponible)' });

  expect(api.getContact).toHaveBeenCalledWith(contactLié.id);
  expect(champ.selectedOptions[0]).toBe(option);
  fireEvent.change(champ, { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));

  await waitFor(() => expect(api.updateTask).toHaveBeenCalledWith(tâche.id, expect.objectContaining({
    contact_id: null,
  })));
});

it('utilise le carnet chargé si la personne y figure déjà', async () => {
  useContactsStore.setState({ contacts: [contactRécent, contactLié] });
  render(<TaskForm />);
  const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Contact' });
  const option = await screen.findByRole('option', { name: 'Camille des Épreuves' });

  expect(champ.selectedOptions[0]).toBe(option);
  expect(api.getContact).not.toHaveBeenCalled();
});

it('masque aussi le nom d’une fiche lue séparément en démonstration', async () => {
  useDemoStore.setState({ enabled: true, replacementMap: new Map() });
  try {
    render(<TaskForm />);
    const champ = screen.getByRole<HTMLSelectElement>('combobox', { name: 'Contact' });
    const pseudonyme = maskContact(contactLié);
    const option = await screen.findByRole('option', {
      name: [pseudonyme.first_name, pseudonyme.last_name].join(' '),
    });

    expect(champ.selectedOptions[0]).toBe(option);
    expect(screen.queryByRole('option', { name: 'Camille des Épreuves' })).toBeNull();
  } finally {
    useDemoStore.setState({ enabled: false, replacementMap: new Map() });
  }
});
