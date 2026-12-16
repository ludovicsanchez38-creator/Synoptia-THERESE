import { expect, it, vi } from 'vitest';
import type { EvenementDebat } from '../../services/api/board';
import { fil } from './exempleDebat.testUtils';
import { suivreFilDebat } from './suivreFilDebat';

it('reprend la relance après un flux coupé, un trou et une indisponibilité, jusqu’à la fin', async () => {
  const demandes: number[] = [];
  const publies: EvenementDebat[][] = [];
  const pause = vi.fn().mockResolvedValue(undefined);
  const coupure = vi.fn();
  const controller = new AbortController();
  async function* flux(apres: number) {
    demandes.push(apres);
    switch (demandes.length) {
      case 1:
        yield* fil.slice(0, 26);
        return;
      case 2:
        yield fil[25];
        yield fil[27];
        return;
      case 3:
        throw new Error('Moteur momentanément indisponible');
      case 4:
        yield* fil.slice(25);
        return;
      default:
        controller.abort();
    }
  }
  await suivreFilDebat({ flux, signal: controller.signal, publier: f => publies.push(f), coupure, pause });
  expect(demandes).toEqual([0, 26, 26, 26]);
  expect(pause).toHaveBeenCalledTimes(3);
  expect(coupure).toHaveBeenCalled();
  expect(publies.map(f => f.length)).toEqual(fil.map(e => e.seq));
  expect(publies.at(-1)).toEqual(fil);
});

it('n’ajoute pas deux fois l’intervention reçue par la commande et par le flux', async () => {
  const publies: number[] = [];
  const controller = new AbortController();
  const pause = vi.fn();
  const intervention = fil[38];
  expect(intervention.type).toBe('intervention');
  async function* flux() {
    yield* fil.slice(0, 38);
    reception(intervention);
    yield* fil.slice(38);
  }
  let reception: (e: EvenementDebat) => void = () => { throw new Error('Intervention non raccordée'); };
  await suivreFilDebat({ flux, signal: controller.signal, publier: f => publies.push(f.length),
    coupure: vi.fn(), pause, auRaccord: recevoir => { reception = recevoir; } });
  expect(publies).toEqual(fil.map(e => e.seq));
  expect(pause).not.toHaveBeenCalled();
});

it('garde la dernière séquence continue si la réponse à une intervention devance le flux', async () => {
  const publies: number[] = [];
  const controller = new AbortController();
  const pause = vi.fn();
  const demandes: number[] = [];
  let reception: (e: EvenementDebat) => void = vi.fn();
  async function* flux(apres: number) {
    demandes.push(apres);
    if (!apres) {
      yield* fil.slice(0, 35);
      reception(fil[38]);
      return;
    }
    yield* fil.slice(apres);
  }
  await suivreFilDebat({ flux, signal: controller.signal, publier: f => publies.push(f.length),
    coupure: vi.fn(), pause, auRaccord: recevoir => { reception = recevoir; } });
  expect(demandes).toEqual([0, 35]);
  expect(publies).toEqual(fil.map(e => e.seq));
});

it('quitte la lecture sans relancer le débat lorsque l’écran est démonté pendant la reprise', async () => {
  const controller = new AbortController();
  const flux = vi.fn(async function* () { yield fil[0]; });
  const coupure = vi.fn(() => controller.abort());
  await suivreFilDebat({ flux, signal: controller.signal, publier: vi.fn(), coupure });
  expect(coupure).toHaveBeenCalledOnce();
  expect(flux).toHaveBeenCalledOnce();
});

it('ne boucle pas sur un refus explicite de lecture du fil', async () => {
  const refus = Object.assign(new Error('Débat introuvable.'), { status: 404 });
  const flux = vi.fn(() => { throw refus; });
  const pause = vi.fn();
  await expect(suivreFilDebat({
    flux, signal: new AbortController().signal, publier: vi.fn(), coupure: vi.fn(), pause,
  })).rejects.toBe(refus);
  expect(flux).toHaveBeenCalledOnce();
  expect(pause).not.toHaveBeenCalled();
});

it('publie les interventions confirmées dès que la réplique précédente arrive, sans attendre un nouvel écho', async () => {
  const intervention = fil[38];
  if (intervention.type !== 'intervention') throw new Error('Intervention absente');
  const deuxieme = { ...intervention, texte: 'Quel budget ?', seq: 40 };
  const controller = new AbortController();
  const publies: EvenementDebat[][] = [];
  let reception: (e: EvenementDebat) => void = vi.fn();
  let avantEcho: EvenementDebat[] | undefined;
  async function* flux() {
    yield* fil.slice(0, 16);
    reception(intervention);
    reception(deuxieme);
    expect(publies.at(-1)).toHaveLength(16);
    yield* fil.slice(16, 38);
    avantEcho = publies.at(-1);
    yield intervention;
    yield deuxieme;
    yield { type: 'fin' as const, t: intervention.t, seq: 41, raison: 'arret' as const };
  }
  await suivreFilDebat({ flux, signal: controller.signal, publier: f => publies.push(f),
    coupure: () => controller.abort(), auRaccord: recevoir => { reception = recevoir; } });
  expect(avantEcho).toEqual([...fil.slice(0, 39), deuxieme]);
  expect(publies.map(f => f.length)).toEqual(Array.from({ length: 41 }, (_, i) => i + 1));
});
