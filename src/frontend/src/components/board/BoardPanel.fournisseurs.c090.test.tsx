/**
 * THÉRÈSE 0.90, lot B : le Board choisit ses modèles parmi les clés saisies.
 *
 * Promesse de l'annonce du 05/12 : le Board marche dès une seule clé.
 * L'écran Décision montre AVANT le lancement le fournisseur de chaque
 * conseiller, garde le choix fait à la main, signale une clé retirée entre
 * le choix et le lancement (jamais de remplacement silencieux) et, sans
 * aucune clé, le dit et mène à Paramètres > Service d'IA. Souverain inchangé.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { FournisseursDuBoard } from '../../services/api';

const apiMocks = vi.hoisted(() => ({
  streamDeliberation: vi.fn(),
  listBoardDecisions: vi.fn().mockResolvedValue([]),
  getBoardDecision: vi.fn(),
  deleteBoardDecision: vi.fn(),
  listAdvisors: vi.fn().mockResolvedValue([]),
  getFournisseursDuBoard: vi.fn(),
  getOllamaStatus: vi.fn().mockResolvedValue({ available: false, models: [] }),
}));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, ...apiMocks };
});
vi.mock('../../lib/consent', () => ({ hasCloudConsent: () => true }));
vi.mock('../../lib/modeDuBoardParDefaut', () => ({ modeDuBoardParDefaut: () => Promise.resolve('cloud') }));
vi.mock('./annulerDeliberation', () => ({
  annulerDeliberation: vi.fn().mockResolvedValue(undefined),
  couperTransport: (ref: { current: AbortController | null }) => () => {
    ref.current?.abort();
    ref.current = null;
  },
}));

import { BoardPanel } from './BoardPanel';
import { CLE_DU_CHOIX } from '../../lib/fournisseursDuBoard';
import { usePanelStore } from '../../stores/panelStore';

const ROLES = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'] as const;
const NOMS = ["L'Analyste", 'Le Stratège', "L'Avocat du Diable", 'Le Pragmatique', 'Le Visionnaire'];
const HISTORIQUES = { analyst: 'anthropic', strategist: 'openai', devil: 'grok', pragmatic: 'mistral', visionary: 'gemini' };

function info(disponibles: string[], parDefaut: Partial<Record<string, string | null>>): FournisseursDuBoard {
  return {
    disponibles: disponibles.map((f) => ({ fournisseur: f, modele: `modele-${f}` })),
    par_defaut: Object.fromEntries(ROLES.map((r) => [r, parDefaut[r] ?? null])),
    historiques: HISTORIQUES,
    synthese: disponibles[0] ?? null,
  };
}

const UNE_CLE = info(['mistral'], Object.fromEntries(ROLES.map((r) => [r, 'mistral'])));
const CINQ_CLES = info(['anthropic', 'openai', 'grok', 'mistral', 'gemini'], HISTORIQUES);
const AUCUNE = info([], {});

const stockage = new Map<string, string>();

function fluxQuiAttend() {
  return async function* () {
    yield { type: 'task', content: 'traitement-1' };
    await new Promise<void>(() => {});
  };
}

function selectDe(nom: string): HTMLSelectElement {
  return within(screen.getByTestId('board-fournisseurs')).getByLabelText(nom) as HTMLSelectElement;
}

async function preparer() {
  fireEvent.change(screen.getByLabelText('Ta question stratégique'), {
    target: { value: 'Dois-je ouvrir un second atelier cette année ?' },
  });
  fireEvent.click(screen.getByTestId('board-submit-btn'));
}

beforeEach(() => {
  vi.clearAllMocks();
  stockage.clear();
  vi.mocked(window.localStorage.getItem).mockImplementation((k: string) => stockage.get(k) ?? null);
  vi.mocked(window.localStorage.setItem).mockImplementation((k: string, v: string) => { stockage.set(k, v); });
  apiMocks.streamDeliberation.mockImplementation(fluxQuiAttend());
  apiMocks.getOllamaStatus.mockResolvedValue({ available: false, models: [] });
  apiMocks.listBoardDecisions.mockResolvedValue([]);
});

describe('Lot B : le Board marche dès une seule clé', () => {
  it('une seule clé : les cinq conseillers la prennent, l’écran le montre et l’envoie', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue(UNE_CLE);
    render(<BoardPanel isOpen onClose={vi.fn()} />);

    await screen.findByText('Qui reçoit la question');
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('mistral'));
    for (const nom of NOMS) {
      expect(selectDe(nom).value).toBe('mistral');
      expect(within(selectDe(nom)).getByRole('option', { name: 'Mistral · modele-mistral' })).toBeInTheDocument();
    }
    expect(screen.getByText(/La synthèse est rédigée par ton service principal : Mistral/)).toBeInTheDocument();

    await preparer();
    const confirmation = await screen.findByTestId('board-confirmation');
    expect(within(confirmation).getByRole('list', { name: 'Fournisseurs des conseillers' })).toHaveTextContent(
      'Le Stratège : Mistral · modele-mistral',
    );
    fireEvent.click(within(confirmation).getByRole('button', { name: /Confirmer et lancer/ }));

    await waitFor(() => expect(apiMocks.streamDeliberation).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamDeliberation.mock.calls[0][0].fournisseurs).toEqual(
      Object.fromEntries(ROLES.map((r) => [r, 'mistral'])),
    );
  });

  it('cinq clés : chaque conseiller garde le sien ; un choix à la main est gardé pour la fois suivante', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue(CINQ_CLES);
    const { unmount } = render(<BoardPanel isOpen onClose={vi.fn()} />);
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('anthropic'));
    expect(selectDe('Le Stratège').value).toBe('openai');
    expect(selectDe("L'Avocat du Diable").value).toBe('grok');
    expect(selectDe('Le Pragmatique').value).toBe('mistral');
    expect(selectDe('Le Visionnaire').value).toBe('gemini');

    fireEvent.change(selectDe("L'Analyste"), { target: { value: 'gemini' } });
    expect(JSON.parse(stockage.get(CLE_DU_CHOIX) ?? '{}')).toEqual({ analyst: 'gemini' });
    unmount();

    render(<BoardPanel isOpen onClose={vi.fn()} />);
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('gemini'));
    expect(selectDe('Le Stratège').value).toBe('openai');

    await preparer();
    fireEvent.click(await screen.findByRole('button', { name: /Confirmer et lancer/ }));
    await waitFor(() => expect(apiMocks.streamDeliberation).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamDeliberation.mock.calls[0][0].fournisseurs).toMatchObject({
      analyst: 'gemini', strategist: 'openai',
    });
  });

  it('clé retirée entre le choix et le lancement : le refus nomme la clé et le conseiller, rien ne part', async () => {
    stockage.set(CLE_DU_CHOIX, JSON.stringify({ analyst: 'openai' }));
    apiMocks.getFournisseursDuBoard.mockResolvedValueOnce(
      info(['openai', 'mistral'], { analyst: 'openai', strategist: 'openai', devil: 'mistral', pragmatic: 'mistral', visionary: 'openai' }),
    );
    render(<BoardPanel isOpen onClose={vi.fn()} />);
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('openai'));

    // La clé OpenAI est retirée : la relecture d'avant confirmation le voit.
    apiMocks.getFournisseursDuBoard.mockResolvedValue(UNE_CLE);
    await preparer();

    const alerte = await screen.findByText(/La clé OpenAI \(L'Analyste\) n’est plus saisie/);
    expect(alerte).toHaveAttribute('role', 'alert');
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    expect(apiMocks.streamDeliberation).not.toHaveBeenCalled();
    // Le choix gardé n'est pas remplacé en silence : il reste, signalé.
    expect(selectDe("L'Analyste").value).toBe('openai');
    expect(selectDe("L'Analyste")).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByText('La clé OpenAI n’est plus saisie : choisis un autre fournisseur.')).toBeInTheDocument();

    // Un autre choix lève le refus.
    fireEvent.change(selectDe("L'Analyste"), { target: { value: 'mistral' } });
    fireEvent.click(screen.getByTestId('board-submit-btn'));
    expect(await screen.findByTestId('board-confirmation')).toBeInTheDocument();
  });

  it('aucune clé : l’écran le dit et mène à Paramètres > Service d’IA', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue(AUCUNE);
    const openSettings = vi.fn();
    usePanelStore.setState({ openSettings });
    render(<BoardPanel isOpen onClose={vi.fn()} />);

    await screen.findByText(/Aucune clé d’IA n’est saisie/);
    fireEvent.click(screen.getByRole('button', { name: 'Ouvrir Paramètres > Service d’IA' }));
    expect(openSettings).toHaveBeenCalledWith('ai');

    await preparer();
    await waitFor(() => expect(screen.getAllByText(/Aucune clé d’IA n’est saisie/).length).toBe(2));
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    expect(apiMocks.streamDeliberation).not.toHaveBeenCalled();
  });

  it('les clés illisibles : l’écran le dit, le lancement reste possible et le moteur tranche', async () => {
    apiMocks.getFournisseursDuBoard.mockRejectedValue(new Error('moteur injoignable'));
    render(<BoardPanel isOpen onClose={vi.fn()} />);
    await screen.findByText(/Les clés saisies n’ont pas pu être lues/);
    await preparer();
    expect(await screen.findByTestId('board-confirmation')).toHaveTextContent(
      'Fournisseurs : choisis par le moteur au lancement.',
    );
  });

  it('Souverain inchangé : aucun choix de fournisseur, rien d’envoyé à ce titre', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue(CINQ_CLES);
    apiMocks.getOllamaStatus.mockResolvedValue({ available: true, models: [{ name: 'qwen2.5:3b', size: 2e9 }] });
    render(<BoardPanel isOpen onClose={vi.fn()} />);
    await screen.findByText('Qui reçoit la question');

    const souverain = await screen.findByRole('button', { name: /^Souverain/ });
    await waitFor(() => expect(souverain).not.toBeDisabled());
    fireEvent.click(souverain);
    await waitFor(() => expect(screen.queryByTestId('board-fournisseurs')).toBeNull());
    await preparer();
    fireEvent.click(await screen.findByRole('button', { name: /Confirmer et lancer/ }));
    await waitFor(() => expect(apiMocks.streamDeliberation).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamDeliberation.mock.calls[0][0].fournisseurs).toBeUndefined();
    expect(apiMocks.streamDeliberation.mock.calls[0][0].mode).toBe('sovereign');
  });
});
