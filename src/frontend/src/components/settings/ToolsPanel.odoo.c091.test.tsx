/**
 * 0.91, point 17 quater (Hydro Group) : de la carte Odoo du catalogue à
 * l'installation, sans ligne de commande. La carte dit ce qu'il faudra
 * renseigner avec des mots de dirigeant, le risque se confirme d'abord
 * (P-106), puis la fenêtre des réglages envoie l'adresse, la base et la clé.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers } from '../../lib/escapeStack';
import type { MCPPreset, MCPServer } from '../../services/api';

const api = vi.hoisted(() => ({
  listMCPServers: vi.fn(),
  listMCPPresets: vi.fn(),
  getMCPStatus: vi.fn(),
  checkMCPPresetRequirements: vi.fn(),
  installMCPPreset: vi.fn(),
  startMCPServer: vi.fn(),
}));
vi.mock('../../services/api', async (original) => ({ ...(await original<object>()), ...api }));
import { ToolsPanel } from './ToolsPanel';

const odoo: MCPPreset = {
  id: 'odoo', name: 'Odoo',
  description: 'Ton ERP Odoo : contacts, ventes, achats, stocks, selon les droits de ta clé API',
  category: 'crm', url: 'https://www.odoo.com', command: 'uvx', args: ['mcp-server-odoo==0.9.0'],
  env_required: ['ODOO_URL', 'ODOO_DB', 'ODOO_API_KEY'], installed: false,
  risk_level: 'high',
  risk_warning: 'Peut lire, créer, modifier et supprimer des données de ton Odoo (clients, devis, factures, stocks), pièces jointes comprises.',
  aide_demarrage: 'THÉRÈSE n’a pas pu ouvrir ton Odoo. Vérifie avec ton administrateur que le module « MCP Server » est installé et que l’utilisateur de la clé est dans le groupe « MCP User », puis le nom de la base et la clé (sur Odoo 20, la clé doit avoir la portée « rpc »).',
};

// Relevé mot pour mot le 07/12/2026 sur la démo publique d'Odoo (sans module) :
// ce que la tête d'avant affichait à l'utilisateur.
const TRACE_SANS_MODULE = 'Le serveur s\'est arrêté avant de répondre (initialize, code 1) : raise OdooConnectionError(f"Connection test failed: {e}") from e | mcp_server_odoo.odoo_errors.OdooConnectionError: Connection test failed: <ProtocolError for demo3.odoo.com/mcp/xmlrpc/common: 404 NOT FOUND>';

const installe: MCPServer = {
  id: 'srv-odoo', name: 'Odoo', status: 'running', tools: [],
  command: 'uvx', args: ['mcp-server-odoo==0.9.0'], env: { ODOO_URL: '••••' }, enabled: true,
  error: null, created_at: '2026-12-07T19:00:00Z',
};

describe('0.91 : brancher Odoo depuis le catalogue', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    _clearEscapeHandlers();
    api.listMCPServers.mockResolvedValue([]);
    api.listMCPPresets.mockResolvedValue([odoo]);
    api.getMCPStatus.mockResolvedValue({ total_servers: 0, running_servers: 0, total_tools: 0 });
    api.checkMCPPresetRequirements.mockResolvedValue({ all_satisfied: true, commands: {} });
    api.installMCPPreset.mockResolvedValue(installe);
  });

  it('la carte dit ce qu’il faudra renseigner, sans nom technique', async () => {
    render(<ToolsPanel onError={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Catalogue des connecteurs' }));
    await screen.findByRole('button', { name: 'Installer Odoo' });
    expect(screen.getByText(/Adresse de ton Odoo, Nom de la base, Clé API Odoo/)).toBeInTheDocument();
    expect(screen.queryByText(/ODOO_URL/)).not.toBeInTheDocument();
  });

  it('confirmer le risque, renseigner les trois réglages, installer', async () => {
    render(<ToolsPanel onError={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Catalogue des connecteurs' }));
    await act(async () => { fireEvent.click(await screen.findByRole('button', { name: 'Installer Odoo' })); });

    const question = await screen.findByRole('dialog', { name: 'Installer Odoo ?' });
    expect(question).toHaveTextContent('supprimer des données de ton Odoo');
    expect(api.installMCPPreset).not.toHaveBeenCalled();
    await act(async () => { fireEvent.click(within(question).getByRole('button', { name: 'Installer' })); });

    const reglages = await screen.findByRole('dialog', { name: 'Configuration Odoo' });
    fireEvent.change(within(reglages).getByLabelText('Valeur de Adresse de ton Odoo'), { target: { value: 'https://exemple.odoo.com' } });
    fireEvent.change(within(reglages).getByLabelText('Valeur de Nom de la base'), { target: { value: 'exemple-prod' } });
    fireEvent.change(within(reglages).getByLabelText('Valeur de Clé API Odoo'), { target: { value: 'cle-de-test' } });
    await act(async () => { fireEvent.click(within(reglages).getByRole('button', { name: 'Installer' })); });

    expect(api.installMCPPreset).toHaveBeenCalledWith('odoo', {
      ODOO_URL: 'https://exemple.odoo.com',
      ODOO_DB: 'exemple-prod',
      ODOO_API_KEY: 'cle-de-test',
    });
  });

  it('ouvert depuis « Odoo, connecteur complet », le catalogue s’ouvre filtré sur Odoo', async () => {
    const todoist: MCPPreset = {
      id: 'todoist', name: 'Todoist', description: 'Gestion de tâches', category: 'productivite',
      command: 'npx', args: ['-y', 'todoist-mcp-server@1.0.7'], installed: false,
    };
    api.listMCPPresets.mockResolvedValue([odoo, todoist]);
    render(<ToolsPanel onError={vi.fn()} presetAOuvrir="odoo" />);
    expect(await screen.findByRole('button', { name: 'Installer Odoo' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Catalogue des connecteurs' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByLabelText('Rechercher dans le catalogue')).toHaveValue('Odoo');
    expect(screen.queryByRole('button', { name: 'Installer Todoist' })).not.toBeInTheDocument();
  });

  it('un refus au démarrage dit quoi vérifier, pas la trace technique', async () => {
    const onError = vi.fn();
    api.installMCPPreset.mockResolvedValue({ ...installe, status: 'error', error: TRACE_SANS_MODULE });
    render(<ToolsPanel onError={onError} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Catalogue des connecteurs' }));
    await act(async () => { fireEvent.click(await screen.findByRole('button', { name: 'Installer Odoo' })); });
    const question = await screen.findByRole('dialog', { name: 'Installer Odoo ?' });
    await act(async () => { fireEvent.click(within(question).getByRole('button', { name: 'Installer' })); });
    const reglages = await screen.findByRole('dialog', { name: 'Configuration Odoo' });
    fireEvent.change(within(reglages).getByLabelText('Valeur de Adresse de ton Odoo'), { target: { value: 'https://exemple.odoo.com' } });
    fireEvent.change(within(reglages).getByLabelText('Valeur de Nom de la base'), { target: { value: 'exemple-prod' } });
    fireEvent.change(within(reglages).getByLabelText('Valeur de Clé API Odoo'), { target: { value: 'cle-de-test' } });
    await act(async () => { fireEvent.click(within(reglages).getByRole('button', { name: 'Installer' })); });

    expect(onError).toHaveBeenCalledTimes(1);
    const message = onError.mock.calls[0][0] as string;
    expect(message).toBe(odoo.aide_demarrage);
    expect(message).not.toMatch(/initialize|OdooConnectionError|404/);
  });

  it('la fiche du connecteur en erreur garde la phrase en tête et la trace repliée', async () => {
    api.listMCPServers.mockResolvedValue([{ ...installe, status: 'error', error: TRACE_SANS_MODULE }]);
    api.listMCPPresets.mockResolvedValue([{ ...odoo, installed: true }]);
    render(<ToolsPanel onError={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: /^Odoo/ }));
    expect(await screen.findByText(odoo.aide_demarrage!)).toBeInTheDocument();
    const detail = screen.getByText('Détail technique').closest('details')!;
    expect(detail).not.toHaveAttribute('open');
    expect(detail).toHaveTextContent('404 NOT FOUND');
  });
});
