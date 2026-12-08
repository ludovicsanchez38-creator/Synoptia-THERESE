/**
 * 0.90.2 (campagne Nadia du 08/12, défaut 4) : la carte d'un classeur montrait
 * les arguments du modèle (`5`, `=C2*D2/100`) alors que le fichier contenait
 * « 5 % » et `=C4*D4`. Le moteur joint l'aperçu lu dans le classeur construit
 * en mémoire ; sans lui, la carte garde le contenu écrit par le modèle.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const CONTENU = '| Produit | Prix (€) | Taux (%) | Montant (€) |\n|---|---|---|---|\n| Stylo | 200 | 5 | =B2*C2/100 |';
const APERCU = 'Ventes\nProduit | Prix (€) | Taux (%) | Montant (€)\nStylo | 200,00 € | 5 % | =B4*C4';

describe('0.90.2 : la carte d’un classeur montre ce qui sera écrit', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('montre l’aperçu du moteur à la place des arguments du modèle', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'xlsx-1', conversationId: 'fil-test', tool_name: 'generate_document',
      arguments: { format: 'xlsx', content: CONTENU, _apercu_ecran: APERCU },
    });
    render(<ToolConfirmationCard />);
    const details = screen.getByTestId('tool-confirmation');
    expect(details.textContent).toContain('5 %');
    expect(details.textContent).toContain('=B4*C4');
    expect(details.textContent).not.toContain('/100');
    expect(details.textContent).not.toContain('_apercu_ecran');
  });

  it('sans aperçu du moteur, garde le contenu écrit par le modèle', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'xlsx-2', conversationId: 'fil-test', tool_name: 'generate_document',
      arguments: { format: 'xlsx', content: CONTENU },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByTestId('tool-confirmation').textContent).toContain('=B2*C2/100');
  });
});
