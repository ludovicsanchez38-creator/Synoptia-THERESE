import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useContactsStore } from '../../stores/contactsStore';
import { useCRMStore } from '../../stores/crmStore';
import { useDemoStore } from '../../stores/demoStore';
import { CRMPanel } from './CRMPanel';

const { request } = vi.hoisted(() => ({ request: vi.fn() }));

vi.mock('../../services/api/core', async () => ({
  ...await vi.importActual<typeof import('../../services/api/core')>('../../services/api/core'),
  request,
}));

const racine = '/api/crm/odoo';
const client = { id: 42, name: 'Pompes Exemple', email: 'atelier@example.test', phone: null };

beforeEach(() => {
  useContactsStore.setState({
    contacts: [], selectedContactId: null, truncated: false, fetchContacts: vi.fn().mockResolvedValue(undefined),
  });
  useCRMStore.setState({ projects: [], activeTab: 'pipeline' });
  useDemoStore.setState({ enabled: false });
  request.mockReset();
  request.mockImplementation(async (route: string) => {
    switch (route) {
      case racine + '/clients': return [client];
      case racine + '/apercus': return {
        jeton: 'preuve-fictive', serveur: 'https://erp.example.test', base: 'pompes',
        client, nature: 'note', texte: 'Relever la pression',
      };
      case racine + '/confirmations': return { id: 57 };
      case racine + '/annulations': return { annule: true };
      default: return [];
    }
  });
});

async function ouvrir() {
  render(<CRMPanel standalone />);
  fireEvent.click(await screen.findByRole('tab', { name: 'Pont Odoo' }));
  return screen.findByRole('tabpanel', { name: 'Pont Odoo' });
}

async function rechercherEtPreparer() {
  const panneau = within(await ouvrir());
  fireEvent.change(panneau.getByRole('textbox', { name: 'Adresse du serveur Odoo' }), { target: { value: 'https://erp.example.test' } });
  fireEvent.change(panneau.getByLabelText('Base Odoo'), { target: { value: 'pompes' } });
  fireEvent.change(panneau.getByLabelText(/^Clé API Odoo/), { target: { value: 'cle-fictive' } });
  fireEvent.change(panneau.getByRole('textbox', { name: 'Nom ou adresse e-mail du client' }), { target: { value: 'Pompes' } });
  fireEvent.click(panneau.getByRole('button', { name: 'Rechercher dans Odoo' }));
  fireEvent.click(await panneau.findByRole('button', { name: /Pompes Exemple/ }));
  expect(panneau.getByText('atelier@example.test', { exact: true, selector: 'dd' })).toBeVisible();
  fireEvent.change(panneau.getByRole('textbox', { name: 'Texte de la note' }), { target: { value: 'Relever la pression' } });
  fireEvent.click(panneau.getByRole('button', { name: 'Relire avant envoi' }));
  await panneau.findByRole('heading', { name: 'Confirmer l’écriture dans Odoo' });
  return panneau;
}

describe('Pont Odoo depuis le Pipeline', () => {
  it('lit la fiche, relit la note et ne transmet qu’après confirmation', async () => {
    const panneau = await rechercherEtPreparer();
    const confirmation = within(panneau.getByRole('region', { name: 'Confirmer l’écriture dans Odoo' }));
    expect(confirmation.getByText('https://erp.example.test')).toBeVisible();
    expect(confirmation.getByText('pompes')).toBeVisible();
    expect(confirmation.getByText(/Pompes Exemple/)).toBeVisible();
    expect(confirmation.getByText('Relever la pression')).toBeVisible();
    expect(request.mock.calls.filter(([route]) => route.startsWith(racine)).map(([route]) => route))
      .toEqual([racine + '/clients', racine + '/apercus']);

    const bouton = confirmation.getByRole('button', { name: 'Confirmer l’envoi à Odoo' });
    fireEvent.click(bouton);
    fireEvent.click(bouton);
    expect(await panneau.findByText(/Note enregistrée dans Odoo/)).toBeVisible();

    const envois = request.mock.calls.filter(([route]) => route === racine + '/confirmations');
    expect(envois).toHaveLength(1);
    expect(JSON.parse(envois[0][1].body)).toEqual({ jeton: 'preuve-fictive' });
    expect(envois[0][1].headers.Authorization).toBe('Bearer cle-fictive');
  });

  it('annule l’aperçu sans transmettre la note', async () => {
    const panneau = await rechercherEtPreparer();
    fireEvent.click(panneau.getByRole('button', { name: 'Annuler l’envoi' }));
    await panneau.findByRole('textbox', { name: 'Texte de la note' });
    expect(panneau.queryByRole('button', { name: 'Confirmer l’envoi à Odoo' })).toBeNull();
    expect(request.mock.calls.some(([route]) => route === racine + '/confirmations')).toBe(false);
  });

  it('écarte les données et les envois en mode démo', async () => {
    useDemoStore.setState({ enabled: true });
    const panneau = within(await ouvrir());
    expect(panneau.getByText(/Désactivé en mode démo/)).toBeVisible();
    expect(panneau.queryByLabelText(/^Clé API Odoo/)).toBeNull();
    expect(request.mock.calls.some(([route]) => route.startsWith(racine))).toBe(false);
  });
});
