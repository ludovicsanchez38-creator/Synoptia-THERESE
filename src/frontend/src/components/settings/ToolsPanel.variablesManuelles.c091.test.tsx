/**
 * 0.91, point 17 quater : l'ajout manuel d'un connecteur envoyait nom,
 * commande, arguments et démarrage, jamais de variables, alors que le moteur
 * sait les chiffrer. Un serveur réglé par variables (Odoo : ODOO_URL,
 * ODOO_API_KEY...) ne pouvait pas s'ajouter à la main.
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
  createMCPServer: vi.fn(),
  startMCPServer: vi.fn(),
}));
vi.mock('../../services/api', async (original) => ({ ...(await original<object>()), ...api }));
import { ToolsPanel } from './ToolsPanel';

const cree: MCPServer = {
  id: 'srv-main', name: 'Odoo maison', status: 'stopped', tools: [],
  command: 'uvx', args: ['mcp-server-odoo'], env: { ODOO_URL: '••••' }, enabled: true,
  error: null, created_at: '2026-12-07T19:00:00Z',
};

async function ouvrirFormulaire() {
  render(<ToolsPanel onError={vi.fn()} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Ajouter manuellement' }));
  fireEvent.change(screen.getByLabelText('Nom'), { target: { value: 'Odoo maison' } });
  fireEvent.change(screen.getByLabelText('Commande'), { target: { value: 'uvx' } });
  fireEvent.change(screen.getByLabelText('Arguments (séparés par espaces)'), { target: { value: 'mcp-server-odoo' } });
}

function ajouterVariable(rang: number, nom: string, valeur: string) {
  fireEvent.click(screen.getByRole('button', { name: 'Ajouter une variable' }));
  fireEvent.change(screen.getByLabelText(`Nom de la variable ${rang}`), { target: { value: nom } });
  fireEvent.change(screen.getByLabelText(`Valeur de la variable ${rang}`), { target: { value: valeur } });
}

describe('0.91 : variables dans l’ajout manuel d’un connecteur', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    _clearEscapeHandlers();
    api.listMCPServers.mockResolvedValue([]);
    api.listMCPPresets.mockResolvedValue([]);
    api.getMCPStatus.mockResolvedValue({ total_servers: 0, running_servers: 0, total_tools: 0 });
    api.checkMCPPresetRequirements.mockResolvedValue({ all_satisfied: true, commands: {} });
    api.createMCPServer.mockResolvedValue(cree);
  });

  it('envoie les variables saisies, valeurs masquées à l’écran', async () => {
    await ouvrirFormulaire();
    ajouterVariable(1, 'ODOO_URL', 'https://exemple.odoo.com');
    ajouterVariable(2, ' ODOO_API_KEY ', 'cle-de-test');
    expect((screen.getByLabelText('Valeur de la variable 2') as HTMLInputElement).type).toBe('password');
    expect(screen.getByText(/chiffrées/)).toBeInTheDocument();

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Ajouter' })); });
    expect(api.createMCPServer).toHaveBeenCalledWith({
      name: 'Odoo maison',
      command: 'uvx',
      args: ['mcp-server-odoo'],
      env: { ODOO_URL: 'https://exemple.odoo.com', ODOO_API_KEY: 'cle-de-test' },
      enabled: true,
    });
  });

  it('une ligne laissée vide est ignorée, une ligne retirée ne part pas', async () => {
    await ouvrirFormulaire();
    ajouterVariable(1, 'ODOO_DB', 'exemple-prod');
    ajouterVariable(2, 'ODOO_LOCALE', 'fr_FR');
    fireEvent.click(screen.getByRole('button', { name: 'Ajouter une variable' }));
    fireEvent.click(screen.getByRole('button', { name: 'Retirer la variable 2' }));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Ajouter' })); });
    expect(api.createMCPServer).toHaveBeenCalledWith(expect.objectContaining({ env: { ODOO_DB: 'exemple-prod' } }));
  });

  it.each([
    ['ODOO URL', 'n’est pas un nom de variable'],
    ['PATH', 'réservée'],
    ['', 'Donne un nom'],
  ])('« %s » est signalé et bloque l’ajout', async (nom, message) => {
    await ouvrirFormulaire();
    ajouterVariable(1, nom, 'valeur');
    expect(screen.getByRole('alert')).toHaveTextContent(message);
    expect(screen.getByRole('button', { name: 'Ajouter' })).toBeDisabled();
  });

  it('deux fois le même nom est signalé', async () => {
    await ouvrirFormulaire();
    ajouterVariable(1, 'ODOO_DB', 'a');
    ajouterVariable(2, 'ODOO_DB', 'b');
    expect(screen.getByRole('alert')).toHaveTextContent('deux fois');
    expect(screen.getByRole('button', { name: 'Ajouter' })).toBeDisabled();
  });
});
