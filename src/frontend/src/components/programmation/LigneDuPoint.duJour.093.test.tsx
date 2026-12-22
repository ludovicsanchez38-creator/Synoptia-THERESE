/** 0.93 : « 3 rappels à venir » ne disait pas que l'un d'eux sonne dans une heure. */
import { render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import { LigneDuPoint } from './LigneDuPoint';

vi.mock('../../services/api/core', async (original) => ({
  ...(await original<typeof import('../../services/api/core')>()), request: vi.fn(),
}));

const rappel = (id: string, texte: string, quand: string) => ({
  id, genre: 'rappel', texte, heure: '10:59', jours: null, le: '2026-12-22', jours_en_clair: null, prochaine_en_clair: quand, conversation_id: null,
});

beforeEach(() => { vi.mocked(request).mockReset(); });

it('le rappel du jour se lit en entier, les autres se comptent', async () => {
  vi.mocked(request).mockResolvedValue([rappel('a', 'Appeler l’assurance', 'aujourd’hui à 10 h 59'), rappel('b', 'Payer le loyer', 'demain à 9 h')]);
  render(<LigneDuPoint montrer="programme" />);
  expect(await screen.findByText('Rappel aujourd’hui à 10 h 59 : Appeler l’assurance')).toBeVisible();
  expect(screen.getByTestId('ligne-du-point')).toHaveTextContent('Un autre rappel à venir.');
  expect(screen.queryByText(/Payer le loyer/)).toBeNull();
});

it('sans rappel aujourd’hui, le compte reste', async () => {
  vi.mocked(request).mockResolvedValue([rappel('b', 'Payer le loyer', 'demain à 9 h'), rappel('c', 'Appeler', 'lundi 28 décembre à 9 h')]);
  render(<LigneDuPoint montrer="programme" />);
  expect(await screen.findByText('2 rappels à venir.')).toBeVisible();
});
