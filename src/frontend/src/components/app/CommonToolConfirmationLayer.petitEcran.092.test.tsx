/**
 * 0.92, seconde vague de personas (N-05, avec D-10) : à 800 x 600, deux cartes
 * en attente et le bandeau d'accord mémoire. Le bandeau gonflait le composeur
 * jusqu'à écraser le fil à 0 px ; la pile, bornée sur la fenêtre faute de fil
 * mesurable, montait au-dessus du bord haut (haut à -214 px au banc), et le
 * bouton Confirmer de la première carte ne pouvait plus être atteint.
 *
 * jsdom ne met rien en page : les rectangles sont posés à la main, aux mesures
 * du banc (800 x 600, haut du composeur à 138 px, fil de hauteur nulle).
 */
import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { CloudConsentDialog } from '../shared/CloudConsentDialog';
import { MessageList } from '../chat/MessageList';
import { CommonToolConfirmationLayer } from './CommonToolConfirmationLayer';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
vi.mock('../../hooks/useConversationSync', () => ({ useConversationSync: vi.fn() }));

const rect = (top: number, height: number, width = 520) =>
  ({ top, bottom: top + height, left: 260, right: 260 + width, width, height, x: 260, y: top, toJSON: () => ({}) }) as DOMRect;

function poserLaScene(hautComposeur: number, hautFil: number, hauteurFil: number) {
  const composeur = document.createElement('div');
  composeur.setAttribute('data-zone-composeur', '');
  composeur.getBoundingClientRect = () => rect(hautComposeur, 600 - hautComposeur);
  document.body.appendChild(composeur);
  const origine = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const id = this.getAttribute('data-testid');
    if (id === 'chat-message-list') return rect(hautFil, hauteurFil);
    if (id === 'pile-de-cartes') {
      const borne = parseFloat(this.style.maxHeight);
      return rect(0, Number.isFinite(borne) ? borne : 344);
    }
    return origine.call(this);
  });
  vi.spyOn(window, 'innerHeight', 'get').mockReturnValue(600);
  return composeur;
}

describe('0.92 N-05 : à 800 x 600, la pile de cartes reste dans la fenêtre', () => {
  let composeur: HTMLDivElement;
  beforeEach(() => {
    useChatStore.setState({
      currentConversationId: 'fil-essai', isStreaming: false,
      conversations: [{ id: 'fil-essai', title: 'Essai', createdAt: new Date(), updatedAt: new Date(),
        messages: [{ id: 'm1', role: 'user', content: 'Range ce contact.', timestamp: new Date() }] }] as never,
    });
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0, ancreCalque: 96 });
  });
  afterEach(() => { composeur?.remove(); vi.restoreAllMocks(); });

  it('fil écrasé à 0 px : la pile ne dépasse pas le bord haut de la fenêtre', () => {
    composeur = poserLaScene(138, 137, 0);
    render(<><MessageList /><CommonToolConfirmationLayer /></>);
    act(() => {
      for (const [id, nom] of [['contact-1', 'create_contact'], ['projet-1', 'create_project']]) {
        useToolConfirmationStore.getState().add({
          confirmation_id: id, conversationId: 'fil-essai', tool_name: nom, arguments: { name: 'Fiche fictive' },
        });
      }
    });
    const pile = screen.getByTestId('pile-de-cartes');
    const calque = screen.getByTestId('common-tool-confirmation-layer');
    const bas = parseFloat(calque.style.bottom);
    const borne = parseFloat(pile.style.maxHeight);
    expect(Number.isFinite(borne)).toBe(true);
    // Haut de la pile = 600 - bas - hauteur : jamais au-dessus de 0.
    expect(600 - bas - borne).toBeGreaterThanOrEqual(0);
  });
});

describe('0.92 N-05 : le bandeau d’accord garde ses boutons et défile sur un petit écran', () => {
  it('le texte long est dans une zone qui défile, les boutons restent hors de cette zone', () => {
    render(
      <CloudConsentDialog
        testId="essai-accord" title="Autoriser l’envoi ?"
        explication={'Une longue explication. '.repeat(20)}
        dataCategories={['message saisi', 'contexte de conversation']}
        onCancel={() => {}} onConfirm={() => {}}
      />,
    );
    const details = screen.getByTestId('essai-accord-details');
    expect(details.className).toMatch(/max-height:700px\)\]:overflow-y-auto/);
    expect(details).toContainElement(screen.getByTestId('essai-accord-explication'));
    expect(details).not.toContainElement(screen.getByRole('button', { name: 'Autoriser et envoyer' }));
  });
});
