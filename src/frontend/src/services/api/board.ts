/**
 * THÉRÈSE v2 - Board API Module
 *
 * Board de Décision Stratégique avec 5 conseillers IA.
 */

import { API_BASE, apiFetch, ApiError, request } from './core';
import type { DataExportResult } from './data';

export type AdvisorRole = 'analyst' | 'strategist' | 'devil' | 'pragmatic' | 'visionary';

export interface AdvisorInfo {
  role: AdvisorRole;
  name: string;
  emoji: string;
  color: string;
  personality: string;
  /** A2 (0.48) : null = non sondé, false = frontier vérifié, true = dérive. */
  modele_deprecie?: boolean | null;
}

export type BoardMode = 'cloud' | 'sovereign';

export interface BoardRequest {
  question: string;
  context?: string;
  advisors?: AdvisorRole[];
  mode?: BoardMode;
  ollama_models?: Record<string, string>;
  /** 0.90, lot B : en mode cloud, le fournisseur choisi par conseiller. */
  fournisseurs?: Record<string, string>;
  /** 0.91 (17 quindecies) : le modèle choisi par conseiller ; absent = tête de liste. */
  modeles?: Record<string, string>;
}

/** 0.91 (17 quindecies) : un modèle qu'un conseiller peut recevoir. */
export interface ModeleDuBoard {
  tarif_connu?: boolean | null;
  id: string;
  nom: string;
}

/** 0.90, lot B : les fournisseurs dont la clé est saisie (jamais la clé). */
export interface FournisseursDuBoard {
  /** `modele` : la tête de liste ; `modeles` : tous ceux qu'on peut choisir (0.91). */
  disponibles: Array<{ fournisseur: string; modele: string | null; tarif_connu?: boolean | null; modeles?: ModeleDuBoard[] }>;
  par_defaut: Record<string, string | null>;
  historiques: Record<string, string>;
  /** Le service principal, qui rédige la synthèse. */
  synthese: string | null;
  synthese_tarif_connu?: boolean | null;
  synthese_locale?: boolean | null;
  synthese_modele?: string | null;
  tarif_large_usd_par_million?: { entree: number; sortie: number } | null;
}

export interface CoutAvis {
  /** Montant en dollars. Une décision de 0.91 ne portait pas de drapeau. */
  cost_eur?: number | null;
  tarif_connu?: boolean | null;
  /** La synthèse a tourné sur ce poste, même si les avis viennent du Cloud. */
  local?: boolean | null;
}

export interface BoardDeliberationChunk extends CoutAvis {
  /** Relevés transmis avant la fermeture du flux, même sans décision. */
  releves?: Partial<Record<AdvisorRole | 'synthesis', CoutAvis>>;
  type: 'task' | 'web_search_start' | 'web_search_done' | 'advisor_start' | 'advisor_chunk' | 'advisor_done' | 'synthesis_start' | 'synthesis_chunk' | 'done' | 'cancelled' | 'error' | 'catalogue_status';
  /** 0.91 (17 quindecies) : le modèle interrogé, au départ d'un conseiller en mode cloud. */
  model?: string | null;
  role?: AdvisorRole;
  name?: string;
  emoji?: string;
  provider?: string;
  content: string;
}

export interface BoardSynthesis {
  consensus_points: string[];
  divergence_points: string[];
  recommendation: string;
  confidence: 'high' | 'medium' | 'low';
  next_steps: string[];
}

interface ResumeDebat {
  debat?: boolean;
  raison?: FinDebat | null;
}

export interface BoardDecisionResponse extends ResumeDebat {
  id: string;
  question: string;
  context?: string;
  recommendation: string;
  confidence: string;
  mode?: string;
  created_at: string;
}

export interface BoardDecisionDetail extends ResumeDebat {
  fil?: EvenementDebat[];
  id: string;
  question: string;
  context?: string;
  opinions: Array<CoutAvis & {
    role: AdvisorRole;
    name: string;
    emoji: string;
    content: string;
    provider?: string;
    model?: string;
    input_tokens?: number;
    output_tokens?: number;
  }>;
  synthesis: BoardSynthesis;
  mode?: string;
  web_sources?: Array<{ title: string; url: string; snippet: string }>;
  synthesis_usage?: CoutAvis & {
    provider?: string;
    model?: string;
    input_tokens?: number;
    output_tokens?: number;
  };
  created_at: string;
}

export async function getFournisseursDuBoard(): Promise<FournisseursDuBoard> {
  return request<FournisseursDuBoard>('/api/board/fournisseurs');
}

export async function listAdvisors(): Promise<AdvisorInfo[]> {
  return request<AdvisorInfo[]>('/api/board/advisors');
}

export async function getAdvisor(role: AdvisorRole): Promise<AdvisorInfo> {
  return request<AdvisorInfo>(`/api/board/advisors/${role}`);
}

export async function* streamDeliberation(
  req: BoardRequest,
  signal?: AbortSignal
): AsyncGenerator<BoardDeliberationChunk> {
  const url = `${API_BASE}/api/board/deliberate`;
  const response = await apiFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
    signal,
    timeoutMs: null, // délibération 5 conseillers : LLM long avant le flux
  });

  if (!response.ok) {
    const errorText = await response.text().catch(() => null);
    throw new ApiError(response.status, response.statusText, errorText || undefined);
  }

  const reader = response.body?.getReader();
  if (!reader) throw new Error('No response body');

  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = line.slice(6).trim();
          if (!data || data === '[DONE]') continue;
          try {
            const chunk = JSON.parse(data) as BoardDeliberationChunk;
            yield chunk;
            if (chunk.type === 'done' || chunk.type === 'cancelled' || chunk.type === 'error') {
              return;
            }
          } catch {
            // Ignore parse errors
          }
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export async function listBoardDecisions(limit = 50): Promise<BoardDecisionResponse[]> {
  return request<BoardDecisionResponse[]>(`/api/board/decisions?limit=${limit}`);
}

export async function getBoardDecision(id: string): Promise<BoardDecisionDetail> {
  return request(`/api/board/decisions/${id}`);
}

export async function deleteBoardDecision(id: string): Promise<void> {
  await request<{ deleted: boolean }>(`/api/board/decisions/${id}`, {
    method: 'DELETE',
  });
}

export type TourDebat = 'table' | 'relance-1' | 'relance-2' | 'synthese';
export type FinDebat = 'termine' | 'plafond' | 'arret' | 'erreur' | 'interrompu';

export interface ParticipantDebat {
  id: string;
  personnage: string;
  fournisseur: string;
  modele: string;
  couleur: string;
  place: number;
  present: boolean;
  tarif_connu: boolean;
}

interface FormatDebat {
  participants: ParticipantDebat[];
  mode: BoardMode;
  appels_max: 25 | 11;
  plafond_usd: number;
  recherche_web: boolean;
}

interface EntreeDebat {
  seq: number;
  t: string;
}

export type OuvertureDebat = EntreeDebat & FormatDebat & {
  type: 'ouverture';
  debat_id: string;
  sujet: string;
};

export interface MontantDebat {
  cout_usd: number | null;
  tarif_connu: boolean;
}

type AuTour = EntreeDebat & { agent: string; tour: TourDebat };
export type CoutDebat = AuTour & MontantDebat & {
  type: 'cout';
  total_usd: number;
  detail: Record<string, MontantDebat>;
  appels: number;
};

export type EvenementDebat =
  | OuvertureDebat
  | CoutDebat
  | (AuTour & { type: 'animation'; agent: 'therese'; texte: string; issu_appel?: boolean })
  | (AuTour & { type: 'reflexion' })
  | (AuTour & { type: 'donne_parole' })
  | (AuTour & { type: 'main'; levee: boolean; raison: string })
  | (AuTour & { type: 'parole'; texte: string; repond_a: string | null; duree_s: number; synthese?: BoardSynthesis; synthese_disponible?: boolean })
  | (EntreeDebat & { type: 'intervention'; agent: 'vous'; texte: string })
  | (AuTour & { type: 'erreur'; message: string; ecarte: boolean })
  | (EntreeDebat & { type: 'fin'; raison: FinDebat });

export interface PreparationDebat extends FormatDebat {
  plafond_proche?: { periode: 'jour' | 'mois' | 'jour_mois'; reste_usd: number };
  empreinte: string;
  categories: string[];
}

/** Le moteur produit le même document pour un fil arrêté et pour un débat complet. */
export async function exporterDebat(id: string): Promise<DataExportResult> {
  const reponse = await apiFetch(`${API_BASE}/api/board/debats/${encodeURIComponent(id)}/markdown`);
  if (!reponse.ok) throw new Error('Impossible d’exporter ce débat. Réessaie depuis son historique.');
  const nom = 'debat-' + id.replace(/[^a-zA-Z0-9_-]/g, '_') + '.md';
  const fichier = await reponse.blob();
  if ('__TAURI__' in window || '__TAURI_INTERNALS__' in window) {
    const [{ save }, { writeFile }] = await Promise.all([
      import('@tauri-apps/plugin-dialog'), import('@tauri-apps/plugin-fs'),
    ]);
    const chemin = await save({ defaultPath: nom, filters: [{ name: 'Markdown', extensions: ['md'] }] });
    if (!chemin) return 'cancelled';
    await writeFile(chemin, new Uint8Array(await fichier.arrayBuffer()));
    return 'desktop_saved';
  }
  const lien = document.createElement('a');
  lien.href = URL.createObjectURL(fichier);
  lien.download = nom;
  document.body.appendChild(lien);
  try {
    lien.click();
  } finally {
    lien.remove();
    URL.revokeObjectURL(lien.href);
  }
  return 'browser_download_started';
}

const cheminDebat = (id: string) => `/api/board/debats/${encodeURIComponent(id)}`;

export function preparerDebat(demande: BoardRequest) {
  return request<PreparationDebat>('/api/board/debats/preparer', {
    method: 'POST', body: JSON.stringify(demande),
  });
}

export function lancerDebat(demande: BoardRequest, { empreinte, categories }: PreparationDebat) {
  return request<{ debat_id: string }>('/api/board/debats', {
    method: 'POST', body: JSON.stringify({ demande, empreinte, categories }),
  });
}

export function intervenirDebat(id: string, texte: string) {
  return request<EvenementDebat>(`${cheminDebat(id)}/interventions`, {
    method: 'POST', body: JSON.stringify({ texte }),
  });
}

export function arreterDebat(id: string) {
  return request<{ debat_id: string }>(`${cheminDebat(id)}/arret`, { method: 'POST' });
}

/** Une ligne de données par événement. Une trame incomplète sera relue à la reprise. */
export async function* fluxDebat(id: string, apres: number, signal: AbortSignal): AsyncGenerator<EvenementDebat> {
  const reponse = await apiFetch(`${API_BASE}${cheminDebat(id)}/flux?apres=${apres}`, { signal, timeoutMs: null });
  if (!reponse.ok) {
    const erreur = await reponse.json().catch(() => null);
    const motif = [erreur?.detail, erreur?.message].find(texte => typeof texte === 'string' && texte.trim());
    throw new ApiError(reponse.status, reponse.statusText, motif ?? 'Impossible de relire ce débat.');
  }
  if (!reponse.body) throw new Error('Le fil du débat est indisponible.');
  const lecteur = reponse.body.getReader();
  const decodeur = new TextDecoder('utf-8', { fatal: true });
  let reste = '';
  try {
    while (!signal.aborted) {
      const { done, value } = await lecteur.read();
      if (done) return;
      const lignes = (reste + decodeur.decode(value, { stream: true })).split('\n');
      reste = lignes.pop() ?? '';
      for (const ligne of lignes) {
        if (ligne.startsWith('data:')) yield JSON.parse(ligne.slice(5)) as EvenementDebat;
      }
    }
  } finally {
    await lecteur.cancel().catch(() => {});
    lecteur.releaseLock();
  }
}
