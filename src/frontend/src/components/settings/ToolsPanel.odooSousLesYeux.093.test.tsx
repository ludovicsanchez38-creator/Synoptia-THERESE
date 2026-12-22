/** 0.93 : venu de « Connecter Odoo », on arrive sur le connecteur, pas en haut de la fenêtre où attend le Pont. */
import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { MCPPreset, MCPServer } from '../../services/api';

const api = vi.hoisted(() => ({
  listMCPServers: vi.fn(), listMCPPresets: vi.fn(), getMCPStatus: vi.fn(), checkMCPPresetRequirements: vi.fn(),
}));
vi.mock('../../services/api', async (original) => ({ ...(await original<object>()), ...api }));
import { ToolsPanel } from './ToolsPanel';

const odoo: MCPPreset = {
  id: 'odoo', name: 'Odoo', description: 'Ton ERP Odoo', category: 'crm', command: 'uvx', args: ['mcp-server-odoo==0.9.0'], installed: false,
};
const serveur: MCPServer = {
  id: 'srv-odoo', name: 'Odoo', status: 'running', tools: [], command: 'uvx', args: ['mcp-server-odoo==0.9.0'],
  env: {}, enabled: true, error: null, created_at: '2026-12-07T19:00:00Z',
};
const amenes: string[] = [];

beforeEach(() => {
  amenes.length = 0;
  Element.prototype.scrollIntoView = function amener(this: Element) { amenes.push(this.id); };
  api.listMCPServers.mockResolvedValue([]);
  api.listMCPPresets.mockResolvedValue([odoo]);
  api.getMCPStatus.mockResolvedValue({ total_servers: 0, running_servers: 0, total_tools: 0 });
  api.checkMCPPresetRequirements.mockResolvedValue({ all_satisfied: true, commands: {} });
});

it('pas encore branché : le catalogue filtré vient sous les yeux, prêt au clavier', async () => {
  render(<ToolsPanel onError={vi.fn()} presetAOuvrir="odoo" />);
  await waitFor(() => expect(amenes).toContain('mcp-presets-panel'));
  expect(screen.getByLabelText('Rechercher dans le catalogue')).toHaveFocus();
});

it('déjà branché : sa fiche s’ouvre, sans repasser par le catalogue', async () => {
  api.listMCPServers.mockResolvedValue([serveur]);
  render(<ToolsPanel onError={vi.fn()} presetAOuvrir="odoo" />);
  await waitFor(() => expect(amenes).toContain('mcp-server-details-srv-odoo'));
  expect(screen.queryByLabelText('Rechercher dans le catalogue')).toBeNull();
});

it('ouverte sans venir d’Odoo, la page ne bouge pas', async () => {
  render(<ToolsPanel onError={vi.fn()} />);
  await screen.findByRole('button', { name: 'Catalogue des connecteurs' });
  await new Promise((r) => setTimeout(r, 450));
  expect(amenes).toEqual([]);
});

it('la fiche du catalogue montre qu’elle s’installe d’un clic, sauf si sa commande manque', async () => {
  const { unmount } = render(<ToolsPanel onError={vi.fn()} presetAOuvrir="odoo" />);
  expect(await screen.findByText('Installer')).toBeInTheDocument();
  unmount();
  api.checkMCPPresetRequirements.mockResolvedValue({
    all_satisfied: false, help_message: '', commands: { uvx: { available: false, aide: 'Installe uv.' } },
  });
  render(<ToolsPanel onError={vi.fn()} presetAOuvrir="odoo" />);
  expect(await screen.findByText(/Indisponible sur cet ordinateur/)).toBeInTheDocument();
  expect(screen.queryByText('Installer')).toBeNull();
});
