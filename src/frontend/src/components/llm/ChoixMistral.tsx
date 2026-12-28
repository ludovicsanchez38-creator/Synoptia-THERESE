import { useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { MISTRAL_LARGE as LARGE } from '../../lib/catalogueModeles';
import { Shield, X } from '../../lib/icones';
import { suivrePassageALarge } from '../../lib/fournisseursDuBoard';
import { setLLMConfig, setPreference } from '../../services/api';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';

interface Props {
  modele: string;
  demarrage?: boolean;
  independant?: boolean;
  onFermer: () => void;
  onChoix: (modele: string) => void;
}

/** Le choix du modèle ne remplace aucun accord d’envoi. */
export function ChoixMistral({ modele, demarrage, independant, onFermer, onChoix }: Props) {
  const description = useId();
  const enCours = useRef(false);
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState(false);
  const titre = demarrage ? 'Ton modèle Mistral' : 'Avant ta première demande';
  const nano = modele.endsWith('-nano');
  const nom = nano ? '5 Nano' : '5 Flash';

  async function choisir(cible: string) {
    if (enCours.current) return;
    enCours.current = true;
    setOccupe(true);
    setErreur(false);
    try {
      if (independant) {
        // Une mission ou un conseiller peut avoir son propre modèle.
        await setPreference('choix_preversion_mistral_1', true, 'onboarding');
        window.dispatchEvent(new Event('therese:llm-config-changed'));
        onChoix(cible);
        return;
      }
      const cfg = await setLLMConfig('mistral', cible, undefined, undefined, undefined, modele);
      if (cfg.provider !== 'mistral' || cfg.model !== cible || !cfg.choix_mistral_fait) {
        throw new Error('Choix non confirmé');
      }
      if (cible === LARGE) suivrePassageALarge();
      window.dispatchEvent(new CustomEvent('therese:llm-config-changed', { detail: cfg }));
      onChoix(cfg.model);
    } catch {
      enCours.current = false;
      setOccupe(false);
      setErreur(true);
    }
  }

  return createPortal(
    <DialogShell open isolateBackground ariaLabel={titre} ariaDescribedBy={description}
      onClose={() => { if (!enCours.current) onFermer(); }}
      className="mx-3 max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-md border border-border bg-surface text-text shadow-lg">
      <div className="flex items-center gap-3 px-4 pt-3 sm:px-6 sm:pt-5">
        <Shield aria-hidden="true" className="h-5 w-5 shrink-0 text-accent" />
        <h2 tabIndex={-1} data-dialog-autofocus className="flex-1 text-lg font-semibold outline-none">{titre}</h2>
        <Button type="button" size="icon" variant="ghost" aria-label="Fermer sans choisir"
          disabled={occupe} onClick={onFermer}>
          <X className="h-5 w-5" aria-hidden="true" />
        </Button>
      </div>
      <div id={description} className="space-y-3 px-4 pb-5 pt-3 text-base leading-relaxed sm:px-6">
        <p><strong>Mistral {nom} est une préversion.</strong>{' '}
          Mistral peut se servir de ce que tu lui envoies pour entraîner ses modèles, même si tu as refusé l’entraînement dans ton compte.</p>
        <p>Pour les dossiers de tes clients, prends plutôt <strong>Mistral Large 4.0</strong> : environ deux centimes la demande{nano ? '.' : ', au lieu d’un demi-centime.'}</p>
      </div>
      {erreur && <p className="px-4 pb-4 text-sm text-error sm:px-6" role="alert">
        Impossible d’enregistrer ton choix. Réessaie ou ferme cette fenêtre pour vérifier tes réglages.
      </p>}
      <div className="flex flex-col gap-2 border-t border-border p-4 sm:flex-row sm:justify-end sm:px-6">
        <Button type="button" className="h-auto min-h-11 py-2" disabled={occupe}
          onClick={() => void choisir(LARGE)}>Passer à Mistral Large 4.0</Button>
        <Button type="button" className="h-auto min-h-11 py-2" variant="secondary" disabled={occupe}
          onClick={() => void choisir(modele)}>{demarrage ? 'Garder' : 'Continuer avec'} {nom}</Button>
      </div>
    </DialogShell>,
    document.body,
  );
}
