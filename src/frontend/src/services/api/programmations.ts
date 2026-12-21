import { request } from './core';

/** Un point qui revient ou un rappel, tel que le moteur l'a programmé (0.93). */
export interface Programmation {
  id: string;
  genre: 'point' | 'rappel';
  texte: string | null;
  heure: string;
  jours: string | null;
  le: string | null;
  jours_en_clair: string | null;
  prochaine_en_clair: string | null;
  conversation_id: string | null;
}

const chemin = '/api/programmations';

export const listerProgrammations = (signal?: AbortSignal) => request<Programmation[]>(chemin, { signal });

export const reglerLePoint = (heure: string, jours: string) =>
  request<Programmation>(`${chemin}/point`, { method: 'PUT', body: JSON.stringify({ heure, jours }) });

/** Relit la boîte et les agendas : peut durer. */
export const preparerLePointMaintenant = () =>
  request<{ conversation_id: string }>(`${chemin}/point/maintenant`, { method: 'POST', timeoutMs: null });

export const poserUnRappel = (rappel: { texte: string; le: string; heure: string }) =>
  request<Programmation>(`${chemin}/rappels`, { method: 'POST', body: JSON.stringify(rappel) });

export const arreterProgrammation = (id: string) =>
  request<{ arrete: boolean }>(`${chemin}/${encodeURIComponent(id)}`, { method: 'DELETE' });
