import { avantDemandeInteractive } from '../../lib/demandeInteractive';
import { API_BASE, ApiError, apiFetch, request } from './core';
import type { ActivityResponse } from './crm-extended';
import { notifyMemoryChange } from './memoryCards';
export interface MeetingChoice { id: string; calendar_id: string; summary: string; date: string | null }
export const listMeetingEvents = (query = '', skip = 0): Promise<MeetingChoice[]> => request(`/api/crm/meeting-events?query=${encodeURIComponent(query)}&skip=${skip}&limit=50`);
export const createMeetingNote = (data: { calendar_event_id: string; calendar_id: string; contact_id: string | null; description: string }): Promise<{ id: string }> => request('/api/crm/meeting-notes', { method: 'POST', body: JSON.stringify(data) });

export interface SaisieNoteDatee {
  fiche_id: string;
  date: string;
  titre: string;
  texte: string;
  prochaines_etapes: string[];
  rappel?: { titre: string; date: string };
}

export async function saisirNoteDatee(id: string, saisie: SaisieNoteDatee, image?: File): Promise<ActivityResponse> {
  const url = `/api/crm/notes-datees/${id}`;
  const json = JSON.stringify(saisie);
  let activite: ActivityResponse;
  if (image) {
    const formulaire = new FormData();
    formulaire.append('saisie', json);
    formulaire.append('image', image);
    const reponse = await apiFetch(`${API_BASE}${url}/avec-image`, { method: 'PUT', body: formulaire });
    if (!reponse.ok) {
      const erreur = await reponse.json().catch(() => null);
      throw new ApiError(reponse.status, reponse.statusText, erreur?.message || 'Impossible d’enregistrer la note et son illustration.');
    }
    activite = await reponse.json();
  } else {
    activite = await request<ActivityResponse>(url, { method: 'PUT', body: json });
  }
  notifyMemoryChange();
  return activite;
}

export interface DestinationSyntheseRendezVous {
  destination: string;
  fournisseur: string | null;
  libelle: string | null;
}

export interface SyntheseRendezVous {
  resume: string;
  technique: string;
  prochaines_etapes: string[];
}

export async function lireDestinationSynthese(signal: AbortSignal): Promise<DestinationSyntheseRendezVous> {
  if (avantDemandeInteractive) await avantDemandeInteractive(signal);
  return request('/api/crm/syntheses-rendez-vous/destination', { signal });
}

export function proposerSyntheseRendezVous(
  transcription: string, destination: string, signal: AbortSignal,
): Promise<SyntheseRendezVous> {
  return request('/api/crm/syntheses-rendez-vous', {
    method: 'POST', body: JSON.stringify({ transcription, destination }), signal, timeoutMs: 120_000,
  });
}

export async function lireIllustrationNote(id: string, signal: AbortSignal): Promise<Blob> {
  const reponse = await apiFetch(`${API_BASE}/api/crm/activities/${encodeURIComponent(id)}/illustration`, { signal });
  if (!reponse.ok) {
    const erreur = await reponse.json().catch(() => null);
    throw new ApiError(reponse.status, reponse.statusText, erreur?.message || 'Impossible de lire l’illustration de la note.');
  }
  return reponse.blob();
}

export async function importerTranscriptionRendezVous(fichier: File, signal: AbortSignal): Promise<string> {
  const formulaire = new FormData();
  formulaire.append('fichier', fichier);
  const reponse = await apiFetch(`${API_BASE}/api/crm/transcriptions-rendez-vous`, {
    method: 'POST',
    body: formulaire,
    signal,
  });
  if (!reponse.ok) {
    const erreur = await reponse.json().catch(() => null);
    throw new ApiError(reponse.status, reponse.statusText, erreur?.message || 'Impossible de lire la transcription Teams.');
  }
  const resultat: { texte: string } = await reponse.json();
  return resultat.texte;
}
