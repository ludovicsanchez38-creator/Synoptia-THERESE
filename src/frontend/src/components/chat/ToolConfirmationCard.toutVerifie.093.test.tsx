/**
 * 0.93 (décision de Ludo du 22/12) : cinq clients importés d'un tableau demandaient
 * 34 clics. « Tout est vérifié » accepte la carte d'un seul geste, une fois toutes
 * ses lignes passées à l'écran.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const confirmTool = vi.hoisted(() => vi.fn());
vi.mock('../../services/api/chat', async (original) => ({
  ...(await original<typeof import('../../services/api/chat')>()), confirmTool,
}));

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

const FIL = 'fil-tableau';
const CHAMPS = ['first_name', 'last_name', 'company', 'email', 'phone', 'address'];
const FICHE = {
  first_name: 'Paul', last_name: 'Ferrier', company: 'Ferrier Bois', email: 'paul@ferrier-bois.test',
  phone: '04 92 00 00 01', address: '3 rue du Lavoir', _champs_a_valider: CHAMPS, _documents_d_origine: ['clients.xlsx'],
};
const poser = (args: Record<string, unknown> = FICHE) => useToolConfirmationStore.setState({
  pending: [{ confirmation_id: 'k', tool_name: 'create_contact', arguments: args, conversationId: FIL }], enCours: {},
});
const bouton = () => screen.getByRole('button', { name: 'Tout est vérifié' }) as HTMLButtonElement;

const poserLaCarte = () => act(() => { vi.advanceTimersByTime(500); });

afterEach(() => vi.useRealTimers());
beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  confirmTool.mockReset().mockResolvedValue({ status: 'executed', result: 'Fiche créée.' });
  useChatStore.setState({ currentConversationId: FIL });
});

it('une carte qui tient à l’écran s’accepte d’un seul geste, avec toutes ses lignes', async () => {
  poser();
  render(<ToolConfirmationCard />);
  expect(within(screen.getByTestId('tool-confirmation')).getAllByRole('checkbox')).toHaveLength(6);
  expect((screen.getByRole('button', { name: 'Confirmer' }) as HTMLButtonElement).disabled).toBe(true);
  poserLaCarte();
  fireEvent.click(bouton());
  await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('k', true, {
    conversation_id: FIL, dossier_choisi: undefined, champs_valides: CHAMPS,
  }));
  expect(confirmTool).toHaveBeenCalledTimes(1);
});

it('cochées à la main jusqu’à la dernière, il ne reste que Confirmer', () => {
  poser();
  render(<ToolConfirmationCard />);
  screen.getAllByRole('checkbox').forEach((c) => fireEvent.click(c));
  expect(screen.queryByRole('button', { name: 'Tout est vérifié' })).toBeNull();
  expect((screen.getByRole('button', { name: 'Confirmer' }) as HTMLButtonElement).disabled).toBe(false);
});

it('sans document, pas de bouton de plus', () => {
  const { _champs_a_valider: _, ...ordinaire } = FICHE;
  poser(ordinaire);
  render(<ToolConfirmationCard />);
  expect(screen.queryByRole('button', { name: 'Tout est vérifié' })).toBeNull();
});

describe('une liste plus longue que la pile', () => {
  let defile = 0;
  let largeur = 600;
  // La pile va de 100 à 250, ses boutons commencent à 220 : deux lignes de 50 px se voient à la fois.
  beforeEach(() => {
    defile = 0;
    largeur = 600;
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function cadre(this: HTMLElement) {
      const rang = CHAMPS.indexOf(this.dataset.ligne ?? '');
      if (rang >= 0) return { top: 100 + rang * 50 - defile, bottom: 150 + rang * 50 - defile, width: 1, height: 50 } as DOMRect;
      if (this.dataset.testid === 'pile-de-cartes') return { top: 100, bottom: 250, width: largeur, height: 150 } as DOMRect;
      return { top: 220, bottom: 250, width: 1, height: 30 } as DOMRect;
    });
  });
  afterEach(() => vi.restoreAllMocks());

  const monter = () => {
    poser();
    render(<div data-testid="pile-de-cartes"><ToolConfirmationCard /></div>);
    poserLaCarte();
  };
  const defiler = (y: number) => {
    defile = y;
    act(() => { fireEvent.scroll(screen.getByTestId('pile-de-cartes')); });
  };

  it('le bouton attend que toutes les lignes soient passées à l’écran', () => {
    monter();
    expect(bouton().disabled).toBe(true);
    expect(bouton()).toHaveAccessibleDescription(/passées à l’écran : encore 4\./);
    defiler(100);
    expect(bouton().disabled).toBe(true);
    defiler(200);
    expect(bouton().disabled).toBe(false);
    expect(screen.queryByText(/passées à l’écran/)).toBeNull();
    // Remonter ne l'éteint pas : ces lignes ont été lues.
    defiler(0);
    expect(bouton().disabled).toBe(false);
  });

  it('la pile née trop haute puis réduite ne fait rien lire', () => {
    // Vu à l'écran : la carte tenait entière le temps d'une image, et le bouton restait allumé.
    defile = 200;
    poser();
    render(<div data-testid="pile-de-cartes"><ToolConfirmationCard /></div>);
    defiler(100);
    defiler(0);
    poserLaCarte();
    expect(bouton()).toHaveAccessibleDescription(/encore 4\./);
  });

  it('sauter à la fin ne vaut pas pour le milieu', () => {
    monter();
    defiler(200);
    expect(bouton().disabled).toBe(true);
    expect(bouton()).toHaveAccessibleDescription(/encore 2\./);
    defiler(100);
    expect(bouton().disabled).toBe(false);
  });

  it('une ligne changée après coup éteint l’accord, cases cochées comprises', () => {
    monter();
    fireEvent.click(screen.getAllByRole('checkbox')[0]);
    defiler(100);
    defiler(200);
    expect(bouton().disabled).toBe(false);
    act(() => poser({ ...FICHE, email: 'autre@adresse.test' }));
    poserLaCarte();
    expect(bouton().disabled).toBe(true);
    expect(screen.getAllByRole('checkbox').some((c) => (c as HTMLInputElement).checked)).toBe(false);
    expect(confirmTool).not.toHaveBeenCalled();
  });

  it('couverte par une autre page, la carte ne compte aucune ligne comme lue', () => {
    largeur = 0;
    monter();
    expect(bouton().disabled).toBe(true);
    expect(bouton()).toHaveAccessibleDescription(/encore 6\./);
  });
});
