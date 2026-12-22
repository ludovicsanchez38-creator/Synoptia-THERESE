// Onglet Limites & Consommation - Paramètres THÉRÈSE
// Usage quotidien/mensuel, limites configurables, budget (US-ESC-01 à US-ESC-05)

import { useState, useEffect, useCallback } from 'react';
import { formaterCout, UNITE_COUT } from '../../lib/coutAffiche';
import { AlertTriangle } from '../../lib/icones';
import { Button } from '../ui/Button';
import { Carte } from '../ui/Carte';
import * as api from '../../services/api';
import { Spinner } from '../ui/Spinner';
import {
  enregistrerPlafondsDebat, lirePlafondsDebat, type PlafondsDebat,
} from '../../services/api/escalation';

/** La même précision dans les deux modes, même quand la dépense est minime. */
function depense(cumul: api.DailyUsage | api.MonthlyUsage) {
  const montant = cumul.cost_eur;
  if (cumul.tarif_inconnu_board && montant === 0) return 'tarif inconnu';
  const connu = montant > 0 && montant < 0.0001 ? `< 0.0001 ${UNITE_COUT}` : formaterCout(montant, 4);
  return cumul.tarif_inconnu_board ? `${connu} et tarif inconnu` : connu;
}

function plafondAffiche(montant: number) {
  if (Number(montant.toFixed(2)) === montant) return formaterCout(montant);
  return `${montant.toLocaleString('en-US', { useGrouping: false, maximumSignificantDigits: 17 })} ${UNITE_COUT}`;
}

export function LimitsTab({ lectureSeule = false }: { lectureSeule?: boolean } = {}) {
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<api.EscalationStatus | null>(null);
  const [limits, setLimits] = useState<api.TokenLimits | null>(null);
  const [saving, setSaving] = useState(false);
  /** #187 : une panne de lecture ou d'enregistrement se dit, elle ne se logue pas seulement. */
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statusData, limitsData] = await Promise.all([
        api.getEscalationStatus(),
        lectureSeule ? null : api.getTokenLimits(),
      ]);
      setStatus(statusData);
      setLimits(limitsData);
    } catch (err) {
      console.error('Échec du chargement des données de limites:', err);
      setError(lectureSeule ? 'La consommation n’a pas pu être lue.' : 'Les limites n’ont pas pu être lues.');
    } finally {
      setLoading(false);
    }
  }, [lectureSeule]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleSaveLimits() {
    if (!limits) return;
    setSaving(true);
    setError(null);
    try {
      await api.setTokenLimits(limits);
      await loadData();
    } catch (err) {
      console.error('Échec de la sauvegarde des limites:', err);
      setError('Les limites n’ont pas pu être enregistrées.');
    } finally {
      setSaving(false);
    }
  }

  if (lectureSeule) {
    const mois = status?.monthly_usage;
    const jour = status?.daily_usage;
    return (
      <Carte as="section" aria-label="Consommation des services d’IA" className="mb-4 space-y-2 p-4 text-sm">
        {loading && <p role="status" className="text-text-muted">Lecture de la consommation…</p>}
        {error && <div className="flex flex-wrap items-center gap-2">
          <p role="status">{error}</p>
          <Button variant="ghost" size="sm" onClick={() => void loadData()}>Réessayer</Button>
        </div>}
        {!loading && !error && mois && <>
          <p>Coût estimé ce mois <strong className="ml-1 tabular-nums">{depense(mois)}</strong></p>
          <details>
            <summary className="min-h-9 cursor-pointer py-2 text-accent-cyan-ink underline">Voir le détail de la consommation</summary>
            <dl className="space-y-1 text-text-muted">
              {jour && <div className="grid grid-cols-[1fr_auto] gap-3">
                <dt>Aujourd’hui</dt>
                <dd>
                  {jour.total_tokens.toLocaleString('fr-FR')} jetons · {depense(jour)}
                  {typeof jour.daily_budget_usd === 'number' && jour.daily_budget_usd > 0 && <> · plafond {plafondAffiche(jour.daily_budget_usd)}</>}
                </dd>
              </div>}
              <div className="grid grid-cols-[1fr_auto] gap-3">
                <dt>Ce mois</dt>
                <dd>{mois.total_tokens.toLocaleString('fr-FR')} jetons · {depense(mois)}</dd>
              </div>
            </dl>
          </details>
        </>}
        <ReglagesDebat />
      </Carte>
    );
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-32">
        <Spinner taille="zone" className="text-accent-cyan-ink" />
      </div>
    );
  }

  // Calcul des pourcentages d'utilisation
  // #188 : une limite à zéro ne se divise pas ; la barre reste à 0 au lieu de NaN ou 100.
  // 0.91 : la barre du jour suit la dépense en dollars, comme le plafond qui
  // bloque. Les jetons (500 000 par défaut) arrêtaient une journée à 0,46 $.
  const plafondDuJour = limits?.daily_budget_usd ?? 0;
  const dailyCostPercent = status?.daily_usage && plafondDuJour > 0
    ? Math.min(100, (status.daily_usage.cost_eur / plafondDuJour) * 100)
    : 0;
  const monthlyBudgetPercent = limits && status?.monthly_usage && limits.monthly_budget_eur > 0
    ? Math.min(100, (status.monthly_usage.cost_eur / limits.monthly_budget_eur) * 100)
    : 0;

  return (
    <div className="space-y-6">
      {error && (
        <div role="alert" className="flex items-center justify-between gap-2 rounded-md border border-error/30 bg-error/10 px-3 py-2 text-sm text-error">
          <span>{error}</span>
          {!limits && (
            <Button variant="ghost" size="sm" onClick={() => void loadData()}>Réessayer</Button>
          )}
        </div>
      )}
      {/* En-tête */}
      <div className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
          <AlertTriangle className="w-5 h-5 text-accent" />
        </div>
        <div>
          <h3 className="font-medium text-text">Limites & Consommation</h3>
          <p className="text-xs text-text-muted">
            Contrôle des coûts et de l'utilisation des tokens
          </p>
        </div>
      </div>

      <ReglagesDebat />

      {/* Usage quotidien (US-ESC-04) */}
      {status?.daily_usage && (
        <div className="space-y-3">
          <h4 className="text-sm font-medium text-text">Usage aujourd'hui</h4>
          <div className="grid grid-cols-3 gap-3">
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-xl font-bold text-text">
                {(status.daily_usage.input_tokens / 1000).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} K
              </p>
              <p className="text-xs text-text-muted">Tokens entrée</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-xl font-bold text-text">
                {(status.daily_usage.output_tokens / 1000).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} K
              </p>
              <p className="text-xs text-text-muted">Tokens sortie</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-xl font-bold text-text">
                {depense(status.daily_usage)}
              </p>
              <p className="text-xs text-text-muted">Coût</p>
            </div>
          </div>
          {/* Barre de progression */}
          <div className="space-y-1">
            <div className="flex justify-between text-xs text-text-muted">
              <span>Plafond du jour ({plafondDuJour} {UNITE_COUT})</span>
              <span>{dailyCostPercent.toFixed(0)}%</span>
            </div>
            <div className="h-2 bg-background rounded-full overflow-hidden">
              <div
                className={`h-full transition-all ${
                  dailyCostPercent > 90 ? 'bg-error-fill' : dailyCostPercent > 75 ? 'bg-warning-fill' : 'bg-accent-cyan'
                }`}
                style={{ width: `${dailyCostPercent}%` }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Usage mensuel */}
      {status?.monthly_usage && (
        <div className="space-y-3 pt-4 border-t border-border/30">
          <h4 className="text-sm font-medium text-text">Usage ce mois</h4>
          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-xl font-bold text-text">
                {/* B-1475 : le total compte l'entrée ET la sortie. */}
                {(status.monthly_usage.total_tokens / 1000).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} K
              </p>
              <p className="text-xs text-text-muted">Tokens totaux</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-xl font-bold text-text">
                {depense(status.monthly_usage)}
              </p>
              <p className="text-xs text-text-muted">Coût total</p>
            </div>
          </div>
          {/* Progression du budget */}
          <div className="space-y-1">
            <div className="flex justify-between text-xs text-text-muted">
              <span>Budget mensuel ({limits?.monthly_budget_eur ?? 50} {UNITE_COUT})</span>
              <span>{monthlyBudgetPercent.toFixed(0)}%</span>
            </div>
            <div className="h-2 bg-background rounded-full overflow-hidden">
              <div
                className={`h-full transition-all ${
                  monthlyBudgetPercent > 90 ? 'bg-error-fill' : monthlyBudgetPercent > 75 ? 'bg-warning-fill' : 'bg-success-fill'
                }`}
                style={{ width: `${monthlyBudgetPercent}%` }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Configuration des limites (US-ESC-03) */}
      {limits && (
        <div className="space-y-3 pt-4 border-t border-border/30">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-medium text-text">Limites configurables</h4>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleSaveLimits}
              disabled={saving}
            >
              {saving ? <Spinner taille="bouton" /> : 'Sauver'}
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="settings-limit-max-input" className="text-xs text-text-muted mb-1 block">Max tokens/requête (entrée)</label>
              <input
                id="settings-limit-max-input"
                type="number"
                value={limits.max_input_tokens}
                onChange={(e) => setLimits({ ...limits, max_input_tokens: parseInt(e.target.value) || 0 })}
                className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
            <div>
              <label htmlFor="settings-limit-max-output" className="text-xs text-text-muted mb-1 block">Max tokens/requête (sortie)</label>
              <input
                id="settings-limit-max-output"
                type="number"
                value={limits.max_output_tokens}
                onChange={(e) => setLimits({ ...limits, max_output_tokens: parseInt(e.target.value) || 0 })}
                className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
            <div>
              <label htmlFor="settings-limit-daily" className="text-xs text-text-muted mb-1 block">Limite quotidienne (tokens)</label>
              <input
                id="settings-limit-daily"
                type="number"
                value={limits.daily_input_limit}
                onChange={(e) => setLimits({ ...limits, daily_input_limit: parseInt(e.target.value) || 0 })}
                className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
            {/* Le refus « limite quotidienne de sortie atteinte » envoyait ici, où rien ne la réglait. */}
            <div>
              <label htmlFor="settings-limit-daily-output" className="text-xs text-text-muted mb-1 block">Limite quotidienne de sortie (tokens)</label>
              <input
                id="settings-limit-daily-output"
                type="number"
                value={limits.daily_output_limit}
                onChange={(e) => setLimits({ ...limits, daily_output_limit: parseInt(e.target.value) || 0 })}
                className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
            <div>
              <label htmlFor="settings-limit-budget" className="text-xs text-text-muted mb-1 block">Budget mensuel ({UNITE_COUT})</label>
              <p className="text-xs text-text-muted mb-1">
                Les tarifs des services d'IA sont publiés en dollars : ton
                budget et les coûts affichés sont donc exprimés en {UNITE_COUT}.
              </p>
              <input
                id="settings-limit-budget"
                type="number"
                step="0.01"
                value={limits.monthly_budget_eur}
                onChange={(e) => setLimits({ ...limits, monthly_budget_eur: parseFloat(e.target.value) || 0 })}
                className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
            <div>
              <label htmlFor="settings-limit-daily-budget" className="text-xs text-text-muted mb-1 block">Plafond du jour ({UNITE_COUT})</label>
              <input
                id="settings-limit-daily-budget"
                type="number"
                step="0.01"
                value={limits.daily_budget_usd ?? ''}
                onChange={(e) => setLimits({ ...limits, daily_budget_usd: parseFloat(e.target.value) || 0 })}
                className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
          </div>
          <div>
            <label htmlFor="settings-limit-warn" className="text-xs text-text-muted mb-1 block">Alerter à (% du budget)</label>
            <input
              id="settings-limit-warn"
              type="number"
              min="0"
              max="100"
              value={limits.warn_at_percentage}
              onChange={(e) => setLimits({ ...limits, warn_at_percentage: parseInt(e.target.value) || 80 })}
              className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring"
            />
          </div>
        </div>
      )}

      {/* Information */}
      <div className="p-3 bg-accent-cyan/10 border border-accent-cyan/20 rounded-md">
        <div className="flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 text-accent-cyan-ink mt-0.5" />
          <div className="text-sm text-accent-cyan-ink">
            <p className="font-medium">Indicateurs IA</p>
            <p className="text-xs text-accent-cyan-ink mt-1">
              THÉRÈSE détecte automatiquement quand l'IA n'est pas sûre de sa réponse et l'indique dans la conversation.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

const classeChamp = 'w-full min-w-0 rounded-md border border-bordure-champ bg-background px-2 py-2 text-sm text-text focus-visible:ring-2 focus-visible:ring-ring';

function ChampDuree({ nom, libelle, initial }: { nom: string; libelle: string; initial: number }) {
  const [duree, setDuree] = useState(initial);
  const minutes = Math.floor(duree / 60);
  const secondes = duree % 60;
  const repere = [minutes && `${minutes} min`, secondes && `${secondes} s`].filter(Boolean).join(' ');
  return (
    <label className="min-w-0 space-y-1">
      <span>{libelle}</span>
      <input
        type="number" min={20} step={1} required name={nom} aria-label={libelle}
        className={classeChamp} defaultValue={initial}
        onChange={(e) => setDuree(e.currentTarget.valueAsNumber)}
      />
      {Number.isInteger(duree) && duree > 0 && <span className="block text-text-muted">{repere}</span>}
    </label>
  );
}

function ReglagesDebat() {
  const [choix, setChoix] = useState<PlafondsDebat | null>(null);
  const [attente, setAttente] = useState(false);
  const [erreur, setErreur] = useState('');
  const [enregistre, setEnregistre] = useState(false);

  async function lire() {
    setAttente(true);
    setErreur('');
    try {
      setChoix(await lirePlafondsDebat());
    } catch {
      setErreur('Les plafonds du débat n’ont pas pu être lus.');
    } finally {
      setAttente(false);
    }
  }

  async function enregistrer(formulaire: HTMLFormElement) {
    if (attente) return;
    setEnregistre(false);
    const donnees = new FormData(formulaire);
    const montant = String(donnees.get('cout')).trim().replace(',', '.');
    if (!/^\d*\.?\d+$/.test(montant) || !Number.isFinite(Number(montant)) || Number(montant) <= 0) {
      setErreur('Indique un montant supérieur à zéro, par exemple 0,50 $.');
      return;
    }
    const durees = (mode: string) => ({
      duree_s: Number(donnees.get(`debat-${mode}`)),
      replique_s: Number(donnees.get(`replique-${mode}`)),
    });
    const cloud = durees('cloud');
    const local = durees('local');
    if ([cloud, local].some((d) => Object.values(d).some((n) => !Number.isSafeInteger(n) || n < 20))) {
      setErreur('Chaque durée doit être un nombre entier d’au moins 20 secondes.');
      return;
    }
    setAttente(true);
    setErreur('');
    try {
      setChoix(await enregistrerPlafondsDebat({ cloud: { ...cloud, plafond_usd: Number(montant) }, local }));
      setEnregistre(true);
    } catch {
      setErreur('L’enregistrement a échoué. Vérifie les valeurs et réessaie.');
    } finally {
      setAttente(false);
    }
  }

  return (
    <details className="border-t border-border pt-1 text-sm" onToggle={(e) => {
      if (e.currentTarget.open && !choix && !attente) void lire();
    }}>
      <summary className="min-h-9 cursor-pointer py-2 font-medium text-accent-cyan-ink">Plafonds du débat</summary>
      {!choix && attente && <p role="status">Lecture des plafonds…</p>}
      {choix && (
        <form
          noValidate className="space-y-3 pb-2"
          onChange={() => { setEnregistre(false); setErreur(''); }}
          onSubmit={(e) => { e.preventDefault(); void enregistrer(e.currentTarget); }}
        >
          {(['cloud', 'local'] as const).map((mode) => (
            <fieldset key={mode} disabled={attente} className="min-w-0 space-y-2">
              <legend className="font-semibold">{mode === 'cloud' ? 'Cloud' : 'Local, sans coût'}</legend>
              {mode === 'cloud' && (
                <label className="flex flex-wrap items-center justify-between gap-2">
                  Coût maximal du débat Cloud ($)
                  <input
                    name="cout" inputMode="decimal" required defaultValue={String(choix.cloud.plafond_usd).replace('.', ',')}
                    className={`${classeChamp} max-w-28`}
                  />
                </label>
              )}
              <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(100%,11rem),1fr))]">
                <ChampDuree nom={`debat-${mode}`} initial={choix[mode].duree_s}
                  libelle={`Durée du débat ${mode === 'cloud' ? 'Cloud' : 'local'} (s)`} />
                <ChampDuree nom={`replique-${mode}`} initial={choix[mode].replique_s}
                  libelle={`Durée par réplique ${mode === 'cloud' ? 'Cloud' : 'en local'} (s)`} />
              </div>
            </fieldset>
          ))}
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" aria-disabled={attente}>Enregistrer les plafonds</Button>
            {enregistre && <p role="status">Plafonds enregistrés pour le prochain débat.</p>}
            {erreur && <p role="alert" className="flex-1 basis-52 text-error">{erreur}</p>}
          </div>
        </form>
      )}
      {!choix && erreur && <>
        <p role="alert" className="text-error">{erreur}</p>
        <Button variant="ghost" onClick={() => void lire()}>Relire les plafonds</Button>
      </>}
    </details>
  );
}
