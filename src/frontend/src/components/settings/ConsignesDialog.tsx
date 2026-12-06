import { useEffect, useState, type ChangeEvent } from 'react';
import { X } from '../../lib/icones';

import * as api from '../../services/api';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { Spinner } from '../ui/Spinner';

const TITRE = 'Consignes de Thérèse';

export function ConsignesDialog({ onClose }: { onClose: () => void }) {
  const [vue, setVue] = useState<api.VueConsignes | null>(null);
  const [brouillon, setBrouillon] = useState('');
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    let ouvert = true;
    api.getThereseMd().then((donnees) => {
      if (!ouvert) return;
      setVue(donnees);
      setBrouillon(donnees.content);
    }).catch((cause: unknown) => {
      if (ouvert) setErreur(cause instanceof Error ? cause.message : 'Impossible de charger les consignes.');
    });
    return () => { ouvert = false; };
  }, []);

  const editionEnCours = vue !== null && brouillon !== vue.content;
  const fermer = () => { if (!operation) onClose(); };

  async function executer(action: () => Promise<api.VueConsignes>, confirmation: string) {
    setOperation(true);
    setErreur('');
    setMessage('');
    try {
      const nouvelleVue = await action();
      setVue(nouvelleVue);
      setBrouillon(nouvelleVue.content);
      setMessage(confirmation);
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'Impossible de mettre à jour les consignes.');
    } finally {
      setOperation(false);
    }
  }

  async function importerTexte(e: ChangeEvent<HTMLInputElement>) {
    const fichier = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!fichier) return;
    setOperation(true);
    setErreur('');
    setMessage('');
    try {
      const texte = new TextDecoder('utf-8', { fatal: true }).decode(await fichier.arrayBuffer());
      if (Array.from(texte).length > 200_000) {
        setErreur('Ce fichier dépasse la limite de 200 000 caractères.');
        return;
      }
      setBrouillon(texte);
      setMessage('Texte chargé dans l’éditeur. Enregistre pour l’utiliser.');
    } catch {
      setErreur('Impossible de lire ce fichier en UTF-8. Tes consignes sont conservées.');
    } finally {
      setOperation(false);
    }
  }

  function adopter(source: api.NomFichierConsignes) {
    if (!vue) return;
    void executer(() => api.adopterConsignes(vue.revision, source), 'Le nouveau fichier est actif.');
  }

  return (
    <DialogShell open onClose={fermer} ariaLabel={TITRE}
      className="mx-3 flex max-h-[90dvh] w-full max-w-2xl flex-col rounded-md border border-border bg-surface shadow-2xl"
    >
      <div className="flex items-center justify-between gap-3 border-b border-border/50 px-4 py-3">
        <h3 className="font-medium text-text">{TITRE}</h3>
        <button type="button" aria-label="Fermer l’éditeur de consignes" onClick={fermer}
          className="rounded-md p-1 text-text-muted hover:bg-border/30 hover:text-text focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {vue && (
          <div className="space-y-3">
            <p className="text-sm text-text-muted">Ces consignes s’appliquent aux conversations et au Conseil de ce profil.</p>
            {vue.invalide && (
              <p className="text-sm text-error">Ce fichier est illisible. Ouvre les détails pour vérifier sa source.</p>
            )}
            <textarea aria-label="Tes consignes" value={brouillon}
              readOnly={operation || vue.invalide || vue.mode === 'a_choisir'}
              onChange={(e) => { setBrouillon(e.target.value); setMessage(''); }}
              className="min-h-32 w-full resize-y rounded-md border border-border bg-background/80 px-3 py-2 text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring sm:min-h-56"
              placeholder="Vouvoie mes clients dans les brouillons de relance."
            />
            <details className="space-y-3 text-sm text-text-muted" open={vue.mode === 'a_choisir' ? true : undefined}>
              <summary className="w-fit cursor-pointer rounded-sm focus-visible:ring-2 focus-visible:ring-ring">Détails du fichier</summary>
              <p className="break-all">
                {vue.exists ? 'Source actuelle' : 'Emplacement prévu'} · {vue.path}
              </p>
              <p>Le Conseil utilise jusqu’aux 8 000 premiers caractères.</p>
              <label className="inline-flex cursor-pointer rounded-sm border border-border px-3 py-2 font-semibold text-text focus-within:ring-2 focus-within:ring-ring has-disabled:cursor-not-allowed has-disabled:opacity-50">
                Importer un texte
                <input type="file" accept=".md,.txt,text/plain,text/markdown" onChange={importerTexte}
                  disabled={operation || vue.invalide || vue.mode === 'a_choisir'}
                  className="sr-only"
                />
              </label>
              {(vue.mode === 'historique' || vue.mode === 'a_choisir') && (
                <div className="space-y-2 border-t border-border pt-3">
                  {vue.conflit && (
                    <p>Les deux fichiers diffèrent. Choisis la version à utiliser. Les deux textes sont conservés.</p>
                  )}
                  {vue.mode === 'a_choisir' && !vue.agent_disponible && (
                    <p>Le fichier présent à cet emplacement est illisible. Vérifie-le avant de l’utiliser.</p>
                  )}
                  {vue.apercu_agent !== null && (
                    <details>
                      <summary className="w-fit cursor-pointer rounded-sm focus-visible:ring-2 focus-visible:ring-ring">Lire agent.md</summary>
                      <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-words py-2 font-sans">{vue.apercu_agent}</pre>
                    </details>
                  )}
                  {editionEnCours && <p>Enregistre ton brouillon avant de changer de fichier.</p>}
                  <div className="flex flex-wrap gap-2">
                    {vue.historique_disponible && (
                      <Button variant="secondary" size="md" disabled={operation || editionEnCours}
                        onClick={() => adopter('THERESE.md')}
                      >
                        {vue.conflit ? 'Copier THERESE.md vers agent.md' : 'Adopter agent.md'}
                      </Button>
                    )}
                    {(vue.conflit || vue.mode === 'a_choisir') && vue.agent_disponible && (
                      <Button variant="secondary" size="md" disabled={operation || editionEnCours}
                        onClick={() => adopter('agent.md')}
                      >
                        Utiliser le texte d’agent.md
                      </Button>
                    )}
                  </div>
                </div>
              )}
              {vue.mode === 'nouveau' && vue.exists && !vue.invalide && (
                <div className="space-y-2 border-t border-border pt-3">
                  {vue.cible_retour_modifiee && (
                    <p>Le fichier de la 0.88 a changé. Sa version actuelle sera conservée en copie avant le remplacement.</p>
                  )}
                  {editionEnCours && <p>Enregistre ton brouillon avant de préparer le retour.</p>}
                  <Button variant="secondary" size="md" disabled={operation || editionEnCours} onClick={() => {
                    void executer(
                      () => api.preparerRetourConsignes(vue.revision, vue.cible_retour_modifiee),
                      'La version actuelle est prête pour THÉRÈSE 0.88.',
                    );
                  }}>
                    {vue.cible_retour_modifiee ? 'Conserver la copie et préparer la 0.88' : 'Préparer le retour à la 0.88'}
                  </Button>
                </div>
              )}
            </details>
          </div>
        )}
        <p role="alert" aria-atomic="true" className={vue ? 'text-sm text-error not-empty:mt-3' : 'text-sm text-error'}>
          {erreur}
        </p>
        <div role="status" aria-atomic="true" className={message ? 'mt-3 text-sm text-success' : undefined}>
          {!vue && !erreur ? (
            <div className="flex items-center gap-2 text-text-muted">
              <Spinner taille="zone" /> Chargement…
            </div>
          ) : message}
        </div>
      </div>
      <div className="flex flex-wrap justify-end gap-2 border-t border-border/50 px-4 py-3">
        <Button variant="ghost" size="md" onClick={fermer}>Fermer</Button>
        <Button variant="primary" size="md" disabled={!vue || vue.invalide || vue.mode === 'a_choisir'}
          aria-disabled={operation || undefined}
          className="aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
          onClick={() => {
            if (!vue || operation) return;
            void executer(() => api.saveThereseMd(brouillon, vue.revision), 'Consignes enregistrées.');
          }}
        >
          Enregistrer
        </Button>
      </div>
    </DialogShell>
  );
}
