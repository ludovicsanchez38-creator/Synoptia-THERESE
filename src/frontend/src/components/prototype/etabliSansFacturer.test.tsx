/**
 * Sur une installation neuve, l'établi de l'accueil ne propose pas Facturer.
 *
 * La règle vit dans `actionsDeLEtabli`, testée à part. Ce test-ci vérifie
 * qu'elle est BRANCHÉE : une fonction parfaite que la coque n'appelle pas ne
 * change rien à ce que voit le persona 08.
 *
 * C'est la leçon la plus chère de la campagne : « un champ JSON que l'UI
 * n'affiche pas, c'est POST qui jetait l'adresse - même geste. »
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { ACTIONS_ETABLI } from '../../lib/etabli';
import { actionsDeLEtabli } from '../../lib/etabliDePremierLancement';
import { fetchSetupStatus } from '../../services/api/dashboard';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

vi.mock('../../services/api/dashboard', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  fetchSetupStatus: vi.fn(),
}));

beforeEach(() => {
  _clearEscapeHandlers();
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.getState().retourAccueil();
  usePanelStore.setState(usePanelStore.getInitialState());
  usePersonalisationStore.setState(usePersonalisationStore.getInitialState());
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  vi.mocked(fetchSetupStatus).mockResolvedValue({
    has_calendar: true, has_email: true, billing_complete: false,
    has_invoices: false, has_llm_key: true, indisponibles: [],
  });
});

async function ouvrirPalette() {
  fireEvent.click(screen.getByRole('button', { name: /^Rechercher/ }));
  const resultats = screen.getByRole('listbox', { name: 'Résultats' });
  await waitFor(() => expect(resultats).toBeVisible());
  return within(resultats);
}

const COQUE = readFileSync(
  join(__dirname, 'ConversationCanvasPrototype.tsx'),
  'utf-8',
)
  .replace(/\{\/\*[\s\S]*?\*\/\}/g, '')
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');

describe("La règle est branchée dans l'accueil", () => {
  it("l'établi rend la liste FILTRÉE, pas la table brute", () => {
    expect(COQUE).toContain('actionsVisibles.map');
    expect(COQUE).not.toMatch(/\{ACTIONS_ETABLI\.map\(\(action\) => \(/);
  });

  it('la liste filtrée dérive du statut d’installation', () => {
    expect(COQUE).toContain('actionsDeLEtabli({');
    expect(COQUE).toContain('setupStatus.has_invoices');
    expect(COQUE).toContain('setupStatus.billing_complete');
  });

  it('au premier démarrage, la palette garde tous les verbes quand l’établi masque Facturer', async () => {
    render(<ConversationCanvasPrototype />);
    const etabli = within(screen.getByTestId('etabli-composeur'));
    await waitFor(() => expect(etabli.queryByRole('button', { name: 'Facturer' })).toBeNull());

    const palette = await ouvrirPalette();
    for (const { label } of ACTIONS_ETABLI) {
      expect(palette.getByRole('option', { name: new RegExp(`^${label}`) })).toBeVisible();
    }
    fireEvent.click(palette.getByRole('option', { name: /^Facturer/ }));
    expect(await screen.findByRole('heading', { name: 'Facturer un client' })).toBeVisible();
  });

  it('la recherche ouvre Facturer quand le profil le masque dans l’accueil et les suggestions', async () => {
    vi.mocked(fetchSetupStatus).mockResolvedValue({
      has_calendar: true, has_email: true, billing_complete: true,
      has_invoices: true, has_llm_key: true, indisponibles: [],
    });
    usePersonalisationStore.getState().basculerModule('billing');
    render(<ConversationCanvasPrototype />);
    const etabli = within(screen.getByTestId('etabli-composeur'));
    expect(etabli.queryByRole('button', { name: 'Facturer' })).toBeNull();

    const palette = await ouvrirPalette();
    expect(palette.queryByRole('option', { name: /^Facturer/ })).toBeNull();
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'Facturer' } });
    fireEvent.click(palette.getByRole('option', { name: /^Facturer un client/ }));
    expect(await screen.findByRole('heading', { name: 'Facturer un client' })).toBeVisible();
  });

  it('rien n’est masqué tant que le statut n’est pas lu', () => {
    expect(COQUE).toContain('setupStatus === null');
  });

  it('la règle elle-même masque bien Facturer sur une installation vide', () => {
    const visibles = actionsDeLEtabli({
      auMoinsUneFacture: false,
      infosSocieteCompletes: false,
    });
    expect(visibles.length).toBe(ACTIONS_ETABLI.length - 1);
    expect(visibles.map((a) => a.id)).not.toContain('invoice');
  });
});
