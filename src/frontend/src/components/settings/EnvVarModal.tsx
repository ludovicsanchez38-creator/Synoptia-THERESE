import { useState } from 'react';
import { motion } from 'framer-motion';
import { Eye, EyeOff, ExternalLink, AlertCircle, Check } from '../../lib/icones';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';

interface PresetMCP {
  id: string;
  name: string;
  description: string;
  category?: string;
  env_required?: string[];
  risk_level?: string;
  risk_warning?: string;
}

interface EnvVarModalProps {
  preset: PresetMCP;
  onSubmit: (envVars: Record<string, string>) => void;
  onCancel: () => void;
}

// Configuration de validation par variable d'environnement
const ENV_VAR_CONFIG: Record<string, {
  prefix?: string;
  consoleUrl: string;
  label: string;
}> = {
  // Google Workspace
  GOOGLE_OAUTH_CLIENT_ID: {
    consoleUrl: 'https://console.cloud.google.com/apis/credentials',
    label: 'Google OAuth - ID client',
  },
  GOOGLE_OAUTH_CLIENT_SECRET: {
    consoleUrl: 'https://console.cloud.google.com/apis/credentials',
    label: 'Google OAuth - Code secret du client',
  },
  // Productivite
  NOTION_API_KEY: {
    prefix: 'secret_',
    consoleUrl: 'https://www.notion.so/my-integrations',
    label: 'Notion Integration Token',
  },
  AIRTABLE_API_KEY: {
    prefix: 'pat',
    consoleUrl: 'https://airtable.com/create/tokens',
    label: 'Airtable Personal Access Token',
  },
  TODOIST_API_KEY: {
    consoleUrl: 'https://todoist.com/app/settings/integrations/developer',
    label: 'Todoist API Key',
  },
  // Recherche
  BRAVE_API_KEY: {
    consoleUrl: 'https://brave.com/search/api/',
    label: 'Brave Search API Key',
  },
  // Marketing
  BREVO_API_KEY: {
    prefix: 'xkeysib-',
    consoleUrl: 'https://app.brevo.com/settings/keys/api',
    label: 'Brevo API Key',
  },
  // CRM
  HUBSPOT_ACCESS_TOKEN: {
    consoleUrl: 'https://developers.hubspot.com/',
    label: 'HubSpot Access Token',
  },
  // Finance
  STRIPE_API_KEY: {
    prefix: 'sk_',
    consoleUrl: 'https://dashboard.stripe.com/apikeys',
    label: 'Stripe Secret Key',
  },
  // Communication
  WHATSAPP_API_TOKEN: {
    consoleUrl: 'https://developers.facebook.com/apps/',
    label: 'WhatsApp API Token',
  },
  WHATSAPP_PHONE_NUMBER_ID: {
    consoleUrl: 'https://developers.facebook.com/apps/',
    label: 'WhatsApp Phone Number ID',
  },
  WHATSAPP_BUSINESS_ACCOUNT_ID: {
    consoleUrl: 'https://developers.facebook.com/apps/',
    label: 'WhatsApp Business Account ID',
  },
  // Recherche (Tier A)
  PERPLEXITY_API_KEY: {
    prefix: 'pplx-',
    consoleUrl: 'https://www.perplexity.ai/settings/api',
    label: 'Perplexity API Key',
  },
  // LLM (DeepSeek)
  DEEPSEEK_API_KEY: {
    prefix: 'sk-',
    consoleUrl: 'https://platform.deepseek.com/api_keys',
    label: 'DeepSeek API Key',
  },
  SYNTHETIC_API_KEY: {
    consoleUrl: 'https://synthetic.new/',
    label: 'Clé API Synthetic',
  },
  // CRM (Tier A)
  PIPEDRIVE_API_TOKEN: {
    consoleUrl: 'https://app.pipedrive.com/settings/personal/api',
    label: 'Pipedrive API Token',
  },
  // Productivite (Tier A)
  TRELLO_API_KEY: {
    consoleUrl: 'https://trello.com/power-ups/admin',
    label: 'Trello API Key',
  },
  TRELLO_TOKEN: {
    consoleUrl: 'https://trello.com/power-ups/admin',
    label: 'Trello Token',
  },
  // Avance
  SLACK_BOT_TOKEN: {
    prefix: 'xoxb-',
    consoleUrl: 'https://api.slack.com/apps',
    label: 'Slack Bot Token',
  },
};

export function EnvVarModal({ preset, onSubmit, onCancel }: EnvVarModalProps) {
  const [envVars, setEnvVars] = useState<Record<string, string>>({});
  const [showValues, setShowValues] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  const envRequired = preset.env_required || [];

  // Vérifier si toutes les clés sont renseignées et valides
  const isValid = envRequired.every((envVar) => {
    const value = envVars[envVar];
    if (!value) return false;

    // Validation du préfixe si configuré
    const config = ENV_VAR_CONFIG[envVar];
    if (config?.prefix && !value.startsWith(config.prefix)) {
      return false;
    }

    return true;
  });

  function handleValueChange(envVar: string, value: string) {
    setEnvVars((prev) => ({ ...prev, [envVar]: value }));

    // Validation en temps réel
    const config = ENV_VAR_CONFIG[envVar];
    if (config?.prefix && value && !value.startsWith(config.prefix)) {
      setErrors((prev) => ({
        ...prev,
        [envVar]: `Doit commencer par "${config.prefix}"`,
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
      onSubmit(envVars);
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
          {preset.risk_warning && (preset.risk_level === 'high' || preset.risk_level === 'medium') && (
            <p className={`mt-2 text-sm ${preset.risk_level === 'high' ? 'text-error' : 'text-warning'}`}>
              {preset.risk_warning}
            </p>
          )}
        </div>

        {/* Info */}
        <div className="flex items-start gap-3 p-3 bg-accent-cyan/10 border border-accent-cyan/20 rounded-md mb-6">
          <AlertCircle className="w-5 h-5 text-accent-cyan-ink shrink-0 mt-0.5" />
          <div className="text-sm text-text-muted">
            <p>Ce serveur nécessite des clés API pour fonctionner.</p>
            <p className="mt-1">Tes clés seront chiffrées et stockées localement.</p>
          </div>
        </div>

        {/* Env Vars Inputs */}
        <div className="space-y-4 mb-6">
          {envRequired.map((envVar) => {
            const config = ENV_VAR_CONFIG[envVar] || {
              consoleUrl: '',
              label: envVar,
            };
            const value = envVars[envVar] || '';
            const show = showValues[envVar] || false;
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
                    placeholder={config.prefix ? `${config.prefix}...` : 'Entre la clé API'}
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
                    {hasValue && (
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
