import { describe, expect, it } from 'vitest';
import { duPlusRecent } from './duPlusRecent';

/** 0.93, Plateau (passe 3) : la boîte montrait 3 h 20, puis « Hier », puis 0 h 20. */
describe('la liste des mails', () => {
  it('va du plus récent au plus ancien, sans déplacer un mail sans date', () => {
    const mails = [
      { id: 'hier', date: '2027-01-04T09:00:00Z' }, { id: 'sans', date: null },
      { id: 'matin', date: '2027-01-05T08:00:00Z' }, { id: 'nuit', date: '2027-01-05T00:20:00+01:00' },
    ];
    expect(duPlusRecent(mails).map((m) => m.id)).toEqual(['matin', 'sans', 'nuit', 'hier']);
  });

  it('garde l’ordre du serveur à date égale', () => {
    const mails = ['a', 'b', 'c'].map((id) => ({ id, date: '2027-01-04T09:00:00Z' }));
    expect(duPlusRecent(mails)).toEqual(mails);
  });
});
