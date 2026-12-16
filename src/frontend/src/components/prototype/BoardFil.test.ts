import { describe, expect, it } from 'vitest';
import type { EvenementDebat, OuvertureDebat } from '../../services/api/board';
import { ajouterAuFil, lireDebat } from './filDebat';

const t = '2026-12-16T08:30:00+01:00';
const ouverture: OuvertureDebat = {
  type: 'ouverture', seq: 1, t, debat_id: 'essai', sujet: 'Quel délai proposer ?',
  mode: 'cloud', appels_max: 25, plafond_usd: 3, recherche_web: true,
  participants: ['therese', 'analyst', 'devil'].map((id, place) => ({
    id, place, personnage: id, modele: 'exemple', fournisseur: 'local',
    couleur: '', present: true, tarif_connu: true,
  })),
};
const tour = 'relance-1';
const main = { type: 'main', agent: 'analyst', levee: true, raison: 'Un délai oublié', seq: 2, t, tour } as const;

describe('Fil du débat', () => {
  it('ne consomme ni doublon, ni trou, ni événement après la clôture', () => {
    const fin = { type: 'fin', seq: 3, t, raison: 'arret' } as const;
    const fil = ajouterAuFil([], ouverture);
    expect(ajouterAuFil(fil, ouverture)).toBe(fil);
    expect(() => ajouterAuFil(fil, fin)).toThrow(/manqu/);
    expect(() => ajouterAuFil([], { ...main, seq: 1 })).toThrow(/ouverture/i);
    const clos = ajouterAuFil(ajouterAuFil(fil, main), fin);
    expect(ajouterAuFil(clos, { ...main, seq: 4 })).toBe(clos);
    expect(clos.map(e => e.seq)).toEqual([1, 2, 3]);
  });

  it('rend le tour, les mains et la parole sans effacer les autres réflexions', () => {
    const fil: EvenementDebat[] = [
      ouverture, main, { type: 'reflexion', seq: 3, t, tour, agent: 'devil' },
      { type: 'donne_parole', seq: 4, t, tour, agent: 'therese' },
    ];
    const vue = lireDebat(fil);
    expect(vue.tour).toBe(tour);
    expect(vue.places.map(p => p.etat)).toEqual(['parole', 'main', 'reflexion']);
    expect(vue.places[1].raison).toBe(main.raison);
    fil.push({ type: 'donne_parole', t, tour, seq: 5, agent: 'analyst' });
    expect(lireDebat(fil).places.map(p => p.etat)).toEqual(['table', 'parole', 'reflexion']);
    expect(lireDebat([...fil, { type: 'fin', raison: 'interrompu', t, seq: 6 }]).places.every(p => p.etat === 'table')).toBe(true);
  });

  it('distingue une absence temporaire, une exclusion et la panne de Thérèse', () => {
    const panne = { type: 'erreur', t, seq: 2, agent: 'analyst', tour, ecarte: false, message: 'Délai dépassé' } as const;
    const fil: EvenementDebat[] = [ouverture, panne,
      { ...panne, seq: 3, agent: 'devil', ecarte: true }, { ...panne, seq: 4, agent: 'therese' }];
    expect(lireDebat(fil).places.map(p => p.etat)).toEqual(['table', 'absent', 'absent']);
    fil.push({ type: 'reflexion', t, seq: 5, tour: 'relance-2', agent: 'therese' });
    expect(lireDebat(fil).places.map(p => p.etat)).toEqual(['reflexion', 'table', 'absent']);
    expect(lireDebat(fil).incidents).toHaveLength(3);
  });

  it('associe le coût à la bonne réplique malgré les appels croisés et les mains payées', () => {
    const cout = { type: 'cout', t, seq: 2, tour, agent: 'analyst', cout_usd: 0.1, tarif_connu: true,
      total_usd: 0.1, appels: 1, detail: {} } as const;
    const parole = { type: 'parole', t, seq: 6, tour, agent: 'devil', texte: 'Réponse', repond_a: null, duree_s: 2 } as const;
    const fil: EvenementDebat[] = [ouverture, cout, { ...main, seq: 3 },
      { ...cout, seq: 4, agent: 'devil', cout_usd: null, tarif_connu: false, appels: 2 },
      { ...cout, seq: 5, cout_usd: 0.2, appels: 3, total_usd: 0.3 },
      parole, { ...parole, seq: 7, agent: 'analyst' }, { ...parole, seq: 8, agent: 'analyst' }];
    const vue = lireDebat(fil);
    expect(vue.repliques.map(r => r.cout?.cout_usd)).toEqual([null, 0.2, undefined]);
    expect(vue.cout?.total_usd).toBe(0.3);
    expect(vue.tarifInconnu).toBe(true);
  });
});

describe('Messages de Thérèse et coût de l’appel précédent', () => {
  const cout = { type: 'cout', t, seq: 2, tour, agent: 'therese', cout_usd: 0.0001917, tarif_connu: true,
    total_usd: 0.0001917, appels: 1, detail: { therese: { cout_usd: 0.0001917, tarif_connu: true } } } as const;
  const animation = { type: 'animation', agent: 'therese', t, seq: 3, tour, texte: 'Le débat est arrêté.' } as const;
  const fin = { type: 'fin', seq: 4, t, raison: 'arret' } as const;

  it.each([
    animation,
    { ...animation, issu_appel: false, texte: 'Je clos la séance.' },
  ])('laisse la dépense au total quand une réponse manque avant « $texte »', annonce => {
    const vue = lireDebat([ouverture, cout, annonce, fin]);
    expect(vue.repliques[0].cout).toBeUndefined();
    expect(vue.cout).toBe(cout);
    expect(vue.cout?.detail.therese.cout_usd).toBe(0.0001917);
    expect(vue.fin).toBe('arret');
  });

  it.each([
    { ...animation, texte: 'Voici la question.' },
    { ...animation, issu_appel: true },
  ])('garde le prix de la réponse « $texte » et respecte le signal du moteur', reponse => {
    const vue = lireDebat([ouverture, cout, reponse, { ...animation, seq: 4 }, { ...fin, seq: 5 }]);
    expect(vue.repliques.map(r => r.cout)).toEqual([cout, undefined]);
  });
});
