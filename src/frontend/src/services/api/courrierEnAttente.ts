import { request } from './core';

const chemin = '/api/email/en-attente';
export const PREFIXE_BROUILLON_RELANCE = 'relance-locale:';

export interface ReglagesEnAttente {
  actif: boolean;
  delai_jours: number;
  heure: string;
  alias: string[];
}

export interface CourrierEnAttente {
  id: string;
  compte_id: string;
  compte: string;
  message_id: string;
  objet: string;
  correspondants: string[];
  date: string;
}

export interface ReleveEnAttente {
  envoyes: CourrierEnAttente[];
  recus: CourrierEnAttente[];
  comptes_incomplets: string[];
  comptes_indisponibles: string[];
  limite_par_dossier: number;
  horizon_jours: number;
}

export interface BrouillonRelance {
  id: string;
  account_id: string;
  subject: string;
  to_emails: string[];
  cc_emails: string[];
  bcc_emails: string[];
  body_plain: string | null;
  body_html: string | null;
}

export interface RappelCourrier {
  id: string;
  title: string;
  message: string;
}

export const lireReglagesEnAttente = (signal: AbortSignal) =>
  request<ReglagesEnAttente>(`${chemin}/reglages`, { signal });

export const enregistrerReglagesEnAttente = (reglages: ReglagesEnAttente) =>
  request<ReglagesEnAttente>(`${chemin}/reglages`, { method: 'PUT', body: JSON.stringify(reglages) });

export const releverCourrierEnAttente = (signal: AbortSignal) =>
  request<ReleveEnAttente>(chemin, { signal, timeoutMs: null });

export const traiterCourrierEnAttente = (id: string) =>
  request<{ traite: boolean }>(`${chemin}/traiter`, { method: 'POST', body: JSON.stringify({ id }) });

export const preparerBrouillonRelance = (id: string) =>
  request<BrouillonRelance>(`${chemin}/brouillon`, {
    method: 'POST', body: JSON.stringify({ id }), timeoutMs: null,
  });

export const lireBrouillonsRelance = (signal: AbortSignal) =>
  request<BrouillonRelance[]>(`${chemin}/brouillons`, { signal });

export const lireRappelCourrier = (signal: AbortSignal) =>
  request<RappelCourrier | null>(`${chemin}/rappel`, { signal });
