import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers, runTopEscapeHandler } from '../../lib/escapeStack';
import { createActivity, type ActivityResponse, type ContactResponse } from '../../services/api';
import { useContactsStore } from '../../stores/contactsStore';
import { useCRMStore } from '../../stores/crmStore';
import { CRMPanel } from './CRMPanel';

const contact: ContactResponse = {
  id: 'fiche-test', first_name: 'Mina', last_name: 'Rivage', company: null, email: null,
  phone: null, address: null, notes: null, tags: null, source: null, stage: 'contact',
  score: 50, last_interaction: null, created_at: '2026-11-29T10:00:00',
  updated_at: '2026-11-29T10:00:00',
};

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api')>()),
  listProjects: vi.fn().mockResolvedValue([]),
  listActivities: vi.fn().mockResolvedValue([]),
  createActivity: vi.fn(),
}));

vi.mock('../../services/api/prestations', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/prestations')>()),
  listerLesPrestations: vi.fn().mockResolvedValue([]),
}));

beforeEach(() => {
  vi.mocked(createActivity).mockReset();
  useCRMStore.setState({ projects: [], activeTab: 'activities' });
  useContactsStore.setState({
    contacts: [contact],
    selectedContactId: contact.id,
    truncated: false,
    loaded: true,
    fetchContacts: vi.fn().mockResolvedValue(undefined),
  });
});
afterEach(() => _clearEscapeHandlers());

it('protège la saisie de l’activité pendant l’envoi et la rend disponible après un refus', async () => {
  let refuser!: (erreur: Error) => void;
  vi.mocked(createActivity).mockImplementation(() => new Promise<ActivityResponse>((_, reject) => {
    refuser = reject;
  }));

  render(<CRMPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: 'Ajouter une activité' }));
  const dialogue = screen.getByRole('dialog', { name: 'Nouvelle activité CRM' });
  const activité = within(dialogue);
  const titre = activité.getByRole('textbox', { name: /Titre/ });
  const description = activité.getByRole('textbox', { name: 'Description' });
  const appel = activité.getByRole('button', { name: 'Appel' });
  const annuler = activité.getByRole('button', { name: 'Annuler' });
  const fermer = activité.getByRole('button', { name: 'Fermer la nouvelle activité' });

  fireEvent.click(appel);
  fireEvent.change(titre, { target: { value: 'Rappeler mardi' } });
  fireEvent.change(description, { target: { value: 'Confirmer le lieu de la visite.' } });
  fireEvent.click(activité.getByRole('button', { name: 'Ajouter' }));

  await waitFor(() => expect(createActivity).toHaveBeenCalledWith({
    contact_id: contact.id, type: 'call', title: 'Rappeler mardi', description: 'Confirmer le lieu de la visite.',
  }));
  expect(titre).toBeDisabled();
  expect(description).toBeDisabled();
  expect(appel).toBeDisabled();
  expect(annuler).toBeDisabled();
  expect(fermer).toBeDisabled();
  expect(runTopEscapeHandler()).toBe(true);
  expect(dialogue).toBeInTheDocument();
  await act(async () => fireEvent.submit(titre.closest('form')!));
  expect(createActivity).toHaveBeenCalledTimes(1);

  await act(async () => refuser(new Error('Échec simulé')));
  expect(activité.getByRole('alert')).toHaveTextContent('L’activité n’a pas été enregistrée.');
  expect(appel).toHaveAttribute('aria-pressed', 'true');
  expect(titre).toHaveValue('Rappeler mardi');
  expect(description).toHaveValue('Confirmer le lieu de la visite.');
  expect(titre).toBeEnabled();
  expect(description).toBeEnabled();
  expect(appel).toBeEnabled();
  expect(annuler).toBeEnabled();
  expect(fermer).toBeEnabled();
  expect(activité.getByRole('button', { name: 'Ajouter' })).toBeEnabled();
});

it.each(['confirmation', 'fiche plus récente', 'fiche retirée'] as const)(
  'applique le score renvoyé après un appel selon l’état de la fiche : %s',
  async (cas) => {
    let confirmer!: (activité: Awaited<ReturnType<typeof createActivity>>) => void;
    vi.mocked(createActivity).mockImplementation(() => new Promise((resolve) => {
      confirmer = resolve;
    }));
    const initial = { ...contact, updated_at: '2026-11-29T10:00:01.000001+00:00', next_follow_up: '2026-12-01' };
    useContactsStore.setState({ contacts: [initial], searchResults: [initial] });
    render(<CRMPanel standalone />);
    const fiche = await screen.findByRole('region', { name: 'Fiche de Mina Rivage' });
    await waitFor(() => expect(fiche).toBeVisible());
    fireEvent.click(await screen.findByRole('button', { name: 'Ajouter une activité' }));
    const dialogue = within(screen.getByRole('dialog', { name: 'Nouvelle activité CRM' }));
    fireEvent.click(dialogue.getByRole('button', { name: 'Appel' }));
    fireEvent.change(dialogue.getByRole('textbox', { name: /Titre/ }), { target: { value: 'Appel de confirmation' } });
    fireEvent.click(dialogue.getByRole('button', { name: /^Ajouter$/ }));
    await waitFor(() => expect(createActivity).toHaveBeenCalledTimes(1));

    const état = {
      score: 75, updated_at: '2026-11-29T10:00:01.000002+00:00',
      last_interaction: '2026-11-29T10:00:01.000002+00:00', next_follow_up: null,
    };
    const activité = {
      id: 'activité-1', contact_id: contact.id, type: 'call', title: 'Appel de confirmation',
      description: null, extra_data: null, created_at: état.updated_at, etat_contact: état,
    };
    const plusRécente = { ...initial, score: 90, updated_at: '2026-11-29T10:00:01.000003+00:00' };
    await act(async () => {
      if (cas === 'fiche plus récente') useContactsStore.getState().upsertLocal(plusRécente);
      if (cas === 'fiche retirée') useContactsStore.getState().removeLocal(contact.id);
      confirmer(activité);
    });

    const attendu = cas === 'confirmation' ? [{ ...initial, ...état }]
      : cas === 'fiche plus récente' ? [plusRécente] : [];
    expect(useContactsStore.getState().contacts).toEqual(attendu);
    expect(useContactsStore.getState().searchResults).toEqual(attendu);
    if (cas === 'confirmation') {
      expect(within(screen.getByRole('region', { name: 'Fiche de Mina Rivage' })).getByText('75')).toBeVisible();
    }
    useContactsStore.setState({ searchResults: null });
  },
);
