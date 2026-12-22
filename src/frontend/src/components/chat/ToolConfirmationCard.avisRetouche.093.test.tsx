/** 0.93 : « la TVA devient 6,42 € », et 0,06 € dans le classeur. La carte le dit avant l'accord, pas seulement après. */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

const AVIS = 'À vérifier avant d’accepter : la réponse annonce 6,42 €, que le fichier ne contient pas. Il calcule : Déjeuner client, 0,06 €.';

function poser(avis?: string[]) {
  useToolConfirmationStore.setState({ pending: [{
    confirmation_id: 'c1', tool_name: 'generate_document', conversationId: null,
    arguments: { format: 'xlsx', title: 'Frais', content: '| a |', _retouche_ecran: {
      nom: 'frais.xlsx', bilan: '1 passage modifié', changements: [['Déjeuner client : 3,50 €', '0,06 €']], ajouts: [], retires: [], ...(avis ? { avis } : {}),
    } },
  } as never] });
  render(<ToolConfirmationCard />);
  return screen.getByTestId('carte-retouche').textContent ?? '';
}

describe('la carte d’un classeur retouché', () => {
  beforeEach(() => useToolConfirmationStore.setState({ pending: [] }));
  afterEach(cleanup);

  it('dit le chiffre annoncé que le fichier ne contient pas', () => expect(poser([AVIS])).toContain(AVIS));
  it('ne dit rien de plus quand tout concorde', () => expect(poser()).not.toContain('À vérifier'));
});
