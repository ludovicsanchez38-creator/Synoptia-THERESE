import { request } from './core';

export type GenreDeFiche = 'contact' | 'project' | 'task' | 'invoice' | 'event';

/** 0.93 : les documents dont cette fiche a été tirée ; aucun pour une fiche ordinaire. */
export const origineDeLaFiche = (genre: GenreDeFiche, id: string): Promise<{ documents: string[] }> =>
  request(`/api/memory/origines/${genre}/${encodeURIComponent(id)}`);
