import { StrictMode } from 'react';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { runTopEscapeHandler } from '../../lib/escapeStack';
import { apiFetch, type ContactResponse } from '../../services/api';
import { useContactsStore } from '../../stores/contactsStore';
import { useCRMStore } from '../../stores/crmStore';
import { CRMPanel } from './CRMPanel';

const fiche: ContactResponse = {
  id: 'atelier', first_name: 'Camille', last_name: 'Martin', company: 'Pompes Exemple',
  email: null, phone: null, address: null, notes: null, tags: null, source: null,
  stage: 'contact', score: 50, last_interaction: null,
  created_at: '2026-11-29T10:00:00', updated_at: '2026-11-29T10:00:00',
};

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api')>()),
  listProjects: vi.fn().mockResolvedValue([]),
  listActivities: vi.fn().mockResolvedValue([]),
}));
vi.mock('../../services/api/prestations', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/prestations')>()),
  listerLesPrestations: vi.fn().mockResolvedValue([]),
}));
vi.mock('../../services/api/core', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/core')>()),
  apiFetch: vi.fn(),
  request: vi.fn(),
}));

const preparation = {
  contact: { personne: 'Camille Martin', entreprise: 'Pompes Exemple', email: null,
    telephone: null, adresse: null, notes: 'Prévoir un badge.' },
  historique: [{ id: 'note', type: 'note', titre: 'Visite initiale', date: '2026-11-25',
    extrait: 'Vibration observée.', prochaine_etape: 'Relever le débit.' }],
  historique_complet: false,
  documents: [{ id: 'fichier', titre: 'Courbe de pompe.pdf', dossier: 'Diagnostic station' }],
  documents_complets: true,
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  useCRMStore.setState({ projects: [], activeTab: 'activities' });
  useContactsStore.setState({
    contacts: [fiche], selectedContactId: fiche.id, truncated: false, loaded: true,
    fetchContacts: vi.fn().mockResolvedValue(undefined),
  });
});

it('ouvre la préparation depuis la fiche et garde le texte collé dans le dialogue', async () => {
  const { request } = await import('../../services/api/core');
  vi.mocked(request).mockResolvedValue(preparation);
  const copier = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: { writeText: copier } } }));
  try {
    render(<StrictMode><CRMPanel standalone /></StrictMode>);
    const bouton = await screen.findByRole('button', { name: 'Préparer un rendez-vous' });
    expect(request).not.toHaveBeenCalled();
    fireEvent.click(bouton);
    const page = within(screen.getByRole('dialog', { name: 'Préparer un rendez-vous' }));
    expect(await page.findByText('Camille Martin')).toBeVisible();
    expect(page.getByText('Pompes Exemple')).toBeVisible();
    expect(page.getByText('Visite initiale')).toBeVisible();
    expect(page.getByText('25 novembre 2026')).toBeVisible();
    expect(page.getByText('Courbe de pompe.pdf')).toBeVisible();
    expect(page.getByText('Diagnostic station')).toBeVisible();
    expect(page.getByText('Seuls les 5 échanges les plus récents sont affichés.')).toBeVisible();
    fireEvent.change(page.getByLabelText('Complément facultatif (ex. texte LinkedIn collé)'), {
      target: { value: 'Rôles des participants, relevés manuellement.' },
    });
    fireEvent.click(page.getByRole('button', { name: 'Copier la préparation' }));
    expect(await page.findByRole('status')).toHaveTextContent('Préparation copiée.');
    expect(copier).toHaveBeenCalledWith(expect.stringContaining('Rôles des participants, relevés manuellement.'));
    expect(request).toHaveBeenCalledExactlyOnceWith(
      '/api/crm/contacts/atelier/preparation-rendez-vous', { signal: expect.any(AbortSignal) },
    );
    expect(apiFetch).not.toHaveBeenCalled();
    act(() => { runTopEscapeHandler(); });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  } finally {
    vi.unstubAllGlobals();
  }
});

it('permet une relance après erreur et distingue une fiche sans données liées', async () => {
  const { request } = await import('../../services/api/core');
  vi.mocked(request).mockRejectedValueOnce(new Error('Lecture indisponible.')).mockResolvedValueOnce({
    ...preparation, historique: [], historique_complet: true, documents: [], documents_complets: true,
  });
  render(<CRMPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: 'Préparer un rendez-vous' }));
  const page = within(screen.getByRole('dialog', { name: 'Préparer un rendez-vous' }));
  expect(await page.findByRole('alert')).toHaveTextContent('Lecture indisponible.');
  fireEvent.click(page.getByRole('button', { name: 'Réessayer' }));
  expect(await page.findByText('Aucun échange ni note dans le CRM.')).toBeVisible();
  expect(page.getByText('Aucun document rattaché.')).toBeVisible();
});
