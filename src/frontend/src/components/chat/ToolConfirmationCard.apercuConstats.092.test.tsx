/**
 * 0.92 (défauts du 14/12, point 4) : la carte d'un classeur dit, comme le
 * fichier, combien de graphiques il aura et quelles formules ne liront que
 * des cellules vides. Avant, l'aperçu ne montrait que les cellules : « un
 * Excel avec des graphiques » se confirmait sans savoir qu'il n'en aurait aucun.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const GRILLE = {
  feuilles: [{
    onglet: null,
    lignes: [['Action fictive'], ['Date', 'Cours (€)'], ['03/03/2031', '61,00 €'], ['04/03/2031', '']],
  }],
  tronque: true,
};

function carte(apercu: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'xlsx-092', conversationId: 'fil-test', tool_name: 'generate_document',
    arguments: { format: 'xlsx', content: '| Date | Cours (€) |', _apercu_ecran: 'Action fictive', _apercu_classeur: apercu },
  });
  render(<ToolConfirmationCard />);
  return screen.getByTestId('tool-confirmation').textContent ?? '';
}

describe('0.92 : la carte d’un classeur dit ses graphiques et ses calculs sur du vide', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('montre les constats du moteur sous la grille', () => {
    const texte = carte({
      ...GRILLE,
      constats: [
        'Aucun graphique dans ce classeur.',
        '62 formules sur 64 ne lisent que des cellules vides (colonne « Cours (€) » : 2 valeurs sur 64 lignes).',
      ],
    });
    expect(texte).toContain('Aucun graphique dans ce classeur.');
    expect(texte).toContain('2 valeurs sur 64 lignes');
  });

  it('une grille sans constats reste affichée comme avant', () => {
    const texte = carte(GRILLE);
    expect(texte).toContain('Cours (€)');
    expect(texte).not.toContain('graphique');
  });
});
