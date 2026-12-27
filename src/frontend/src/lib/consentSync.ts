/** File durable des décisions : aucun envoi métier ne la dépasse. */
import type { CloudGrant, CloudPurpose } from './consent';

export const CONSENT_OUTBOX_PREFIX = 'therese-cloud-consent-pending';
const PROFILE = 'therese:data-profile';
function profile(): string {
  return localStorage.getItem(PROFILE) || '';
}
function outbox(id: string): string {
  return `${CONSENT_OUTBOX_PREFIX}:${encodeURIComponent(id)}`;
}

/** Appelé avant toute purge, quand l’identité du profil précédent est encore connue. */
export function migrateConsentOutbox(id: string): void {
  const legacy = localStorage.getItem(CONSENT_OUTBOX_PREFIX);
  if (!legacy || !id) return;
  const decisions: Decision[] = JSON.parse(legacy);
  const known = pending(id);
  localStorage.setItem(outbox(id), JSON.stringify([
    ...decisions.filter(d => !known.some(k => k.event_id === d.event_id)), ...known]));
  localStorage.removeItem(CONSENT_OUTBOX_PREFIX);
}
export const CONSENT_SAVE_ERROR = 'therese:cloud-consent-save-error';
export const CONSENT_SAVE_SUCCESS = 'therese:cloud-consent-save-success';
interface Decision {
  event_id: string;
  purpose: CloudPurpose;
  provider: string;
  granted: boolean;
  text_version: '3' | '4';
  data_categories: string[];
  occurred_at: string;
}
const inFlight = new Map<string, Promise<void>>();
function pending(id: string): Decision[] {
  return JSON.parse(localStorage.getItem(id ? outbox(id) : CONSENT_OUTBOX_PREFIX) || '[]');
}

/** La file du profil reste consultable quand l’écran des accords est fermé. */
export function hasPendingConsentDecisions(): boolean {
  try {
    const decisions = pending(profile());
    return Array.isArray(decisions) && decisions.length > 0;
  } catch {
    return false;
  }
}

function checkProfile(id: string): void {
  if (!id || profile() !== id) {
    throw new Error('Le profil a changé. Reviens au profil concerné pour enregistrer tes accords avant de réessayer.');
  }
}

/** L'effacement des données retire aussi les accords encore en attente d'écriture. */
export function revokePendingConsentGrants(): void {
  const latest = new Map(pending(profile()).map(d => [`${d.purpose}:${d.provider}`, d]));
  for (const decision of latest.values()) {
    if (decision.granted) queueConsentDecision(decision.purpose, decision.provider, false);
  }
}

export function queueConsentDecision(purpose: CloudPurpose, provider: string, granted: boolean,
  dataCategories: string[] = [], occurredAt = new Date().toISOString(), enregistrerCache?: () => void,
  textVersion: Decision['text_version'] = '3'): void {
  const id = profile();
  const file = id ? outbox(id) : CONSENT_OUTBOX_PREFIX;
  const decisions = pending(id);
  const decision: Decision = { event_id: crypto.randomUUID(), purpose, provider: provider.trim().toLowerCase(),
    granted, text_version: textVersion, data_categories: dataCategories, occurred_at: occurredAt };
  // Invalider une relecture en cours avant la dernière écriture. Si la révision
  // échoue, aucun accord annoncé en échec ne doit pouvoir partir plus tard.
  const revisionKey = `${outbox(id)}:revision`;
  localStorage.setItem(revisionKey, String(Number(localStorage.getItem(revisionKey) || '0') + 1));
  // Le cache ne doit jamais annoncer une décision absente de la file. En cas
  // de manque de place, rétablir la file plus courte avant tout envoi.
  localStorage.setItem(file, JSON.stringify([...decisions, decision]));
  try {
    enregistrerCache?.();
  } catch (erreur) {
    localStorage.setItem(file, JSON.stringify(decisions));
    throw erreur;
  }
  // La reprise signale son échec, quel que soit le geste qui l’a lancée.
  void flushConsentDecisions().catch(() => undefined);
}

export async function flushConsentDecisions(): Promise<void> {
  const id = profile();
  if (inFlight.has(id)) return inFlight.get(id)!;
  const migrationBloquée = Boolean(id && pending('').length);
  if (!migrationBloquée && !pending(id).length) return;
  const flight = (async () => {
    if (migrationBloquée) {
      throw new Error('Des accords attendent dans un profil non identifié. Rouvre ton profil habituel pour les synchroniser avant de réessayer.');
    }
    const { request } = await import('../services/api/core');
    checkProfile(id);
    while (pending(id).length) {
      checkProfile(id);
      const decision = pending(id)[0];
      await request('/api/consents', { method: 'POST',
        body: JSON.stringify({ ...decision, data_profile: id }) });
      // Une réponse tardive acquitte seulement la file de son profil d'origine.
      localStorage.setItem(outbox(id), JSON.stringify(pending(id).filter(d => d.event_id !== decision.event_id)));
    }
    if (profile() === id) window.dispatchEvent(new Event(CONSENT_SAVE_SUCCESS));
  })().finally(() => { inFlight.delete(id); }).catch((erreur: unknown) => {
    if (profile() === id) window.dispatchEvent(new Event(CONSENT_SAVE_ERROR));
    throw erreur;
  });
  inFlight.set(id, flight);
  return flight;
}

interface EtatAccords {
  grants: CloudGrant[];
  history?: { purpose: CloudPurpose; provider: string; granted: boolean; text_version: string; data_categories: string }[];
}

/** Une décision sur la mémoire peut avoir pris la place de l'accord de mise en route.
 * On ne relit que celui des services encore autorisés, depuis leur dernier retrait. */
export function servicesAncienAccord({ grants, history }: EtatAccords): string[] {
  const actifs = new Set(grants.filter(g => g.purpose === 'llm' && !g.provider.startsWith('board')).map(g => g.provider));
  const anciens = new Set<string>();
  for (const ligne of history ?? []) {
    if (ligne.purpose !== 'llm' || !actifs.has(ligne.provider)) continue;
    if (!ligne.granted || ligne.text_version === '4') {
      anciens.delete(ligne.provider);
    } else if (ligne.text_version === '2' || ligne.text_version === '3') {
      // La mise en route enregistrait « messages ». Le chat écrit « message saisi ».
      try {
        const categories: unknown = JSON.parse(ligne.data_categories);
        if (Array.isArray(categories) && (!categories.length || categories.includes('messages'))) {
          anciens.add(ligne.provider);
        }
      } catch {
        // Un ancien détail illisible ne bloque ni le démarrage ni les autres décisions.
        continue;
      }
    }
  }
  return [...anciens];
}

/**
 * Appelé après l'isolation du profil local, avant de monter les écrans métier.
 *
 * Correctifs 0.83 : l'import n'écrit que s'il reste des accords v2 sans version
 * de texte, et une seule fois ; sinon on relit le moteur (`GET`). Toute erreur
 * remonte sans toucher au cache : les accords anciens restent en place et la
 * reprise est retentée au démarrage suivant. L'appelant ne bloque pas dessus.
 */
export async function synchroniserConsentements(): Promise<string[]> {
  const id = profile();
  const { request } = await import('../services/api/core');
  checkProfile(id);
  const { CLOUD_CONSENT_KEY, listCloudConsents } = await import('./consent');
  const legacy = listCloudConsents().filter(g => !g.textVersion);
  let importer = legacy.length > 0;
  for (;;) {
    await flushConsentDecisions();
    checkProfile(id);
    const revision = localStorage.getItem(`${outbox(id)}:revision`);
    const result = importer
      ? await request<EtatAccords>('/api/consents/import', {
        method: 'POST', body: JSON.stringify({ grants: legacy, data_profile: id }),
      })
      : await request<EtatAccords>('/api/consents');
    // Import acquitté : si une décision est arrivée entre-temps, une relecture suffit.
    importer = false;
    checkProfile(id);
    if (localStorage.getItem(`${outbox(id)}:revision`) !== revision) continue;
    // Un retrait arrivé pendant l'import gagne aussi sur sa réponse périmée.
    const retraits = new Set(pending(id).filter(d => !d.granted).map(d => `${d.purpose}:${d.provider}`));
    const grants = Object.fromEntries(result.grants.filter(g => !retraits.has(`${g.purpose}:${g.provider.toLowerCase()}`)).map(g => [`${g.purpose}:${g.provider.toLowerCase()}`, g]));
    localStorage.setItem(CLOUD_CONSENT_KEY, JSON.stringify({ version: '2', grants }));
    return servicesAncienAccord({ grants: Object.values(grants), history: result.history });
  }
}
