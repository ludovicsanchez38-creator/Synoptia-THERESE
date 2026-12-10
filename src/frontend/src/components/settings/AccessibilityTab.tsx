// Onglet Accessibilité (A11Y) - Paramètres THÉRÈSE
// Animations réduites, taille de police, contraste élevé, raccourcis clavier

import { Accessibility, Sun, Moon } from '../../lib/icones';
import { useAccessibilityStore } from '../../stores/accessibilityStore';
import { handleRovingFocus } from '../../lib/rovingFocus';
import { RACCOURCIS_PENDANT_LA_SAISIE, descriptionDuRaccourci, TOUCHES_DICTEE_CHAT } from '../../lib/raccourcisAnnonces';
import { ModulesAffiches } from './ModulesAffiches';

export function AccessibilityTab() {
  const mod = navigator.platform.toUpperCase().indexOf('MAC') >= 0 ? '⌘' : 'Ctrl';
  const {
    reduceMotion,
    setReduceMotion,
    fontSize,
    setFontSize,
    highContrast,
    setHighContrast,
    showKeyboardHints,
    setShowKeyboardHints,
    theme,
    setTheme,
  } = useAccessibilityStore();

  return (
    <div className="space-y-6">
      {/* En-tête */}
      <div className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
          <Accessibility className="w-5 h-5 text-accent" />
        </div>
        <div>
          <h3 className="font-medium text-text">Accessibilité</h3>
          <p className="text-xs text-text-muted">
            Personnalise l'interface selon tes besoins
          </p>
        </div>
      </div>

      <ModulesAffiches />

      {/* Thème clair / sombre (Refonte DA) */}
      <div className="space-y-2">
        <label className="text-sm font-medium text-text">Apparence</label>
        <p className="text-xs text-text-muted">Clair (Équilibre) par défaut, ou sombre (Signature)</p>
        <div className="flex gap-2" role="radiogroup" aria-label="Thème de l'interface">
          {([
            { v: 'light' as const, label: 'Clair', Icon: Sun },
            { v: 'dark' as const, label: 'Sombre', Icon: Moon },
          ]).map(({ v, label, Icon }) => (
            <button
              key={v}
              role="radio"
              aria-checked={theme === v}
              tabIndex={theme === v ? 0 : -1}
              onClick={() => setTheme(v)}
              onKeyDown={(event) => handleRovingFocus(event, '[role="radio"]', 'horizontal')}
              className={`flex-1 py-2 px-3 rounded-md border text-sm transition-colors flex items-center justify-center gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                theme === v
                  ? 'bg-accent-tint border-accent-cyan text-accent-cyan-ink'
                  : 'bg-background/40 border-border/30 text-text-muted hover:border-border'
              }`}
            >
              <Icon className="w-4 h-4" />
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Réduire les animations (US-A11Y-04) */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div>
            <label htmlFor="reduce-motion" className="text-sm font-medium text-text">
              Réduire les animations
            </label>
            <p className="text-xs text-text-muted">
              Désactive les animations pour les utilisateurs photosensibles
            </p>
          </div>
          <button
            id="reduce-motion"
            role="switch"
            aria-checked={reduceMotion}
            onClick={() => setReduceMotion(!reduceMotion)}
            className={`relative w-11 h-6 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background ${
              reduceMotion ? 'bg-accent' : 'bg-border'
            }`}
          >
            <span
              className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-ink-on-fill transition-transform ${
                reduceMotion ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>
      </div>

      {/* Taille de police */}
      <div className="space-y-2">
        <label className="text-sm font-medium text-text">Taille de police</label>
        <div className="flex gap-2" role="radiogroup" aria-label="Taille de police">
          {(['small', 'medium', 'large'] as const).map((size) => (
            <button
              key={size}
              role="radio"
              aria-checked={fontSize === size}
              tabIndex={fontSize === size ? 0 : -1}
              onClick={() => setFontSize(size)}
              onKeyDown={(event) => handleRovingFocus(event, '[role="radio"]', 'horizontal')}
              className={`flex-1 py-2 px-3 rounded-md border text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                fontSize === size
                  ? 'bg-accent-tint border-accent-cyan text-accent-cyan-ink'
                  : 'bg-background/40 border-border/30 text-text-muted hover:border-border'
              }`}
            >
              {size === 'small' ? 'Petite' : size === 'medium' ? 'Moyenne' : 'Grande'}
            </button>
          ))}
        </div>
      </div>

      {highContrast && (
        <p className="text-xs text-warning" role="status">
          Contraste élevé actif : il impose un fond noir et prend le pas sur le thème choisi ci-dessus, qui s'appliquera de nouveau une fois le contraste élevé désactivé.
        </p>
      )}

      {/* Contraste élevé (US-A11Y-03) */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div>
            <label htmlFor="high-contrast" className="text-sm font-medium text-text">
              Contraste élevé
            </label>
            <p className="text-xs text-text-muted">
              Augmente le contraste pour une meilleure lisibilité
            </p>
          </div>
          <button
            id="high-contrast"
            role="switch"
            aria-checked={highContrast}
            onClick={() => setHighContrast(!highContrast)}
            className={`relative w-11 h-6 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background ${
              highContrast ? 'bg-accent' : 'bg-border'
            }`}
          >
            <span
              className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-ink-on-fill transition-transform ${
                highContrast ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>
      </div>

      {/* Raccourcis clavier (US-A11Y-01, US-A11Y-05) */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div>
            <label htmlFor="keyboard-hints" className="text-sm font-medium text-text">
              Afficher les raccourcis clavier
            </label>
            <p className="text-xs text-text-muted">
              Affiche les indications de raccourcis dans l'interface
            </p>
          </div>
          <button
            id="keyboard-hints"
            role="switch"
            aria-checked={showKeyboardHints}
            onClick={() => setShowKeyboardHints(!showKeyboardHints)}
            className={`relative w-11 h-6 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background ${
              showKeyboardHints ? 'bg-accent' : 'bg-border'
            }`}
          >
            <span
              className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-ink-on-fill transition-transform ${
                showKeyboardHints ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>
      </div>

      {/* Boîte d'information */}
      <div className="p-3 bg-accent-cyan/10 border border-accent-cyan/20 rounded-md">
        <div className="flex items-start gap-2">
          <Accessibility className="w-4 h-4 text-accent-cyan-ink mt-0.5" />
          <div className="text-sm text-accent-cyan-ink">
            <p className="font-medium">Raccourcis clavier disponibles</p>
            <ul className="mt-1 text-xs space-y-0.5 text-accent-cyan-ink">
              {/* B-1376 : mêmes noms que la fenêtre des raccourcis (⌘M ouvre Contacts). */}
              {/* P-124 : ⌘N, le raccourci le plus courant, y figure aussi. */}
              {(['⌘ + N', '⌘ + K', '⌘ + B', '⌘ + M', '⌘ + D'] as const).map((keys) => (
                <li key={keys}>{mod}+{keys.slice(-1)} : {descriptionDuRaccourci(keys)}</li>
              ))}
              <li>{mod}+O dans le champ de message pour joindre un fichier</li>
              <li>{TOUCHES_DICTEE_CHAT} · {descriptionDuRaccourci(TOUCHES_DICTEE_CHAT)}</li>
              <li>Tab / Shift+Tab : Navigation</li>
            </ul>
            <p className="mt-1 text-xs text-accent-cyan-ink">
              En écrivant dans un champ, seuls ces raccourcis restent actifs :{' '}
              {RACCOURCIS_PENDANT_LA_SAISIE.map((keys) => keys.replace(/⌘/g, mod)).join(' · ')}.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
