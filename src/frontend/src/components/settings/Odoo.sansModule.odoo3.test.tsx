/**
 * Lot odoo3 (essai réel du 07/12/2026 sur un Odoo 18 sans le module « MCP
 * Server ») : la fenêtre propose un choix, avec ou sans module ; sans module,
 * elle demande l'identifiant et dit la lecture seule ; elle dit ce que
 * THÉRÈSE verra avant la clé ; la fiche du connecteur dit la phrase du
 * moteur et « Connecté en tant que … ».
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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

const DROITS_SANS = 'THÉRÈSE verra tout ce que cet utilisateur voit dans Odoo, factures comprises selon ses droits : un vendeur sans droit comptable peut déjà lire des factures et l’agenda de ses collègues. Pour limiter, crée un utilisateur dédié aux droits réduits.';

const odoo: MCPPreset = {
  id: 'odoo', name: 'Odoo', description: 'Ton ERP Odoo', category: 'crm',
  command: 'uvx', args: ['mcp-server-odoo==0.9.0'],
  env_required: ['ODOO_URL', 'ODOO_DB', 'ODOO_API_KEY'], installed: false,
  risk_level: 'high', risk_warning: 'Peut lire, créer, modifier et supprimer des données de ton Odoo.',
  aide_demarrage: 'THÉRÈSE n’a pas pu ouvrir ton Odoo.',
  variantes: [
    {
      id: 'avec_module', libelle: 'Mon Odoo a le module « MCP Server »',
      env_required: ['ODOO_URL', 'ODOO_DB', 'ODOO_API_KEY'],
      prerequis: 'Avant de coller ta clé : ton Odoo doit avoir le module « MCP Server » installé.',
      droits: 'THÉRÈSE verra tout ce que cet utilisateur voit dans Odoo parmi les données activées dans le module.',
    },
    {
      id: 'sans_module', libelle: 'Mon Odoo n’a pas ce module',
      explication: 'THÉRÈSE se connecte alors en lecture seule : elle peut lire ton Odoo, mais ni créer, ni modifier, ni supprimer.',
      env_required: ['ODOO_URL', 'ODOO_DB', 'ODOO_USER', 'ODOO_API_KEY'],
      prerequis: 'Avant de coller ta clé : il te faut aussi l’identifiant de connexion de l’utilisateur à qui appartient la clé.',
      droits: DROITS_SANS,
      risk_warning: 'Peut lire les données de ton Odoo (clients, devis, factures, agenda), pièces jointes comprises.',
    },
  ],
};

const serveur = (champs: Partial<MCPServer>): MCPServer => ({
  id: 'srv-odoo', name: 'Odoo', status: 'running', tools: [],
  command: 'uvx', args: ['mcp-server-odoo==0.9.0'], env: { ODOO_URL: '••••' }, enabled: true,
  error: null, created_at: '2026-12-07T23:00:00Z', ...champs,
});

async function ouvrirLaFenetre() {
  fireEvent.click(await screen.findByRole('button', { name: 'Catalogue des connecteurs' }));
  await act(async () => { fireEvent.click(await screen.findByRole('button', { name: 'Installer Odoo' })); });
  const question = await screen.findByRole('dialog', { name: 'Installer Odoo ?' });
  await act(async () => { fireEvent.click(within(question).getByRole('button', { name: 'Installer' })); });
  return screen.findByRole('dialog', { name: 'Configuration Odoo' });
}

describe('lot odoo3 : Odoo avec ou sans le module', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    _clearEscapeHandlers();
    api.listMCPServers.mockResolvedValue([]);
    api.listMCPPresets.mockResolvedValue([odoo]);
    api.getMCPStatus.mockResolvedValue({ total_servers: 0, running_servers: 0, total_tools: 0 });
    api.checkMCPPresetRequirements.mockResolvedValue({ all_satisfied: true, commands: {} });
    api.installMCPPreset.mockResolvedValue(serveur({ connecte_en_tant_que: 'Charles Essai (charles.essai)' }));
  });

  it('le choix « avec le module » garde les trois réglages et dit les droits avant la clé', async () => {
    render(<ToolsPanel onError={vi.fn()} />);
    const fenetre = await ouvrirLaFenetre();
    const avec = within(fenetre).getByRole('radio', { name: 'Mon Odoo a le module « MCP Server »' });
    expect(avec).toBeChecked();
    expect(within(fenetre).queryByLabelText('Valeur de Identifiant de connexion Odoo')).not.toBeInTheDocument();
    const droits = within(fenetre).getByText(/parmi les données activées dans le module/);
    const cle = within(fenetre).getByLabelText('Valeur de Clé API Odoo');
    expect(droits.compareDocumentPosition(cle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('sans module : l’identifiant en plus, la lecture seule dite, la variante envoyée', async () => {
    render(<ToolsPanel onError={vi.fn()} />);
    const fenetre = await ouvrirLaFenetre();
    fireEvent.click(within(fenetre).getByRole('radio', { name: 'Mon Odoo n’a pas ce module' }));
    expect(within(fenetre).getByText(/en lecture seule/)).toBeInTheDocument();
    // Le risque affiché suit le choix : plus de « supprimer » au-dessus de « lecture seule ».
    expect(within(fenetre).getByText(/Peut lire les données de ton Odoo/)).toBeInTheDocument();
    expect(within(fenetre).queryByText(/supprimer des données/)).not.toBeInTheDocument();
    expect(within(fenetre).getByText(DROITS_SANS)).toBeInTheDocument();
    const identifiant = within(fenetre).getByLabelText('Valeur de Identifiant de connexion Odoo') as HTMLInputElement;
    expect(identifiant.type).toBe('text');
    fireEvent.change(within(fenetre).getByLabelText('Valeur de Adresse de ton Odoo'), { target: { value: 'http://127.0.0.1:18069' } });
    fireEvent.change(within(fenetre).getByLabelText('Valeur de Nom de la base'), { target: { value: 'essai_hydro' } });
    fireEvent.change(within(fenetre).getByLabelText('Valeur de Clé API Odoo'), { target: { value: 'cle-de-test' } });
    const installer = within(fenetre).getByRole('button', { name: 'Installer' });
    expect(installer).toBeDisabled();
    fireEvent.change(identifiant, { target: { value: ' charles.essai ' } });
    await act(async () => { fireEvent.click(installer); });
    expect(api.installMCPPreset).toHaveBeenCalledWith('odoo', {
      ODOO_URL: 'http://127.0.0.1:18069', ODOO_DB: 'essai_hydro',
      ODOO_USER: 'charles.essai', ODOO_API_KEY: 'cle-de-test',
    }, 'sans_module');
    // Le mode n'est jamais envoyé par l'écran : le moteur le fixe.
    expect(JSON.stringify(api.installMCPPreset.mock.calls)).not.toContain('ODOO_YOLO');
  });

  it('un connecteur Odoo actif dit sous qui THÉRÈSE est connectée', async () => {
    api.listMCPServers.mockResolvedValue([serveur({ connecte_en_tant_que: 'Charles Essai (charles.essai)' })]);
    render(<ToolsPanel onError={vi.fn()} />);
    expect(await screen.findByText('Connecté en tant que Charles Essai (charles.essai)')).toBeInTheDocument();
    expect(screen.queryByText('Droits à vérifier dans le service d’origine')).not.toBeInTheDocument();
  });

  it('la fiche en erreur dit la phrase du moteur, la trace sous « Détail technique »', async () => {
    const aide = 'THÉRÈSE n’arrive pas à joindre ton Odoo à cette adresse.';
    api.listMCPServers.mockResolvedValue([serveur({
      status: 'error', error: 'Contrôle de connexion à Odoo : Cannot connect to Odoo server (next attempt in 1s)', aide,
    })]);
    render(<ToolsPanel onError={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Déplier Odoo' }));
    expect(await screen.findByText(aide)).toBeInTheDocument();
    expect(screen.queryByText('THÉRÈSE n’a pas pu ouvrir ton Odoo.')).not.toBeInTheDocument();
    expect(screen.getByText('Détail technique')).toBeInTheDocument();
  });

  it('une redirection explique quoi vérifier et garde la trace anglaise repliée', async () => {
    const aide = 'Odoo renvoie THÉRÈSE vers une autre page. Garde ta clé et demande à ton administrateur de vérifier l’adresse de connexion à Odoo. N’ajoute rien à la fin de l’adresse.';
    const error = 'Odoo redirected the request (HTTP 303) to /en/web/version. Set ODOO_URL to the address it redirects to.';
    api.listMCPServers.mockResolvedValue([serveur({ status: 'error', error, aide })]);
    render(<ToolsPanel onError={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Déplier Odoo' }));
    await waitFor(() => expect(screen.getByText(aide)).toBeVisible());
    const detail = screen.getByText('Détail technique').closest('details')!;
    expect(detail.open).toBe(false);
    expect(within(detail).getByText(error)).not.toBeVisible();
  });

  it('une installation en erreur annonce la phrase du moteur', async () => {
    const onError = vi.fn();
    const aide = 'Ton Odoo a refusé la connexion : la clé API, l’identifiant de connexion ou le nom de la base n’est pas accepté.';
    api.installMCPPreset.mockResolvedValue(serveur({ status: 'error', error: 'Authentication failed', aide }));
    render(<ToolsPanel onError={onError} />);
    const fenetre = await ouvrirLaFenetre();
    fireEvent.change(within(fenetre).getByLabelText('Valeur de Adresse de ton Odoo'), { target: { value: 'http://127.0.0.1:18069' } });
    fireEvent.change(within(fenetre).getByLabelText('Valeur de Nom de la base'), { target: { value: 'x' } });
    fireEvent.change(within(fenetre).getByLabelText('Valeur de Clé API Odoo'), { target: { value: 'y' } });
    await act(async () => { fireEvent.click(within(fenetre).getByRole('button', { name: 'Installer' })); });
    expect(onError).toHaveBeenCalledWith(aide);
  });
});
