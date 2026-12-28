/**
 * 0.94 (relecture du 28/12, vu dans un vrai navigateur) : l'accord ne vaut que pour ce qui a été montré.
 * À 1 366 x 768, un devis de dix lignes ne montrait ni ses lignes ni son total, et « Confirmer » répondait. Un double clic
 * sur la première carte acceptait aussi la suivante, remontée sous le pointeur : un mail partait sans avoir été lu.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const confirmTool = vi.hoisted(() => vi.fn());
vi.mock('../../services/api/chat', async (original) => ({
  ...(await original<typeof import('../../services/api/chat')>()), confirmTool,
}));

import { useChatStore } from '../../stores/chatStore';
import { hauteurMaxDeLaPile, useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { POSE_DE_LA_CARTE_MS } from './lectureDeCarte';
import { ToolConfirmationCard } from './ToolConfirmationCard';

const FIL = 'fil-montre';
const MAIL = { to: 'zoe@client.test', subject: 'Jeudi', body: 'Bonjour Zoé' };
const poser = (...cartes: [string, Record<string, unknown>][]) => useToolConfirmationStore.setState({
  pending: cartes.map(([tool_name, args], i) => ({ confirmation_id: `c${i + 1}`, tool_name, arguments: args, conversationId: FIL })), enCours: {},
});
const cartes = () => screen.getAllByTestId('tool-confirmation');
const bouton = (carte: number, nom: string) => within(cartes()[carte]).getByRole('button', { name: nom }) as HTMLButtonElement;
const attendre = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

/** Le bas du texte, par carte, dans une pile dont les boutons commencent à 200 px. */
let fin: number;
beforeEach(() => {
  fin = 200;
  vi.useFakeTimers();
  confirmTool.mockReset().mockResolvedValue({ status: 'executed', result: 'Fait.' });
  useChatStore.setState({ currentConversationId: FIL });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function cadre(this: HTMLElement) {
    if (this.dataset.testid === 'pile-de-cartes') return { top: 0, bottom: 250, width: 600, height: 250 } as DOMRect;
    if (this.dataset.testid === 'choix-de-la-carte') return { top: 200, bottom: 250, width: 600, height: 50 } as DOMRect;
    return { top: fin, bottom: fin, width: 600, height: 0 } as DOMRect;
  });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

const monter = () => {
  render(<div data-testid="pile-de-cartes"><ToolConfirmationCard /></div>);
  screen.getByTestId('pile-de-cartes').scrollBy = vi.fn();
};

describe('une carte plus longue que sa place', () => {
  it.each([
    ['send_email', MAIL, 'Envoyer'],
    ['create_invoice', { document_type: 'devis', lines: [{ description: 'Pose', quantity: 1, unit_price_ht: 45 }] }, 'Confirmer'],
    ['generate_document', { format: 'docx', title: 'Lettre', content: 'Madame' }, 'Confirmer'],
    ['atelier__write_file', { path: '/Formation/essai.txt', content: 'test' }, 'Confirmer'],
    ['atelier__list_directory', { path: '/Formation/essai' }, 'Confirmer'],
    ['atelier__create_directory', { path: '/Formation/essai' }, 'Confirmer'],
    ['atelier__search_files', { path: '/Formation', pattern: '*.txt' }, 'Confirmer'],
    ['web_search', { query: 'grès cérame' }, 'Confirmer'],
  ])('%s : le bouton attend la dernière ligne, et la lecture est le geste principal', async (outil, args, nom) => {
    fin = 480;
    poser([outil, args]);
    monter();
    attendre(POSE_DE_LA_CARTE_MS);
    expect(bouton(0, nom).disabled).toBe(true);
    expect(bouton(0, 'Annuler').disabled).toBe(false);
    expect(bouton(0, 'Lire la suite').className).toContain('bg-accent-fill');
    fireEvent.click(bouton(0, nom));
    expect(confirmTool).not.toHaveBeenCalled();

    fin = 200;
    act(() => { fireEvent.scroll(screen.getByTestId('pile-de-cartes')); });
    expect(bouton(0, nom).disabled).toBe(false);
    // Remonter relire le début ne l'éteint pas.
    fin = 480;
    act(() => { fireEvent.scroll(screen.getByTestId('pile-de-cartes')); });
    expect(bouton(0, nom).disabled).toBe(false);
    await act(async () => { fireEvent.click(bouton(0, nom)); });
    expect(confirmTool).toHaveBeenCalledTimes(1);
  });

  it.each(['list_directory', 'search_files', 'create_directory'])(
    'garde les choix de %s au pied après la dernière ligne du chemin',
    (outil) => {
      fin = 480;
      poser([`atelier__${outil}`, { path: '/Formation/' + 'sous-dossier/'.repeat(92) }]);
      monter();
      attendre(POSE_DE_LA_CARTE_MS);
      const pied = screen.getByTestId('choix-de-la-carte');
      expect(bouton(0, 'Confirmer')).toBeDisabled();
      fin = 200;
      fireEvent.scroll(screen.getByTestId('pile-de-cartes'));
      expect(bouton(0, 'Confirmer')).toBeEnabled();
      expect(pied).toContainElement(bouton(0, 'Confirmer'));
      expect(pied).toContainElement(bouton(0, 'Annuler'));
    },
  );

  it('déplier les destinataires cachés remet la suite à lire', () => {
    poser(['send_email', { ...MAIL, _cci_ecran: { nombre: 1, adresses: ['paul@client.test'], sans_adresse: [] } }]);
    monter();
    attendre(POSE_DE_LA_CARTE_MS);
    expect(bouton(0, 'Envoyer').disabled).toBe(false);
    fin = 480;
    const liste = screen.getByText('Vérifier les adresses').closest('details')!;
    liste.open = true;
    fireEvent(liste, new Event('toggle'));
    expect(bouton(0, 'Envoyer').disabled).toBe(true);
    fin = 200;
    fireEvent.scroll(screen.getByTestId('pile-de-cartes'));
    expect(bouton(0, 'Envoyer').disabled).toBe(false);
  });

  it('un contenu qui change remet tout à lire', () => {
    poser(['send_email', MAIL]);
    monter();
    attendre(POSE_DE_LA_CARTE_MS);
    expect(bouton(0, 'Envoyer').disabled).toBe(false);
    fin = 480;
    act(() => poser(['send_email', { ...MAIL, body: 'Bonjour Zoé, encore un mot' }]));
    attendre(POSE_DE_LA_CARTE_MS);
    expect(bouton(0, 'Envoyer').disabled).toBe(true);
  });
});

describe('deux cartes, un double clic', () => {
  it('la seconde carte, remontée sous le pointeur, ne prend pas le second clic', async () => {
    poser(['create_task', { title: 'Commander le carrelage' }], ['send_email', MAIL]);
    monter();
    attendre(POSE_DE_LA_CARTE_MS);
    await act(async () => { fireEvent.click(bouton(0, 'Confirmer')); });
    expect(cartes()).toHaveLength(1);
    attendre(200);
    await act(async () => { fireEvent.click(bouton(0, 'Envoyer')); });
    expect(confirmTool.mock.calls.map(([id]) => id)).toEqual(['c1']);
    attendre(POSE_DE_LA_CARTE_MS);
    await act(async () => { fireEvent.click(bouton(0, 'Envoyer')); });
    expect(confirmTool.mock.calls.map(([id]) => id)).toEqual(['c1', 'c2']);
  });

  it('chaque carte dit sa place, une carte seule ne dit rien', () => {
    poser(['create_task', { title: 'Commander' }], ['send_email', MAIL], ['create_contact', { last_name: 'Vidal' }]);
    monter();
    expect(cartes().map((c) => within(c).getByText(/^\d sur \d$/).textContent)).toEqual(['1 sur 3', '2 sur 3', '3 sur 3']);
    act(() => poser(['send_email', MAIL]));
    expect(screen.queryByText(/^\d sur \d$/)).toBeNull();
  });
});

describe('ce qu’il faut savoir se lit en tête', () => {
  it.each([
    ['send_email', { ...MAIL, a_savoir: 'Zoé t’a écrit depuis.' }, 'Bonjour Zoé'],
    ['create_calendar_event', { summary: 'Visite', start: '2027-01-14T09:00:00Z', end: '2027-01-14T10:00:00Z', a_savoir: 'Zoé t’a écrit depuis.' }, 'Visite'],
    ['modifier_ou_annuler', { geste: 'modifier', element: 'Rappel « Gaines »', avant: '9 h', apres: '10 h', a_savoir: 'Zoé t’a écrit depuis.' }, 'Rappel « Gaines »'],
    ['generate_document', { format: 'docx', content: 'Madame', a_savoir: 'Zoé t’a écrit depuis.' }, 'Madame'],
  ])('%s : avant le détail, une seule fois', (outil, args, detail) => {
    poser([outil, args]);
    monter();
    const avis = screen.getByText('Zoé t’a écrit depuis.');
    expect(avis).toHaveTextContent('À savoir : Zoé t’a écrit depuis.');
    expect(avis.compareDocumentPosition(screen.getByText(detail)) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('la place de la pile', () => {
  it('une fenêtre basse la donne à la carte : le portable à 150 % montre plus que des boutons', () => {
    // 911 x 464 : 189 px entre le haut du fil et le composeur. Avant : 94 px, dont 48 de boutons.
    expect(hauteurMaxDeLaPile(189)).toBe(149);
    for (let place = 0; place < 300; place += 7) {
      expect(hauteurMaxDeLaPile(place)).toBeLessThanOrEqual(place);
      expect(hauteurMaxDeLaPile(place)).toBeGreaterThanOrEqual(Math.floor(place / 2));
    }
  });

  it('une carte qui tient en laissant de quoi lire au fil se montre entière', () => {
    expect(hauteurMaxDeLaPile(437, 275)).toBe(276);
    expect(hauteurMaxDeLaPile(437, 330)).toBe(237);
    expect(hauteurMaxDeLaPile(437, 685)).toBe(237);
    expect(hauteurMaxDeLaPile(900, 600)).toBe(512);
  });
});
