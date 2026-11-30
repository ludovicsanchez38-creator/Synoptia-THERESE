import { request } from './core';

export interface PreparationRendezVous {
  contact: {
    personne: string | null;
    entreprise: string | null;
    email: string | null;
    telephone: string | null;
    adresse: string | null;
    notes: string | null;
  };
  historique: {
    id: string;
    type: string;
    titre: string;
    date: string;
    extrait: string | null;
    prochaine_etape: string | null;
  }[];
  historique_complet: boolean;
  documents: { id: string; titre: string; dossier: string | null }[];
  documents_complets: boolean;
}

export function lirePreparationRendezVous(ficheId: string, signal: AbortSignal): Promise<PreparationRendezVous> {
  return request(`/api/crm/contacts/${encodeURIComponent(ficheId)}/preparation-rendez-vous`, { signal });
}
