// Onglet Services - Paramètres THÉRÈSE
// Génération d'images, transcription vocale, recherche web, extraction auto
// Extrait de LLMTab pour alléger la navigation

import { Check, AlertCircle, Eye, EyeOff, Mic, Image as ImageIcon, Globe, Sparkles } from 'lucide-react';
import { Button } from '../ui/Button';
import { IMAGE_PROVIDERS } from './LLMTab';
import { ExportProfileSection } from './ExportProfileSection';
import { VariablesSection } from './VariablesSection';
import { handleRovingFocus } from '../../lib/rovingFocus';
import { EmailAccountsSection } from './EmailAccountsSection';
import { CalDAVSection } from './CalDAVSection';
import { Spinner } from '../ui/Spinner';
import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';

export interface ServicesTabProps {
  // Clés API (pour vérifier si configurées)
  apiKeys: Record<string, boolean>;
  /** B-526 : visibilité par identifiant de clé (openai_image, gemini_image, fal, groq). */
  clesVisibles: Record<string, boolean>;
  basculerCle: (id: string) => void;
  error: string | null;
  setError: (v: string | null) => void;
  // Génération d'images
  selectedImageProvider: string;
  onSelectImageProvider: (provider: string) => void;
  imageKeyInputs: Record<string, string>;
  setImageKeyInputs: (v: Record<string, string> | ((prev: Record<string, string>) => Record<string, string>)) => void;
  imageKeySaving: string | null;
  imageKeySaved: string | null;
  onSaveImageKey: (apiKeyId: 'openai_image' | 'gemini_image' | 'fal') => void;
  // Transcription vocale Groq
  hasGroqKey: boolean;
  groqKeyInput: string;
  setGroqKeyInput: (v: string) => void;
  groqSaving: boolean;
  groqSaved: boolean;
  onSaveGroqKey: () => void;
  // Recherche web
  webSearchEnabled: boolean;
  webSearchLoading: boolean;
  onToggleWebSearch: () => void;
  // Brave Search
  hasBraveKey: boolean;
  braveKeyInput: string;
  setBraveKeyInput: (v: string) => void;
  braveSaving: boolean;
  braveSaved: boolean;
  onSaveBraveKey: () => void;
  // Extraction automatique
  autoExtractEntities: boolean;
  onToggleAutoExtract: () => void;
}

export function ServicesTab({
  apiKeys,
  clesVisibles,
  basculerCle,
  error,
  setError,
  selectedImageProvider,
  onSelectImageProvider,
  imageKeyInputs,
  setImageKeyInputs,
  imageKeySaving,
  imageKeySaved,
  onSaveImageKey,
  hasGroqKey,
  groqKeyInput,
  setGroqKeyInput,
  groqSaving,
  groqSaved,
  onSaveGroqKey,
  webSearchEnabled,
  webSearchLoading,
  onToggleWebSearch,
  hasBraveKey,
  braveKeyInput,
  setBraveKeyInput,
  braveSaving,
  braveSaved,
  onSaveBraveKey,
  autoExtractEntities,
  onToggleAutoExtract,
}: ServicesTabProps) {
  function ouvrirConnexionAgenda(service: 'gmail' | 'microsoft') {
    demanderLaConnexionEmail(service);
    useNavigationStore.getState().setView('email');
    usePanelStore.getState().closeSettings();
  }

  return (
    <div className="space-y-6">
      {error && (
        <div role="alert" className="rounded-md border border-error/40 bg-[var(--color-error-tint)] p-3 text-sm text-error">
          {error}
        </div>
      )}
      {/* Chantier 5 : profil des exports Word (Atelier + conversations) */}
      <ExportProfileSection />
      <VariablesSection />

      {/* Génération d'images */}
      <EmailAccountsSection />

      <section aria-labelledby="settings-agendas-title" className="space-y-3">
        <h3 id="settings-agendas-title" tabIndex={-1} className="font-semibold text-text">Brancher un agenda</h3>
        <p className="text-sm text-text-muted">
          Outlook et Google Agenda utilisent le même compte que le courrier. Pour iCloud ou Nextcloud, utilise CalDAV.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => ouvrirConnexionAgenda('microsoft')}>Connecter Outlook</Button>
          <Button variant="secondary" size="sm" onClick={() => ouvrirConnexionAgenda('gmail')}>Connecter Google Agenda</Button>
        </div>
        <CalDAVSection />
      </section>

      <div className="space-y-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-sm bg-domaine-prospects-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
            <ImageIcon className="w-5 h-5 text-agent-purple" />
          </div>
          <div>
            <h3 className="font-medium text-text">Génération d'images</h3>
            <p className="text-xs text-text-muted">
              Clés API dédiées pour la génération d'images
            </p>
          </div>
        </div>

        <div className="space-y-4" role="radiogroup" aria-label="Fournisseur de génération d’images">
          {IMAGE_PROVIDERS.map((provider) => {
            const hasImageKey = apiKeys[provider.apiKeyId] === true;
            const keyInput = imageKeyInputs[provider.apiKeyId] || '';
            const isSaving = imageKeySaving === provider.apiKeyId;
            const isSaved = imageKeySaved === provider.apiKeyId;

            return (
              <div key={provider.id} className="space-y-2">
                <button
                  type="button"
                  role="radio"
                  aria-checked={selectedImageProvider === provider.id}
                  tabIndex={selectedImageProvider === provider.id ? 0 : -1}
                  onClick={() => onSelectImageProvider(provider.id)}
                  onKeyDown={(event) => handleRovingFocus(event, '[role="radio"]', 'vertical')}
                  className={`w-full flex items-center gap-3 p-3 rounded-md border transition-all text-left ${
                    selectedImageProvider === provider.id
                      ? 'bg-accent-cyan/10 border-accent-cyan/50'
                      : 'bg-background/40 border-border/50 hover:border-border'
                  }`}
                >
                  <div
                    className={`w-4 h-4 rounded-full border-2 flex items-center justify-center shrink-0 ${
                      selectedImageProvider === provider.id
                        ? 'border-accent-cyan bg-accent-cyan'
                        : 'border-border'
                    }`}
                  >
                    {selectedImageProvider === provider.id && (
                      <div className="w-1.5 h-1.5 rounded-full bg-background" />
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-text">{provider.name}</span>
                      {hasImageKey ? (
                        <span className="px-1.5 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-success-tint)] text-success">
                          Clé OK
                        </span>
                      ) : (
                        <span className="px-1.5 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-warning-tint)] text-warning">
                          Clé requise
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-text-muted mt-0.5">{provider.description}</p>
                  </div>
                </button>

                <div className="pl-7 space-y-2">
                  <div className="flex gap-2">
                    <div className="relative flex-1">
                      <label htmlFor={`settings-image-key-${provider.apiKeyId}`} className="sr-only">Clé API {provider.keyName}</label>
                      <input
                        id={`settings-image-key-${provider.apiKeyId}`}
                        type={clesVisibles[provider.apiKeyId] ? 'text' : 'password'}
                        value={keyInput}
                        onChange={(e) => {
                          setImageKeyInputs(prev => ({ ...prev, [provider.apiKeyId]: e.target.value }));
                          setError(null);
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && keyInput.trim()) {
                            onSaveImageKey(provider.apiKeyId);
                          }
                        }}
                        placeholder={provider.keyPlaceholder}
                        className="w-full px-3 py-2 pr-10 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring transition-colors font-mono"
                      />
                      <button
                        type="button"
                        onClick={() => basculerCle(provider.apiKeyId)}
                        aria-label={clesVisibles[provider.apiKeyId] ? `Masquer la clé API ${provider.keyName}` : `Afficher la clé API ${provider.keyName}`}
                        aria-pressed={clesVisibles[provider.apiKeyId]}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-text-muted hover:text-text transition-colors"
                      >
                        {clesVisibles[provider.apiKeyId] ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                    <Button
                      variant="primary"
                      onClick={() => onSaveImageKey(provider.apiKeyId)}
                      disabled={isSaving || !keyInput.trim()}
                    >
                      {isSaving ? <Spinner taille="bouton" /> : 'Sauver'}
                    </Button>
                  </div>

                  {isSaved && (
                    <p role="status" className="text-sm text-success flex items-center gap-1">
                      <Check className="w-3 h-3" />
                      Clé enregistrée
                    </p>
                  )}

                  <p className="text-xs text-text-muted">
                    Obtiens ta clé sur{' '}
                    <a href={provider.consoleUrl} target="_blank" rel="noopener noreferrer" className="text-accent-cyan-ink hover:underline">
                      {new URL(provider.consoleUrl).hostname}
                    </a>
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Transcription vocale Groq */}
      <div className="space-y-3 pt-4 border-t border-border/30">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-sm bg-domaine-factures-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
            <Mic className="w-5 h-5 text-accent-magenta-ink" />
          </div>
          <div>
            <h3 className="font-medium text-text">Transcription vocale</h3>
            <p className="text-xs text-text-muted">
              Transcription audio via Groq (whisper-large-v3-turbo, cloud)
            </p>
          </div>
        </div>

        {hasGroqKey ? (
          <div className="flex items-center gap-2 px-3 py-2 bg-[var(--color-success-tint)] border border-success/40 rounded-md">
            <Check className="w-4 h-4 text-success" />
            <span className="text-sm text-success">Dictée vocale active</span>
          </div>
        ) : (
          <div className="flex items-center gap-2 px-3 py-2 bg-[var(--color-warning-tint)] border border-warning/40 rounded-md">
            <AlertCircle className="w-4 h-4 text-warning" />
            <span className="text-sm text-warning">Dictée vocale désactivée</span>
          </div>
        )}

        <div className="space-y-2">
          <div className="flex gap-2">
            <div className="relative flex-1">
              <label htmlFor="settings-groq-key" className="sr-only">Clé API Groq</label>
              <input
                id="settings-groq-key"
                type={clesVisibles.groq ? 'text' : 'password'}
                value={groqKeyInput}
                onChange={(e) => {
                  setGroqKeyInput(e.target.value);
                  setError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && groqKeyInput.trim()) {
                    onSaveGroqKey();
                  }
                }}
                placeholder="gsk_..."
                className="w-full px-3 py-2 pr-10 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring transition-colors font-mono"
              />
              <button
                type="button"
                onClick={() => basculerCle('groq')}
                aria-label={clesVisibles.groq ? 'Masquer la clé API Groq' : 'Afficher la clé API Groq'}
                aria-pressed={clesVisibles.groq}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-text-muted hover:text-text transition-colors"
              >
                {clesVisibles.groq ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <Button variant="primary" onClick={onSaveGroqKey} disabled={groqSaving || !groqKeyInput.trim()}>
              {groqSaving ? <Spinner taille="bouton" /> : 'Sauver'}
            </Button>
          </div>

          {groqSaved && (
            <p role="status" className="text-sm text-success flex items-center gap-1">
              <Check className="w-3 h-3" />
              Clé Groq enregistrée
            </p>
          )}

          <p className="text-xs text-text-muted">
            Obtiens ta clé sur{' '}
            <a href="https://console.groq.com/keys" target="_blank" rel="noopener noreferrer" className="text-accent-cyan-ink hover:underline">
              console.groq.com
            </a>
            {' '}- gratuit jusqu'à un certain volume, puis payant
          </p>
        </div>
      </div>

      {/* Recherche Web */}
      <div className="space-y-3 pt-4 border-t border-border/30">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
            <Globe className="w-5 h-5 text-accent" />
          </div>
          <div className="flex-1">
            <h3 className="font-medium text-text">Recherche Web</h3>
            <p className="text-xs text-text-muted">
              Permet aux LLMs de chercher sur le web
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-label="Activer la recherche Web"
            aria-checked={webSearchEnabled}
            onClick={onToggleWebSearch}
            disabled={webSearchLoading}
            className={`relative w-12 h-6 rounded-full transition-colors ${
              webSearchEnabled ? 'bg-accent-cyan' : 'bg-surface-elevated'
            } ${webSearchLoading ? 'opacity-50' : ''}`}
          >
            <span
              className={`absolute top-1 left-1 w-4 h-4 rounded-full bg-ink-on-fill shadow transition-transform ${
                webSearchEnabled ? 'translate-x-6' : 'translate-x-0'
              }`}
            />
          </button>
        </div>

        {/* Brave Search (optionnel) */}
        <div className="ml-[52px] space-y-2">
          <div className="flex items-center gap-2">
            <p className="text-xs text-text-muted flex-1">
              <strong>Brave Search</strong> (optionnel) -{' '}
              <button
                onClick={async () => {
                  try {
                    const { open } = await import('@tauri-apps/plugin-shell');
                    await open('https://brave.com/search/api/');
                  } catch {
                    window.open('https://brave.com/search/api/', '_blank');
                  }
                }}
                className="text-accent-cyan-ink hover:underline cursor-pointer bg-transparent border-none p-0 text-sm"
              >
                Obtenir une clé API
              </button>
            </p>
            {hasBraveKey && (
              <span className="flex items-center gap-1 text-xs text-success">
                <Check className="w-3 h-3" /> OK
              </span>
            )}
          </div>
          <div className="flex gap-2">
            <input
              aria-label="Clé API Brave Search"
              type="password"
              value={braveKeyInput}
              onChange={(e) => setBraveKeyInput(e.target.value)}
              placeholder="BSA..."
              className="flex-1 px-3 py-1.5 rounded-md bg-surface border border-border text-sm text-text placeholder:text-text-muted focus:outline-none focus:border-accent-cyan/50"
            />
            <Button variant="primary" size="sm" onClick={onSaveBraveKey} disabled={braveSaving || !braveKeyInput.trim()} className="text-sm px-3">
              {braveSaving ? <Spinner taille="ligne" /> : braveSaved ? <Check className="w-3 h-3" /> : 'Sauver'}
            </Button>
            {braveSaved && <span role="status" className="sr-only">Clé Brave Search sauvegardée.</span>}
          </div>
        </div>
      </div>

      {/* Extraction automatique */}
      <div className="pt-4 border-t border-border/30">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
            <Sparkles className="w-5 h-5 text-accent" />
          </div>
          <div className="flex-1">
            <h3 className="font-medium text-text">Extraction automatique</h3>
            <p className="text-xs text-text-muted">
              Extraire contacts et projets des conversations
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-label="Activer l’extraction automatique"
            aria-checked={autoExtractEntities}
            onClick={onToggleAutoExtract}
            className={`w-12 h-6 rounded-full p-1 transition-colors ${
              autoExtractEntities ? 'bg-accent' : 'bg-border'
            }`}
          >
            <div
              className={`w-4 h-4 rounded-full bg-ink-on-fill transition-transform ${
                autoExtractEntities ? 'translate-x-6' : ''
              }`}
            />
          </button>
        </div>
      </div>
    </div>
  );
}
