/**
 * Q5 de la carte des personas (Ludo, 05/12 à 19h10) : la fiche en lecture
 * du Pipeline porte un bouton « Modifier », qui ouvre l'édition du contact.
 * C'est là qu'arrive le nom d'un expéditeur cliqué dans le Mail.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Contact } from '../../services/api/memory';
import { useCRMStore } from '../../stores/crmStore';
import { useContactsStore } from '../../stores/contactsStore';
import { useDemoStore } from '../../stores/demoStore';
import { usePanelStore } from '../../stores/panelStore';

const lectures = vi.hoisted(() => ({
  contacts: vi.fn(), projets: vi.fn(), activites: vi.fn(), prestations: vi.fn(),
}));
vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, listProjects: lectures.projets, listActivities: lectures.activites };
});
vi.mock('../../services/api/memory', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/memory')>('../../services/api/memory');
  return { ...reel, listContacts: lectures.contacts };
});
vi.mock('../../services/api/prestations', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/prestations')>('../../services/api/prestations');
  return { ...reel, listerLesPrestations: lectures.prestations };
});

import { CRMPanel } from './CRMPanel';

const temoin: Contact = {
  id: 'c-q5', first_name: 'Inès', last_name: 'Modèle', company: 'Atelier témoin',
  email: 'ines@exemple.invalid', phone: null, address: null, notes: null, tags: null,
  scope: 'global', stage: 'discovery', score: 40, source: null, last_interaction: null,
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
};

beforeEach(() => {
  vi.clearAllMocks();
  lectures.contacts.mockResolvedValue([temoin]);
  lectures.projets.mockResolvedValue([]);
  lectures.activites.mockResolvedValue([]);
  lectures.prestations.mockResolvedValue([]);
  useDemoStore.setState({ enabled: false } as never);
  useCRMStore.setState({ projects: [], activeTab: 'activities' });
  useContactsStore.setState({
    contacts: [temoin], selectedContactId: temoin.id, searchResults: null,
    loading: false, loaded: true, error: null, truncated: false,
  });
  usePanelStore.setState({ showContactModal: false, editingContact: null, contactPrerempli: null });
});
afterEach(() => cleanup());

describe('Q5 : la fiche en lecture porte Modifier', () => {
  it('« Modifier » ouvre l’édition du contact de la fiche', async () => {
    render(<CRMPanel standalone />);
    await screen.findByRole('region', { name: 'Fiche de Inès Modèle' });
    fireEvent.click(screen.getByRole('button', { name: 'Modifier' }));
    await waitFor(() => expect(usePanelStore.getState().showContactModal).toBe(true));
    expect(usePanelStore.getState().editingContact).toEqual(temoin);
  });

  it('la fiche reste en lecture tant qu’on n’a pas demandé Modifier', async () => {
    render(<CRMPanel standalone />);
    await screen.findByRole('region', { name: 'Fiche de Inès Modèle' });
    expect(usePanelStore.getState().showContactModal).toBe(false);
  });
});
