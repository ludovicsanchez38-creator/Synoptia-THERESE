/**
 * 0.90.2 (campagne Bruno du 08/12/2026, défaut 2) : après « Démarrer » en
 * échec, la fiche gardait l'ancien détail ; la bonne phrase, que le moteur
 * avait déjà, n'apparaissait qu'en fermant et rouvrant Paramètres. La route
 * répond 500 en échec, et la fiche ne relisait la liste qu'en cas de succès.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers } from '../../lib/escapeStack';
import type { MCPServer } from '../../services/api';

const api = vi.hoisted(() => ({
  listMCPServers: vi.fn(),
  listMCPPresets: vi.fn(),
  getMCPStatus: vi.fn(),
  checkMCPPresetRequirements: vi.fn(),
  startMCPServer: vi.fn(),
}));
vi.mock('../../services/api', async (original) => ({ ...(await original<object>()), ...api }));
import { ToolsPanel } from './ToolsPanel';

const AIDE_TELECHARGEMENT = 'THÉRÈSE n\'a pas pu télécharger le connecteur Odoo. Vérifie ta connexion à Internet ; au bureau, demande à ton informaticien si un proxy bloque les téléchargements.';
const AIDE_ADRESSE = 'THÉRÈSE n\'arrive pas à joindre ton Odoo à cette adresse. Vérifie l\'adresse (elle commence par http:// ou https://) et que ton Odoo est bien en ligne.';

const avant: MCPServer = {
  id: 'srv-odoo', name: 'Odoo', status: 'error', tools: [],
  command: 'uvx', args: ['mcp-server-odoo==0.9.0'], env: { ODOO_URL: '••••' }, enabled: true,
  error: 'Le serveur s\'est arrêté avant de répondre (initialize, code 2) : Caused by: dns error',
  aide: AIDE_TELECHARGEMENT,
  created_at: '2026-12-08T13:00:00Z',
};
const apres: MCPServer = {
  ...avant,
  error: 'Contrôle de connexion à Odoo : Cannot connect to Odoo server (next attempt in 1s)',
  aide: AIDE_ADRESSE,
};

describe('0.90.2 : la fiche du connecteur après « Démarrer »', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    _clearEscapeHandlers();
    api.listMCPPresets.mockResolvedValue([]);
    api.getMCPStatus.mockResolvedValue({ total_servers: 1, running_servers: 0, total_tools: 0 });
    api.checkMCPPresetRequirements.mockResolvedValue({ all_satisfied: true, commands: {} });
  });

  it('un « Démarrer » en échec montre la phrase et le détail à jour, sans rouvrir Paramètres', async () => {
    api.listMCPServers.mockResolvedValueOnce([avant]).mockResolvedValue([apres]);
    // La route répond 500 en échec : le client lève, avec la trace en anglais.
    api.startMCPServer.mockRejectedValue(new Error('Failed to start server: Cannot connect to Odoo server'));
    render(<ToolsPanel onError={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: 'Déplier Odoo' }));
    expect(screen.getByText(AIDE_TELECHARGEMENT)).toBeInTheDocument();

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Démarrer' })); });

    expect(await screen.findByText(AIDE_ADRESSE)).toBeInTheDocument();
    expect(screen.queryByText(AIDE_TELECHARGEMENT)).not.toBeInTheDocument();
    expect(screen.getByText(/Cannot connect to Odoo server \(next attempt/)).toBeInTheDocument();
  });

  it('un « Démarrer » réussi relit aussi l\'état', async () => {
    const actif: MCPServer = { ...avant, status: 'running', error: null, aide: null };
    api.listMCPServers.mockResolvedValueOnce([avant]).mockResolvedValue([actif]);
    api.startMCPServer.mockResolvedValue(actif);
    render(<ToolsPanel onError={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: 'Déplier Odoo' }));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Démarrer' })); });

    expect(screen.queryByText(AIDE_TELECHARGEMENT)).not.toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Arrêter' })).toBeInTheDocument();
  });
});
