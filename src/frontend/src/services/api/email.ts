/**
 * THÉRÈSE v2 - Email API Module
 *
 * Gestion email Gmail OAuth, messages, labels et fonctionnalités intelligentes.
 */

import { avantDemandeInteractive } from '../../lib/demandeInteractive';
import { API_BASE, ApiError, apiFetch, request } from './core';

export interface EmailAccount {
  id: string;
  email: string;
  provider: string;
  scopes: string[];
  created_at: string;
  last_sync: string | null;
  updated_at?: string | null;
}

export interface EmailMessage {
  ai_generation_id?: string | null;
  account_id?: string;
  id: string;
  thread_id: string;
  subject: string | null;
  from_email: string;
  reply_to_emails?: string[] | null;
  from_name: string | null;
  to_emails: string[];
  cc_emails?: string[];
  bcc_emails?: string[];
  date: string;
  labels: string[];
  is_read: boolean;
  is_starred: boolean;
  is_draft: boolean;
  has_attachments: boolean;
  snippet: string | null;
  body_plain: string | null;
  body_html: string | null;
  priority?: 'high' | 'medium' | 'low' | null;
  priority_score?: number | null;
  priority_reason?: string | null;
  category?: 'transactional' | 'administrative' | 'business' | 'promotional' | 'newsletter' | null;
}

/** Forme enrichie réellement renvoyée par GET /api/email/messages. */
export interface EmailMessageListItem {
  id: string;
  threadId?: string;
  snippet?: string | null;
  subject?: string | null;
  from?: string;
  date?: string;
  labelIds?: string[];
  is_read?: boolean;
  is_starred?: boolean;
  error?: string;
}

export interface EmailMessageListResponse {
  messages: EmailMessageListItem[];
  nextPageToken?: string;
  resultSizeEstimate?: number;
  /** BUG-122 : dossier IMAP spécial introuvable - liste vide assumée. */
  warning?: string;
}

export interface EmailLabel {
  id: string;
  name: string;
  type: 'system' | 'user';
  systemLabels?: string[];
  messagesTotal: number;
  messagesUnread: number;
}

export interface OAuthFlowData {
  auth_url: string;
  state: string;
  redirect_uri: string;
}

export interface EmailAttachment {
  filename: string;
  content_type: string;
  content_base64: string;
}

export interface PieceRecue {
  id: string;
  filename: string;
  content_type: string;
  size: number;
}

export interface SendEmailRequest {
  /** Message reçu auquel on répond : la réponse reste dans son fil. */
  en_reponse_a?: string;
  brouillon_relance_id?: string;
  ai_generation_id?: string;
  ai_generation_source_account_id?: string;
  to: string[];
  subject: string;
  body: string;
  cc?: string[];
  bcc?: string[];
  html?: boolean;
  attachments?: EmailAttachment[];
}

export function getDraftAttachments(accountId: string, messageId: string): Promise<EmailAttachment[]> {
  return request(`/api/email/draft-attachments?message_id=${encodeURIComponent(messageId)}&account_id=${encodeURIComponent(accountId)}`);
}

export interface GoogleCredentials {
  client_id: string;
  client_secret: string;
  source: 'mcp' | 'manual';
}

export interface SetupStatus {
  has_gmail: boolean;
  has_smtp: boolean;
  gmail_email: string | null;
  smtp_email: string | null;
  google_credentials: GoogleCredentials | null;
}

export interface ValidationResult {
  valid: boolean;
  field: string;
  message: string;
}

export interface ValidateCredentialsResponse {
  client_id: ValidationResult;
  client_secret: ValidationResult;
  all_valid: boolean;
}

export interface GenerateGuideResponse {
  message: string;
}

// Setup
export async function getEmailSetupStatus(): Promise<SetupStatus> {
  const response = await apiFetch(`${API_BASE}/api/email/setup/status`);
  if (!response.ok) throw new Error('Impossible de lire l’état de la configuration email');
  return response.json();
}

export async function validateEmailCredentials(
  clientId: string,
  clientSecret: string
): Promise<ValidateCredentialsResponse> {
  const response = await apiFetch(`${API_BASE}/api/email/setup/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
  });
  if (!response.ok) throw new Error('Impossible de vérifier les identifiants');
  return response.json();
}

export async function generateEmailSetupGuide(
  provider: string,
  hasProject: boolean
): Promise<GenerateGuideResponse> {
  const response = await apiFetch(`${API_BASE}/api/email/setup/guide`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, has_project: hasProject }),
  });
  if (!response.ok) throw new Error('Impossible de générer le guide');
  return response.json();
}

// SMTP/IMAP Setup
export interface SmtpSetupRequest {
  email: string;
  password: string;
  imap_host: string;
  imap_port: number;
  smtp_host: string;
  smtp_port: number;
  smtp_use_tls: boolean;
}

export interface EmailProviderConfig {
  name: string;
  imap_host: string;
  imap_port: number;
  smtp_host: string;
  smtp_port: number;
  smtp_use_tls: boolean;
}

export async function setupSmtpAccount(request: SmtpSetupRequest): Promise<EmailAccount> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/imap-setup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || data.message || 'Échec de la configuration SMTP');
  }
  return response.json();
}

export async function testSmtpConnection(request: SmtpSetupRequest): Promise<{ success: boolean; message: string }> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/test-connection`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || 'Échec du test de connexion');
  }
  return response.json();
}

export async function getEmailProviders(): Promise<EmailProviderConfig[]> {
  const response = await apiFetch(`${API_BASE}/api/email/providers`);
  if (!response.ok) throw new Error('Impossible de lire la liste des fournisseurs');
  return response.json();
}

// OAuth
export async function initiateEmailOAuth(clientId: string, clientSecret: string): Promise<OAuthFlowData> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/initiate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
  });
  if (!response.ok) throw new Error('Impossible de démarrer l’autorisation Google');
  return response.json();
}

export async function reauthorizeEmail(accountId: string): Promise<OAuthFlowData> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/reauthorize/${accountId}`, {
    method: 'POST',
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({ detail: 'Échec de la réautorisation' }));
    throw new Error(data.detail || 'Échec de la réautorisation');
  }
  return response.json();
}

export async function handleEmailOAuthCallback(state: string, code: string): Promise<EmailAccount> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/callback`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ state, code }),
  });
  if (!response.ok) throw new Error('Impossible de terminer l’autorisation Google');
  return response.json();
}

export async function getEmailAuthStatus(signal?: AbortSignal): Promise<{ connected: boolean; accounts: EmailAccount[] }> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/status`, { signal });
  if (!response.ok) throw new Error('Impossible de lire l’état de connexion des comptes');
  return response.json();
}

export async function disconnectEmailAccount(accountId: string): Promise<void> {
  const response = await apiFetch(`${API_BASE}/api/email/auth/disconnect/${accountId}`, {
    method: 'DELETE',
  });
  if (!response.ok) throw new Error('Impossible de déconnecter le compte');
}

// Signature HTML par compte (le backend sanitise via nh3 au PUT)
export async function getEmailSignature(
  accountId: string
): Promise<{ account_id: string; signature_html: string | null }> {
  const response = await apiFetch(`${API_BASE}/api/email/accounts/${accountId}/signature`);
  if (!response.ok) throw new Error('Impossible de lire la signature');
  return response.json();
}

export async function updateEmailSignature(
  accountId: string,
  signatureHtml: string
): Promise<{ account_id: string; signature_html: string }> {
  const response = await apiFetch(`${API_BASE}/api/email/accounts/${accountId}/signature`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ signature_html: signatureHtml }),
  });
  if (!response.ok) throw new Error('Impossible d’enregistrer la signature');
  return response.json();
}

// Messages
export async function listEmailMessages(
  accountId: string,
  params?: {
    maxResults?: number;
    pageToken?: string;
    query?: string;
    labelIds?: string[];
  }
): Promise<EmailMessageListResponse> {
  const searchParams = new URLSearchParams({ account_id: accountId });
  if (params?.maxResults) searchParams.set('max_results', params.maxResults.toString());
  if (params?.pageToken) searchParams.set('page_token', params.pageToken);
  if (params?.query) searchParams.set('query', params.query);
  if (params?.labelIds) searchParams.set('label_ids', params.labelIds.join(','));

  const response = await apiFetch(`${API_BASE}/api/email/messages?${searchParams}`);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, response.statusText, data.detail || data.message || `Erreur ${response.status}`);
  }
  return response.json();
}

export async function getEmailMessage(accountId: string, messageId: string): Promise<EmailMessage> {
  const response = await apiFetch(`${API_BASE}/api/email/messages/${encodeURIComponent(messageId)}?account_id=${accountId}`);
  if (!response.ok) throw new Error('Impossible de lire le message');
  return response.json();
}

export function listerPiecesRecues(accountId: string, messageId: string, signal: AbortSignal): Promise<PieceRecue[]> {
  const paramètres = new URLSearchParams({ account_id: accountId, message_id: messageId });
  return request<PieceRecue[]>(`/api/email/attachments?${paramètres}`, { signal });
}

export async function lirePieceRecue(
  accountId: string, messageId: string, piece: PieceRecue, signal: AbortSignal,
): Promise<Blob> {
  const paramètres = new URLSearchParams({ account_id: accountId, message_id: messageId, attachment_id: piece.id });
  const réponse = await apiFetch(`${API_BASE}/api/email/attachments/content?${paramètres}`, { signal });
  if (!réponse.ok) {
    throw new ApiError(réponse.status, réponse.statusText, 'Impossible de télécharger cette pièce jointe.');
  }
  return réponse.blob();
}

export async function enregistrerPieceRecue(
  accountId: string, messageId: string, piece: PieceRecue, signal: AbortSignal,
): Promise<boolean> {
  const fichier = await lirePieceRecue(accountId, messageId, piece, signal);
  const resultat = await enregistrerFichierEmail(fichier, piece.filename, signal, 'documents');
  return resultat !== 'annule';
}

type ResultatFichierEmail = 'enregistre' | 'telechargement' | 'annule';

async function enregistrerFichierEmail(
  fichier: Blob, nom: string, signal: AbortSignal, dossier?: 'documents',
): Promise<ResultatFichierEmail> {
  if (signal.aborted) return 'annule';
  if ('__TAURI__' in window || '__TAURI_INTERNALS__' in window) {
    const [{ save }, { writeFile }] = await Promise.all([
      import('@tauri-apps/plugin-dialog'),
      import('@tauri-apps/plugin-fs'),
    ]);
    if (signal.aborted) return 'annule';
    let defaultPath = nom;
    if (dossier === 'documents') {
      try {
        const { documentDir, join } = await import('@tauri-apps/api/path');
        defaultPath = await join(await documentDir(), nom);
      } catch {
        // Si le poste ne fournit pas de dossier Documents, proposer le nom seul.
      }
    }
    if (signal.aborted) return 'annule';
    const destination = await save({ defaultPath });
    if (!destination || signal.aborted) return 'annule';
    const octets = new Uint8Array(await fichier.arrayBuffer());
    if (signal.aborted) return 'annule';
    await writeFile(destination, octets);
    return 'enregistre';
  }

  const url = URL.createObjectURL(fichier);
  const lien = document.createElement('a');
  lien.href = url;
  lien.download = nom;
  document.body.appendChild(lien);
  lien.click();
  lien.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  return 'telechargement';
}

export async function exporterMessage(
  accountId: string, messageId: string, signal: AbortSignal,
): Promise<ResultatFichierEmail> {
  const parametres = new URLSearchParams({ account_id: accountId, message_id: messageId });
  const reponse = await apiFetch(`${API_BASE}/api/email/archive?${parametres}`, { signal, timeoutMs: null });
  if (!reponse.ok || reponse.headers.get('Content-Type') !== 'application/zip') {
    throw new ApiError(reponse.status, reponse.statusText, 'Impossible d’exporter une copie complète du message.');
  }
  const disposition = reponse.headers.get('Content-Disposition');
  const nom = disposition?.match(/filename="(Courriel-\d{4}-\d{2}-\d{2}_\d{6}Z\.zip)"/)?.[1];
  const date = new Date().toISOString().slice(0, 10);
  return enregistrerFichierEmail(await reponse.blob(), nom ?? `Courriel-${date}.zip`, signal);
}

export async function sendEmail(
  accountId: string,
  req: SendEmailRequest,
  signal?: AbortSignal,
): Promise<any> {
  const response = await apiFetch(`${API_BASE}/api/email/messages?account_id=${accountId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...req, tentative_id: crypto.randomUUID() }),
    signal,
  });
  if (response.status === 413) {
    const refus = await response.json().catch(() => null);
    throw new Error(refus?.message || 'Ce message dépasse la limite de taille de cette boîte.');
  }
  if (!response.ok) throw new ApiError(response.status, response.statusText, 'L’envoi du message a échoué');
  if (!signal) return response.json();
  // Les en-têtes sont arrivés : le délai de apiFetch est déjà désarmé.
  // L'abandon du composeur doit encore interrompre la lecture du corps.
  return await new Promise((resolve, reject) => {
    const surAbandon = () => {
      reject(signal.reason instanceof Error ? signal.reason : new DOMException('Abandon', 'AbortError'));
    };
    if (signal.aborted) {
      surAbandon();
      return;
    }
    signal.addEventListener('abort', surAbandon, { once: true });
    void response.json().then(
      (valeur) => {
        signal.removeEventListener('abort', surAbandon);
        resolve(valeur);
      },
      (erreur: unknown) => {
        signal.removeEventListener('abort', surAbandon);
        reject(erreur);
      },
    );
  });
}

/**
 * Enregistre un brouillon chez le fournisseur.
 *
 * B-060 : sans `draftId`, la route CREE. Avec lui, elle REMPLACE le brouillon
 * designe (le fournisseur rend alors l'identifiant du brouillon vivant, qui
 * n'est pas forcement l'ancien : chez IMAP, remplacer, c'est re-deposer).
 * Tant que ce parametre n'existait pas, corriger un brouillon deja enregistre
 * en empilait un second.
 */
export async function createDraft(
  accountId: string,
  req: SendEmailRequest,
  draftId?: string | null,
  sourceMessageId?: string | null,
): Promise<{ id: string; labelIds?: string[] }> {
  const remplace = sourceMessageId ? `&source_message_id=${encodeURIComponent(sourceMessageId)}` : draftId ? `&draft_id=${encodeURIComponent(draftId)}` : '';
  const response = await apiFetch(
    `${API_BASE}/api/email/messages/draft?account_id=${accountId}${remplace}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    },
  );
  if (response.status === 413) {
    const refus = await response.json().catch(() => null);
    throw new Error(refus?.message || 'Les pièces jointes dépassent la limite de taille de cette boîte.');
  }
  if (!response.ok) throw new Error('Impossible d’enregistrer le brouillon');
  return response.json();
}

export async function modifyEmailMessage(
  accountId: string,
  messageId: string,
  params: {
    addLabelIds?: string[];
    removeLabelIds?: string[];
  }
): Promise<any> {
  const response = await apiFetch(`${API_BASE}/api/email/messages/${messageId}?account_id=${accountId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    // B-310 : le schema FastAPI attend du snake_case. Envoyer directement les
    // noms TypeScript produisait un corps ignore, puis un messages.modify vide
    // que Gmail refusait en 400.
    body: JSON.stringify({
      add_label_ids: params.addLabelIds,
      remove_label_ids: params.removeLabelIds,
    }),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || data.message || `Erreur ${response.status}`);
  }
  return response.json();
}

export async function deleteEmailMessage(
  accountId: string,
  messageId: string,
  permanent: boolean = false
): Promise<void> {
  const response = await apiFetch(
    `${API_BASE}/api/email/messages/${messageId}?account_id=${accountId}&permanent=${permanent}`,
    { method: 'DELETE' }
  );
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, response.statusText, data.detail || data.message || `Erreur ${response.status}`);
  }
}

/**
 * 0.90, lot 4 : Archiver. Le message quitte la boîte de réception sans aller
 * à la corbeille (Gmail : libellé retiré ; Microsoft : dossier Archive ; IMAP :
 * dossier d'archives du serveur, sinon refus 409 qui le dit).
 */
export async function archiverEmailMessage(accountId: string, messageId: string): Promise<void> {
  const response = await apiFetch(
    `${API_BASE}/api/email/messages/${encodeURIComponent(messageId)}/archive?account_id=${encodeURIComponent(accountId)}`,
    { method: 'POST' }
  );
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, response.statusText, data.detail || data.message || `Erreur ${response.status}`);
  }
}

// Labels
export async function listEmailLabels(accountId: string): Promise<EmailLabel[]> {
  const response = await apiFetch(`${API_BASE}/api/email/labels?account_id=${accountId}`);
  if (!response.ok) {
    throw new ApiError(response.status, response.statusText, 'Impossible de lire les dossiers');
  }
  return response.json();
}

export async function createEmailLabel(accountId: string, name: string): Promise<EmailLabel> {
  const response = await apiFetch(`${API_BASE}/api/email/labels?account_id=${accountId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!response.ok) throw new Error('Impossible de créer le dossier');
  return response.json();
}

export async function updateEmailLabel(accountId: string, labelId: string, name: string): Promise<EmailLabel> {
  const response = await apiFetch(`${API_BASE}/api/email/labels/${labelId}?account_id=${accountId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!response.ok) throw new Error('Impossible de renommer le dossier');
  return response.json();
}

export async function deleteEmailLabel(accountId: string, labelId: string): Promise<void> {
  const response = await apiFetch(`${API_BASE}/api/email/labels/${labelId}?account_id=${accountId}`, {
    method: 'DELETE',
  });
  if (!response.ok) throw new Error('Impossible de supprimer le dossier');
}

// Smart Email Features
export async function classifyEmail(
  messageId: string,
  accountId: string,
  forceReclassify: boolean = false
): Promise<{
  message_id: string;
  priority: 'high' | 'medium' | 'low';
  category?: 'transactional' | 'administrative' | 'business' | 'promotional' | 'newsletter';
  score: number;
  reason: string;
  signals?: Record<string, any>;
  cached: boolean;
}> {
  const response = await apiFetch(
    `${API_BASE}/api/email/messages/${messageId}/classify?account_id=${accountId}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ force_reclassify: forceReclassify }),
      timeoutMs: null, // classification LLM
    }
  );
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function generateEmailResponse(
  messageId: string,
  accountId: string,
  tone: 'formal' | 'friendly' | 'neutral' = 'formal',
  length: 'short' | 'medium' | 'detailed' = 'medium',
  intent?: string,
): Promise<{
  message_id: string;
  draft: string;
  ai_generation_id?: string | null;
  tone: string;
  length: string;
}> {
  if (avantDemandeInteractive) await avantDemandeInteractive();
  const response = await apiFetch(
    `${API_BASE}/api/email/messages/${messageId}/generate-response?account_id=${accountId}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tone, length, intent }),
      timeoutMs: null, // génération LLM de la réponse
    }
  );
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

// 0.91, point 17 septies : rédaction d'un nouveau mail par Thérèse (objet et
// corps à partir d'une consigne). Rien n'est envoyé : le résultat revient dans
// la fenêtre de rédaction.
export async function generateNewEmail(
  accountId: string | null,
  demande: {
    intent: string;
    tone?: 'formal' | 'friendly' | 'neutral';
    length?: 'short' | 'medium' | 'detailed';
    to?: string[];
    subject?: string;
  },
): Promise<{ subject: string; body: string; ai_generation_id?: string | null; tone?: string; length?: string }> {
  if (avantDemandeInteractive) await avantDemandeInteractive();
  const requete = accountId ? `?account_id=${encodeURIComponent(accountId)}` : '';
  const response = await apiFetch(`${API_BASE}/api/email/compose/generate${requete}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(demande),
    timeoutMs: null, // génération LLM du mail
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function updateEmailPriority(
  messageId: string,
  accountId: string,
  priority: 'high' | 'medium' | 'low'
): Promise<{
  message_id: string;
  priority: string;
  score: number;
  reason: string;
}> {
  const response = await apiFetch(
    `${API_BASE}/api/email/messages/${messageId}/priority?account_id=${accountId}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ priority }),
    }
  );
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function getEmailStats(accountId: string): Promise<{
  high: number;
  medium: number;
  low: number;
  total_unread: number;
  total: number;
}> {
  const response = await apiFetch(`${API_BASE}/api/email/messages/stats?account_id=${accountId}`);
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export interface CompteMicrosoft {
  id: string;
  email: string;
}

export type StatutConnexionMicrosoft =
  | { status: 'pending' }
  | { status: 'connected'; email: string }
  | { status: 'failed'; message: string };

export function connecterMicrosoft(clientId: string, tenantId?: string): Promise<OAuthFlowData> {
  return request('/api/email/microsoft/connect', {
    method: 'POST',
    body: JSON.stringify({ client_id: clientId, tenant_id: tenantId }),
  });
}

export function reconnecterMicrosoft(id: string): Promise<OAuthFlowData> {
  return request(`/api/email/microsoft/accounts/${encodeURIComponent(id)}/reconnect`, { method: 'POST' });
}

export function voirStatutMicrosoft(state: string, signal: AbortSignal): Promise<StatutConnexionMicrosoft> {
  return request('/api/email/microsoft/flow-status', {
    method: 'POST',
    body: JSON.stringify({ state }),
    signal,
  });
}

export function listerComptesMicrosoft(signal: AbortSignal): Promise<CompteMicrosoft[]> {
  return request('/api/email/microsoft/accounts', { signal });
}

export function verifierCompteMicrosoft(id: string): Promise<{ email: string }> {
  return request(`/api/email/microsoft/accounts/${encodeURIComponent(id)}/check`, { method: 'POST' });
}
