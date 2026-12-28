import { notifyMemoryChange } from './memoryCards';
/**
 * THÉRÈSE v2 - Chat API Module
 *
 * Chat, streaming, and conversation management.
 * Sprint 2 - PERF-2.2: Extracted from monolithic api.ts
 */

import { API_BASE, apiFetch, request, ApiError } from './core';
import type { CarteLocale, CompteEtapes, MessageSkillFile } from '../../stores/chatStore';
import type { PendingConfirmation } from '../../stores/toolConfirmationStore';

// Types
export interface ChatMessage {
  role: 'user' | 'assistant' | 'system';
  content: string;
}

export interface ChatRequest {
  message: string;
  conversation_id?: string;
  locale_seulement?: boolean;
  include_memory?: boolean;
  resume_message_id?: string;
  dossier_apercu_id?: string;
  dossier_confirme?: boolean;
  rfc_source_ids?: string[];
  memory_card_grants?: string[];
  memory_card_purpose?: "llm" | "documents";
  stream?: boolean;
  skill_id?: string;
  file_paths?: string[];
  disable_tools?: boolean;  // BUG-097 : RFC mini-chat - pas d'outils pour éviter les boucles
  email_account_id?: string;
  email_message_id?: string;
  calendar_id?: string;
  repertoire_ouvert?: string;  // Point 17 quinquies (0.91) : dossier du volet Fichiers
}

export interface ChatResponse {
  id: string;
  conversation_id: string;
  role: 'assistant';
  content: string;
  tokens_in?: number;
  tokens_out?: number;
  model?: string;
  references_dossier?: string[] | null;
  confirmations?: Array<{
    confirmation_id: string;
    tool_name: string;
    arguments: Record<string, unknown>;
  }>;
  created_at: string;
}

export interface ExtractedContact {
  name: string;
  company: string | null;
  role: string | null;
  email: string | null;
  phone: string | null;
  confidence: number;
}

export interface ExtractedProject {
  name: string;
  description: string | null;
  budget: number | null;
  status: string | null;
  confidence: number;
}

export interface DetectedEntities {
  contacts: ExtractedContact[];
  projects: ExtractedProject[];
}

export interface StreamChunk {
  type: 'memory_consent_required' | 'memory_receipt' | 'notice' | 'text' | 'done' | 'error' | 'status' | 'tool_result' | 'entities_detected' | 'conversation_id' | 'sources' | 'decomposition' | 'searching' | 'search_done' | 'synthesizing' | 'skill_file' | 'skill_file_error' | 'confirmation_required' | 'client_action' | 'generation' | 'cancelled' | 'warning';
  content: string;
  /** Avis de lenteur à retirer dès la réponse ou l'arrêt. */
  temporaire?: boolean;
  conversation_id?: string;
  message_id?: string;
  retry_after_seconds?: number | null;
  /** 0.46 : id du ProcessingTask de la génération (émis en premier). */
  generation_id?: string;
  entities?: DetectedEntities;
  receipt?: { id: string; version: number; operation: string };
  purpose?: "llm" | "documents";
  /** 0.91 (Nadia) : une carte est née de la demande ; seule la fiche attend l’accord. */
  demande_partie?: boolean;
  /** 0.91 (Bruno, vague 4) : la demande est déjà partie une fois au service avant l’arrêt du tour. */
  demande_envoyee?: boolean;
  piece_recue?: boolean;
  memory_used?: string[];
  references_dossier?: string[];
  /** RFC : réponses référencées puis supprimées, ignorées par le moteur. */
  rfc_sources_absentes?: string[];
  tool_name?: string;
  /** 0.93 : point, rappel ou suivi à régler sous la réponse (type `done`). */
  carte_locale?: CarteLocale | null;
  skill_file?: MessageSkillFile & { download_url: string };
  confirmation?: {
    confirmation_id: string;
    tool_name: string;
    arguments: Record<string, unknown>;
  };
  client_action?: {
    action: string;
    action_id: string;
    target?: string;
  };
  usage?: {
    input_tokens: number;
    output_tokens: number;
    cost_eur?: number;
    model: string;
    provider?: string; // P0-IA-3 : badge local/cloud
  };
  provider?: string; // P0-IA-3 : provider LLM (event done)
  uncertainty?: {
    is_uncertain: boolean;
    confidence_level: 'high' | 'medium' | 'low';
    confidence_score: number;
    uncertainty_phrases: string[];
  };
  /** 0.92 : étapes exécutées pendant la réponse (événement status). */
  compte?: CompteEtapes;
  /** P-159 : présent sur l'événement done quand un modèle a été appelé. */
  contexte?: {
    messages_relus: number;
    messages_transmis: number;
    caracteres_retires?: number;
  };
}

export interface ConversationResponse {
  id: string;
  title: string | null;
  summary: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
  /** Projet auquel la conversation est rattachée (si `memory_scope` vaut
   *  `project`). */
  project_id: string | null;
  /** Politique documentaire : `global` (défaut, documents généraux
   *  uniquement), `project`, ou `all` (aucune cloison, choix explicite). */
  memory_scope: string;
  /** 0.90 : date d’épinglage, `null` quand la conversation n’est pas épinglée. */
  pinned_at?: string | null;
}

export interface MessageResponse {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  tokens_in: number | null;
  tokens_out: number | null;
  model: string | null;
  provider?: string | null; // P0-IA-3 : badge local/cloud par message
  extra_data?: string | null; // BUG-130 : JSON {skill_file: {...}} pour restaurer le fichier généré
  created_at: string;
}

export interface FichierDossierProjet {
  chemin: string;
  format: string;
  octets: number | null;
  motif?: string | null;
}

export interface ApercuDossierProjet {
  id: string;
  lus: FichierDossierProjet[];
  ignores: FichierDossierProjet[];
  octets_lus: number;
  fournisseur: string;
  modele: string;
  adresse: string | null;
  destination: string | null;
  inventaire_partiel: boolean;
}

export function previsualiserDossierProjet(conversationId: string): Promise<ApercuDossierProjet> {
  return request(`/api/chat/conversations/${encodeURIComponent(conversationId)}/dossier/apercu`, {
    method: 'POST',
    timeoutMs: 120_000,
  });
}

// Chat - Non-streaming
export async function sendMessage(req: ChatRequest): Promise<ChatResponse> {
  return request<ChatResponse>('/api/chat/send', {
    method: 'POST',
    body: JSON.stringify({ ...req, stream: false }),
    timeoutMs: null, // LLM non-stream : la réponse n'arrive qu'à la fin
  });
}

// Chat - Streaming (SSE)
export async function* streamMessage(
  req: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<StreamChunk> {
  const url = `${API_BASE}/api/chat/send`;
  const response = await apiFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...req, stream: true }),
    signal,
    timeoutMs: null, // SSE : le premier octet peut attendre un modèle local froid
  });

  if (!response.ok) {
    if (req.dossier_apercu_id && response.status === 409) {
      const erreur = await response.json().catch(() => null);
      throw new ApiError(409, response.statusText, erreur?.detail);
    }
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
            const chunk = JSON.parse(data) as StreamChunk;
            yield chunk;
            if (chunk.type === 'done' || chunk.type === 'error') {
              return;
            }
          } catch {
            // Ignore parse errors for malformed chunks
          }
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

// Deep Research - Streaming (SSE)
export interface DeepResearchRequest {
  question: string;
  conversation_id?: string;
  max_queries?: number;
}

export async function* streamDeepResearch(
  req: DeepResearchRequest,
  signal?: AbortSignal,
): AsyncGenerator<StreamChunk> {
  const url = `${API_BASE}/api/chat/deep-research`;
  const response = await apiFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
    signal,
    timeoutMs: null, // deep-research SSE : longue phase de recherche avant le flux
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
            const chunk = JSON.parse(data) as StreamChunk;
            yield chunk;
            if (chunk.type === 'done' || chunk.type === 'error') {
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

// Conversations
export async function listConversations(
  limit = 50,
  offset = 0
): Promise<ConversationResponse[]> {
  return request<ConversationResponse[]>(
    `/api/chat/conversations?limit=${limit}&offset=${offset}`
  );
}

export async function chercherDansLesMessages(
  phrase: string,
  projectId: string | undefined,
  signal: AbortSignal,
): Promise<string[]> {
  return request<string[]>('/api/chat/conversations/search-messages', {
    method: 'POST',
    body: JSON.stringify({ phrase, project_id: projectId }),
    signal,
  });
}

export async function getConversation(id: string): Promise<ConversationResponse> {
  return request<ConversationResponse>(`/api/chat/conversations/${id}`);
}

export async function createConversation(title?: string, id?: string): Promise<ConversationResponse> {
  return request<ConversationResponse>('/api/chat/conversations', {
    method: 'POST',
    body: JSON.stringify({ title: title || 'Nouvelle conversation', id }),
  });
}

export async function renameConversation(id: string, title: string): Promise<ConversationResponse> {
  return request<ConversationResponse>(`/api/chat/conversations/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ title }),
  });
}

/** 0.90 : épingle ou désépingle une conversation (elle reste en tête des fils). */
export async function epinglerConversation(id: string, epinglee: boolean): Promise<ConversationResponse> {
  return request<ConversationResponse>(`/api/chat/conversations/${id}/epingle`, {
    method: 'PATCH',
    body: JSON.stringify({ epinglee }),
  });
}

/**
 * Rattache une conversation à un projet, ou l'en détache (`null`).
 *
 * Ce rattachement commande le CLOISONNEMENT du contexte documentaire : une
 * conversation rattachée ne consulte plus que les documents de son projet et
 * les documents globaux. Sans lui, un document du projet A pouvait être injecté
 * dans une conversation parlant du projet B, sans rien à l'écran pour le dire.
 */
export async function setConversationProject(
  id: string,
  projectId: string | null,
  memoryScope: string = 'global'
): Promise<ConversationResponse> {
  return request<ConversationResponse>(`/api/chat/conversations/${id}/project`, {
    method: 'PATCH',
    body: JSON.stringify({ project_id: projectId, memory_scope: memoryScope }),
  });
}

export async function getConversationMessages(
  conversationId: string,
  limit = 100,
  aroundMessageId?: string,
): Promise<MessageResponse[]> {
  return request<MessageResponse[]>(
    `/api/chat/conversations/${conversationId}/messages?limit=${limit}${aroundMessageId ? `&around_message_id=${encodeURIComponent(aroundMessageId)}` : ''}`
  );
}

/** 0.91 (Karim, vague 4) : retire du fil le dernier message de la personne,
 *  resté sans réponse (« Annuler » sur l’accord des fiches). Le moteur refuse
 *  (409) tout message qui a déjà une suite. */
export async function retirerMessageSansReponse(
  conversationId: string, messageId: string, retirerConversationVide = false,
): Promise<void> {
  // 0.91 (lot écran5) : le moteur retire aussi la conversation s'il n'y trouve plus aucun message.
  const suite = retirerConversationVide ? '?retirer_conversation_vide=true' : '';
  await request<{ deleted: boolean }>(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/sans-reponse${suite}`,
    { method: 'DELETE' },
  );
}

export async function deleteConversation(id: string): Promise<void> {
  await request<{ deleted: boolean }>(`/api/chat/conversations/${id}`, {
    method: 'DELETE',
  });
}

export interface ConversationExportResponse {
  success: boolean;
  format: 'md' | 'docx';
  file_name: string;
  download_url: string;
}

/**
 * Exporte une conversation en Markdown ou Word. Dans l'application de
 * bureau, la boîte d'enregistrement s'ouvre dans Documents.
 *
 * `download_url` renvoyé par le backend est un chemin RELATIF - `apiFetch`
 * ne le préfixe jamais (revue finale du 07/07/2026, jumeau du finding
 * bloquant 2 de `documents.ts::downloadExportedDocument`, même bug, même
 * fix). Sans `API_BASE`, cassé dès que le front n'est pas sur l'origine
 * backend (toujours le cas : localhost:1420 en dev, tauri://localhost
 * packagé).
 */
export async function exportConversation(
  id: string,
  format: 'md' | 'docx'
): Promise<void> {
  const exported = await request<ConversationExportResponse>(
    `/api/chat/conversations/${id}/export?format=${format}`
  );
  const response = await apiFetch(`${API_BASE}${exported.download_url}`);
  if (!response.ok) {
    throw new ApiError(response.status, response.statusText, 'Téléchargement impossible');
  }
  if (typeof window !== 'undefined' && ('__TAURI__' in window || '__TAURI_INTERNALS__' in window)) {
    const [chemins, { save }, { writeFile }] = await Promise.all([
      import('@tauri-apps/api/path'),
      import('@tauri-apps/plugin-dialog'),
      import('@tauri-apps/plugin-fs'),
    ]);
    // 0.90.2 (paquet Linux, Karim) : sur un compte sans dossier Documents
    // déclaré, documentDir() échoue et l'export affichait « a échoué » alors
    // que le fichier était prêt. Repli : dossier personnel, puis nom seul ;
    // la fenêtre d'enregistrement s'ouvre toujours.
    let defaultPath = exported.file_name;
    try {
      defaultPath = await chemins.join(await chemins.documentDir(), exported.file_name);
    } catch {
      try {
        defaultPath = await chemins.join(await chemins.homeDir(), exported.file_name);
      } catch {
        /* nom seul : la fenêtre du système choisit son dossier */
      }
    }
    const destination = await save({
      defaultPath,
      filters: [{ name: format === 'md' ? 'Markdown' : 'Document Word', extensions: [format] }],
    });
    if (destination) await writeFile(destination, new Uint8Array(await response.arrayBuffer()));
    return;
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = exported.file_name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export interface ConfirmToolResponse {
  status: 'executed' | 'cancelled' | 'refused';
  tool_name: string;
  result?: string;
  skill_files?: MessageSkillFile[];
  dossier_cree?: string;
  /** Lot odoo4 : trace bornée d'un échec d'outil Odoo, affichée repliée et inerte. */
  detail_technique?: string;
  message_id?: string;
  confirmation?: Omit<PendingConfirmation, 'conversationId'>;
  /** 0.91 : actions préparées par la reprise après une recherche confirmée. */
  confirmations?: Array<Omit<PendingConfirmation, 'conversationId'>>;
  /** 0.92 : la tâche menée sous accord (étapes faites, arrêtée ou non). */
  tache?: CompteEtapes & { arretee: boolean };
  /** 0.92 (D-01) : cartes sœurs du même tour prises en charge par l'accord de tâche. */
  cartes_couvertes?: string[];
}

export function ouvrirDossierCree(messageId: string): Promise<{ ouvert: boolean }> {
  return request('/api/chat/dossiers/' + encodeURIComponent(messageId) + '/ouvrir', { method: 'POST' });
}

/** Le moteur sert seulement le PDF de cette carte encore en attente dans ce fil. */
export async function lirePdfDuMail(fil: string, carte: string): Promise<Blob> {
  const chemin = `/api/chat/conversations/${encodeURIComponent(fil)}/confirmations/${encodeURIComponent(carte)}/pdf`;
  const lecteur = navigator.pdfViewerEnabled === true;
  const reponse = await apiFetch(API_BASE + chemin + (lecteur ? '' : '?texte=true'), { cache: 'no-store' });
  const type = reponse.headers.get('content-type')?.split(';')[0];
  if (!reponse.ok || type !== (lecteur ? 'application/pdf' : 'text/plain')) {
    throw new Error('Cet aperçu n’est plus disponible.');
  }
  return reponse.blob();
}

// US-002 : valide (ou annule) une action sensible mise en attente (ex. send_email).
export async function confirmTool(
  confirmationId: string,
  approved: boolean,
  decision: { conversation_id: string; dossier_choisi?: string; accord_tache?: boolean; champs_valides?: string[]; portee_rendez_vous?: 'jour' | 'serie'; choix_versement?: string; accord_adresses_visibles?: boolean },
): Promise<ConfirmToolResponse> {
  const resultat = await request<ConfirmToolResponse>('/api/chat/confirm-tool', {
    method: 'POST',
    body: JSON.stringify({ confirmation_id: confirmationId, approved, ...decision }),
    // B-1459 : l'action confirmée peut durer (document, indexation, envoi) ;
    // le délai de 30 s annonçait un échec pendant qu'elle aboutissait.
    timeoutMs: null,
  });
  notifyMemoryChange();
  return resultat;
}

/** 0.92 : le compte de la tâche menée sous accord, pendant qu'elle tourne. */
export async function etatDeLaTache(conversationId: string): Promise<CompteEtapes & { en_cours: boolean }> {
  return request(`/api/chat/conversations/${encodeURIComponent(conversationId)}/tache`);
}

/** 0.92 : le bouton d'arrêt de la tâche ; l'étape en cours finit, aucune autre ne part. */
export async function arreterLaTache(conversationId: string): Promise<{ arretee: boolean }> {
  return request(`/api/chat/conversations/${encodeURIComponent(conversationId)}/tache/arreter`, {
    method: 'POST',
  });
}

/**
 * Demande au serveur d'arrêter la génération en cours (J1b, 31/07/2026).
 *
 * La route existait depuis longtemps mais aucun code d'interface ne l'appelait :
 * le bouton Arrêter se contentait d'un `abort()` local. La réponse s'arrêtait à
 * l'écran pendant que le serveur continuait de produire et de consommer des
 * tokens.
 */
export async function cancelGeneration(conversationId: string): Promise<void> {
  await request<unknown>(`/api/chat/cancel/${encodeURIComponent(conversationId)}`, {
    method: 'POST',
  });
}
