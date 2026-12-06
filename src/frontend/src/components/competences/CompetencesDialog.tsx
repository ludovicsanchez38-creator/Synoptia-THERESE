import { useEffect, useRef, useState, type MouseEvent, type Ref } from 'react';
import { ArrowLeft, X } from '../../lib/icones';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { listUserCommands } from '../../services/api/commands';
import { listSkills } from '../../services/api/skills';
import { Z_LAYER } from '../../styles/z-layers';
import { Button } from '../ui/Button';
import { Textarea } from '../ui/Textarea';
import { exemples, RELANCE, type ExempleDeCompetence } from './exemples';

type Vue = { type: 'commandes' } | { type: 'exemple'; id: string; exemple: ExempleDeCompetence };

function FicheCompetence({ id, exemple, miseEnAvant = false, onEssayer }: {
  id: string;
  exemple: ExempleDeCompetence;
  miseEnAvant?: boolean;
  onEssayer: (event: MouseEvent<HTMLButtonElement>) => void;
}) {
  const titreId = `competence-${id}`;
  return (
    <article
      aria-labelledby={titreId}
      className={miseEnAvant
        ? 'flex flex-col items-start gap-3 rounded-md border border-accent bg-accent-tint px-4 py-4 sm:px-5'
        : 'flex flex-col items-start gap-3 rounded-md border border-border bg-surface px-4 py-4'}
    >
      <div className="flex-1 space-y-1">
        <h3 id={titreId} className={miseEnAvant ? 'text-lg font-semibold' : 'text-base font-semibold'}>
          {exemple.titre}
        </h3>
        <p className="text-sm">{exemple.livrable}</p>
        <p className="text-sm text-text-muted"><strong>À fournir</strong> · {exemple.donnees}</p>
      </div>
      <Button type="button" variant={miseEnAvant ? 'primary' : 'secondary'} aria-describedby={titreId} onClick={onEssayer}>
        Essayer sur un exemple
      </Button>
    </article>
  );
}

function useListeAvecReprise<T>(lire: () => Promise<T[]>) {
  const [liste, setListe] = useState<T[] | 'erreur' | null>(null);
  const [tentative, setTentative] = useState(0);
  const reessayerRef = useRef<HTMLButtonElement>(null);
  const listeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    // StrictMode peut annuler ce montage avant la première lecture.
    queueMicrotask(() => {
      if (!active) return;
      lire().then(
        (elements) => {
          if (!active) return;
          if (document.activeElement === reessayerRef.current) {
            listeRef.current?.focus({ preventScroll: true });
          }
          setListe(elements);
        },
        () => { if (active) setListe('erreur'); },
      );
    });
    return () => { active = false; };
  }, [lire, tentative]);

  function reessayer() {
    if (liste !== 'erreur') return;
    setListe(null);
    setTentative((n) => n + 1);
  }

  return { liste, listeRef, reessayerRef, reessayer, repriseEnCours: liste === null && tentative > 0 };
}

function BoutonReessayer({ boutonRef, enCours, onReessayer }: {
  boutonRef: Ref<HTMLButtonElement>;
  enCours: boolean;
  onReessayer: () => void;
}) {
  return (
    <Button
      ref={boutonRef}
      type="button"
      variant="secondary"
      aria-disabled={enCours}
      className="aria-disabled:cursor-wait aria-disabled:text-text-muted"
      onClick={onReessayer}
    >
      Réessayer
    </Button>
  );
}

function Catalogue({ onEssayer, onOuvrirCommandes }: {
  onEssayer: (id: string, exemple: ExempleDeCompetence, event: MouseEvent<HTMLButtonElement>) => void;
  onOuvrirCommandes: (event: MouseEvent<HTMLButtonElement>) => void;
}) {
  const { liste, listeRef, reessayerRef, reessayer, repriseEnCours } = useListeAvecReprise(listSkills);

  const relance = exemples[RELANCE];
  const autres = Array.isArray(liste) ? liste.filter(({ skill_id }) => skill_id !== RELANCE) : [];
  return (
    <>
      <FicheCompetence
        id={RELANCE}
        exemple={relance}
        miseEnAvant
        onEssayer={(event) => onEssayer(RELANCE, relance, event)}
      />
      <Button type="button" variant="secondary" onClick={onOuvrirCommandes}>Mes commandes</Button>
      <div ref={listeRef} role="group" aria-label="Autres compétences" tabIndex={-1} className="space-y-2">
        {liste === null && <p role="status" className="text-sm text-text-muted">Chargement des autres compétences…</p>}
        {liste === 'erreur' && (
          <p role="alert" className="text-sm">Les autres compétences sont indisponibles pour le moment.</p>
        )}
        {(liste === 'erreur' || repriseEnCours) && (
          <BoutonReessayer boutonRef={reessayerRef} enCours={repriseEnCours} onReessayer={reessayer} />
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          {autres.map(({ skill_id }) => {
            // L’API sert aussi les outils installés. Seules les compétences livrées ont un exemple ici.
            if (!Object.prototype.hasOwnProperty.call(exemples, skill_id)) return null;
            const exemple = exemples[skill_id];
            return (
              <FicheCompetence
                key={skill_id}
                id={skill_id}
                exemple={exemple}
                onEssayer={(event) => onEssayer(skill_id, exemple, event)}
              />
            );
          })}
        </div>
      </div>
    </>
  );
}

function MesCommandes({ onChoisir, onCreer }: {
  onChoisir: (consigne: string) => void;
  onCreer: () => void;
}) {
  const { liste: commandes, listeRef, reessayerRef, reessayer, repriseEnCours } =
    useListeAvecReprise(listUserCommands);

  return (
    <>
      <div ref={listeRef} role="group" aria-label="Commandes enregistrées" tabIndex={-1} className="space-y-2">
        {commandes === null && <p role="status" className="text-sm text-text-muted">Chargement de tes commandes…</p>}
        {commandes === 'erreur' && (
          <p role="alert" className="text-sm">Tes commandes sont indisponibles pour le moment.</p>
        )}
        {(commandes === 'erreur' || repriseEnCours) && (
          <BoutonReessayer boutonRef={reessayerRef} enCours={repriseEnCours} onReessayer={reessayer} />
        )}
        {Array.isArray(commandes) && (
          commandes.length === 0 ? <p className="text-sm text-text-muted">Tu n’as encore enregistré aucune commande.</p> : (
            <ul className="space-y-2">
              {commandes.map((commande) => (
                <li key={commande.name}>
                  <button
                    type="button"
                    className="w-full break-words rounded-md border border-border bg-surface px-4 py-3 text-left hover:bg-surface-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                    onClick={() => onChoisir(commande.content)}
                  >
                    <span className="block font-semibold">{commande.name}</span>
                    {commande.description && <span className="block text-sm text-text-muted">{commande.description}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )
        )}
      </div>
      <Button type="button" variant="secondary" onClick={onCreer}>
        Créer une commande
      </Button>
    </>
  );
}

export function CompetencesDialog({ onClose, onChoisirCommande, onCreerCommande }: {
  onClose: () => void;
  onChoisirCommande: (consigne: string) => void;
  onCreerCommande: () => void;
}) {
  const [vue, setVue] = useState<Vue | null>(null);
  const [brouillon, setBrouillon] = useState(exemples[RELANCE].resultat);
  const dialogRef = useRef<HTMLElement>(null);
  const titreRef = useRef<HTMLHeadingElement>(null);
  const contenuRef = useRef<HTMLDivElement>(null);
  const declencheur = useRef<HTMLButtonElement>(null);
  useDialogFocusTrap(dialogRef, { active: true, onEscape: onClose, isolateBackground: true });

  useEffect(() => {
    if (vue) {
      if (contenuRef.current) contenuRef.current.scrollTop = 0;
      titreRef.current?.focus();
    } else {
      declencheur.current?.focus();
    }
  }, [vue]);

  function ouvrir(suivante: Vue, event: MouseEvent<HTMLButtonElement>) {
    declencheur.current = event.currentTarget;
    setVue(suivante);
  }

  return (
    <div
      className={`fixed inset-0 ${Z_LAYER.COMMAND_PALETTE} flex items-center justify-center bg-text/35 p-2 backdrop-blur-[4px] sm:p-5`}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
    >
      <section
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="titre-competences"
        tabIndex={-1}
        className="flex max-h-[calc(100dvh-1rem)] w-full max-w-3xl flex-col overflow-hidden rounded-md border border-border bg-bg shadow-lg sm:max-h-[88vh]"
      >
        <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border bg-surface px-4 py-3 sm:px-6">
          <div className="min-w-0">
            {vue && (
              <Button type="button" variant="ghost" size="sm" onClick={() => setVue(null)}>
                <ArrowLeft className="mr-2 size-4" aria-hidden="true" />
                Retour aux compétences
              </Button>
            )}
            <h2 ref={titreRef} id="titre-competences" tabIndex={-1} data-dialog-autofocus className="outline-none">
              {vue?.type === 'exemple' ? vue.exemple.titre : vue?.type === 'commandes' ? 'Mes commandes' : 'Compétences'}
            </h2>
          </div>
          <Button type="button" variant="ghost" size="icon" aria-label="Fermer" onClick={onClose}>
            <X className="size-5" aria-hidden="true" />
          </Button>
        </header>
        <div ref={contenuRef} className="min-h-0 overflow-y-auto p-4 sm:p-6">
          <div hidden={vue !== null}>
            <div className="space-y-3">
              <Catalogue
                onEssayer={(id, exemple, event) => ouvrir({ type: 'exemple', id, exemple }, event)}
                onOuvrirCommandes={(event) => ouvrir({ type: 'commandes' }, event)}
              />
            </div>
          </div>
          {vue?.type === 'commandes' && (
            <div className="space-y-3">
              <MesCommandes onChoisir={onChoisirCommande} onCreer={onCreerCommande} />
            </div>
          )}
          {vue?.type === 'exemple' && (
            <div className="space-y-4">
              <div className="space-y-1">
                <h3 className="font-semibold">Situation fictive</h3>
                <p className="text-sm text-text-muted">{vue.exemple.situation}</p>
              </div>
              {vue.id === RELANCE ? (
                <div className="space-y-1">
                  <label htmlFor="brouillon-relance" className="font-semibold">Brouillon de relance</label>
                  <Textarea
                    id="brouillon-relance"
                    aria-describedby="portee-brouillon-relance"
                    rows={9}
                    value={brouillon}
                    onChange={(event) => setBrouillon(event.target.value)}
                  />
                  <p id="portee-brouillon-relance" className="text-sm text-text-muted">
                    Tes modifications restent dans cette fenêtre.
                  </p>
                </div>
              ) : (
                <div className="space-y-1">
                  <h3 className="font-semibold">Aperçu du résultat</h3>
                  <p className="whitespace-pre-wrap rounded-md border border-border bg-surface p-3 text-sm">{vue.exemple.resultat}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
