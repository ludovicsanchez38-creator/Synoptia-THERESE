import { request } from './core';
import type { BrouillonRelance } from './courrierEnAttente';

/** Un mail retrouvé dans les messages envoyés du compte. */
export interface EnvoiRetrouve {
  account_id: string;
  compte: string;
  message_id: string;
  message_rfc: string | null;
  objet: string;
  destinataires: string[];
  date: string | null;
  quand: string | null;
}

export interface VerificationEnvoi {
  etat: 'retrouve' | 'absent' | 'non_remis' | 'indisponible';
  message: EnvoiRetrouve | null;
}

export interface SuiviReponse {
  id: string;
  statut: 'pending' | 'done' | 'cancelled';
  issue: 'repondu' | 'sans_reponse' | 'non_remis' | 'indisponible' | 'relance' | null;
  detail: string | null;
  echeance: string;
  echeance_en_clair: string;
  objet: string;
  destinataires: string[];
  account_id: string | null;
  message_id: string | null;
}

export interface DerniersEnvois {
  branche: boolean;
  envois: EnvoiRetrouve[];
  indisponibles: string[];
}

export const verifierEnvoi = (
  envoi: { account_id: string; to: string[]; subject: string; message_id?: string; depuis?: string },
) => request<VerificationEnvoi>('/api/email/envois/verifier', {
  method: 'POST', body: JSON.stringify(envoi), timeoutMs: null,
});

export const lireDerniersEnvois = (signal?: AbortSignal) =>
  request<DerniersEnvois>('/api/email/envois/recents', { signal, timeoutMs: null });

export const listerSuivis = (signal?: AbortSignal) =>
  request<SuiviReponse[]>('/api/email/suivis', { signal });

export const suivreReponse = (envoi: EnvoiRetrouve, echeance: string, carteMessageId?: string) =>
  request<SuiviReponse>('/api/email/suivis', {
    method: 'POST', timeoutMs: null,
    body: JSON.stringify({
      account_id: envoi.account_id, message_id: envoi.message_id, message_rfc: envoi.message_rfc, echeance,
      carte_message_id: carteMessageId,
    }),
  });

export const reporterSuivi = (id: string, echeance: string) =>
  request<SuiviReponse>(`/api/email/suivis/${encodeURIComponent(id)}`, {
    method: 'PUT', body: JSON.stringify({ echeance }),
  });

export const arreterSuivi = (id: string) =>
  request<{ arrete: boolean }>(`/api/email/suivis/${encodeURIComponent(id)}`, { method: 'DELETE' });

export const preparerRelanceDuSuivi = (id: string) =>
  request<BrouillonRelance>(`/api/email/suivis/${encodeURIComponent(id)}/relance`, { method: 'POST', timeoutMs: null });
