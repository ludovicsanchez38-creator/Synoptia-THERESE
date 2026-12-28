/** 0.94 : un total que le modèle a gardé faux se lit sur la carte du document, avant l'accord. Données inventées. */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

function carte(plus: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'docx-094', conversationId: 'fil-test', tool_name: 'generate_document',
    arguments: { format: 'docx', title: 'Contrat', content: '| Bois | 120 € |', ...plus },
  });
  render(<ToolConfirmationCard />);
  return screen.getByTestId('tool-confirmation').textContent ?? '';
}

describe('0.94 : la carte d’un document dit ce qui ne tombe pas juste', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('montre la réserve du moteur', () => {
    const texte = carte({ a_savoir: 'À vérifier : « Total HT » dit 560,50, ses lignes font 550,50.' });
    expect(texte).toContain('À savoir');
    expect(texte).toContain('ses lignes font 550,50');
  });

  it('ne dit rien quand tout tombe juste', () => {
    expect(carte({})).not.toContain('À savoir');
  });

  it('nomme le document et dit si le texte a été coupé', () => {
    const texte = carte({ content: 'Pose '.repeat(70) });
    expect(texte).toContain('Contrat');
    expect(texte).toContain('Début du document');
  });

  it('montre chaque avertissement une seule fois', () => {
    const texte = carte({ _a_verifier: ['Vérifie ce lien.'], a_savoir: 'Le montant est incertain.' });
    for (const mot of ['À vérifier', 'Vérifie ce lien.', 'À savoir', 'Le montant est incertain.']) {
      expect(texte.split(mot)).toHaveLength(2);
    }
  });

  it('réunit les doutes de date et de destinataire sous un seul titre', () => {
    const date = 'mercredi 6 janvier 2027, tu parlais de : mardi 5 janvier 2027.';
    const texte = carte({ a_savoir: 'À vérifier : ' + date, _a_verifier: ['Adresse inconnue.'] });
    for (const mot of ['À vérifier', date, 'Adresse inconnue.']) {
      expect(texte.split(mot)).toHaveLength(2);
    }
  });

  it('montre aussi les champs déclarés du connecteur dont le nom commence par un tiret bas', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'connecteur', conversationId: 'fil-test', tool_name: 'outil__publier',
      arguments: { _champs_connecteur: { _copie: 'ailleurs@exemple.test' }, _interne: 'invisible', texte: 'Pose' },
    });
    render(<ToolConfirmationCard />);
    const texte = screen.getByTestId('tool-confirmation').textContent;
    expect(texte).toContain('_copie');
    expect(texte).toContain('ailleurs@exemple.test');
    expect(texte).not.toContain('invisible');
  });

  it('donne le titre et prévient quand seul le début est visible', () => {
    const texte = carte({ title: 'Portail de la cour', content: 'Traverse en chêne. '.repeat(24) });
    expect(texte).toContain('Portail de la cour');
    expect(texte).toContain('Début du document');
  });

  it('ne présente pas un court document comme coupé', () => {
    expect(carte({})).not.toContain('Début du document');
  });
});
