/**
 * 0.93 (Plateau, passe 1) : une clé Odoo mal tapée laissait le connecteur « Erreur »,
 * avec « Démarrer » et « Supprimer » pour seuls gestes, et la cause hors de vue.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers } from '../../lib/escapeStack';
import type { MCPPreset, MCPServer } from '../../services/api';

const api = vi.hoisted(() => ({
  listMCPServers: vi.fn(), listMCPPresets: vi.fn(), getMCPStatus: vi.fn(), checkMCPPresetRequirements: vi.fn(),
  installMCPPreset: vi.fn(), deleteMCPServer: vi.fn(), startMCPServer: vi.fn(),
}));
vi.mock('../../services/api', async (original) => ({ ...(await original<object>()), ...api }));
import { ToolsPanel } from './ToolsPanel';

const odoo: MCPPreset = {
  id: 'odoo', name: 'Odoo', description: 'Ton ERP Odoo', category: 'crm', url: 'https://www.odoo.com', command: 'uvx',
  args: ['mcp-server-odoo==0.9.0'], env_required: ['ODOO_URL', 'ODOO_DB', 'ODOO_API_KEY'], installed: true, risk_level: 'high',
};
const serveur = (id: string, champs: Partial<MCPServer>): MCPServer => ({
  id, name: 'Odoo', status: 'running', tools: [], command: 'uvx', args: ['mcp-server-odoo==0.9.0'], env: { ODOO_URL: '••••' },
  enabled: true, error: null, created_at: '2026-12-22T01:00:00Z', ...champs,
});
const REFUS = 'Ton Odoo a refusé la connexion : la clé API n’est pas acceptée.';

/** Le moteur rend le nouveau connecteur à l'installation, puis dans la liste relue. */
function repondra(neuf: MCPServer) {
  api.installMCPPreset.mockImplementation(async () => {
    api.listMCPServers.mockResolvedValue([neuf]);
    return neuf;
  });
}

async function corriger() {
  const onError = vi.fn();
  render(<ToolsPanel onError={onError} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Déplier Odoo' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Corriger mes accès' }));
  const fenetre = await screen.findByRole('dialog', { name: 'Configuration Odoo' });
  return { onError, fenetre };
}

describe('corriger les accès d’un connecteur refusé', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    _clearEscapeHandlers();
    api.listMCPServers.mockResolvedValue([serveur('ancien', { status: 'error', error: 'trace', aide: REFUS })]);
    api.listMCPPresets.mockResolvedValue([odoo]);
    api.getMCPStatus.mockResolvedValue({ total_servers: 1, running_servers: 0, total_tools: 0 });
    api.checkMCPPresetRequirements.mockResolvedValue({ all_satisfied: true, commands: {} });
    api.deleteMCPServer.mockResolvedValue(undefined);
  });

  it('les nouveaux accès remplacent le connecteur en erreur', async () => {
    repondra(serveur('neuf', {}));
    const { fenetre } = await corriger();
    for (const [champ, valeur] of [['Adresse de ton Odoo', 'https://exemple.odoo.com'], ['Nom de la base', 'exemple'], ['Clé API Odoo', 'cle-juste']]) {
      fireEvent.change(within(fenetre).getByLabelText(`Valeur de ${champ}`), { target: { value: valeur } });
    }
    await act(async () => { fireEvent.click(within(fenetre).getByRole('button', { name: 'Installer' })); });
    expect(api.deleteMCPServer).toHaveBeenCalledWith('ancien');
    expect(api.installMCPPreset.mock.calls[0]?.slice(0, 2)).toEqual(['odoo', { ODOO_URL: 'https://exemple.odoo.com', ODOO_DB: 'exemple', ODOO_API_KEY: 'cle-juste' }]);
    expect(screen.queryByText('Erreur')).not.toBeInTheDocument();
    expect(screen.getByText('Actif')).toBeInTheDocument();
  });

  it('annuler ne supprime rien', async () => {
    const { fenetre } = await corriger();
    fireEvent.click(within(fenetre).getByRole('button', { name: 'Annuler' }));
    expect(api.deleteMCPServer).not.toHaveBeenCalled();
    expect(screen.getByText('Erreur')).toBeInTheDocument();
  });

  it('un nouveau refus ouvre la fiche avec sa cause', async () => {
    repondra(serveur('neuf', { status: 'error', error: 'trace', aide: REFUS }));
    const { fenetre } = await corriger();
    for (const champ of ['Adresse de ton Odoo', 'Nom de la base', 'Clé API Odoo']) {
      fireEvent.change(within(fenetre).getByLabelText(`Valeur de ${champ}`), { target: { value: 'https://x.test' } });
    }
    await act(async () => { fireEvent.click(within(fenetre).getByRole('button', { name: 'Installer' })); });
    expect(await screen.findByText(REFUS)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Corriger mes accès' })).toBeInTheDocument();
  });
});
