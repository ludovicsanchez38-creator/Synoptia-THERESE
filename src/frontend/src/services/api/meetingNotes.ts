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

export async function saisirNoteDatee(id: string, saisie: SaisieNoteDatee): Promise<ActivityResponse> {
  const activite = await request<ActivityResponse>(`/api/crm/notes-datees/${id}`, {
    method: 'PUT',
    body: JSON.stringify(saisie),
  });
  notifyMemoryChange();
  return activite;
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
