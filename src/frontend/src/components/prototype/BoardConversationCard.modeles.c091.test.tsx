/**
 * THÉRÈSE 0.91, point 17 quindecies : un couple fournisseur et modèle par
 * conseiller (Ludo, TG 24959 : « choisir plusieurs models chez un même
 * provider dans le board, exemple Synthetic »).
 *
 * Le même menu par conseiller propose désormais chaque modèle de chaque
 * fournisseur dont la clé est saisie. Le choix du modèle est gardé à part
 * (`CLE_DES_MODELES`) : les choix de fournisseur déjà enregistrés par les
 * testeurs se relisent tels quels, sur la tête de liste, comme avant.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({
  getFournisseursDuBoard: vi.fn(),
  getOllamaStatus: vi.fn().mockResolvedValue({ available: false, models: [] }),
}));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, ...apiMocks };
});
vi.mock('../../lib/modeDuBoardParDefaut', () => ({ modeDuBoardParDefaut: () => Promise.resolve('cloud') }));

import type { FournisseursDuBoard } from '../../services/api';
import { CLE_DES_MODELES, CLE_DU_CHOIX } from '../../lib/fournisseursDuBoard';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import type { BoardRunState, BoardWorkspaceData } from './usePrototypeBoardData';

const ROLES = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];

const SYNTHETIC_ET_MISTRAL: FournisseursDuBoard = {
  disponibles: [
    {
      fournisseur: 'synthetic',
      modele: 'syn:large:text',
      modeles: [
        { id: 'syn:large:text', nom: 'Synthetic Large' },
        { id: 'hf:zai-org/GLM-5.3', nom: 'GLM 5.3' },
        { id: 'hf:moonshotai/Kimi-K3.1-Pro', nom: 'Kimi K3.1 Pro' },
      ],
    },
    {
      fournisseur: 'mistral',
      modele: 'mistral-large-3',
      modeles: [{ id: 'mistral-large-3', nom: 'Mistral Large 3' }],
    },
  ],
  par_defaut: Object.fromEntries(ROLES.map((r) => [r, 'synthetic'])),
  historiques: {},
  synthese: 'synthetic',
};

const stockage = new Map<string, string>();

function selectDe(nom: string): HTMLSelectElement {
  return within(screen.getByTestId('board-fournisseurs')).getByLabelText(nom) as HTMLSelectElement;
}

function preparer() {
  fireEvent.change(screen.getByLabelText('Question stratégique'), {
    target: { value: 'Dois-je ouvrir un second atelier cette année ?' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
}

const idleRun: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
  advisors: {}, synthesis: null, decisionId: null, error: null,
};
const workspace: BoardWorkspaceData = { advisors: [], decisions: [] };

function canevas(onStart = vi.fn().mockResolvedValue(undefined)) {
  const rendu = render(<BoardWorkspaceCanvas
    resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
    run={idleRun} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
    onStart={onStart} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
  />);
  return { onStart, unmount: rendu.unmount };
}

beforeEach(() => {
  vi.clearAllMocks();
  stockage.clear();
  vi.mocked(window.localStorage.getItem).mockImplementation((k: string) => stockage.get(k) ?? null);
  vi.mocked(window.localStorage.setItem).mockImplementation((k: string, v: string) => { stockage.set(k, v); });
  apiMocks.getOllamaStatus.mockResolvedValue({ available: false, models: [] });
  apiMocks.getFournisseursDuBoard.mockResolvedValue(SYNTHETIC_ET_MISTRAL);
});

describe('17 quindecies : plusieurs modèles chez un même fournisseur', () => {
  it('chaque modèle de chaque fournisseur est proposé à chaque conseiller', async () => {
    canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('synthetic'));
    const libelles = [...selectDe("L'Analyste").options].map((o) => o.textContent);
    expect(libelles).toEqual([
      'Synthetic · Synthetic Large',
      'Synthetic · GLM 5.3',
      'Synthetic · Kimi K3.1 Pro',
      'Mistral · Mistral Large 3',
    ]);
  });

  it('deux conseillers chez Synthetic avec deux modèles : gardé, rappelé, envoyé', async () => {
    const premier = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('synthetic'));
    const glm = [...selectDe("L'Analyste").options].find((o) => o.textContent === 'Synthetic · GLM 5.3');
    const kimi = [...selectDe('Le Stratège').options].find((o) => o.textContent === 'Synthetic · Kimi K3.1 Pro');
    fireEvent.change(selectDe("L'Analyste"), { target: { value: glm?.value } });
    fireEvent.change(selectDe('Le Stratège'), { target: { value: kimi?.value } });
    expect(JSON.parse(stockage.get(CLE_DES_MODELES) ?? '{}')).toEqual({
      analyst: { fournisseur: 'synthetic', modele: 'hf:zai-org/GLM-5.3' },
      strategist: { fournisseur: 'synthetic', modele: 'hf:moonshotai/Kimi-K3.1-Pro' },
    });
    premier.unmount();

    const { onStart } = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe(glm?.value));
    expect(selectDe('Le Stratège').value).toBe(kimi?.value);
    expect(selectDe('Le Visionnaire').value).toBe('synthetic');
    preparer();
    const confirmation = await screen.findByTestId('board-confirmation');
    expect(confirmation).toHaveTextContent("L'Analyste : Synthetic · GLM 5.3");
    expect(confirmation).toHaveTextContent('Le Stratège : Synthetic · Kimi K3.1 Pro');
    expect(confirmation).toHaveTextContent('Le Visionnaire : Synthetic · Synthetic Large');
    fireEvent.click(within(confirmation).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({
      fournisseurs: expect.objectContaining({ analyst: 'synthetic', strategist: 'synthetic', visionary: 'synthetic' }),
      modeles: { analyst: 'hf:zai-org/GLM-5.3', strategist: 'hf:moonshotai/Kimi-K3.1-Pro' },
    }));
  });

  it('migration douce : un choix de fournisseur gardé par un testeur se relit tel quel', async () => {
    stockage.set(CLE_DU_CHOIX, JSON.stringify({ analyst: 'mistral' }));
    const { onStart } = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('mistral'));
    expect(selectDe("L'Analyste")).not.toHaveAttribute('aria-invalid');
    preparer();
    fireEvent.click(within(await screen.findByTestId('board-confirmation')).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({
      fournisseurs: expect.objectContaining({ analyst: 'mistral' }),
      modeles: {},
    }));
    expect(JSON.parse(stockage.get(CLE_DU_CHOIX) ?? '{}')).toEqual({ analyst: 'mistral' });
  });

  it('un autre fournisseur choisi ensuite : l’ancien modèle ne le suit pas', async () => {
    stockage.set(CLE_DU_CHOIX, JSON.stringify({ analyst: 'synthetic' }));
    stockage.set(CLE_DES_MODELES, JSON.stringify({ analyst: { fournisseur: 'synthetic', modele: 'hf:zai-org/GLM-5.3' } }));
    const { onStart } = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).not.toBe('synthetic'));
    fireEvent.change(selectDe("L'Analyste"), { target: { value: 'mistral' } });
    expect(JSON.parse(stockage.get(CLE_DES_MODELES) ?? '{}')).toEqual({});
    preparer();
    fireEvent.click(within(await screen.findByTestId('board-confirmation')).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ modeles: {} }));
  });

  it('un modèle gardé que la liste ne propose plus retombe sur la tête de liste, et l’écran le dit', async () => {
    // Suite du 07/12 (Ludo, carte val-2026-12-07-14, q3) : les modèles
    // tournants de Synthetic vont et viennent ; un choix devenu absent ne
    // bloque pas le Board, il retombe proprement sur le défaut.
    stockage.set(CLE_DU_CHOIX, JSON.stringify({ analyst: 'synthetic' }));
    stockage.set(CLE_DES_MODELES, JSON.stringify({ analyst: { fournisseur: 'synthetic', modele: 'hf:retire/Ancien-1' } }));
    const { onStart } = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('synthetic'));
    expect(selectDe("L'Analyste")).not.toHaveAttribute('aria-invalid');
    expect(screen.getByText(/Ancien-1 n’est plus proposé par Synthetic : L'Analyste reçoit Synthetic Large\./)).toBeInTheDocument();
    preparer();
    const confirmation = await screen.findByTestId('board-confirmation');
    expect(confirmation).toHaveTextContent("L'Analyste : Synthetic · Synthetic Large");
    fireEvent.click(within(confirmation).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ modeles: {} }));
  });
});

describe('17 quindecies : pendant la délibération, chaque carte dit son modèle', () => {
  it('deux conseillers chez Synthetic se distinguent par leur modèle', () => {
    const enCours: BoardRunState = {
      ...idleRun,
      status: 'running',
      question: 'Dois-je ouvrir un second atelier cette année ?',
      phase: 'Consultation des conseillers',
      advisors: {
        analyst: {
          role: 'analyst', name: "L'Analyste", provider: 'synthetic', model: 'hf:zai-org/GLM-5.3',
          content: '', isRunning: true, isComplete: false,
        },
        strategist: {
          role: 'strategist', name: 'Le Stratège', provider: 'synthetic', model: 'hf:moonshotai/Kimi-K3.1-Pro',
          content: '', isRunning: true, isComplete: false,
        },
      },
    };
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
      run={enCours} target="current" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);
    expect(screen.getByText('synthetic · hf:zai-org/GLM-5.3')).toBeInTheDocument();
    expect(screen.getByText('synthetic · hf:moonshotai/Kimi-K3.1-Pro')).toBeInTheDocument();
  });
});

it.each([
  ['ollama', 'modele:8b', true, 'Ollama local'],
  ['ollama', 'modele:8b', false, 'Ollama distant'],
  ['ollama', 'modele:cloud', false, 'Ollama distant'],
  ['mistral', 'mistral-large-3', false, 'Mistral'],
] as const)('nomme le rédacteur de la synthèse à la confirmation (%s, %s, local %s)', async (synthese, synthese_modele, synthese_locale, service) => {
  const { onStart } = canevas();
  await waitFor(() => expect(selectDe("L'Analyste").value).toBe('synthetic'));
  apiMocks.getFournisseursDuBoard.mockResolvedValue({
    ...SYNTHETIC_ET_MISTRAL, synthese, synthese_modele, synthese_locale,
  });
  preparer();
  const confirmation = await screen.findByTestId('board-confirmation');
  expect(confirmation).toHaveTextContent(`Synthèse par ${service} · ${synthese_modele}`);
  if (!synthese_locale) expect(confirmation).not.toHaveTextContent('Ollama local');
  expect(onStart).not.toHaveBeenCalled();
});
