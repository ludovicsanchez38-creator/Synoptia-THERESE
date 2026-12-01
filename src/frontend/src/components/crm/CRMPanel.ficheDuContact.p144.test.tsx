/**
 * P-144 (persona Nathalie, cycle 13) : « Ouvrir la fiche » du Pipeline ouvrait
 * l'onglet Activités : nom, entreprise, prestations, historique, mais ni
 * e-mail, ni téléphone, ni étape, ni score. La fiche montre désormais ses
 * coordonnées, son étape (le nom d'écran, pas le code) et son score, avec
 * l'explication du score.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useCRMStore } from '../../stores/crmStore';
import { useContactsStore } from '../../stores/contactsStore';

const elodie = vi.hoisted(() => ({
  id: 'ct-1', first_name: 'Élodie', last_name: 'Martin', company: 'Boulangerie Martin',
  email: 'elodie@boulangerie-exemple.fr', phone: '06 12 34 56 78', address: null, notes: null, tags: null,
  scope: 'global', stage: 'discovery', score: 105, source: null, last_interaction: null,
  created_at: '2026-09-01T00:00:00Z', updated_at: '2026-09-01T00:00:00Z',
}));

const contactsLus = vi.hoisted(() => vi.fn());
const etapeChangee = vi.hoisted(() => vi.fn());
const activitesLues = vi.hoisted(() => vi.fn());

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, listProjects: vi.fn().mockResolvedValue([]), listActivities: vi.fn().mockResolvedValue([]), updateContactStage: (...a: unknown[]) => etapeChangee(...a) };
});
vi.mock('../../services/api/crm-extended', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/crm-extended')>('../../services/api/crm-extended');
  return { ...reel, listActivities: activitesLues };
});
vi.mock('../../services/api/memory', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/memory')>('../../services/api/memory');
  return { ...reel, listContacts: (...a: unknown[]) => contactsLus(...a) };
});
vi.mock('../../services/api/prestations', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/prestations')>('../../services/api/prestations');
  return { ...reel, listerLesPrestations: vi.fn().mockResolvedValue([]) };
});

import { CRMPanel } from './CRMPanel';

beforeEach(() => {
  activitesLues.mockReset().mockResolvedValue([]);
});

describe('P-132 : l’étape se change depuis la fiche', () => {
  beforeEach(() => {
    etapeChangee.mockReset();
    contactsLus.mockResolvedValue([elodie]);
    etapeChangee.mockResolvedValue({ ...elodie, stage: 'proposition', score: 120 });
    useCRMStore.setState({ projects: [], activeTab: 'activities' });
    useContactsStore.setState({ contacts: [elodie] as never, loaded: true, loading: false, error: null, selectedContactId: 'ct-1', truncated: false });
  });

  it('choisir une étape passe par le même chemin que le glisser (activité et score)', async () => {
    render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });
    const etape = within(fiche).getByLabelText('Étape') as HTMLSelectElement;
    expect(etape.value).toBe('discovery');
    fireEvent.change(etape, { target: { value: 'proposition' } });
    await waitFor(() => expect(etapeChangee).toHaveBeenCalledWith('ct-1', 'proposition'));
    await waitFor(() => expect((within(fiche).getByLabelText('Étape') as HTMLSelectElement).value).toBe('proposition'));
  });

  it('relit le motif tant que l’explication reste ouverte et que le score change', async () => {
    const activité = (avant: number, après: number, motif: string) => ({
      id: `score-${après}`, contact_id: elodie.id, type: 'score_change', title: 'Score',
      description: null, created_at: elodie.created_at,
      extra_data: JSON.stringify({ old_score: avant, new_score: après, reason: motif }),
    });
    activitesLues.mockImplementation(({ type }: { type?: string }) => {
      if (type !== 'score_change') return Promise.resolve([]);
      const scoreCourant = useContactsStore.getState().contacts[0]?.score;
      const dernier = scoreCourant === 120
        ? activité(105, 120, 'stage_change_proposition')
        : activité(95, 105, 'initial_creation');
      return Promise.resolve([dernier]);
    });

    render(<CRMPanel standalone />);
    const regionFiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });
    await waitFor(() => expect(regionFiche).toBeVisible());
    const fiche = within(regionFiche);
    const bouton = fiche.getByRole('button', { name: 'Expliquer le score' });
    fireEvent.click(bouton);
    expect(await fiche.findByText(/95 → 105 · Motif : création de la fiche/)).toBeVisible();

    fireEvent.change(fiche.getByLabelText('Étape'), { target: { value: 'proposition' } });
    expect(await fiche.findByText('120')).toBeVisible();
    expect(await fiche.findByText(/105 → 120 · Motif : changement d’étape/)).toBeVisible();
    expect(fiche.queryByText(/95 → 105/)).not.toBeInTheDocument();
    expect(bouton).toHaveAttribute('aria-expanded', 'true');
  });

  it('garde l’étape confirmée et n’envoie qu’un changement tant que le moteur répond', async () => {
    let confirmer!: (contact: typeof elodie) => void;
    etapeChangee.mockImplementationOnce(() => new Promise<typeof elodie>((resolve) => {
      confirmer = resolve;
    }));
    render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });
    const etape = within(fiche).getByRole('combobox', { name: 'Étape' });

    fireEvent.change(etape, { target: { value: 'proposition' } });
    expect(etapeChangee).toHaveBeenCalledWith('ct-1', 'proposition');
    try {
      expect(etape).toHaveValue('discovery');
      expect(etape).toBeDisabled();
      expect(within(fiche).getByRole('status')).toHaveTextContent('Enregistrement de l’étape');
      fireEvent.change(etape, { target: { value: 'signature' } });
      expect(etapeChangee).toHaveBeenCalledTimes(1);
    } finally {
      await act(async () => confirmer({ ...elodie, stage: 'proposition' }));
    }
    expect(etape).toHaveValue('proposition');
    expect(etape).toBeEnabled();
  });

  it('signale le refus sur la fiche et permet de reprendre le même changement', async () => {
    etapeChangee.mockRejectedValueOnce(new Error('Écriture momentanément indisponible.'));
    render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });
    const etape = within(fiche).getByRole('combobox', { name: 'Étape' });

    fireEvent.change(etape, { target: { value: 'proposition' } });
    expect(await within(fiche).findByRole('alert')).toHaveTextContent('Écriture momentanément indisponible.');
    expect(etape).toHaveValue('discovery');
    expect(etape).toBeEnabled();

    fireEvent.change(etape, { target: { value: 'proposition' } });
    await waitFor(() => expect(etape).toHaveValue('proposition'));
    expect(within(fiche).queryByRole('alert')).not.toBeInTheDocument();
  });

  it('retrouve l’enregistrement en cours après avoir quitté le CRM', async () => {
    let confirmer!: (contact: typeof elodie) => void;
    etapeChangee.mockImplementationOnce(() => new Promise<typeof elodie>((resolve) => {
      confirmer = resolve;
    }));
    const premier = render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });
    fireEvent.change(within(fiche).getByLabelText('Étape'), { target: { value: 'signature' } });
    premier.unmount();

    render(<CRMPanel standalone />);
    const réouverte = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });
    const etape = within(réouverte).getByLabelText('Étape');
    try {
      expect(etape).toBeDisabled();
      expect(etape).toHaveValue('discovery');
    } finally {
      await act(async () => confirmer({ ...elodie, stage: 'signature' }));
    }
    expect(etape).toBeEnabled();
    expect(etape).toHaveValue('signature');
  });
});

describe('P-144 : « Ouvrir la fiche » ouvre une vraie fiche', () => {
  beforeEach(() => {
    contactsLus.mockResolvedValue([elodie]);
    useCRMStore.setState({ projects: [], activeTab: 'activities' });
    useContactsStore.setState({ contacts: [elodie] as never, loaded: true, loading: false, error: null, selectedContactId: 'ct-1', truncated: false });
  });

  it('montre e-mail, téléphone, étape et score', async () => {
    render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });

    expect(within(fiche).getByText('elodie@boulangerie-exemple.fr')).toBeInTheDocument();
    expect(within(fiche).getByText('06 12 34 56 78')).toBeInTheDocument();
    expect((within(fiche).getByLabelText('Étape') as HTMLSelectElement).value).toBe('discovery');
    expect(within(fiche).getByText('105')).toBeInTheDocument();
    // P-152 : l'explication se déplie depuis un bouton, lisible au clavier.
    fireEvent.click(within(fiche).getByRole('button', { name: 'Expliquer le score' }));
    expect(within(fiche).getByText(/Score de potentiel commercial/)).toBeInTheDocument();
  });

  it('une coordonnée absente se dit, sans case vide', async () => {
    contactsLus.mockResolvedValue([{ ...elodie, phone: null }]);
    useContactsStore.setState({ contacts: [{ ...elodie, phone: null }] as never });
    render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Élodie Martin' });

    expect(within(fiche).getByText('Non renseigné')).toBeInTheDocument();
  });
});
