import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { ToolConfirmationCard } from './ToolConfirmationCard';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';

/**
 * 0.93, Plateau (passe 3) : « mets la caution à 300 € » sur un contrat joint
 * montrait tout le texte du contrat. La carte dit ce qui change dans le fichier.
 */
const poser = (args: Record<string, unknown>) => useToolConfirmationStore.setState({
  pending: [{
    confirmation_id: 'c1', tool_name: 'generate_document', conversationId: null,
    arguments: { format: 'docx', title: 'Contrat', content: 'Le contrat entier, mot pour mot.', ...args },
  } as never],
});

describe('la carte d’un fichier repris', () => {
  beforeEach(() => useToolConfirmationStore.setState({ pending: [] }));
  afterEach(cleanup);

  it('montre le fichier, les changements et les ajouts, pas tout le texte', () => {
    poser({
      _retouche_ecran: {
        nom: 'contrat.docx', bilan: '1 passage modifié, 1 ajout', changements: [['caution de 200 €', 'caution de 300 €']],
        ajouts: ['Article 5. Annulation'], retires: ['Article 4'], aspects: ['caution'],
      },
    });
    render(<ToolConfirmationCard />);
    const carte = screen.getByTestId('carte-retouche');
    expect(carte.textContent).toContain('Ton fichier « contrat.docx » est repris dans une copie, avec 1 passage modifié, 1 ajout.');
    expect(carte.textContent).toContain('« caution de 200 € » devient « caution de 300 € »');
    for (const dit of ['Ajout : Article 5. Annulation', 'Retiré : Article 4', 'Mis en valeur : caution']) {
      expect(carte.textContent).toContain(dit);
    }
    expect(screen.queryByText(/Le contrat entier/)).toBeNull();
  });

  it('garde la carte d’avant pour un document neuf', () => {
    poser({});
    render(<ToolConfirmationCard />);
    expect(screen.queryByTestId('carte-retouche')).toBeNull();
    expect(screen.getByText(/Le contrat entier/)).toBeInTheDocument();
  });
});
