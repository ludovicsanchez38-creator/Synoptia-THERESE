/**
 * 0.91, lot ecran6 (persona Nadia, vague 6, captures m/18, m/18b, s/17) : une
 * grande carte en attente, plus la bannière d'accord mémoire, réduisait le fil
 * à 100 px, voire à rien, suivi d'une bande vide au-dessus de la carte.
 *
 * jsdom ne met rien en page : les rectangles sont posés à la main, aux mesures
 * du banc (1366 x 768, haut du fil à 100 px, composeur à 510 px).
 */
import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { FIL_MIN_PX, PILE_MIN_PX, useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { MessageList } from '../chat/MessageList';
import { CommonToolConfirmationLayer } from './CommonToolConfirmationLayer';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
vi.mock('../../hooks/useConversationSync', () => ({ useConversationSync: vi.fn() }));

const rect = (top: number, height: number, width = 1100) =>
  ({ top, bottom: top + height, left: 250, right: 250 + width, width, height, x: 250, y: top, toJSON: () => ({}) }) as DOMRect;

function poserLaScene(hautComposeur: number) {
  const composeur = document.createElement('div');
  composeur.setAttribute('data-zone-composeur', '');
  composeur.getBoundingClientRect = () => rect(hautComposeur, 768 - hautComposeur);
  document.body.appendChild(composeur);
  const origine = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const id = this.getAttribute('data-testid');
    // Le fil occupe la colonne du haut de la conversation jusqu'au composeur.
    if (id === 'chat-message-list') return rect(100, hautComposeur - 100);
    // Une grande carte : la pile prend toute la hauteur que sa borne lui laisse.
    if (id === 'pile-de-cartes') {
      const borne = parseFloat(this.style.maxHeight);
      return rect(0, Number.isFinite(borne) ? borne : 512);
    }
    return origine.call(this);
  });
  vi.spyOn(window, 'innerHeight', 'get').mockReturnValue(768);
  return composeur;
}

function conversation() {
  useChatStore.setState({
    currentConversationId: 'fil-nadia',
    isStreaming: false,
    conversations: [{
      id: 'fil-nadia', title: 'Compte rendu', createdAt: new Date(), updatedAt: new Date(),
      messages: [
        { id: 'm1', role: 'user', content: 'Prépare-moi un compte rendu de visite en Word.', timestamp: new Date() },
        { id: 'm2', role: 'assistant', content: 'Voici le compte rendu, deux hypothèses à vérifier.', timestamp: new Date() },
      ],
    }] as never,
  });
}

function ajouterLaGrandeCarte() {
  act(() => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-1', conversationId: 'fil-nadia', tool_name: 'generate_document',
      arguments: { format: 'docx', content: '# Compte rendu\n\n' + 'Ligne du document.\n'.repeat(40) },
    });
  });
}

describe('0.91 ecran6 : une grande carte en attente laisse au fil une hauteur lisible', () => {
  let composeur: HTMLDivElement;
  beforeEach(() => {
    conversation();
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0, ancreCalque: 96 });
  });
  afterEach(() => { composeur?.remove(); vi.restoreAllMocks(); });

  it.each([
    ['écran de portable, bannière « Choisis un modèle » (composeur à 510 px)', 510],
    ['bannière d’accord mémoire en plus (composeur à 430 px)', 430],
  ])('%s : le fil garde au moins 200 px', (_nom, haut) => {
    composeur = poserLaScene(haut);
    render(<><MessageList /><CommonToolConfirmationLayer /></>);
    ajouterLaGrandeCarte();

    const fil = haut - 100;
    const reserve = parseFloat(screen.getByTestId('reserve-confirmation').style.height);
    expect(fil - reserve).toBeGreaterThanOrEqual(Math.min(FIL_MIN_PX, fil - PILE_MIN_PX - 8));
    // La pile reste bornée et défile, avec un plancher qui montre la carte.
    const pile = screen.getByTestId('pile-de-cartes');
    expect(parseFloat(pile.style.maxHeight)).toBeGreaterThanOrEqual(PILE_MIN_PX);
  });

  it('pas de bande vide : la réserve colle à la pile (8 px d’écart, pas 96)', () => {
    composeur = poserLaScene(618);
    render(<><MessageList /><CommonToolConfirmationLayer /></>);
    ajouterLaGrandeCarte();

    const pile = parseFloat(screen.getByTestId('pile-de-cartes').style.maxHeight);
    const reserve = parseFloat(screen.getByTestId('reserve-confirmation').style.height);
    expect(reserve - pile).toBe(8);
  });

  it('à l’arrivée d’un avis, ajuste la pile après la mesure du contenu sans le redimensionner en pleine mesure', () => {
    const rappels = new Map<Element, () => void>();
    vi.stubGlobal('ResizeObserver', class {
      constructor(private rappel: () => void) {}
      observe(cible: Element) { rappels.set(cible, this.rappel); }
      unobserve(cible: Element) { rappels.delete(cible); }
      disconnect() {}
    });
    try {
      composeur = poserLaScene(510);
      render(<><MessageList /><CommonToolConfirmationLayer /></>);
      ajouterLaGrandeCarte();
      const pile = screen.getByTestId('pile-de-cartes');
      const avant = pile.style.maxHeight;
      const contenu = pile.firstElementChild!;
      const images: FrameRequestCallback[] = [];
      vi.stubGlobal('requestAnimationFrame', (f: FrameRequestCallback) => images.push(f));
      Object.defineProperty(pile, 'scrollHeight', { configurable: true, value: 250 });
      act(() => { rappels.get(contenu)!(); });
      expect(pile.style.maxHeight).toBe(avant);
      act(() => { images.splice(0).forEach(f => f(0)); });
      expect(pile.style.maxHeight).toBe('251px');
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('garde la réserve du fil masqué par Fichiers et reprend les mesures à sa réouverture', () => {
    const rappels = new Map<Element, () => void>();
    vi.stubGlobal('ResizeObserver', class {
      constructor(private rappel: () => void) {}
      observe(cible: Element) { rappels.set(cible, this.rappel); }
      unobserve(cible: Element) { rappels.delete(cible); }
      disconnect() {}
    });
    try {
      composeur = poserLaScene(510);
      render(<><MessageList /><CommonToolConfirmationLayer /></>);
      ajouterLaGrandeCarte();
      const pile = screen.getByTestId('pile-de-cartes');
      const fil = screen.getByTestId('chat-message-list');
      const reserve = screen.getByTestId('reserve-confirmation');
      const avant = reserve.style.height;
      expect(parseFloat(avant)).toBeGreaterThan(96);

      // Pleine page : les éléments toujours montés n'ont plus de rectangle.
      const masqué = rect(0, 0, 0);
      const mesurerPile = vi.fn(() => masqué);
      pile.getBoundingClientRect = mesurerPile;
      const mesurerFil = vi.fn(() => masqué);
      fil.getBoundingClientRect = mesurerFil;
      const mesurerComposeur = vi.fn(() => masqué);
      composeur.getBoundingClientRect = mesurerComposeur;
      act(() => {
        rappels.get(pile)!();
        rappels.get(composeur)!();
      });
      expect(reserve.style.height).toBe(avant);
      expect(useToolConfirmationStore.getState().ancreCalque).toBe(8);

      mesurerComposeur.mockReturnValue(rect(540, 228, 640));
      mesurerFil.mockReturnValue(rect(100, 440, 640));
      mesurerPile.mockReturnValue(rect(400, 132, 640));
      act(() => {
        rappels.get(composeur)!();
        rappels.get(pile)!();
      });
      expect(reserve.style.height).toBe('140px');
      expect(screen.getByTestId('common-tool-confirmation-layer').style.width).toBe('640px');
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('sans fil mesurable (canevas, accueil), la borne de la fenêtre et l’ancrage de 96 px restent', () => {
    composeur = poserLaScene(618);
    vi.mocked(HTMLElement.prototype.getBoundingClientRect).mockImplementation(() => rect(0, 0, 0));
    render(<CommonToolConfirmationLayer />);
    ajouterLaGrandeCarte();
    expect(screen.getByTestId('pile-de-cartes').style.maxHeight).toBe('');
    expect(useToolConfirmationStore.getState().ancreCalque).toBe(96);
  });
});

describe('0.91 ecran6 : le fil qui rétrécit par le bas reste en bas si on y était', () => {
  const rappels: Array<{ cible: Element; rappel: () => void }> = [];
  beforeEach(() => {
    conversation();
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0, ancreCalque: 96 });
    rappels.length = 0;
    vi.stubGlobal('ResizeObserver', class {
      constructor(private rappel: () => void) {}
      observe(cible: Element) { rappels.push({ cible, rappel: this.rappel }); }
      unobserve() {}
      disconnect() {}
    });
    vi.stubGlobal('requestAnimationFrame', (f: FrameRequestCallback) => { f(0); return 0; });
  });
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  function zoneEtDefilement(hauteurs: number[], scrollTop: number) {
    render(<MessageList />);
    const defil = document.querySelector<HTMLElement>('[data-virtuoso-scroller="true"]');
    expect(defil).not.toBeNull();
    const observe = rappels.find((r) => r.cible.contains(defil));
    expect(observe, 'la zone du fil est observée').toBeDefined();
    let i = 0;
    vi.spyOn(observe!.cible, 'getBoundingClientRect').mockImplementation(() => rect(100, hauteurs[Math.min(i, hauteurs.length - 1)]));
    Object.defineProperty(defil!, 'scrollHeight', { configurable: true, value: 900 });
    Object.defineProperty(defil!, 'clientHeight', { configurable: true, get: () => hauteurs[Math.min(i, hauteurs.length - 1)] });
    defil!.scrollTop = scrollTop;
    // Première mesure : la hauteur de départ (jsdom rend 0 au montage).
    act(() => observe!.rappel());
    return { defil: defil!, retrecir: () => { i += 1; act(() => observe!.rappel()); } };
  }

  it('en bas avant (Nadia) : après une carte, le bas de la réponse reste en vue', () => {
    // 410 px de fil, au bas (900 - 410 = 490) ; la carte en prend 210.
    const { defil, retrecir } = zoneEtDefilement([410, 200], 490);
    retrecir();
    expect(defil.scrollTop).toBe(900);
  });

  it('remonté dans l’historique : on ne bouge pas', () => {
    const { defil, retrecir } = zoneEtDefilement([410, 200], 0);
    retrecir();
    expect(defil.scrollTop).toBe(0);
  });
});
