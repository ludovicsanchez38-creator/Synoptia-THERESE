import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers, runTopEscapeHandler } from '../../lib/escapeStack';
import { createCRMContact } from '../../services/api/crm';
import type { ContactResponse } from '../../services/api';
import { useContactsStore } from '../../stores/contactsStore';
import { useCRMStore } from '../../stores/crmStore';
import { CRMPanel } from './CRMPanel';

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api')>()),
  listProjects: vi.fn().mockResolvedValue([]),
}));

vi.mock('../../services/api/crm', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/crm')>()),
  createCRMContact: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(createCRMContact).mockReset();
  useCRMStore.setState({ projects: [], activeTab: 'pipeline' });
  useContactsStore.setState({
    contacts: [],
    selectedContactId: null,
    truncated: false,
    fetchContacts: vi.fn().mockResolvedValue(undefined),
  });
});
afterEach(() => _clearEscapeHandlers());

it('garde la fiche de contact intacte pendant l’écriture, puis permet de la reprendre après un refus', async () => {
  let refuser!: (erreur: Error) => void;
  vi.mocked(createCRMContact).mockImplementationOnce(() => new Promise<ContactResponse>((_, reject) => {
    refuser = reject;
  }));

  render(<CRMPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: 'Nouveau contact' }));
  const dialogue = screen.getByRole('dialog', { name: 'Nouveau contact CRM' });
  const fiche = within(dialogue);
  const prénom = fiche.getByRole('textbox', { name: /Prénom/ });
  const entreprise = fiche.getByRole('textbox', { name: 'Entreprise' });
  const annuler = fiche.getByRole('button', { name: 'Annuler' });

  fireEvent.change(prénom, { target: { value: 'Camille' } });
  fireEvent.change(entreprise, { target: { value: 'Atelier Boussole' } });
  fireEvent.click(fiche.getByRole('button', { name: 'Créer le contact' }));

  expect(createCRMContact).toHaveBeenCalledWith(expect.objectContaining({
    first_name: 'Camille',
    company: 'Atelier Boussole',
  }));
  expect(entreprise).toBeDisabled();
  expect(annuler).toBeDisabled();
  expect(fiche.getByRole('button', { name: 'Fermer le nouveau contact' })).toBeDisabled();
  expect(runTopEscapeHandler()).toBe(true);
  expect(dialogue).toBeInTheDocument();
  fireEvent.submit(prénom.closest('form')!);
  expect(createCRMContact).toHaveBeenCalledTimes(1);

  await act(async () => refuser(new Error('Enregistrement indisponible')));
  expect(fiche.getByRole('alert')).toHaveTextContent('Enregistrement indisponible');
  expect(entreprise).toBeEnabled();
  expect(entreprise).toHaveValue('Atelier Boussole');
  expect(fiche.getByRole('button', { name: 'Créer le contact' })).toBeEnabled();
  expect(annuler).toBeEnabled();
});
