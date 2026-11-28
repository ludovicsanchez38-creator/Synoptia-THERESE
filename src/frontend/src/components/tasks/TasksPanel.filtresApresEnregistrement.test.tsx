import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import type { Task } from '../../services/api';
import { useTaskStore } from '../../stores/taskStore';
import { TasksPanel } from './TasksPanel';

const api = vi.hoisted(() => ({
  createTask: vi.fn(),
  deleteTask: vi.fn(),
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
  api.deleteTask.mockImplementation(async (id: string) => {
    enregistrees = enregistrees.filter((t) => t.id !== id);
  });
});

const afficherLesFiltres = () =>
  fireEvent.click(screen.getByRole('button', { name: 'Filtrer les tâches' }));
const boutonEnregistrer = { name: /^Enregistrer$/ };

function lectureDifferee<T = Task[]>() {
  let resoudre!: (reponse: T) => void;
  let rejeter!: (erreur: Error) => void;
  const promesse = new Promise<T>((resolve, reject) => {
    resoudre = resolve;
    rejeter = reject;
  });
  return { promesse, resoudre, rejeter };
}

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

it.each([false, true])('propose la nouvelle étiquette dès l’enregistrement (filtre actif : %s)', async (filtreActif) => {
  render(<TasksPanel standalone />);
  const nom = { name: 'Ouvrir la tâche Envoyer la maquette' };
  await screen.findByRole('button', nom);
  afficherLesFiltres();
  const selecteur = screen.getByRole('combobox', { name: 'Filtrer par étiquette' });
  if (filtreActif) {
    fireEvent.change(selecteur, { target: { value: 'client' } });
    await waitFor(() => expect(api.listTasks).toHaveBeenCalledTimes(2));
  }

  fireEvent.click(screen.getByRole('button', nom));
  fireEvent.change(await screen.findByLabelText('Tags', { exact: true }), { target: { value: 'révision' } });
  fireEvent.click(screen.getByRole('button', boutonEnregistrer));
  await waitFor(() => expect(screen.queryByRole('button', boutonEnregistrer)).toBeNull());

  expect(screen.getByRole('option', { name: 'révision' })).toBeInTheDocument();
  if (filtreActif) {
    expect(selecteur).toHaveValue('client');
    expect(screen.queryByRole('button', nom)).not.toBeInTheDocument();
  } else {
    expect(screen.queryByRole('option', { name: 'client' })).not.toBeInTheDocument();
  }
  fireEvent.change(selecteur, { target: { value: 'révision' } });
  expect(await screen.findByRole('button', nom)).toBeInTheDocument();
  expect(screen.queryByRole('option', { name: 'client' })).not.toBeInTheDocument();
});

it('retire l’étiquette du sélecteur après la suppression de la dernière tâche qui la porte', async () => {
  render(<TasksPanel standalone />);
  const nom = { name: 'Ouvrir la tâche Envoyer la maquette' };
  await screen.findByRole('button', nom);
  afficherLesFiltres();
  expect(screen.getByRole('option', { name: 'client' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Supprimer la tâche Envoyer la maquette' }));
  fireEvent.click(screen.getByRole('button', { name: 'Supprimer définitivement' }));

  await waitFor(() => expect(screen.queryByRole('button', nom)).not.toBeInTheDocument());
  expect(screen.queryByRole('combobox', { name: 'Filtrer par étiquette' })).not.toBeInTheDocument();
});

it.each([
  ['list', 'Ouvrir la tâche Envoyer la maquette', 'priorité', 'Priorité', 'low', { priority: 'low' }],
  ['kanban', tache.title, 'statut', 'Statut', 'in_progress', { status: 'in_progress' }],
] as const)('réaffiche une tâche modifiée qui rejoint le filtre actif en vue %s',
  async (viewMode, nom, filtre, champ, valeur, modification) => {
    useTaskStore.setState({ viewMode });
    render(<TasksPanel standalone />);
    afficherLesFiltres();
    fireEvent.click(await screen.findByRole('button', { name: nom }));
    const titre = await screen.findByPlaceholderText('Titre de la tâche');
    expect(titre).toHaveValue(tache.title);

    const selecteur = screen.getByRole('combobox', { name: `Filtrer par ${filtre}` });
    fireEvent.change(selecteur, { target: { value: valeur } });
    await waitFor(() => expect(useTaskStore.getState().tasks).toEqual([]));
    expect(titre).toHaveValue(tache.title);
    fireEvent.change(screen.getByLabelText(champ, { exact: true }), { target: { value: valeur } });
    fireEvent.click(screen.getByRole('button', boutonEnregistrer));

    await waitFor(() => expect(titre).not.toBeInTheDocument());
    expect(api.updateTask).toHaveBeenCalledExactlyOnceWith(tache.id, expect.objectContaining(modification));
    expect(api.createTask).not.toHaveBeenCalled();
    expect(api.listTasks).toHaveBeenCalledTimes(2);
    expect(selecteur).toHaveValue(valeur);
    expect(screen.queryAllByRole('button', { name: nom })).toHaveLength(1);
    expect(screen.getByText('1 tâche')).toBeInTheDocument();
  });

it.each([
  ['list', 'Ouvrir la tâche Envoyer la maquette', 'Ouvrir la tâche Classer les photos'],
  ['kanban', 'Envoyer la maquette', 'Classer les photos'],
] as const)('affiche le cache qui correspond au filtre pendant et après un échec en vue %s', async (viewMode, incluse, exclue) => {
  const lecture = lectureDifferee();
  const autre: Task = { ...tache, id: 't-photos', title: 'Classer les photos', priority: 'low' };
  api.listTasks.mockResolvedValueOnce([tache, autre]).mockReturnValueOnce(lecture.promesse)
    .mockResolvedValueOnce([tache, autre]);
  useTaskStore.setState({ viewMode });
  render(<TasksPanel standalone />);
  await screen.findByRole('button', { name: exclue });
  afficherLesFiltres();
  const filtre = screen.getByRole('combobox', { name: 'Filtrer par priorité' });
  fireEvent.change(filtre, { target: { value: 'high' } });
  expect(api.listTasks).toHaveBeenLastCalledWith({ priority: 'high' });
  expect(screen.getByRole('button', { name: incluse })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: exclue })).toBeNull();
  expect(screen.getByText('1 tâche')).toBeInTheDocument();

  await act(async () => lecture.rejeter(new Error('Lecture filtrée indisponible')));
  expect(screen.getByText(/Impossible de rafraîchir les tâches/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: incluse })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: exclue })).toBeNull();
  expect(filtre).toHaveValue('high');

  fireEvent.change(filtre, { target: { value: '' } });
  expect(await screen.findByRole('button', { name: exclue })).toBeInTheDocument();
});

it('garde le dernier résultat quand une ancienne lecture arrive après lui', async () => {
  const ancienne = lectureDifferee();
  render(<TasksPanel standalone />);
  await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  afficherLesFiltres();
  const filtre = screen.getByRole('combobox', { name: 'Filtrer par statut' });
  api.listTasks.mockReturnValueOnce(ancienne.promesse).mockResolvedValueOnce([
    { ...tache, title: 'Valider la maquette', status: 'done' },
  ]);

  fireEvent.change(filtre, { target: { value: 'todo' } });
  fireEvent.change(filtre, { target: { value: 'done' } });
  expect(await screen.findByRole('button', { name: 'Ouvrir la tâche Valider la maquette' })).toBeInTheDocument();
  await act(async () => ancienne.resoudre([tache]));

  expect(filtre).toHaveValue('done');
  expect(screen.queryByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' })).toBeNull();
  expect(screen.getByRole('button', { name: 'Ouvrir la tâche Valider la maquette' })).toBeInTheDocument();
});

it('ignore l’échec d’un rafraîchissement dépassé par un nouveau filtre', async () => {
  const ancienne = lectureDifferee();
  render(<TasksPanel standalone />);
  await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  afficherLesFiltres();
  const rafraichir = screen.getByRole('button', { name: 'Rafraîchir les tâches' });
  api.listTasks.mockReturnValueOnce(ancienne.promesse);
  fireEvent.click(rafraichir);
  expect(rafraichir).toHaveAttribute('aria-busy', 'true');

  const filtre = screen.getByRole('combobox', { name: 'Filtrer par priorité' });
  fireEvent.change(filtre, { target: { value: 'low' } });
  await waitFor(() => expect(useTaskStore.getState().tasks).toEqual([]));
  await act(async () => ancienne.rejeter(new Error('Ancienne lecture en échec')));

  expect(screen.queryByText(/Impossible de rafraîchir les tâches/)).toBeNull();
  expect(screen.queryByText(/Liste relue à/)).toBeNull();
  expect(rafraichir).toHaveAttribute('aria-busy', 'false');
});

it('ignore une lecture encore en cours à la fermeture du panneau', async () => {
  const ancienne = lectureDifferee();
  api.listTasks.mockReturnValueOnce(ancienne.promesse);
  const panneau = render(<TasksPanel isOpen />);
  expect(api.listTasks).toHaveBeenCalledOnce();
  panneau.rerender(<TasksPanel isOpen={false} />);
  await act(async () => ancienne.resoudre([tache]));

  expect(useTaskStore.getState().tasks).toEqual([]);
});

it('garde une modification enregistrée pendant une lecture du filtre', async () => {
  const ancienne = lectureDifferee();
  render(<TasksPanel standalone />);
  const ouvrir = await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  afficherLesFiltres();
  api.listTasks.mockReturnValueOnce(ancienne.promesse);
  fireEvent.change(screen.getByRole('combobox', { name: 'Filtrer par priorité' }), { target: { value: 'high' } });

  fireEvent.click(ouvrir);
  fireEvent.change(await screen.findByPlaceholderText('Titre de la tâche'), { target: { value: 'Signer la maquette' } });
  fireEvent.click(screen.getByRole('button', boutonEnregistrer));
  const nom = { name: 'Ouvrir la tâche Signer la maquette' };
  await screen.findByRole('button', nom);
  await act(async () => ancienne.resoudre([tache]));

  expect(screen.getByRole('button', nom)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' })).toBeNull();
  expect(api.listTasks).toHaveBeenCalledTimes(3);
  expect(api.listTasks).toHaveBeenLastCalledWith({ priority: 'high' });
});

it('garde une création enregistrée pendant un rafraîchissement', async () => {
  const ancienne = lectureDifferee();
  render(<TasksPanel standalone />);
  await screen.findByRole('button', { name: 'Ouvrir la tâche Envoyer la maquette' });
  api.listTasks.mockReturnValueOnce(ancienne.promesse);
  const rafraichir = screen.getByRole('button', { name: 'Rafraîchir les tâches' });
  fireEvent.click(rafraichir);
  fireEvent.click(screen.getByRole('button', { name: 'Nouvelle tâche' }));
  fireEvent.change(await screen.findByPlaceholderText('Titre de la tâche'), { target: { value: 'Vérifier le stock' } });
  fireEvent.click(screen.getByRole('button', boutonEnregistrer));
  const nom = { name: 'Ouvrir la tâche Vérifier le stock' };
  await screen.findByRole('button', nom);
  await act(async () => ancienne.resoudre([tache]));

  expect(rafraichir).toHaveAttribute('aria-busy', 'false');
  expect(screen.getByRole('button', nom)).toBeInTheDocument();
});

it.each([
  ['list', 'Vérifier le stock', 'Ouvrir la tâche Vérifier le stock', 1],
  ['kanban', tache.title, tache.title, 2],
] as const)('affiche une seule carte par identifiant si le rafraîchissement devance la confirmation en vue %s',
  async (viewMode, titre, nom, nombre) => {
    const lecture = lectureDifferee();
    const confirmation = lectureDifferee<Task>();
    const creee = { ...tache, id: 't-nouvelle', title: titre };
    api.createTask.mockReturnValueOnce(confirmation.promesse);
    useTaskStore.setState({ viewMode, filterPriority: 'high' });
    render(<TasksPanel standalone />);
    await screen.findByRole('button', {
      name: viewMode === 'list' ? 'Ouvrir la tâche Envoyer la maquette' : tache.title,
    });

    api.listTasks.mockReturnValueOnce(lecture.promesse);
    fireEvent.click(screen.getByRole('button', { name: 'Rafraîchir les tâches' }));
    fireEvent.click(screen.getByRole('button', { name: 'Nouvelle tâche' }));
    const champ = screen.getByPlaceholderText('Titre de la tâche');
    fireEvent.change(champ, { target: { value: titre } });
    fireEvent.change(screen.getByLabelText('Priorité', { exact: true }), { target: { value: 'high' } });
    fireEvent.click(screen.getByRole('button', boutonEnregistrer));
    expect(api.createTask).toHaveBeenCalledOnce();
    expect(api.listTasks).toHaveBeenLastCalledWith({ priority: 'high' });

    await act(async () => lecture.resoudre([tache, creee]));
    expect(screen.getByRole('button', { name: 'Enregistrement...' })).toBeDisabled();
    expect(screen.getByText('2 tâches')).toBeInTheDocument();
    expect(useTaskStore.getState().tasks.map((t) => t.id)).toEqual([tache.id, creee.id]);
    await act(async () => confirmation.resoudre(creee));

    await waitFor(() => expect(champ).not.toBeInTheDocument());
    expect(screen.getAllByRole('button', { name: nom })).toHaveLength(nombre);
    expect(useTaskStore.getState().tasks.map((t) => t.id)).toEqual([tache.id, creee.id]);
  });

it('ne ressuscite pas une tâche supprimée pendant un rafraîchissement', async () => {
  const ancienne = lectureDifferee();
  render(<TasksPanel standalone />);
  const nom = { name: 'Ouvrir la tâche Envoyer la maquette' };
  await screen.findByRole('button', nom);
  api.listTasks.mockReturnValueOnce(ancienne.promesse);
  fireEvent.click(screen.getByRole('button', { name: 'Rafraîchir les tâches' }));
  fireEvent.click(screen.getByRole('button', { name: 'Supprimer la tâche Envoyer la maquette' }));
  fireEvent.click(screen.getByRole('button', { name: 'Supprimer définitivement' }));
  await waitFor(() => expect(screen.queryByRole('button', nom)).toBeNull());
  await act(async () => ancienne.resoudre([tache]));

  expect(screen.queryByRole('button', nom)).toBeNull();
});
