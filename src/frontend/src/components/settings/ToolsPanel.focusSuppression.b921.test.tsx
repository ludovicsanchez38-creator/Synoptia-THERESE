/**
 * B-921 : la question « Supprimer ce connecteur ? » se déclarait modale
 * (aria-modal) sans y mettre le focus ni le rendre au bouton d'origine : au
 * clavier, on restait derrière le voile.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers, runTopEscapeHandler } from '../../lib/escapeStack';

const api = vi.hoisted(() => ({ deleteMCPServer: vi.fn(), listMCPServers: vi.fn() }));
vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  listMCPServers: api.listMCPServers,
  listMCPPresets: vi.fn().mockResolvedValue([]),
  getMCPStatus: vi.fn().mockResolvedValue({ total_servers: 1, running_servers: 0, total_tools: 0 }),
  checkMCPPresetRequirements: vi.fn().mockResolvedValue({ all_satisfied: true, commands: {} }),
  deleteMCPServer: api.deleteMCPServer,
}));

import { ToolsPanel } from './ToolsPanel';

function reponseDifferee() {
  let resoudre!: () => void;
  let refuser!: (erreur: Error) => void;
  const promesse = new Promise<void>((resolve, reject) => {
    resoudre = resolve;
    refuser = reject;
  });
  return { promesse, resoudre, refuser };
}

describe('ToolsPanel - B-921, focus de la question de suppression', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    _clearEscapeHandlers();
    api.deleteMCPServer.mockReset();
    api.listMCPServers.mockReset().mockResolvedValue([
      { id: 's1', name: 'filesystem', command: 'npx', args: [], status: 'stopped', env: {}, created_at: '2026-09-01T10:00:00Z', tools: [] },
    ]);
  });

  it('le focus entre dans la question et revient à « Supprimer » après « Annuler »', async () => {
    render(<ToolsPanel onError={vi.fn()} />);
    fireEvent.click(await screen.findByText('filesystem'));
    const supprimer = await screen.findByRole('button', { name: 'Supprimer' });
    supprimer.focus();
    fireEvent.click(supprimer);
    const question = await screen.findByRole('dialog', { name: 'Confirmer la suppression du connecteur' });

    await waitFor(() => expect(question.contains(document.activeElement)).toBe(true));

    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Confirmer la suppression du connecteur' })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(supprimer));
    expect(api.deleteMCPServer).not.toHaveBeenCalled();
  });

  it('après la suppression, garde le catalogue focalisable même si la relecture échoue', async () => {
    const suppression = reponseDifferee();
    api.deleteMCPServer.mockReturnValue(suppression.promesse);
    const onError = vi.fn();
    render(<ToolsPanel onError={onError} />);
    const catalogue = await screen.findByRole('button', { name: 'Catalogue des connecteurs' });
    expect(screen.getByText(/^0 actif\(s\) sur 1/)).toBeInTheDocument();
    fireEvent.click(await screen.findByText('filesystem'));
    const supprimer = await screen.findByRole('button', { name: 'Supprimer' });
    supprimer.focus();
    fireEvent.click(supprimer);
    const question = await screen.findByRole('dialog', { name: 'Confirmer la suppression du connecteur' });
    fireEvent.click(within(question).getByRole('button', { name: 'Supprimer' }));

    const relecture = reponseDifferee();
    api.listMCPServers.mockReturnValue(relecture.promesse);
    await act(async () => { suppression.resoudre(); });
    await waitFor(() => expect(question).not.toBeInTheDocument());
    expect(api.deleteMCPServer).toHaveBeenCalledExactlyOnceWith('s1');
    expect(screen.queryByText('filesystem')).not.toBeInTheDocument();
    expect(screen.queryByText(/^0 actif\(s\) sur 1/)).not.toBeInTheDocument();
    expect(catalogue).toHaveFocus();
    await act(async () => { relecture.refuser(new Error('Moteur indisponible')); });
    expect(screen.queryByText('filesystem')).not.toBeInTheDocument();
    expect(catalogue).toHaveFocus();
  });

  it('pendant la suppression, conserve la question et ignore les confirmations répétées', async () => {
    const suppression = reponseDifferee();
    api.deleteMCPServer.mockReturnValue(suppression.promesse);
    const onError = vi.fn();
    render(<ToolsPanel onError={onError} />);
    fireEvent.click(await screen.findByText('filesystem'));
    const supprimer = await screen.findByRole('button', { name: 'Supprimer' });
    supprimer.focus();
    fireEvent.click(supprimer);
    const question = await screen.findByRole('dialog', { name: 'Confirmer la suppression du connecteur' });
    const confirmer = within(question).getByRole('button', { name: 'Supprimer' });
    confirmer.focus();
    fireEvent.click(confirmer);
    fireEvent.click(confirmer);
    fireEvent.click(within(question).getByRole('button', { name: 'Annuler' }));
    act(() => { runTopEscapeHandler(); });

    expect(api.deleteMCPServer).toHaveBeenCalledExactlyOnceWith('s1');
    expect(question).toBeInTheDocument();
    expect(within(question).getByRole('status')).toHaveTextContent('Suppression en cours…');
    expect(confirmer).toHaveFocus();
    await act(async () => { suppression.refuser(new Error('Suppression refusée')); });
    await waitFor(() => expect(question).not.toBeInTheDocument());
    expect(onError).toHaveBeenCalledWith(expect.stringContaining('Suppression refusée'));
    expect(supprimer).toBeInTheDocument();
    expect(supprimer).toHaveFocus();
  });
});
