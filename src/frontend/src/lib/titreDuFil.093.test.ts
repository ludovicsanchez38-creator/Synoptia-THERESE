import { describe, expect, it } from 'vitest';
import { titreDuFil } from './titreDuFil';

/** 0.93, Plateau (passe 3) : « Ajoute tous ces clients dans mes fiches [Fichiers... » dans la barre de gauche. */
describe('le titre d’une conversation', () => {
  it('s’arrête à la demande', () => {
    expect(titreDuFil('Ajoute ces clients\n\n[Fichiers joints: clients.xlsx]')).toBe('Ajoute ces clients');
    expect(titreDuFil('[Fichiers joints: clients.xlsx]')).toBe('clients.xlsx');
    expect(titreDuFil('Un message court')).toBe('Un message court');
    expect(titreDuFil('a'.repeat(60))).toBe(`${'a'.repeat(50)}...`);
  });
});
