// Onglet Performance - Paramètres THÉRÈSE
// Métriques streaming, gestion mémoire, économie d'énergie (US-PERF-01 à US-PERF-05)

import { useState, useEffect } from 'react';
import { Check, AlertCircle, Gauge } from '../../lib/icones';
import { Button } from '../ui/Button';
import * as api from '../../services/api';
import { Spinner } from '../ui/Spinner';

export function PerformanceTab() {
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<api.PerformanceStatus | null>(null);
  const [cleaningUp, setCleaningUp] = useState(false);

  useEffect(() => {
    loadStatus();
  }, []);

  async function loadStatus() {
    setLoading(true);
    try {
      const data = await api.getPerformanceStatus();
      setStatus(data);
    } catch (err) {
      console.error('Échec du chargement du statut performance:', err);
    } finally {
      setLoading(false);
    }
  }

  async function handleCleanup() {
    setCleaningUp(true);
    try {
      await api.triggerMemoryCleanup();
      await loadStatus();
    } catch (err) {
      console.error('Échec du nettoyage:', err);
    } finally {
      setCleaningUp(false);
    }
  }

  async function handleToggleBatterySaver() {
    if (!status) return;
    try {
      const newEnabled = !status.power.battery_saver_mode;
      await api.setBatterySaver(newEnabled);
      await loadStatus();
    } catch (err) {
      console.error('Échec du changement mode économie:', err);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-32">
        <Spinner taille="zone" className="text-accent-cyan-ink" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* En-tête */}
      <div className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
          <Gauge className="w-5 h-5 text-accent" />
        </div>
        <div>
          <h3 className="font-medium text-text">Performances</h3>
          <p className="text-xs text-text-muted">
            Monitoring et optimisation
          </p>
        </div>
      </div>

      {/* Métriques streaming (US-PERF-01) */}
      {status?.streaming && (
        <div className="space-y-3">
          <h4 className="text-sm font-medium text-text">Temps de réponse</h4>
          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-2xl font-bold text-text">
                {status.streaming.avg_first_token_ms?.toFixed(0) || '-'} ms
              </p>
              <p className="text-xs text-text-muted">Premier token (moyenne)</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-2xl font-bold text-text">
                {status.streaming.p95_first_token_ms?.toFixed(0) || '-'} ms
              </p>
              <p className="text-xs text-text-muted">Premier token (P95)</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-2xl font-bold text-text">{status.streaming.total_requests}</p>
              <p className="text-xs text-text-muted">Requêtes totales</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-2xl font-bold text-text">
                {status.streaming.tokens_measured
                  ? (status.streaming.total_tokens?.toLocaleString('fr-FR') || 0)
                  : '—'}
              </p>
              <p className="text-xs text-text-muted">
                {status.streaming.tokens_measured ? 'Tokens mesurés' : 'Tokens non mesurés'}
              </p>
            </div>
          </div>
          {/* Statut SLA — Revue 30/08 : sans échantillon, 0 < 2s n'est pas un respect. */}
          <div className={`flex items-center gap-2 px-3 py-2 rounded-md ${
            status.streaming.meets_sla === true
              ? 'bg-[var(--color-success-tint)] border border-success/40'
              : status.streaming.meets_sla === false
                ? 'bg-[var(--color-warning-tint)] border border-warning/40'
                : 'bg-background/40 border border-border/30'
          }`}>
            {status.streaming.meets_sla === true ? (
              <>
                <Check className="w-4 h-4 text-success" />
                <span className="text-sm text-success">SLA respecté ({"<"} 2s)</span>
              </>
            ) : status.streaming.meets_sla === false ? (
              <>
                <AlertCircle className="w-4 h-4 text-warning" />
                <span className="text-sm text-warning">SLA non respecté ({">"} 2s)</span>
              </>
            ) : (
              <>
                <AlertCircle className="w-4 h-4 text-text-muted" />
                <span className="text-sm text-text-muted">SLA non mesuré</span>
              </>
            )}
          </div>
        </div>
      )}

      {/* Gestion mémoire (US-PERF-03) */}
      {status?.memory && (
        <div className="space-y-3 pt-4 border-t border-border/30">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-medium text-text">Mémoire</h4>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleCleanup}
              disabled={cleaningUp}
            >
              {cleaningUp ? (
                <Spinner taille="bouton" />
              ) : (
                'Nettoyer'
              )}
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-2xl font-bold text-text">
                {status.memory.uptime_hours.toFixed(1)}h
              </p>
              <p className="text-xs text-text-muted">Uptime</p>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-2xl font-bold text-text">
                {status.memory.last_cleanup_ago_minutes.toFixed(0)} min
              </p>
              <p className="text-xs text-text-muted">Dernier nettoyage</p>
            </div>
          </div>
        </div>
      )}

      {/* Économie d'énergie (US-PERF-05) */}
      {status?.power && (
        <div className="space-y-3 pt-4 border-t border-border/30">
          <div className="flex items-center justify-between">
            <div>
              <h4 id="mode-economie-energie" className="text-sm font-medium text-text">Mode économie d'énergie</h4>
              <p className="text-xs text-text-muted">
                Réduit les vérifications et animations pour économiser la batterie
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={status.power.battery_saver_mode}
              aria-labelledby="mode-economie-energie"
              onClick={handleToggleBatterySaver}
              className={`relative w-11 h-6 rounded-full transition-colors ${
                status.power.battery_saver_mode ? 'bg-accent' : 'bg-border'
              }`}
            >
              <span
                className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-ink-on-fill transition-transform ${
                  status.power.battery_saver_mode ? 'translate-x-5' : 'translate-x-0'
                }`}
              />
            </button>
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="p-2 bg-background/40 rounded-sm border border-border/30">
              <span className="text-text-muted">Health check : </span>
              <span className="text-text">{status.power.health_check_interval}s</span>
            </div>
            <div className="p-2 bg-background/40 rounded-sm border border-border/30">
              <span className="text-text-muted">Animations : </span>
              <span className="text-text">{status.power.reduce_animations ? 'Réduites' : 'Normales'}</span>
            </div>
          </div>
        </div>
      )}

      {/* Nombre de conversations réellement présentes dans l'index. */}
      {status?.search_index?.indexed_conversations !== undefined && (
        <div className="pt-4 border-t border-border/30">
          <div className="p-3 bg-background/40 rounded-md border border-border/30">
            <p className="text-2xl font-bold text-text">{status.search_index.indexed_conversations}</p>
            <p className="text-xs text-text-muted">Conversations indexées</p>
          </div>
        </div>
      )}
    </div>
  );
}
