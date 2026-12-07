import { useState } from 'react';
import { motion } from 'framer-motion';
import { Eye, EyeOff, ExternalLink, AlertCircle, Check } from '../../lib/icones';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { ENV_VAR_CONFIG, erreurVariable, type ConfigVariable } from './variablesConnecteurs';
import type { MCPPresetVariante } from '../../services/api/mcp';

interface PresetMCP {
  id: string;
  name: string;
  description: string;
  category?: string;
  env_required?: string[];
  risk_level?: string;
  risk_warning?: string;
  prerequis?: string;
  variantes?: MCPPresetVariante[];
}

interface EnvVarModalProps {
  preset: PresetMCP;
  /** `variante` : l'identifiant du choix fait dans la fenêtre, s'il y en a un. */
  onSubmit: (envVars: Record<string, string>, variante?: string) => void;
  onCancel: () => void;
}

export function EnvVarModal({ preset, onSubmit, onCancel }: EnvVarModalProps) {
  const [envVars, setEnvVars] = useState<Record<string, string>>({});
  const [showValues, setShowValues] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  // Lot odoo3 : un préréglage peut proposer un choix (Odoo avec ou sans le
  // module). Le premier choix reprend les réglages d'avant.
  const variantes = preset.variantes ?? [];
  const [varianteId, setVarianteId] = useState<string | undefined>(variantes[0]?.id);
  const variante = variantes.find((v) => v.id === varianteId);
  const envRequired = variante?.env_required ?? preset.env_required ?? [];
  const prerequis = variante ? variante.prerequis : preset.prerequis;
  const risque = variante?.risk_warning ?? preset.risk_warning;

  // Vérifier si toutes les clés sont renseignées et valides. Une valeur
  // faite d'espaces ne compte pas (0.91 : le moteur la refuse aussi).
  const isValid = envRequired.every((envVar) => {
    const value = (envVars[envVar] || '').trim();
    return Boolean(value) && !erreurVariable(envVar, value);
  });

  function handleValueChange(envVar: string, value: string) {
    setEnvVars((prev) => ({ ...prev, [envVar]: value }));

    // Validation en temps réel (préfixe, ou forme propre au réglage)
    const erreur = erreurVariable(envVar, value);
    if (erreur) {
      setErrors((prev) => ({
        ...prev,
        [envVar]: erreur,
      }));
    } else {
      setErrors((prev) => {
        const newErrors = { ...prev };
        delete newErrors[envVar];
        return newErrors;
      });
    }
  }

  function toggleShowValue(envVar: string) {
    setShowValues((prev) => ({ ...prev, [envVar]: !prev[envVar] }));
  }

  function handleSubmit() {
    if (isValid) {
      // Les espaces d'un copier-coller ne partent pas au connecteur.
      const valeurs = Object.fromEntries(
        envRequired.map((envVar) => [envVar, (envVars[envVar] || '').trim()]),
      );
      if (variante) onSubmit(valeurs, variante.id);
      else onSubmit(valeurs);
    }
  }

  return (
    <DialogShell open={true} onClose={onCancel} ariaLabel={`Configuration ${preset.name}`}>
      <motion.div
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        exit={{ opacity: 0, scale: 0.95 }}
        className="bg-surface border border-border rounded-md p-6 max-w-lg w-full shadow-2xl max-h-[80vh] overflow-y-auto"
      >
        {/* Header */}
        <div className="mb-6">
          <h3 className="text-lg font-semibold text-text mb-1">
            Configuration {preset.name}
          </h3>
          <p className="text-sm text-text-muted">{preset.description}</p>
          {/* B-1193 : le risque du connecteur, avant de saisir ses clés. */}
          {risque && (preset.risk_level === 'high' || preset.risk_level === 'medium') && (
            <p className={`mt-2 text-sm ${preset.risk_level === 'high' ? 'text-error' : 'text-warning'}`}>
              {risque}
            </p>
          )}
        </div>

        {variantes.length > 0 && (
          <fieldset className="mb-4">
            <legend className="text-sm font-medium text-text mb-2">Ton Odoo</legend>
            <div className="space-y-2">
              {variantes.map((v) => (
                <label key={v.id} className="flex items-start gap-2 text-sm text-text cursor-pointer">
                  <input
                    type="radio"
                    name={`variante-${preset.id}`}
                    value={v.id}
                    checked={varianteId === v.id}
                    onChange={() => setVarianteId(v.id)}
                    className="mt-1"
                  />
                  <span>{v.libelle}</span>
                </label>
              ))}
            </div>
            {variante?.explication && (
              <p className="mt-2 text-sm text-text-muted">{variante.explication}</p>
            )}
          </fieldset>
        )}

        {/* Info */}
        <div className="flex items-start gap-3 p-3 bg-accent-cyan/10 border border-accent-cyan/20 rounded-md mb-6">
          <AlertCircle className="w-5 h-5 text-accent-cyan-ink shrink-0 mt-0.5" />
          <div className="text-sm text-text-muted">
            {/* Lot odoo2 : ce qu'il faut côté service, lu avant de coller la clé. */}
            <p>{prerequis ?? 'Ce serveur nécessite des clés API pour fonctionner.'}</p>
            {/* Lot odoo3 : ce que THÉRÈSE verra réellement, avant la clé. */}
            {variante?.droits && <p className="mt-1">{variante.droits}</p>}
            <p className="mt-1">Tes clés seront chiffrées et stockées localement.</p>
          </div>
        </div>

        {/* Env Vars Inputs */}
        <div className="space-y-4 mb-6">
          {envRequired.map((envVar) => {
            const config: ConfigVariable = ENV_VAR_CONFIG[envVar] || {
              consoleUrl: '',
              label: envVar,
            };
            const value = envVars[envVar] || '';
            // 0.91 : une adresse ou un nom de base se lit en clair.
            const secret = config.secret !== false;
            const show = !secret || showValues[envVar] || false;
            const error = errors[envVar];
            const hasValue = !!value;
            const isValidValue = hasValue && !error;

            return (
              <div key={envVar}>
                <div className="flex items-center justify-between mb-2">
                  <label className="text-sm font-medium text-text">
                    {config.label}
                  </label>
                  {config.consoleUrl && (
                    <a
                      href={config.consoleUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-sm text-accent-cyan-ink hover:underline flex items-center gap-1"
                    >
                      Obtenir une clé
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>

                <div className="relative">
                  <input aria-label={`Valeur de ${config.label}`}
                    type={show ? 'text' : 'password'}
                    value={value}
                    onChange={(e) => handleValueChange(envVar, e.target.value)}
                    placeholder={config.placeholder ?? (config.prefix ? `${config.prefix}...` : 'Entre la clé API')}
                    className={`w-full px-3 py-2 pr-20 bg-background/60 border rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 ${
                      error
                        ? 'border-error/40 focus:ring-error/50'
                        : isValidValue
                        ? 'border-success/40 focus:ring-agent-green/50'
                        : 'border-border/50 focus:ring-ring/50'
                    }`}
                  />

                  <div className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center gap-1">
                    {/* Indicateur de validation */}
                    {isValidValue && (
                      <Check className="w-4 h-4 text-success" />
                    )}
                    {error && (
                      <AlertCircle className="w-4 h-4 text-error" />
                    )}

                    {/* Toggle show/hide */}
                    {hasValue && secret && (
                      <button
                        type="button"
                        onClick={() => toggleShowValue(envVar)}
                        aria-label={`Afficher la valeur de ${config.label}`}
                        aria-pressed={show}
                        className="p-1 hover:bg-border/30 rounded-sm transition-colors"
                      >
                        {show ? (
                          <EyeOff className="w-4 h-4 text-text-muted" />
                        ) : (
                          <Eye className="w-4 h-4 text-text-muted" />
                        )}
                      </button>
                    )}
                  </div>
                </div>

                {/* Error message */}
                {error && (
                  <p role="alert" className="text-xs text-error mt-1">{error}</p>
                )}

                {/* Hint */}
                {config.prefix && !error && (
                  <p className="text-xs text-text-muted mt-1">
                    Format attendu : {config.prefix}...
                  </p>
                )}
                {config.aide && (
                  <p className="text-xs text-text-muted mt-1">{config.aide}</p>
                )}
              </div>
            );
          })}
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-4 border-t border-border/30">
          <Button variant="ghost" size="sm" onClick={onCancel}>
            Annuler
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={handleSubmit}
            disabled={!isValid}
          >
            Installer
          </Button>
        </div>
      </motion.div>
    </DialogShell>
  );
}
