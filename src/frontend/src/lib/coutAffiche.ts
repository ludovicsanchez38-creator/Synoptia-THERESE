/**
 * L'unité des coûts affichés (revue Soso S2-4, hotfix 0.48.1).
 *
 * Tous les tarifs de `token_tracker.TOKEN_PRICES` sont relevés en USD dans
 * les documentations officielles (Anthropic, OpenAI, Google, Mistral, xAI).
 * Le backend les additionne tels quels : le champ s'appelle `cost_eur` pour
 * des raisons historiques, mais la VALEUR est en dollars. L'afficher avec
 * « € » annonçait un chiffre faux d'environ 9 %.
 *
 * Tant qu'aucun taux de change n'est sourcé dans l'application (et un taux
 * inventé serait pire), on affiche la vérité : des dollars.
 * Dette : renommer `cost_eur` / `monthly_budget_eur` côté API et base.
 */
export const UNITE_COUT = '$';

/** Formate un coût en USD, ou « — » quand il n'y en a pas. */
export function formaterCout(
  montant: number | null | undefined,
  decimales = 2,
): string {
  if (typeof montant !== 'number' || Number.isNaN(montant)) return '—';
  return `${montant.toFixed(decimales)} ${UNITE_COUT}`;
}

/** En 0.91, le tarif n’était pas renseigné. Garder alors le montant d’origine. */
export function formaterCoutBoard(
  montant: number | null | undefined,
  tarifConnu?: boolean | null,
  local = false,
  decimales = 2,
): string {
  if (local) return 'local, sans coût';
  if (tarifConnu === false) return 'tarif inconnu';
  return formaterCout(montant, decimales);
}

/** Le total ne comprend que les appels chiffrés. Une place peut manquer. */
export function formaterTotalBoard(
  montantConnu: number,
  tarifInconnu: boolean,
  local = false,
): string {
  if (local) return 'local, sans coût';
  if (tarifInconnu && !montantConnu) return 'tarif inconnu';
  const montant = montantConnu > 0 && montantConnu < 0.0001
    ? `< 0.0001 ${UNITE_COUT}`
    : formaterCout(montantConnu, montantConnu > 0 && montantConnu < 0.01 ? 4 : 2);
  return tarifInconnu ? `${montant} et tarif inconnu` : montant;
}

/** Le plafond choisi peut être inférieur au centime. Conserver ses décimales. */
export function formaterPlafondDebat(plafond: number | null | undefined): string {
  if (typeof plafond !== 'number' || !Number.isFinite(plafond)) return formaterCout(null);
  if (Number(plafond.toFixed(2)) === plafond) return formaterCout(plafond);
  const valeur = plafond.toLocaleString('en-US', { useGrouping: false, maximumSignificantDigits: 17 });
  return `${valeur} ${UNITE_COUT}`;
}
