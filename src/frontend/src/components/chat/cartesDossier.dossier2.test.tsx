/**
 * 0.91 (lot dossier2, personas Bruno et Hélène) : les cartes de dossier ne
 * s'empilent plus en restant cliquables, chacune nomme le dossier demandé, le
 * non se dit dans le fil, et la pile suit la colonne du chat.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { CommonToolConfirmationLayer } from '../app/CommonToolConfirmationLayer';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
vi.mock('@tauri-apps/api/path', () => ({ desktopDir: async () => '/p/Bureau', documentDir: async () => '/p/Documents', dirname: async () => '/p' }));
vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }));
import { confirmTool } from '../../services/api/chat';

const autoriser = (id: string, libelle: string, nom: string, fil = 'fil-test') => ({
  confirmation_id: id, conversationId: fil, tool_name: 'autoriser_dossier_local', arguments: { libelle, nom },
});

describe('cartes de dossier (lot dossier2)', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0 });
    vi.clearAllMocks();
  });

  it('une nouvelle carte de dossier remplace l’ancienne du même fil, pas celles des autres genres ni des autres fils', () => {
    const magasin = useToolConfirmationStore.getState();
    magasin.add({ confirmation_id: 'tache', conversationId: 'fil-test', tool_name: 'create_task', arguments: { title: 'Relancer' } });
    magasin.add(autoriser('ailleurs', 'Bureau', 'Chantier Roux', 'autre-fil'));
    magasin.add(autoriser('blanc', 'Bureau', 'Chantier Blanc'));
    magasin.add(autoriser('martin', 'Documents', 'Chantier Martin'));
    expect(useToolConfirmationStore.getState().pending.map((c) => c.confirmation_id))
      .toEqual(['tache', 'ailleurs', 'martin']);

    render(<ToolConfirmationCard />);
    expect(screen.getAllByRole('button', { name: 'Choisir le dossier' })).toHaveLength(1);
    expect(screen.queryByText('Chantier Blanc')).toBeNull();
  });

  it('la carte « Autoriser ce dossier » nomme le dossier demandé', () => {
    useToolConfirmationStore.getState().add(autoriser('martin', 'Bureau', 'Chantier Martin'));
    render(<ToolConfirmationCard />);
    const carte = screen.getByTestId('tool-confirmation');
    expect(carte).toHaveTextContent('Dossier à créer : Chantier Martin');
    expect(carte).toHaveTextContent('Lieu : Bureau');
  });

  it('la carte de création nomme le dossier avant son chemin', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'creer', conversationId: 'fil-test', tool_name: 'creer_dossier_local',
      arguments: { chemin: '/p/Bureau/Chantier Martin', nom: 'Chantier Martin' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer la création du dossier'))
      .toHaveAccessibleDescription('Dossier à créer : Chantier Martin Chemin : /p/Bureau/Chantier Martin');
  });

  it('Annuler une création se dit dans le fil', async () => {
    vi.mocked(confirmTool).mockResolvedValueOnce({
      status: 'cancelled', tool_name: 'creer_dossier_local',
      result: 'Rien n’a été créé. Pour un autre nom, redemande avec le nom voulu.',
    } as never);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'creer', conversationId: 'fil-test', tool_name: 'creer_dossier_local',
      arguments: { chemin: '/p/Bureau/Chantier Martin', nom: 'Chantier Martin' },
    });
    const addMessage = vi.fn();
    useChatStore.setState({ addMessage } as never);
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(useToolConfirmationStore.getState().pending).toHaveLength(0));
    expect(addMessage).toHaveBeenCalledWith(
      expect.objectContaining({ role: 'assistant', content: expect.stringMatching(/^Rien n’a été créé\./) }),
      'fil-test',
    );
  });
});

describe('la pile suit la colonne du chat (lot dossier2)', () => {
  let composeur: HTMLDivElement;
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0 });
    composeur = document.createElement('div');
    composeur.setAttribute('data-zone-composeur', '');
    composeur.getBoundingClientRect = () => ({ top: 600, bottom: 800, left: 260, right: 900, width: 640, height: 200, x: 260, y: 600, toJSON: () => ({}) });
    document.body.appendChild(composeur);
    vi.spyOn(window, 'innerHeight', 'get').mockReturnValue(800);
  });
  afterEach(() => { composeur.remove(); vi.restoreAllMocks(); });

  it('se pose sur la largeur du composeur, pas sur toute la fenêtre (volet de droite libre)', () => {
    render(<CommonToolConfirmationLayer />);
    act(() => { useToolConfirmationStore.getState().add(autoriser('martin', 'Bureau', 'Chantier Martin')); });
    const calque = screen.getByTestId('common-tool-confirmation-layer');
    expect(calque.style.left).toBe('260px');
    expect(calque.style.width).toBe('640px');
    expect(calque.className).not.toMatch(/inset-x-0/);
  });
});

describe('la pile retrouve le composeur après un passage par l’Accueil (banc lot dossier2)', () => {
  const composeurA = (top: number) => {
    const z = document.createElement('div');
    z.setAttribute('data-zone-composeur', '');
    z.getBoundingClientRect = () => ({ top, bottom: 900, left: 240, right: 1440, width: 1200, height: 900 - top, x: 240, y: top, toJSON: () => ({}) });
    return z;
  };
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0 });
    vi.spyOn(window, 'innerHeight', 'get').mockReturnValue(900);
  });
  afterEach(() => { document.querySelectorAll('[data-zone-composeur]').forEach((z) => z.remove()); vi.restoreAllMocks(); });

  it('se recale sur le nouveau composeur, jamais sur celui qui a été démonté', async () => {
    const premier = composeurA(724);
    document.body.appendChild(premier);
    render(<CommonToolConfirmationLayer />);
    act(() => { useToolConfirmationStore.getState().add(autoriser('martin', 'Bureau', 'Chantier Martin')); });
    const calque = screen.getByTestId('common-tool-confirmation-layer');
    expect(calque.style.bottom).toBe('184px');

    premier.remove();
    window.dispatchEvent(new Event('resize'));
    await waitFor(() => expect(calque.style.bottom).toBe(''));
    expect(calque.className).toMatch(/inset-x-0/);

    document.body.appendChild(composeurA(700));
    await waitFor(() => expect(calque.style.bottom).toBe('208px'));
    expect(calque.style.left).toBe('240px');
  });
});
