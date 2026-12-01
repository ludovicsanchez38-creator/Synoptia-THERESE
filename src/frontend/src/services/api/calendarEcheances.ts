import { request } from './core';

export type OrigineEcheance = 'tache' | 'relance-email' | 'relance-contact';

export interface EcheanceAgenda {
  type: OrigineEcheance;
  id: string;
  titre: string;
  jour: string;
  terminee: boolean;
}

export function lireLesEcheancesAgenda(debut: string, fin: string): Promise<EcheanceAgenda[]> {
  const params = new URLSearchParams({ debut, fin });
  return request(`/api/calendar/echeances?${params}`);
}
