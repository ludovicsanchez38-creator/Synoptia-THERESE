import { request } from './core';

export const REGLAGES_BOT = '/api/config/integration-bot/reglages';
export const EVENEMENT_MOTEUR_IMAGES = 'therese:images-config-changed';

type Destination = { fournisseur?: string; modele?: string };

export type ChoixBot = Destination & { famille: 'chat' | 'images'; fournisseur: string };

export type DemandeBot = {
  id: string;
  agent: string;
  avant: Destination;
  apres: ChoixBot;
  cle_disponible: boolean;
  accord_cloud: boolean;
  conditions_valides: boolean;
  plafonds?: {
    max_input_tokens: number;
    max_output_tokens: number;
    daily_input_limit: number;
    daily_output_limit: number;
    monthly_budget_eur: number;
    daily_budget_usd?: number;
  } | null;
};

export type EtatReglagesBot = {
  actif: boolean;
  choix_autorises: ChoixBot[];
  demandes: DemandeBot[];
  journal: {
    id: number;
    le: string;
    agent: string;
    famille: ChoixBot['famille'];
    avant: Destination;
    apres: Destination;
    issue: 'applique' | 'annule';
    annulation_possible: boolean;
  }[];
};

export type DecisionReglage = 'appliquer' | 'autoriser' | 'refuser';

export function lireDemandesReglagesBot(signal: AbortSignal) {
  return request<{
    demandes: string[];
    revision_chat: number | null;
    revision_images: number | null;
  }>(REGLAGES_BOT + '/attente', { signal });
}
