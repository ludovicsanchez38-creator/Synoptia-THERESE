import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { EvenementDebat } from '../../services/api/board';

export const fil: EvenementDebat[] = readFileSync(resolve('../../tests/fixtures/board/exemple-debat.jsonl'), 'utf8')
  .trim().split(/\r?\n/).map(ligne => JSON.parse(ligne));
const debut = fil[0];
if (debut.type !== 'ouverture') throw new Error('Ouverture manquante dans le fil partagé.');
export const ouverture = debut;
