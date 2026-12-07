/**
 * 0.91 (lot cartes, persona Camille) : une carte annoncée pendant une longue
 * reprise se retrouve au retour dans sa conversation (rechargement compris).
 */
import { beforeEach, expect, it, vi } from 'vitest';
import { reprendreLesCartesDuFil, useToolConfirmationStore } from './toolConfirmationStore';

const CARTE = { confirmation_id: 'c-ppt', tool_name: 'generate_document', arguments: { format: 'pptx', title: 'Aides' } };

beforeEach(() => useToolConfirmationStore.setState({ pending: [] }));

it('au retour dans le fil, la carte gardée par le moteur revient, une seule fois', async () => {
  const lire = vi.fn().mockResolvedValue([CARTE]);
  await reprendreLesCartesDuFil('fil-a', lire);
  await reprendreLesCartesDuFil('fil-a', lire);
  expect(lire).toHaveBeenCalledWith('fil-a');
  expect(useToolConfirmationStore.getState().pending).toEqual([{ ...CARTE, conversationId: 'fil-a' }]);
});

it('une lecture qui échoue ne retire aucune carte', async () => {
  useToolConfirmationStore.getState().add({ ...CARTE, conversationId: 'fil-a' });
  await reprendreLesCartesDuFil('fil-a', vi.fn().mockRejectedValue(new Error('hors ligne')));
  expect(useToolConfirmationStore.getState().pending).toHaveLength(1);
});
