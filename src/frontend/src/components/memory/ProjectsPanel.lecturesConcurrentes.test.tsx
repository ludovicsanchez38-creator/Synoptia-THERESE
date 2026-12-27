import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import type { Project } from '../../services/api';
import { ProjectsPanel } from './ProjectsPanel';

const api = vi.hoisted(() => ({
  listProjects: vi.fn(),
  listContacts: vi.fn(),
  createProject: vi.fn(),
}));
vi.mock('../../services/api', () => api);

function projet(id: string, name: string): Project {
  return {
    id, name, description: null, contact_id: null, status: 'active',
    budget: null, notes: null, tags: null, created_at: '', updated_at: '',
  };
}

const premier = projet('p1', 'Préparation Sureau');
const second = projet('p2', 'Livraison Pivoine');

function différerLecture() {
  let résoudre!: (projets: Project[]) => void;
  let rejeter!: (erreur: Error) => void;
  const résultat = new Promise<Project[]>((resolve, reject) => {
    résoudre = resolve;
    rejeter = reject;
  });
  return { résultat, résoudre, rejeter };
}

async function créer(projetCréé: Project) {
  api.createProject.mockResolvedValueOnce(projetCréé);
  fireEvent.click(screen.getByTestId('nouveau-projet-entete'));
  const fenêtre = await screen.findByRole('dialog', { name: 'Nouveau projet' });
  fireEvent.change(within(fenêtre).getByLabelText(/Nom du projet/), {
    target: { value: projetCréé.name },
  });
  fireEvent.click(within(fenêtre).getByRole('button', { name: /^Créer$/ }));
  await waitFor(() => expect(fenêtre).not.toBeInTheDocument());
}

describe('Lectures concurrentes de la vue Projets', () => {
  beforeEach(() => {
    api.listProjects.mockReset();
    api.createProject.mockReset();
    api.listContacts.mockResolvedValue([]);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('relit le projet renommé dans le fil quand sa carte est confirmée', async () => {
    const nouveau = { ...premier, name: 'Cour des Tilleuls' };
    api.listProjects.mockResolvedValueOnce([premier]).mockResolvedValueOnce([nouveau]);
    render(<ProjectsPanel />);
    expect(await screen.findByText(premier.name)).toBeVisible();
    await act(async () => { window.dispatchEvent(new CustomEvent(LISTES_A_RELIRE)); });
    expect(api.listProjects).toHaveBeenCalledTimes(2);
    expect(await screen.findByText(nouveau.name)).toBeVisible();
    expect(screen.queryByText(premier.name)).not.toBeInTheDocument();
  });

  it('conserve la seconde carte quand la première liste arrive en retard', async () => {
    const ancienne = différerLecture();
    api.listProjects
      .mockResolvedValueOnce([])
      .mockReturnValueOnce(ancienne.résultat)
      .mockResolvedValueOnce([premier, second]);

    render(<ProjectsPanel />);
    await screen.findByText('Aucun projet');
    await créer(premier);
    await créer(second);
    expect(await screen.findByText(second.name)).toBeVisible();

    await act(async () => ancienne.résoudre([premier]));
    expect(screen.getByText(second.name)).toBeVisible();
    expect(screen.getByText('2 projets')).toBeVisible();
  });

  it('ignore une erreur tardive après la lecture réussie de la seconde carte', async () => {
    const ancienne = différerLecture();
    const erreur = vi.spyOn(console, 'error').mockImplementation(() => {});
    api.listProjects
      .mockResolvedValueOnce([])
      .mockReturnValueOnce(ancienne.résultat)
      .mockResolvedValueOnce([premier, second]);

    render(<ProjectsPanel />);
    await screen.findByText('Aucun projet');
    await créer(premier);
    await créer(second);
    expect(await screen.findByText(second.name)).toBeVisible();

    await act(async () => ancienne.rejeter(new Error('Lecture des projets expirée')));
    expect(screen.getByText(second.name)).toBeVisible();
    expect(screen.queryByText('Impossible de charger les projets.')).not.toBeInTheDocument();
    expect(erreur).not.toHaveBeenCalled();
  });

  it('garde le chargement de la lecture récente si la première se termine avant elle', async () => {
    const ancienne = différerLecture();
    const récente = différerLecture();
    api.listProjects
      .mockResolvedValueOnce([])
      .mockReturnValueOnce(ancienne.résultat)
      .mockReturnValueOnce(récente.résultat);

    render(<ProjectsPanel />);
    await screen.findByText('Aucun projet');
    await créer(premier);
    await créer(second);
    expect(screen.getByText('Chargement des projets…')).toBeVisible();

    await act(async () => ancienne.résoudre([premier]));
    expect(screen.getByText('Chargement des projets…')).toBeVisible();

    await act(async () => récente.résoudre([premier, second]));
    expect(screen.getByText(second.name)).toBeVisible();
  });
});
