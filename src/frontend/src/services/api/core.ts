/**
 * THÉRÈSE v2 - API Core Module
 *
 * Base types, helpers, and authentication for API communication.
 * Sprint 2 - PERF-2.2: Extracted from monolithic api.ts
 */

import { messageDeValidation } from '../../lib/messageDeValidation';

/**
 * Port par défaut du backend. Surchargable au build/dev par
 * VITE_THERESE_BACKEND_PORT : les E2E isolés (revue 0.40) pointent ainsi le
 * frontend vers leur backend jetable au lieu de l'instance réelle (17293).
 */
// Un VITE_THERESE_BACKEND_PORT vide (variable posée sans valeur) ne doit pas donner le port 0.
const DEFAULT_BACKEND_PORT = Number(import.meta.env.VITE_THERESE_BACKEND_PORT) || 17293;
export let API_BASE = `http://127.0.0.1:${DEFAULT_BACKEND_PORT}`;

/**
 * Singleton : une seule promesse d'init partagée entre toutes les fenêtres/appels.
 * Évite la race condition quand SplashScreen et PanelWindow appellent initApiBase()
 * en parallèle (chaque fenêtre Tauri a son propre contexte JS).
 */
let _initPromise: Promise<void> | null = null;

/**
 * Initialise API_BASE avec le port du sidecar.
 *
 * Ordre de résolution :
 * 1. Paramètre URL ?port=XXXX (passé par la fenêtre principale aux panels)
 * 2. Tauri IPC get_backend_port (retry 10x 300ms pour Mac M1 lent)
 * 3. Fallback port 17293 (mode dev)
 */
export function initApiBase(): Promise<void> {
  if (_initPromise) return _initPromise;
  _initPromise = (async () => {
    // 1. Vérifier le paramètre URL (panels ouverts depuis la fenêtre principale)
    try {
      const urlParams = new URLSearchParams(window.location.search);
      const portParam = urlParams.get('port');
      if (portParam && /^\d+$/.test(portParam)) {
        const port = parseInt(portParam, 10);
        if (port > 0 && port <= 65535) {
          API_BASE = `http://127.0.0.1:${port}`;
          console.log(`[API] Port backend via URL : ${port}`);
          return;
        }
      }
    } catch {
      // window.location peut ne pas être disponible dans certains contextes
    }

    // 2. Tauri IPC avec retry (fenêtre principale / SplashScreen)
    const MAX_RETRIES = 10;
    const RETRY_DELAY = 300;

    for (let attempt = 0; attempt < MAX_RETRIES; attempt++) {
      try {
        const { invoke } = await import('@tauri-apps/api/core');
        const port: number = await invoke('get_backend_port');
        if (port && port > 0 && port <= 65535) {
          API_BASE = `http://127.0.0.1:${port}`;
          console.log(`[API] Port backend : ${port} (tentative ${attempt + 1})`);
          return;
        }
        console.log(`[API] Port invalide reçu, retry ${attempt + 1}/${MAX_RETRIES}...`);
      } catch {
        console.log(`[API] IPC échoué, retry ${attempt + 1}/${MAX_RETRIES}...`);
      }
      await new Promise((r) => setTimeout(r, RETRY_DELAY));
    }

    // 3. Dernier essai ou fallback
    try {
      const { invoke } = await import('@tauri-apps/api/core');
      const port: number = await invoke('get_backend_port');
      if (port && port > 0 && port <= 65535) {
        API_BASE = `http://127.0.0.1:${port}`;
        console.log(`[API] Port backend final : ${port}`);
        return;
      }
    } catch {
      // Fallback : port 17293 déjà défini dans API_BASE
    }
    console.log(`[API] Fallback port ${DEFAULT_BACKEND_PORT} (mode dev)`);
  })();
  return _initPromise;
}

/** Retourne l'URL de base courante */
export function getApiBase(): string {
  return API_BASE;
}

// Auth token de session (SEC-010)
let _sessionToken: string | null = null;

function estDansTauri(): boolean {
  return typeof window !== 'undefined'
    && ('__TAURI__' in window || '__TAURI_INTERNALS__' in window);
}

async function lireLeJetonPrive(): Promise<string> {
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<string>('get_session_token');
}

export class AuthentificationNavigateurImpossible extends Error {
  constructor() {
    super('Le mode navigateur ne peut pas ouvrir de session sécurisée. Ouvrez THÉRÈSE avec l’application desktop.');
    this.name = 'AuthentificationNavigateurImpossible';
  }
}

export async function initializeAuth(): Promise<void> {
  try {
    if (estDansTauri()) {
      _sessionToken = await lireLeJetonPrive();
      return;
    }
    // Le harnais navigateur doit fournir lui-même le secret du fichier privé.
    // Borné : un backend muet au démarrage ne doit pas bloquer l'app (F7).
    const response = await apiFetch(`${API_BASE}/api/auth/token`, { timeoutMs: 10_000 });
    if (response.ok) {
      const data = await response.json();
      _sessionToken = data.token;
      if (!_sessionToken) throw new AuthentificationNavigateurImpossible();
      console.log('Auth token loaded');
    } else {
      throw new AuthentificationNavigateurImpossible();
    }
  } catch (e) {
    // Sans canal privé, le mode web s'arrête avec une explication visible.
    if (!estDansTauri()) throw new AuthentificationNavigateurImpossible();
    console.warn('Could not load auth token:', e);
  }
}

export function getSessionToken(): string | null {
  return _sessionToken;
}

/**
 * Délai maximal commun des appels API (revue 0.40) : une requête bloquée ne
 * doit plus figer un écran sans limite. Le délai couvre l'attente de la
 * RÉPONSE (en-têtes) : une fois la réponse arrivée, le corps (téléchargement,
 * flux SSE) n'est plus soumis au délai.
 */
export const API_TIMEOUT_MS = 30_000;
/** Borne de la sonde périodique et des appels ordinaires en cas de lenteur (n-B-064). */
export const DELAI_MOTEUR_LENT_MS = 45_000;

let moteurLent = false;

export function signalerLenteurMoteur(lent: boolean): void {
  moteurLent = lent;
}

/**
 * Le début du message que NOUS écrivons quand un délai est dépassé.
 *
 * Selon le moteur, l'abandon peut remonter sous le nom générique `AbortError`
 * au lieu de `TimeoutError`. Reconnaître notre propre texte est alors le seul
 * moyen de distinguer un délai d'une annulation voulue par l'utilisateur — et
 * c'est sans risque, puisque cette chaîne vient d'ici.
 */
export const MARQUEUR_DELAI = 'Délai de';

export type ApiFetchOptions = RequestInit & {
  /**
   * Délai maximal en millisecondes, `null` pour désactiver. À désactiver sur
   * les flux SSE (le premier octet peut attendre un modèle local froid), les
   * appels LLM non-stream et les transferts de fichiers longs.
   */
  timeoutMs?: number | null;
};

/**
 * Rafraîchissement du jeton, partagé entre toutes les requêtes concurrentes.
 *
 * Dix appels qui prennent un 401 en même temps ne doivent déclencher qu'UN
 * rafraîchissement. Distinct de `_initPromise` (qui, lui, résout le port du
 * sidecar une fois pour toutes) : celui-ci se remet à zéro après chaque
 * tentative, puisqu'il peut resservir à la relance suivante.
 */
let _rafraichissementEnCours: Promise<string | null> | null = null;

/**
 * Recharge le jeton privé par IPC dans Tauri, avec un `fetch` brut dans le harnais web.
 *
 * Repasser par `apiFetch` ferait qu'un 401 sur cette requête déclencherait un
 * rejeu, qui rechargerait le jeton, qui... — récursion. Et l'ancien jeton
 * périmé ne doit pas être envoyé. Le harnais web authentifie sa requête
 * séparément, à partir du fichier privé de son instance jetable.
 */
async function rechargerLeJeton(): Promise<string | null> {
  if (_rafraichissementEnCours) return _rafraichissementEnCours;
  _rafraichissementEnCours = (async () => {
    try {
      if (estDansTauri()) {
        _sessionToken = await lireLeJetonPrive();
        return _sessionToken;
      }
      const reponse = await fetch(`${API_BASE}/api/auth/token`);
      if (!reponse.ok) throw new AuthentificationNavigateurImpossible();
      const donnees = await reponse.json();
      _sessionToken = donnees.token ?? null;
      if (!_sessionToken) throw new AuthentificationNavigateurImpossible();
      return _sessionToken;
    } catch {
      if (!estDansTauri()) throw new AuthentificationNavigateurImpossible();
      // Contrairement à `initializeAuth`, on ne masque pas : l'appelant doit
      // savoir que le rejeu est impossible plutôt que de le tenter à vide.
      return null;
    } finally {
      _rafraichissementEnCours = null;
    }
  })();
  return _rafraichissementEnCours;
}

/**
 * Ce 401 vient-il de NOTRE middleware d'authentification ?
 *
 * Le marqueur est dans le CORPS, pas dans un en-tête : `expose_headers` ne
 * contient que `Content-Disposition`, donc un en-tête personnalisé serait
 * invisible du JS dans la webview — le rejeu ne serait jamais parti, et les
 * tests Node ne l'auraient pas vu. `code: "UNAUTHORIZED"` n'est émis qu'à
 * `main.py:712` ; les 401 métier (Gmail, Groq, Sheets) sont des
 * `{"detail": ...}`.
 */
async function estUnJetonPerime(reponse: Response): Promise<boolean> {
  if (reponse.status !== 401) return false;
  try {
    const corps = await reponse.clone().json();
    return corps?.code === 'UNAUTHORIZED';
  } catch {
    return false;
  }
}

/** Remet l'authentification à zéro. Réservé aux tests. */
export function _reinitialiserAuthPourTests(): void {
  _sessionToken = null;
  _rafraichissementEnCours = null;
}

function envoyer(url: string, init: RequestInit, timeoutMs: number | null): Promise<Response> {
  const headers = new Headers(init.headers);
  if (_sessionToken) {
    headers.set('X-Therese-Token', _sessionToken);
  }
  if (timeoutMs == null) {
    return fetch(url, { ...init, headers });
  }

  // Un AbortController NEUF à chaque tentative : réutiliser celui du premier
  // envoi rejouerait sur un signal déjà soldé.
  const controller = new AbortController();
  const timer = setTimeout(
    () => controller.abort(new DOMException(`Délai de ${timeoutMs} ms dépassé`, 'TimeoutError')),
    timeoutMs,
  );
  const callerSignal = init.signal;
  if (callerSignal) {
    if (callerSignal.aborted) {
      controller.abort(callerSignal.reason);
    } else {
      callerSignal.addEventListener('abort', () => controller.abort(callerSignal.reason), {
        once: true,
      });
    }
  }
  return fetch(url, { ...init, headers, signal: controller.signal }).finally(() =>
    clearTimeout(timer),
  );
}

/**
 * Un accord en attente que le moteur a refusé d'enregistrer (profil changé,
 * restauration en attente, décision invalide) : l'écriture métier n'est pas
 * partie. Ce n'est ni une panne réseau ni la réponse de la route appelée.
 * Correctifs 0.83 : le message est celui du moteur, et le statut HTTP de
 * `/api/consents` n'est pas exposé, pour qu'aucun appelant ne le lise comme le
 * sien (un 409 y signifie « profil changé », pas un conflit de réorganisation).
 */
export class AccordNonEnregistre extends Error {
  constructor(message: string, readonly cause: unknown) {
    super(message);
    this.name = 'AccordNonEnregistre';
  }
}

/** Une coupure pendant l'accord reste une coupure : l'appelant la traite comme telle. */
function estUneCoupure(erreur: unknown): boolean {
  const nom = (erreur as { name?: string } | null)?.name;
  return erreur instanceof TypeError || nom === 'AbortError' || nom === 'TimeoutError'
    || (erreur instanceof ApiError && erreur.status === 0);
}

/** Vide la file avant une mission ou une écriture métier, sans masquer le refus du moteur. */
export async function viderLesAccords(): Promise<void> {
  const { flushConsentDecisions } = await import('../../lib/consentSync');
  try {
    await flushConsentDecisions();
  } catch (erreur) {
    if (estUneCoupure(erreur)) throw erreur;
    throw new AccordNonEnregistre(erreur instanceof Error && erreur.message
      ? erreur.message : 'Ton accord n’a pas pu être enregistré. Rien n’a été envoyé.', erreur);
  }
}

/**
 * Requête authentifiée, avec UN rejeu si le moteur a été relancé.
 *
 * Campagne dix personas : Tauri relance le sidecar (jusqu'à 3 fois), chaque
 * démarrage génère un nouveau jeton, et le frontend gardait l'ancien. Tout
 * retournait 401 pendant que le bandeau annonçait que le moteur était reparti.
 *
 * Le rejeu couvre AUSSI la branche sans délai : c'est celle du chat en flux,
 * du Board et des agents. Le 401 du middleware arrive avant l'entrée dans la
 * route, donc aucune génération n'a démarré et le message utilisateur n'est pas
 * encore persisté — rejouer est sans effet de bord.
 */
export function apiFetch(url: string, options: ApiFetchOptions = {}): Promise<Response> {
  const délaiParDéfaut = moteurLent ? DELAI_MOTEUR_LENT_MS : API_TIMEOUT_MS;
  const { timeoutMs = délaiParDéfaut, ...init } = options;

  return (async () => {
    if (init.method && !['GET', 'HEAD'].includes(init.method.toUpperCase())
      && !new URL(url, API_BASE).pathname.startsWith('/api/consents')) {
      await viderLesAccords();
    }
    const jetonEnvoye = _sessionToken;
    const reponse = await envoyer(url, init, timeoutMs);

    if (!(await estUnJetonPerime(reponse))) return reponse;

    // Une requête concurrente a peut-être déjà rafraîchi : dans ce cas on
    // rejoue directement, sans relancer un rafraîchissement.
    if (_sessionToken === jetonEnvoye) {
      const nouveau = await rechargerLeJeton();
      if (!nouveau) return reponse;
    }

    // Un seul rejeu : un second refus remonte à l'appelant.
    return envoyer(url, init, timeoutMs);
  })();
}

// API Error
export class ApiError extends Error {
  constructor(
    public status: number,
    public statusText: string,
    message?: string,
    /** P-056 : code métier renvoyé par le backend (`{code, message}`), quand il y en a un. */
    public code?: string
  ) {
    super(message || `${status} ${statusText}`);
    this.name = 'ApiError';
  }
}

// HTTP helpers
export async function request<T>(
  endpoint: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const url = `${API_BASE}${endpoint}`;
  let response: Response;
  try {
    response = await apiFetch(url, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
    });
  } catch (e: any) {
    // BUG-155 : une annulation volontaire (AbortController de l'appelant) ou un
    // délai dépassé n'est pas une panne réseau. La masquer derrière « Impossible
    // de contacter le serveur » empêchait l'appelant de distinguer un abandon
    // assumé d'un vrai incident, et affichait une fausse erreur à l'écran.
    if (e?.name === 'AbortError' || e?.name === 'TimeoutError') throw e;
    // Correctifs 0.83 : un accord refusé par le moteur garde son message.
    if (e instanceof AccordNonEnregistre) throw e;
    if (e instanceof AuthentificationNavigateurImpossible) throw e;
    // Erreur réseau (Load failed / Failed to fetch)
    throw new ApiError(0, 'NetworkError', 'Impossible de contacter le serveur');
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    // B-1399 : un refus 422 nomme le champ et la règle au lieu de « Données
    // invalides dans la requête ».
    const detailDeValidation = response.status === 422 ? messageDeValidation(data?.details) : null;
    const message = detailDeValidation || data?.detail || data?.message || `Erreur ${response.status}`;
    const code = typeof data?.code === 'string' && data.code !== 'HTTP_ERROR' ? data.code : undefined;
    throw new ApiError(response.status, response.statusText, message, code);
  }

  return response.json();
}

// Health & Status
export interface HealthStatus {
  status: string;
  version: string;
}

export interface Stats {
  entities: {
    contacts: number;
    projects: number;
    conversations: number;
    messages: number;
    files: number;
  };
  uptime_seconds: number;
  data_dir: string;
  db_path: string;
}

export async function checkHealth(timeoutMs = API_TIMEOUT_MS): Promise<HealthStatus> {
  // La version doit arriver en entier : le délai d'apiFetch s'arrête aux en-têtes.
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const expiration = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => {
      const erreur = new DOMException(`Délai de ${timeoutMs} ms dépassé`, 'TimeoutError');
      reject(erreur);
      controller.abort(erreur);
    }, timeoutMs);
  });
  try {
    // Une réponse tardive ne peut plus résoudre la tentative expirée.
    return await Promise.race([
      request<HealthStatus>('/health', { signal: controller.signal, timeoutMs: null }),
      expiration,
    ]);
  } finally {
    clearTimeout(timer);
  }
}

export async function getStats(): Promise<Stats> {
  return request<Stats>('/api/config/stats');
}
