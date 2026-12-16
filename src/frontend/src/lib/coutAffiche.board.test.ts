import { describe, expect, it } from 'vitest';
import { formaterCoutBoard, formaterTotalBoard } from './coutAffiche';

describe('Coût d’un débat ou d’un Avis rapide', () => {
  it('ne donne aucun prix à une place hors grille, même en présence d’un ancien zéro', () => {
    expect(formaterCoutBoard(null, false)).toBe('tarif inconnu');
    expect(formaterCoutBoard(0, false)).toBe('tarif inconnu');
    expect(formaterTotalBoard(0, true)).toBe('tarif inconnu');
  });

  it('indique la part connue du total sans la présenter comme le prix du débat', () => {
    expect(formaterTotalBoard(1.23, true)).toBe('1.23 $ et tarif inconnu');
    expect(formaterTotalBoard(0.001, true)).toBe('0.0010 $ et tarif inconnu');
    expect(formaterTotalBoard(1.23, false)).toBe('1.23 $');
  });

  it('distingue Ollama d’un tarif manquant', () => {
    expect(formaterCoutBoard(null, false, true)).toBe('local, sans coût');
    expect(formaterTotalBoard(0, false, true)).toBe('local, sans coût');
  });

  it('conserve les montants des décisions de la 0.91, sans drapeau de tarif', () => {
    expect(formaterCoutBoard(0.0123, undefined, false, 4)).toBe('0.0123 $');
    expect(formaterCoutBoard(0, null, false, 4)).toBe('0.0000 $');
  });
});
