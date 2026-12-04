/**
 * Classification des erreurs d'API calendrier Google.
 *
 * BUG-109 / boucle « connexion expirée » (lcjp 12/06/2026) :
 * un 403 Google (API Calendar non activée dans le projet GCP) NE doit PAS être
 * traité comme une expiration de jeton. Sinon le CalendarPanel affiche la
 * bannière jaune « Connexion Google expirée », masque le message actionnable,
 * et chaque clic sur « Reconnecter » relance un OAuth qui réussit mais ne
 * corrige pas le 403 → boucle de reconnexion infinie.
 *
 * On garde la détection du radical « reconnect » car le vrai message backend
 * d'expiration ("OAuth credentials not found. Please reconnect your account.")
 * en dépend, mais on exclut explicitement les messages d'accès calendrier.
 */
export function isGoogleAuthError(message: string | null | undefined): boolean {
  const msg = (message || '').toLowerCase();
  // Un 403 d'accès calendrier (API non activée / accès non autorisé) n'est pas
  // une expiration de jeton : ne jamais déclencher la reconnexion sur ce cas.
  if (msg.includes('google calendar')) return false;
  return (
    msg.includes('expired') ||
    msg.includes('revoked') ||
    msg.includes('401') ||
    msg.includes('reconnect')
  );
}

export interface CalendarErrorAction {
  /** Message à afficher, ou `null` pour ne rien afficher (cache disponible). */
  error: string | null;
  /**
   * Nouvelle valeur de `needsReauth` à appliquer, ou `undefined` pour ne PAS y
   * toucher (préserver l'état courant sur une erreur générique).
   */
  needsReauth?: boolean;  /** B-271 : le cache reste affiché, mais le dernier rafraîchissement a échoué. */
  staleWarning?: string;
}

export function estConseilCalDAV(message: string): boolean {
  return message.startsWith('Synchronisation CalDAV impossible.');
}

/**
 * Décide quoi afficher pour une erreur d'API calendrier Google.
 *
 * Cas couverts :
 * - vraie expiration de jeton (401/expired/revoked/reconnect) → bannière de
 *   reconnexion (needsReauth=true) ;
 * - 403 d'accès calendrier (API non activée) → message actionnable ET on
 *   DÉSARME la bannière (needsReauth=false). Crucial (BUG-109 / lcjp) : un 403
 *   prouve que le jeton est valide (sinon ce serait un 401). Comme `needsReauth`
 *   est partagé avec l'email, une expiration Gmail antérieure peut l'avoir armé ;
 *   sans ce reset, la bannière jaune resterait, masquerait le message actionnable
 *   (rendu derrière `error && !needsReauth`) et entretiendrait la boucle de
 *   reconnexion ;
 * - autre erreur → message générique (ou `null` si du cache est disponible),
 *   sans toucher à `needsReauth`.
 */
export function classifyCalendarError(
  message: string | null | undefined,
  opts: { fallback: string; hasCache?: boolean; google?: boolean; microsoft?: boolean },
): CalendarErrorAction {
  const msg = message || '';
  const google = opts.google ?? true;
  const reconnexionInutile = google ? { needsReauth: false } : {};
  // R4-5 : conseil rédigé par le backend pour CalDAV (aucun OAuth requis).
  // Le garde explicite évite de recopier une exception technique quelconque.
  if (estConseilCalDAV(msg)) {
    return opts.hasCache
      ? { error: null, staleWarning: msg, ...reconnexionInutile }
      : { error: msg, ...reconnexionInutile };
  }
  if (opts.microsoft) {
    if (/^(Reconnecte ton compte Microsoft|La session Microsoft a expiré|Erreur 401)/i.test(msg)) {
      return {
        error: msg === 'Erreur 401' ? 'La session Microsoft a expiré. Reconnecte ton compte.' : msg,
        needsReauth: true,
      };
    }
    const lisible = /^(Microsoft |Agenda Microsoft |Compte de l’agenda Microsoft |Ton organisation bloque cet accès Microsoft|Vérifie l’identifiant d’application)/.test(msg)
      ? msg : opts.fallback;
    return opts.hasCache
      ? { error: null, staleWarning: lisible, needsReauth: false }
      : { error: lisible, needsReauth: false };
  }
  if (google && isGoogleAuthError(msg)) {
    return { error: 'Connexion Google expirée.', needsReauth: true };
  }
  if (msg.includes('Google Calendar')) {
    return { error: msg, ...reconnexionInutile };
  }
  // B-271 : avec du cache affiché, l'échec n'est plus avalé : pas de bandeau
  // d'erreur qui cacherait les données, mais un marqueur discret à afficher.
  if (opts.hasCache) return { error: null, staleWarning: opts.fallback };
  return { error: opts.fallback };
}
