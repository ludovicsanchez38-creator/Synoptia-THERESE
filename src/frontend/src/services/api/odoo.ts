import { request } from './core';

export type NatureEcritureOdoo = 'note' | 'opportunite';

export interface DestinationOdoo {
  serveur: string;
  base: string;
}

export interface ClientOdoo {
  id: number;
  name: string;
  email: string | null;
  phone: string | null;
}

export interface FicheClientOdoo extends ClientOdoo {
  commercial_company_name: string | null;
  function: string | null;
  ref: string | null;
  contact_address: string | null;
}

export interface ApercuOdoo extends DestinationOdoo {
  jeton: string;
  client: ClientOdoo;
  nature: NatureEcritureOdoo;
  texte: string;
}

function appelerOdoo<T>(chemin: string, cle: string, donnees: object): Promise<T> {
  return request<T>(`/api/crm/odoo/${chemin}`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${cle.trim()}` },
    body: JSON.stringify(donnees),
    timeoutMs: 15000,
  });
}

export function chercherClientsOdoo(destination: DestinationOdoo, cle: string, recherche: string) {
  return appelerOdoo<ClientOdoo[]>('clients', cle, { ...destination, recherche });
}

export function consulterClientOdoo(destination: DestinationOdoo, cle: string, client_id: number) {
  return appelerOdoo<FicheClientOdoo>('fiche', cle, { ...destination, client_id });
}

export function preparerEcritureOdoo(
  destination: DestinationOdoo, cle: string, client_id: number, nature: NatureEcritureOdoo, texte: string,
) {
  return appelerOdoo<ApercuOdoo>('apercus', cle, { ...destination, client_id, nature, texte });
}

export function confirmerEcritureOdoo(cle: string, jeton: string) {
  return appelerOdoo<{ id: number }>('confirmations', cle, { jeton });
}

export function annulerEcritureOdoo(cle: string, jeton: string) {
  return appelerOdoo<{ annule: boolean }>('annulations', cle, { jeton });
}
