/**
 * 0.91 (lot cartes, persona Camille) : une carte annoncée pendant une longue
 * reprise se retrouve au retour dans sa conversation (rechargement compris).
 */
import { beforeEach, expect, it, vi } from 'vitest';
import { lireLesCartesEnAttente } from '../services/api/cartesEnAttente';
import { request } from '../services/api/core';
import { reprendreLesCartesDuFil, useToolConfirmationStore } from './toolConfirmationStore';

vi.mock('../services/api/core', async (original) => ({
  ...(await original<typeof import('../services/api/core')>()), request: vi.fn(),
}));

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

it('relie la carte reprise au seul message de son avis sans toucher aux arguments', async () => {
  vi.mocked(request).mockResolvedValueOnce({ confirmations: [
    { ...CARTE, message_id: 'm1' },
    { ...CARTE, confirmation_id: 'sans-avis' },
  ] });
  await reprendreLesCartesDuFil('fil-a', lireLesCartesEnAttente);
  expect(useToolConfirmationStore.getState().pending).toEqual([
    { ...CARTE, conversationId: 'fil-a', idMessageAvis: 'm1' },
    { ...CARTE, conversationId: 'fil-a', confirmation_id: 'sans-avis' },
  ]);
});
