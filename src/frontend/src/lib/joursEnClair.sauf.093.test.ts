import { expect, it } from 'vitest';
import { joursEnClair } from './joursEnClair';

it.each([['124567', 'tous les jours sauf le mercredi'], ['1234567', 'tous les jours'], ['12345', 'du lundi au vendredi'], ['135', 'le lundi, mercredi et vendredi']])(
  'les jours %s se disent court', (jours, dit) => expect(joursEnClair(jours)).toBe(dit));
