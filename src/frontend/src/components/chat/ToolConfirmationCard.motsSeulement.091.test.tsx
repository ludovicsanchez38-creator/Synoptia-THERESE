/**
 * 0.91, lot phrases (Hélène, Nadia, 07/12/2026) : une carte de confirmation
 * ne montre que des mots. La carte du devis affichait « Client : c75536a8-… »
 * et « TVA applicable : true » ; celle de la tâche « Priorité : high ».
 */
import { render } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const VALEURS_BRUTES = /\btrue\b|\bfalse\b|\bnull\b|\bundefined\b|[0-9a-f]{8}-[0-9a-f]{4}-|\d{4}-\d{2}-\d{2}|\bhigh\b|\bEUR\b|\bdevis\b/;

function carte(tool_name: string, args: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({
    confirmation_id: `${tool_name}-1`, conversationId: 'fil-test', tool_name, arguments: args,
  });
  const { container } = render(<ToolConfirmationCard />);
  return container.querySelector('dl')?.textContent ?? '';
}

describe('0.91 lot phrases : les cartes ne montrent que des mots', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('devis : nom du client, TVA en pourcentage, montants en euros', () => {
    const texte = carte('create_invoice', {
      contact_id: 'c75536a8-7189-4d4b-b7d5-5c00246c6c15', _contact_ecran: 'M. et Mme Martin',
      document_type: 'devis', currency: 'EUR', tva_applicable: true,
      lines: [{ description: 'Fenêtre PVC', quantity: 4, unit_price_ht: 1450, tva_rate: 20 }],
    });
    expect(texte).toContain('Client : M. et Mme Martin');
    expect(texte).toContain('TVA : 20 %');
    expect(texte).toContain('Type de document : Devis');
    expect(texte).toMatch(/4 × 1\s450,00\s€ HT/);
    expect(texte).not.toMatch(VALEURS_BRUTES);
    expect(texte).not.toContain('—');
  });

  it('facture sans TVA : « TVA : non applicable », aucun taux par ligne', () => {
    const texte = carte('create_invoice', {
      contact_id: 'c75536a8-7189-4d4b-b7d5-5c00246c6c15', document_type: 'facture', tva_applicable: false,
      lines: [{ description: 'Pose', quantity: 1, unit_price_ht: 300 }],
    });
    expect(texte).toContain('TVA : non applicable');
    expect(texte).not.toMatch(/TVA 20/);
    // Sans nom connu, jamais l'identifiant.
    expect(texte).toContain('Client : un contact de ton carnet');
    expect(texte).not.toMatch(VALEURS_BRUTES);
  });

  it('tâche : priorité en français, date lisible, ni null ni identifiant', () => {
    const texte = carte('create_task', {
      title: 'Relancer Mme Rossi', priority: 'high', due_date: '2026-12-10',
      description: null, project_id: 'b1c2d3e4-0000-4000-8000-000000000000',
      contact_id: 'a1b2c3d4-0000-4000-8000-000000000000', contact_name: 'Mme Rossi',
    });
    expect(texte).toContain('Priorité : Haute');
    expect(texte).toContain('Contact : Mme Rossi');
    expect(texte).toMatch(/Échéance : jeudi 10 décembre 2026/);
    expect(texte).not.toMatch(VALEURS_BRUTES);
  });

  it('contact et projet : booléens en oui/non, listes en clair', () => {
    const texte = carte('create_contact', {
      first_name: 'Julien', last_name: 'Garnier', tags: ['client', 'menuiserie'], newsletter: true, notes: null,
    });
    expect(texte).toContain('Étiquettes : client, menuiserie');
    expect(texte).toContain('newsletter : oui');
    expect(texte).not.toMatch(VALEURS_BRUTES);
  });

  it('mail : un argument booléen en plus se lit oui/non', () => {
    const texte = carte('send_email', {
      to: 'client@example.test', subject: 'Devis', body: 'Bonjour', accuse_reception: true,
    });
    expect(texte).toContain('accuse_reception : oui');
    expect(texte).not.toMatch(/\btrue\b/);
  });

  it('outil de connecteur : arguments laissés tels quels', () => {
    const texte = carte('43731338__outil', { actif: true });
    expect(texte).toContain('actif : true');
  });
});
