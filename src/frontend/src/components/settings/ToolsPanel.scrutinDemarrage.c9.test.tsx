/**
 * La fiche relit l'état individuel pendant le démarrage et le fonctionnement.
 * Elle doit retirer un accès devenu indisponible sur place.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  listMCPServers: vi.fn(),
  listMCPPresets: vi.fn(),
  lireAccesFichiers: vi.fn(),
  startMCPServer: vi.fn(),
  stopMCPServer: vi.fn(),
}));
vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  listMCPServers: api.listMCPServers,
  listMCPPresets: api.listMCPPresets,
  lireAccesFichiers: api.lireAccesFichiers,
  startMCPServer: api.startMCPServer,
  stopMCPServer: api.stopMCPServer,
  getMCPStatus: vi.fn().mockResolvedValue({ total_servers: 1, running: 0, stopped: 0, error: 0 }),
  checkMCPPresetRequirements: vi.fn().mockResolvedValue({ all_satisfied: true, commands: {} }),
}));

import { ToolsPanel } from './ToolsPanel';

const serveur = (status: string) => ({
  id: 's1', name: 'filesystem', command: 'npx', args: [], status, env: {}, created_at: '2026-09-01T10:00:00Z', tools: [],
});

it.each([
  { avant: 'running', action: 'Arrêter', apres: 'stopped', suite: 'Démarrer', appel: api.stopMCPServer },
  { avant: 'stopped', action: 'Démarrer', apres: 'running', suite: 'Arrêter', appel: api.startMCPServer },
])('garde le focus de « $action » à « $suite »', async ({ avant, action, apres, suite, appel }) => {
  api.listMCPPresets.mockReset().mockResolvedValue([]);
  api.listMCPServers.mockReset().mockResolvedValueOnce([serveur(avant)]).mockResolvedValue([serveur(apres)]);
  appel.mockReset().mockResolvedValue(serveur(apres));

  render(<ToolsPanel onError={vi.fn()} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Déplier filesystem' }));
  const bouton = screen.getByRole('button', { name: action });
  bouton.focus();
  fireEvent.click(bouton);

  const boutonApres = await screen.findByRole('button', { name: suite });
  expect(appel).toHaveBeenCalledExactlyOnceWith('s1');
  expect(boutonApres).toHaveFocus();
});

describe('ToolsPanel - B-875 et j89-connecteurs-005, suivi des serveurs', () => {
  beforeEach(() => {
    api.listMCPServers.mockReset();
    api.listMCPPresets.mockReset().mockResolvedValue([]);
    api.lireAccesFichiers.mockReset();
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  });
  afterEach(() => vi.useRealTimers());

  it('suit le démarrage puis la perte du processus, et s’arrête après l’erreur', async () => {
    api.listMCPServers
      .mockResolvedValueOnce([serveur('starting')])
      .mockResolvedValueOnce([serveur('running')])
      .mockResolvedValue([serveur('error')]);
    render(<ToolsPanel onError={vi.fn()} />);
    await screen.findByText('filesystem');
    expect(api.listMCPServers).toHaveBeenCalledTimes(1);
    // B-1196 : le nom s'affiche parfois avant que l'effet ne pose le scrutin ;
    // avancer le temps à ce moment ne déclenchait rien (1 échec sur 60).
    for (let i = 0; i < 20 && vi.getTimerCount() === 0; i++) {
      await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    }
    expect(vi.getTimerCount()).toBeGreaterThan(0);

    await act(async () => { vi.advanceTimersByTime(3100); await Promise.resolve(); });
    expect(api.listMCPServers).toHaveBeenCalledTimes(2);
    // B-1196 : une seule microtâche ne suffisait pas toujours à propager le
    // « running » (1 échec sur 6 à 10) ; une vraie tâche (setTimeout n'est pas
    // simulé ici) vide toute la chaîne de promesses du rafraîchissement.
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    expect(screen.getByText('Actif', { exact: true })).toBeInTheDocument();

    await act(async () => { vi.advanceTimersByTime(3100); await Promise.resolve(); });
    expect(api.listMCPServers).toHaveBeenCalledTimes(3);
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    expect(screen.getByText('Erreur', { exact: true })).toBeInTheDocument();
    expect(screen.queryByText('Actif', { exact: true })).not.toBeInTheDocument();

    await act(async () => { vi.advanceTimersByTime(3100); await Promise.resolve(); });
    expect(api.listMCPServers).toHaveBeenCalledTimes(3);
  });

  it('conserve le dossier tant que la fiche reste identique et le vérifie après une coupure', async () => {
    const fichiers = { ...serveur('running'), name: 'Mes documents', args: ['serveur-fichiers', '/fictif/Documents'] };
    api.listMCPPresets.mockResolvedValue([{
      id: 'filesystem', name: 'Fichiers', command: 'npx',
      args: ['serveur-fichiers', '{WORKING_DIRECTORY}'],
    }]);
    api.listMCPServers
      .mockResolvedValueOnce([fichiers])
      .mockResolvedValueOnce([{ ...fichiers }])
      .mockRejectedValueOnce(new Error('Moteur indisponible'))
      .mockResolvedValue([{ ...fichiers }]);
    api.lireAccesFichiers
      .mockResolvedValueOnce({ etat: 'verifie', dossier: '/fictif/Documents' })
      .mockResolvedValue({ etat: 'verifie', dossier: '/fictif/Autres' });

    render(<ToolsPanel onError={vi.fn()} />);
    const dossierAvant = await screen.findByText('Dossier autorisé par le connecteur · /fictif/Documents');

    await act(async () => { vi.advanceTimersByTime(3000); });
    expect(dossierAvant).toBeInTheDocument();
    expect(api.lireAccesFichiers).toHaveBeenCalledTimes(1);

    await act(async () => { vi.advanceTimersByTime(3000); });
    expect(screen.getByText('Mes documents')).toBeInTheDocument();
    expect(screen.getByText('État à vérifier')).toBeInTheDocument();
    expect(screen.getByText('Accès à vérifier')).toBeInTheDocument();
    expect(screen.queryByText('Actif', { exact: true })).not.toBeInTheDocument();
    expect(dossierAvant).not.toBeInTheDocument();

    await act(async () => { vi.advanceTimersByTime(3000); });
    expect(screen.getByText('Dossier autorisé par le connecteur · /fictif/Autres')).toBeInTheDocument();
    expect(screen.getByText('Actif', { exact: true })).toBeInTheDocument();
    expect(api.lireAccesFichiers).toHaveBeenCalledTimes(2);
  });

  it('attend une lecture retardée avant de relire et l’annule à la fermeture', async () => {
    api.listMCPServers.mockResolvedValueOnce([serveur('running')]).mockImplementation(() => new Promise(() => {}));
    const { unmount } = render(<ToolsPanel onError={vi.fn()} />);
    await act(async () => {});
    expect(screen.getByText('Actif', { exact: true })).toBeInTheDocument();
    expect(api.listMCPServers).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(1);

    await act(async () => { vi.advanceTimersByTime(6000); });
    expect(api.listMCPServers).toHaveBeenCalledTimes(2);
    const signal: AbortSignal = api.listMCPServers.mock.calls[1][0];
    expect(signal.aborted).toBe(false);
    unmount();
    expect(signal.aborted).toBe(true);

    await act(async () => { vi.advanceTimersByTime(6000); });
    expect(api.listMCPServers).toHaveBeenCalledTimes(2);
  });
});

describe('ToolsPanel - j89-connecteurs-006, reprise de la vérification du dossier', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    const fichiers = { ...serveur('running'), name: 'Mes documents', args: ['serveur-fichiers', '/fictif/Documents'] };
    api.listMCPServers.mockReset().mockImplementation(async () => [{ ...fichiers }]);
    api.listMCPPresets.mockReset().mockResolvedValue([{
      id: 'filesystem', name: 'Fichiers', command: 'npx',
      args: ['serveur-fichiers', '{WORKING_DIRECTORY}'],
    }]);
    api.lireAccesFichiers.mockReset().mockResolvedValue({ etat: 'a_verifier', dossier: null });
  });
  afterEach(() => vi.useRealTimers());

  it.each(['a_verifier', 'lecture interrompue'])('retrouve le dossier sur place après %s', async (premiereLecture) => {
    if (premiereLecture === 'lecture interrompue') {
      api.lireAccesFichiers.mockRejectedValueOnce(new Error('Coupure locale fictive'));
    } else {
      api.lireAccesFichiers.mockResolvedValueOnce({ etat: 'a_verifier', dossier: null });
    }
    api.lireAccesFichiers.mockResolvedValue({ etat: 'verifie', dossier: '/fictif/Documents' });

    await act(async () => { render(<ToolsPanel onError={vi.fn()} />); });
    expect(screen.getByText('Dossier à vérifier')).toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(screen.getByText('Actif', { exact: true })).toBeInTheDocument();
    expect(screen.getByText('Dossier autorisé par le connecteur · /fictif/Documents')).toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
    expect(api.lireAccesFichiers).toHaveBeenCalledTimes(2);
  });

  it('borne la reprise si le dossier reste invérifiable', async () => {
    await act(async () => { render(<ToolsPanel onError={vi.fn()} />); });
    await act(async () => { await vi.advanceTimersByTimeAsync(12000); });

    expect(screen.getByText('Dossier à vérifier')).toBeInTheDocument();
    expect(api.lireAccesFichiers).toHaveBeenCalledTimes(2);
  });

  it('annule la reprise si la fiche est fermée', async () => {
    const rendu = render(<ToolsPanel onError={vi.fn()} />);
    await act(async () => {});
    expect(screen.getByText('Dossier à vérifier')).toBeInTheDocument();
    rendu.unmount();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(api.lireAccesFichiers).toHaveBeenCalledTimes(1);
  });
});

describe('ToolsPanel - j89-connecteurs-007, reprise de la lecture des installations', () => {
  const fichiers = { ...serveur('running'), name: 'Mes documents', args: ['serveur-fichiers', '/fictif/Documents'] };
  const préréglage = {
    id: 'filesystem', name: 'Fichiers', command: 'npx',
    args: ['serveur-fichiers', '{WORKING_DIRECTORY}'],
  };

  beforeEach(() => {
    vi.useFakeTimers();
    api.listMCPServers.mockReset();
    api.listMCPPresets.mockReset();
    api.lireAccesFichiers.mockReset().mockResolvedValue({ etat: 'verifie', dossier: '/fictif/Documents' });
  });
  afterEach(() => vi.useRealTimers());

  it('retrouve Fichiers et vérifie son accès après une ouverture pendant la coupure', async () => {
    api.listMCPServers.mockRejectedValueOnce(new Error('Moteur indisponible')).mockResolvedValue([fichiers]);
    api.listMCPPresets.mockRejectedValueOnce(new Error('Moteur indisponible')).mockResolvedValue([préréglage]);

    await act(async () => { render(<ToolsPanel onError={vi.fn()} />); });
    const fiche = within(screen.getByRole('region', { name: 'Fichiers' }));
    expect(fiche.getByText('Impossible de vérifier les connecteurs installés.')).toBeInTheDocument();
    expect(api.lireAccesFichiers).not.toHaveBeenCalled();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(fiche.getByText('Mes documents')).toBeInTheDocument();
    expect(fiche.getByText('Actif', { exact: true })).toBeInTheDocument();
    expect(fiche.getByText('Dossier autorisé par le connecteur · /fictif/Documents')).toBeInTheDocument();
    expect(api.listMCPPresets).toHaveBeenCalledTimes(2);
  });

  it('retrouve le catalogue même si les installations déjà lues sont toutes arrêtées', async () => {
    api.listMCPServers.mockResolvedValue([{ ...fichiers, status: 'stopped' }]);
    api.listMCPPresets.mockRejectedValueOnce(new Error('Catalogue indisponible')).mockResolvedValue([préréglage]);

    await act(async () => { render(<ToolsPanel onError={vi.fn()} />); });
    const fiche = within(screen.getByRole('region', { name: 'Fichiers' }));
    expect(fiche.getByText('Impossible d’identifier Fichiers sans le catalogue.')).toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(fiche.getByText('Mes documents')).toBeInTheDocument();
    expect(fiche.getByText('Arrêté')).toBeInTheDocument();
    expect(fiche.getByText('Accès indisponible')).toBeInTheDocument();
    expect(api.lireAccesFichiers).not.toHaveBeenCalled();

    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(api.listMCPPresets).toHaveBeenCalledTimes(2);
    expect(api.listMCPServers).toHaveBeenCalledTimes(2);
  });
});
