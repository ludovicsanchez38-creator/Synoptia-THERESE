/**
 * THÉRÈSE v2 - Voice API Module
 *
 * Transcription audio via Groq Whisper, ou 100 % locale (faster-whisper).
 */

import { hasCloudConsent } from '../../lib/consent';
import { API_BASE, apiFetch, ApiError } from './core';

/** Fournisseur cloud de transcription vocale (Groq Whisper). Le consentement
 *  cloud doit être spécifique à ce fournisseur (US-004 / RGPD art. 7). */
export const VOICE_CLOUD_PROVIDER = 'Groq';

export interface TranscriptionResponse {
  text: string;
  duration_seconds?: number;
  language?: string;
}

/** Préférence : le micro utilise la voix locale (aucun audio envoyé au cloud). */
const VOICE_LOCAL_PREF_KEY = 'therese-voice-local';

/**
 * BUG-129 : préférence TRI-ÉTAT. `null` = jamais posée (utilisateur d'avant le
 * fix, réinstallation, localStorage vidé) - dans ce cas le routage de la dictée
 * se réconcilie avec l'état réel du serveur (/local/status) au lieu de retomber
 * silencieusement sur Groq.
 */
export function getVoiceLocalPreference(): boolean | null {
  const raw = localStorage.getItem(VOICE_LOCAL_PREF_KEY);
  if (raw === 'true') return true;
  if (raw === 'false') return false;
  return null;
}

export function isVoiceLocalPreferred(): boolean {
  return getVoiceLocalPreference() === true;
}

export function setVoiceLocalPreferred(value: boolean): void {
  localStorage.setItem(VOICE_LOCAL_PREF_KEY, value ? 'true' : 'false');
}

export interface VoiceLocalSetupState {
  state: 'idle' | 'running' | 'done' | 'error';
  step: string;
  error: string;
}

export interface VoiceLocalStatus {
  stt_available: boolean;
  install_hint?: string;
  tts_available: boolean;
  ready: boolean;
  whisper_models: Record<string, { size_mb: number; ram_mb?: number; label: string; seconds?: string; wer_pct?: string }>;
  models_available?: Record<string, boolean>;
  default_whisper_model: string;
  active_whisper_model: string | null;
  models_downloaded: Record<string, boolean>;
  tts_voice: string;
  tts_voice_downloaded: boolean;
  setup: VoiceLocalSetupState;
}

export async function getVoiceLocalStatus(signal?: AbortSignal): Promise<VoiceLocalStatus> {
  const response = await apiFetch(`${API_BASE}/api/voice/local/status`, { signal });
  if (!response.ok) {
    throw new ApiError(response.status, response.statusText);
  }
  return response.json() as Promise<VoiceLocalStatus>;
}

export async function getVoiceContactNames(signal: AbortSignal): Promise<string[]> {
  const response = await apiFetch(`${API_BASE}/api/voice/local/contact-names`, { signal });
  if (!response.ok) throw new ApiError(response.status, response.statusText);
  const { noms } = (await response.json()) as { noms: string[] };
  return noms;
}

export async function setupVoiceLocal(model?: string): Promise<void> {
  const response = await apiFetch(`${API_BASE}/api/voice/local/setup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(model ? { model } : {}),
    timeoutMs: null, // téléchargement du modèle Whisper : potentiellement long
  });
  if (!response.ok) {
    const message = await response.text().catch(() => null);
    throw new ApiError(response.status, response.statusText, message || undefined);
  }
}

/**
 * Résout le moteur de transcription à utiliser pour CETTE dictée.
 *
 * - Préférence posée ('true'/'false') : respectée sans exception - jamais de
 *   bascule silencieuse entre deux moteurs explicitement choisis.
 * - Préférence absente (null) : on interroge UNE fois /local/status.
 *   - prête -> migration : persiste 'true' et route local (corrige le cas des
 *     modèles installés avant que la préférence existe, BUG-129 rouvert) ;
 *   - installation en cours -> erreur claire, rien n'est envoyé (ni au cloud
 *     alors que l'utilisateur vient de choisir le local, ni au local pas prêt),
 *     rien n'est persisté ;
 *   - pas prête -> persiste 'false' (comportement cloud historique) ;
 *   - status injoignable -> cloud SANS persister, pour re-tenter la
 *     réconciliation à la prochaine dictée.
 */
export async function resolveUseLocalForTranscription(): Promise<boolean> {
  const pref = getVoiceLocalPreference();
  if (pref !== null) return pref;

  let status: VoiceLocalStatus;
  try {
    status = await getVoiceLocalStatus();
  } catch {
    return false;
  }

  if (status.ready) {
    setVoiceLocalPreferred(true);
    return true;
  }
  if (status.setup?.state === 'running') {
    throw new ApiError(
      503,
      'Service Unavailable',
      "Installation de la voix locale en cours. Réessaie dans un instant, ou choisis la transcription cloud dans Paramètres > Confidentialité."
    );
  }
  setVoiceLocalPreferred(false);
  return false;
}

/**
 * La prochaine dictée partirait-elle vers le cloud SANS consentement Groq ?
 * (revue 0.40 : permet de demander l'accord au moment du clic micro, au lieu
 * d'échouer en 403 après l'enregistrement.)
 */
export async function needsVoiceCloudConsent(): Promise<boolean> {
  if (hasCloudConsent('voice', VOICE_CLOUD_PROVIDER)) return false;
  try {
    return !(await resolveUseLocalForTranscription());
  } catch {
    // Installation locale en cours : l'erreur dédiée s'affichera au vrai
    // déclenchement, inutile de demander un consentement cloud ici.
    return false;
  }
}

export async function transcribeAudio(
  audioBlob: Blob,
  filename = 'recording.webm',
  signal?: AbortSignal,
): Promise<string> {
  // Voix locale activée : l'audio ne quitte JAMAIS la machine. Pas de repli
  // cloud silencieux en cas d'échec - ce serait trahir le choix de l'utilisateur.
  const useLocal = await resolveUseLocalForTranscription();

  if (useLocal) return transcribeLocalAudio(audioBlob, filename, signal);
  return transcribeCloudAudio(audioBlob, filename, signal);
}

export async function transcribeCloudAudio(audioBlob: Blob, filename: string, signal?: AbortSignal): Promise<string> {
  // US-004 : aucune donnée vocale ne part vers le cloud (Groq) sans consentement
  // explicite ET spécifique à ce fournisseur (RGPD art. 7). Un consentement donné
  // pour un autre fournisseur (ex. images OpenAI) ne vaut pas pour la voix : on
  // exige que le fournisseur consenti soit bien Groq, sinon on refuse l'envoi.
  if (!hasCloudConsent('voice', VOICE_CLOUD_PROVIDER)) {
    throw new ApiError(
      403,
      'Consentement requis',
      `La transcription cloud enverrait ton audio à ${VOICE_CLOUD_PROVIDER}. Autorise la dictée cloud dans Paramètres > Confidentialité > Consentements cloud, ou active la transcription 100 % locale.`,
    );
  }
  return requestTranscription('/api/voice/transcribe', audioBlob, filename, signal);
}

export function transcribeLocalAudio(audioBlob: Blob, filename: string, signal?: AbortSignal): Promise<string> {
  return requestTranscription('/api/voice/local/transcribe', audioBlob, filename, signal);
}

async function requestTranscription(
  path: string,
  audioBlob: Blob,
  filename: string,
  signal?: AbortSignal,
): Promise<string> {
  const formData = new FormData();
  formData.append('audio', audioBlob, filename);

  const response = await apiFetch(`${API_BASE}${path}`, {
    method: 'POST',
    body: formData,
    signal,
    timeoutMs: null, // envoi audio + transcription : long sur les dictées longues
  });

  if (!response.ok) {
    // Le backend renvoie { code, message } : on extrait le message lisible au
    // lieu d'afficher le JSON brut à l'utilisateur (ex. « Clé API Groq non
    // configurée » plutôt que {"code":"HTTP_ERROR",...}, finding Codex 16/07).
    const raw = await response.text().catch(() => null);
    let message = raw || undefined;
    if (raw) {
      try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed.message === 'string') message = parsed.message;
      } catch {
        // Corps non-JSON : on garde le texte tel quel.
      }
    }
    throw new ApiError(response.status, response.statusText, message);
  }

  const data = await response.json() as TranscriptionResponse;
  return data.text;
}

/** Génère un WAV avec Piper. Cette route est exclusivement locale. */
export async function synthesizeSpeech(text: string, voice = 'fr', signal?: AbortSignal): Promise<Blob> {
  const response = await apiFetch(`${API_BASE}/api/voice/tts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, voice }),
    signal,
    timeoutMs: null, // synthèse locale Piper : dépend de la longueur du texte
  });
  if (!response.ok) {
    const message = await response.text().catch(() => null);
    throw new ApiError(response.status, response.statusText, message || undefined);
  }
  return response.blob();
}
