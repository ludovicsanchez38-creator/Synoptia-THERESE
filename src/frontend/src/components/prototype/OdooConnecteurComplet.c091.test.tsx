/**
 * 0.91, point 17 quater, suite (Ludo, carte val-2026-12-07-14, q2, 07/12
 * 20h15) : « Ajouter une entrée "Odoo, connecteur complet" vers le nouveau
 * préréglage, plus une phrase sur la fiche du Pont ».
 *
 * Avant : taper « Odoo » dans Rechercher ne menait qu'au Pont Odoo, qui ne
 * vaut que pour Odoo 19 ; un client en Odoo 18 tombait sur un pont qui ne
 * marche pas chez lui, sans savoir que le connecteur du catalogue existe.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { usePanelStore } from '../../stores/panelStore';
import { ConnecteursServices } from '../settings/ConnecteursServices';
import { CapabilityCenter } from './CapabilityCenter';
import { ouvrirLeConnecteurOdooComplet } from '../../lib/connecteurOdooComplet';

const api = vi.hoisted(() => ({
  getEmailAuthStatus: vi.fn(async () => ({ connected: false, accounts: [] })),
  listEmailLabels: vi.fn(),
  listCalendars: vi.fn(async () => []),
  setupCaldavCalendars: vi.fn(),
}));
vi.mock('../../services/api/email', () => api);
vi.mock('../../services/api/calendar', () => api);

describe('0.91 : « Odoo, connecteur complet »', () => {
  beforeEach(() => {
    _clearEscapeHandlers();
    usePanelStore.getState().closeSettings();
  });

  it('les Capacités proposent les deux Odoo, et le connecteur complet a sa destination', () => {
    const onChoose = vi.fn();
    render(<CapabilityCenter onChoose={onChoose} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rechercher une capacité' }), { target: { value: 'Odoo' } });
    expect(screen.getByRole('button', { name: /^Connecter Odoo/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Odoo, connecteur complet/ }));
    expect(onChoose).toHaveBeenCalledWith(expect.objectContaining({ destination: { kind: 'connexion', service: 'odoo-complet' } }));
  });

  it('le geste ouvre les réglages sur le catalogue, section Odoo', () => {
    ouvrirLeConnecteurOdooComplet();
    const etat = usePanelStore.getState();
    expect({
      ouvert: etat.showSettings,
      onglet: etat.requestedSettingsTab,
      section: etat.requestedSettingsSection,
    }).toEqual({ ouvert: true, onglet: 'tools', section: 'catalogueOdoo' });
  });

  it('la fiche du Pont dit qu’il ne vaut que pour Odoo 19 et renvoie au connecteur complet', async () => {
    await act(async () => { render(<ConnecteursServices ouvrirAgendas={false} />); });
    const fiche = within(screen.getByRole('region', { name: 'Odoo' }));
    expect(fiche.getByText(/ne vaut que pour Odoo 19/)).toHaveTextContent(/connecteur Odoo complet/);
  });
});
