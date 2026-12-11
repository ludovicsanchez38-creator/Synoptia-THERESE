import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../../services/api/core';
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
const fiche = {
  ...client, phone: '04 00 00 00 00', commercial_company_name: 'Exemple Industrie', function: 'Responsable maintenance',
  ref: 'P-0042', contact_address: '8 rue des Forges\n69000 Lyon',
};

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
      case racine + '/fiche': return fiche;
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

async function ouvrirRecherche() {
  const panneau = within(await ouvrir());
  fireEvent.change(panneau.getByRole('textbox', { name: 'Adresse du serveur Odoo' }), { target: { value: 'https://erp.example.test' } });
  fireEvent.change(panneau.getByLabelText('Base Odoo'), { target: { value: 'pompes' } });
  fireEvent.change(panneau.getByLabelText(/^Clé API Odoo/), { target: { value: 'cle-fictive' } });
  fireEvent.change(panneau.getByRole('textbox', { name: 'Nom ou adresse e-mail du client' }), { target: { value: 'Pompes' } });
  return panneau;
}

async function choisirClient() {
  const panneau = await ouvrirRecherche();
  fireEvent.click(panneau.getByRole('button', { name: 'Rechercher dans Odoo' }));
  fireEvent.click(await panneau.findByRole('button', { name: /Pompes Exemple/ }));
  expect(panneau.getByText('atelier@example.test', { exact: true, selector: 'dd' })).toBeVisible();
  return panneau;
}

async function rechercherEtPreparer() {
  const panneau = await choisirClient();
  fireEvent.change(panneau.getByRole('textbox', { name: 'Texte de la note' }), { target: { value: 'Relever la pression' } });
  fireEvent.click(panneau.getByRole('button', { name: 'Relire avant envoi' }));
  await panneau.findByRole('heading', { name: 'Confirmer l’écriture dans Odoo' });
  return panneau;
}

describe('Pont Odoo depuis le Pipeline', () => {
  it('rend le focus à la recherche si le navigateur l’a perdu pendant le chargement', async () => {
    const panneau = await ouvrirRecherche();
    const rechercher = panneau.getByRole('button', { name: 'Rechercher dans Odoo' });
    rechercher.focus();
    fireEvent.click(rechercher);
    expect(rechercher).toBeDisabled();
    // JSDOM garde le focus sur un bouton désactivé, contrairement à Chromium.
    document.body.tabIndex = -1;
    document.body.focus();
    document.body.removeAttribute('tabindex');
    expect(document.body).toHaveFocus();

    await waitFor(() => {
      expect(panneau.getByRole('button', { name: /Pompes Exemple/ })).toBeVisible();
      expect(rechercher).toHaveFocus();
    });
  });

  it('laisse le focus à l’endroit choisi pendant la recherche', async () => {
    const panneau = await ouvrirRecherche();
    const rechercher = panneau.getByRole('button', { name: 'Rechercher dans Odoo' });
    const onglet = screen.getByRole('tab', { name: 'Pont Odoo' });
    rechercher.focus();
    fireEvent.click(rechercher);
    onglet.focus();

    await panneau.findByRole('button', { name: /Pompes Exemple/ });
    expect(onglet).toHaveFocus();
  });

  it('annonce un refus de recherche sans reprendre le focus déplacé pendant l’attente', async () => {
    const panneau = await ouvrirRecherche();
    const rechercher = panneau.getByRole('button', { name: 'Rechercher dans Odoo' });
    const onglet = screen.getByRole('tab', { name: 'Pont Odoo' });
    const message = 'Odoo a refusé la recherche.';
    request.mockRejectedValueOnce(new ApiError(403, 'Forbidden', message));
    rechercher.focus();
    fireEvent.click(rechercher);
    expect(rechercher).toBeDisabled();
    onglet.focus();

    expect(await panneau.findByRole('alert')).toHaveTextContent(message);
    expect(rechercher).toBeEnabled();
    expect(onglet).toHaveFocus();
  });

  it('affiche la fiche Odoo sélectionnée sans préparer d’écriture', async () => {
    const panneau = await choisirClient();
    expect(panneau.queryByText(fiche.ref)).toBeNull();
    fireEvent.click(panneau.getByRole('button', { name: 'Consulter la fiche Odoo' }));

    const lecture = await panneau.findByRole('region', { name: 'Fiche Odoo en lecture seule' });
    await waitFor(() => expect(within(lecture).getByRole('heading', { name: 'Fiche Odoo en lecture seule' })).toHaveFocus());
    for (const valeur of [fiche.phone, fiche.commercial_company_name, fiche.function, fiche.ref, /8 rue des Forges\s+69000 Lyon/]) {
      expect(within(lecture).getByText(valeur)).toBeVisible();
    }
    expect(within(lecture).queryByRole('textbox')).toBeNull();
    expect(panneau.queryByRole('button', { name: 'Confirmer l’envoi à Odoo' })).toBeNull();
    const appels = request.mock.calls.filter(([route]) => route.startsWith(racine));
    expect(appels.map(([route]) => route)).toEqual([racine + '/clients', racine + '/fiche']);
    expect(JSON.parse(appels[1][1].body)).toEqual({ serveur: 'https://erp.example.test', base: 'pompes', client_id: 42 });
    expect(appels[1][1].headers.Authorization).toBe('Bearer cle-fictive');

    fireEvent.change(panneau.getByLabelText('Base Odoo'), { target: { value: 'autre-base' } });
    expect(panneau.queryByRole('region', { name: 'Fiche Odoo en lecture seule' })).toBeNull();
  });

  it('retire les détails précédents quand la fiche a disparu', async () => {
    const panneau = await choisirClient();
    const consulter = panneau.getByRole('button', { name: 'Consulter la fiche Odoo' });
    fireEvent.click(consulter);
    await panneau.findByRole('region', { name: 'Fiche Odoo en lecture seule' });

    const message = 'Cette fiche client n’est plus disponible dans Odoo.';
    request.mockRejectedValueOnce(new ApiError(404, 'Not Found', message));
    fireEvent.click(consulter);
    expect(await panneau.findByRole('alert')).toHaveTextContent(message);
    expect(panneau.queryByRole('region', { name: 'Fiche Odoo en lecture seule' })).toBeNull();
    expect(consulter).toBeEnabled();
    expect(request.mock.calls.filter(([route]) => route.startsWith(racine)).map(([route]) => route))
      .toEqual([racine + '/clients', racine + '/fiche', racine + '/fiche']);
  });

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
    const annonce = screen.getByRole('tabpanel', { name: 'Pont Odoo' }).querySelector('[aria-live="polite"]');
    expect(annonce).toHaveAttribute('aria-atomic', 'true');
    fireEvent.click(panneau.getByRole('button', { name: 'Annuler l’envoi' }));
    await panneau.findByRole('textbox', { name: 'Texte de la note' });
    expect(annonce).toHaveTextContent('Envoi annulé.');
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
