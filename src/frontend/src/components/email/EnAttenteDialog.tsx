import { useEffect, useRef, useState, type FormEvent } from 'react';
import { X } from '../../lib/icones';
import {
  enregistrerReglagesEnAttente, lireBrouillonsRelance, lireReglagesEnAttente, preparerBrouillonRelance,
  releverCourrierEnAttente, traiterCourrierEnAttente,
  type BrouillonRelance, type CourrierEnAttente, type ReglagesEnAttente, type ReleveEnAttente,
} from '../../services/api/courrierEnAttente';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { SuivisDesReponses } from './SuivisDesReponses';

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' });

interface Props {
  suiviDemande?: string | null;
  onClose: () => void;
  onOuvrirBrouillon: (brouillon: BrouillonRelance) => boolean;
}

export function EnAttenteDialog({ suiviDemande, onClose, onOuvrirBrouillon }: Props) {
  const [reglages, setReglages] = useState<ReglagesEnAttente | null>(null);
  const [saisie, setSaisie] = useState<ReglagesEnAttente | null>(null);
  const [alias, setAlias] = useState('');
  const [reglagesOuverts, setReglagesOuverts] = useState(false);
  const [brouillons, setBrouillons] = useState<BrouillonRelance[]>([]);
  const [releve, setReleve] = useState<ReleveEnAttente | null>(null);
  const [chargement, setChargement] = useState(false);
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState('');
  const controle = useRef<AbortController | null>(null);
  const ecriture = useRef(false);

  function memoriser(valeurs: ReglagesEnAttente) {
    setReglages(valeurs);
    setSaisie(valeurs);
    setAlias(valeurs.alias.join(', '));
  }

  async function relever(signal: AbortSignal) {
    if (gesteBloqueEnDemo()) return;
    setChargement(true);
    try {
      const resultat = await releverCourrierEnAttente(signal);
      if (!signal.aborted) setReleve(resultat);
    } catch (cause) {
      if (!signal.aborted) setErreur(cause instanceof Error ? cause.message : 'La relève a échoué.');
    } finally {
      if (!signal.aborted) setChargement(false);
    }
  }

  useEffect(() => {
    const lecture = new AbortController();
    controle.current = lecture;
    if (!gesteBloqueEnDemo()) {
      void lireReglagesEnAttente(lecture.signal).then((valeurs) => {
        if (lecture.signal.aborted) return;
        memoriser(valeurs);
        setReglagesOuverts(!valeurs.actif);
        if (valeurs.actif) void relever(lecture.signal);
      }).catch(() => {
        if (!lecture.signal.aborted) setErreur('Impossible de lire les paramètres du rendez-vous courrier.');
      });
      void lireBrouillonsRelance(lecture.signal).then((liste) => {
        if (!lecture.signal.aborted) setBrouillons(liste);
      }).catch(() => {
        if (!lecture.signal.aborted) setErreur('Impossible de lire les brouillons de relance.');
      });
    }
    return () => controle.current?.abort();
  }, []);

  function relancerLecture() {
    controle.current?.abort();
    const lecture = new AbortController();
    controle.current = lecture;
    setErreur('');
    void relever(lecture.signal);
  }

  async function effectuer(geste: () => Promise<void>) {
    if (ecriture.current || gesteBloqueEnDemo()) return;
    ecriture.current = true;
    setOperation(true);
    setErreur('');
    try {
      await geste();
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'L’opération a échoué.');
    } finally {
      ecriture.current = false;
      setOperation(false);
    }
  }

  function enregistrer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!saisie) return;
    void effectuer(async () => {
      const valeurs = await enregistrerReglagesEnAttente({
        ...saisie, alias: alias.split(/[\s,;]+/).filter(Boolean),
      });
      memoriser(valeurs);
      setReleve(null);
      setReglagesOuverts(!valeurs.actif);
      if (valeurs.actif) relancerLecture();
      else {
        controle.current?.abort();
        setChargement(false);
      }
    });
  }

  function ouvrir(brouillon: BrouillonRelance) {
    if (!onOuvrirBrouillon(brouillon)) {
      setErreur('Termine le brouillon en cours ou reconnecte le compte de cette relance.');
    }
  }

  function afficherListe(titre: string, courriers: CourrierEnAttente[]) {
    return (
      <section aria-label={titre} className="space-y-2">
        <h3 className="font-semibold text-text">{titre}</h3>
        {courriers.length === 0 ? <p className="text-sm text-text-muted">Aucun message dans cette liste.</p> : (
          <ul className="divide-y divide-border rounded-md border border-border px-3">
            {courriers.map((courrier) => (
              <li key={courrier.id} className="space-y-2 py-3 text-sm [overflow-wrap:anywhere]">
                <p className="font-medium">{courrier.objet}</p>
                <p className="text-text-muted">{courrier.correspondants.join(', ')} · {DATE.format(new Date(courrier.date))}</p>
                <p className="text-text-muted">Boîte {courrier.compte}</p>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" disabled={operation || chargement} onClick={() => void effectuer(async () => {
                    ouvrir(await preparerBrouillonRelance(courrier.id));
                  })}>Préparer la relance</Button>
                  <Button size="sm" variant="ghost" disabled={operation || chargement} onClick={() => void effectuer(async () => {
                    await traiterCourrierEnAttente(courrier.id);
                    setReleve((liste) => liste && {
                      ...liste, envoyes: liste.envoyes.filter((ligne) => ligne.id !== courrier.id),
                      recus: liste.recus.filter((ligne) => ligne.id !== courrier.id),
                    });
                  })}>Traité</Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    );
  }

  function fermer() {
    if (!ecriture.current) onClose();
  }

  return (
    <DialogShell open onClose={fermer} ariaLabel="En attente"
      className="mx-4 max-h-[90dvh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-md border border-border bg-surface p-4 text-text shadow-2xl sm:p-5">
      <header className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">En attente</h2>
        <Button type="button" variant="ghost" size="icon" aria-label="Fermer les mails en attente" onClick={fermer} disabled={operation}>
          <X size={18} />
        </Button>
      </header>
      {erreur && <Alerte ton="attention">{erreur}</Alerte>}
      <SuivisDesReponses suiviDemande={suiviDemande} onOuvrirBrouillon={onOuvrirBrouillon} />
      {saisie && (
        <>
          {reglages?.actif && (
            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" size="sm" variant="ghost" aria-expanded={reglagesOuverts}
                onClick={() => setReglagesOuverts(!reglagesOuverts)}>Paramètres du rappel</Button>
              <Button type="button" size="sm" variant="secondary" disabled={operation || chargement}
                onClick={relancerLecture}>Actualiser la liste</Button>
            </div>
          )}
          {reglagesOuverts && (
            <form onSubmit={enregistrer} className="space-y-3 rounded-md border border-border p-3">
              <fieldset disabled={operation} className="space-y-3">
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={saisie.actif} onChange={(event) => setSaisie({ ...saisie, actif: event.target.checked })} />
                  Activer le rendez-vous courrier
                </label>
                <p className="text-sm text-text-muted">Chaque jour, THÉRÈSE te rappelle tous les mails restés sans réponse, envoyés ou reçus. Elle relève la boîte à l’ouverture de cette liste.</p>
                {/* 0.93 : un seul choix tant que le rendez-vous est éteint ; ses réglages viennent avec lui. */}
                {(saisie.actif || reglages?.actif) && (
                <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <FormField label="Heure du rappel" htmlFor="courrier-attente-heure">
                    <Input id="courrier-attente-heure" type="time" required value={saisie.heure}
                      onChange={(event) => setSaisie({ ...saisie, heure: event.target.value })} />
                  </FormField>
                  <FormField label="Délai après un envoi (jours)" htmlFor="courrier-attente-delai">
                    <Input id="courrier-attente-delai" type="number" min="1" max="30" required value={saisie.delai_jours || ''}
                      onChange={(event) => setSaisie({ ...saisie, delai_jours: Number(event.target.value) })} />
                  </FormField>
                </div>
                <FormField label="Autres adresses depuis lesquelles tu réponds (facultatif)" htmlFor="courrier-attente-alias">
                  <Input id="courrier-attente-alias" value={alias} onChange={(event) => setAlias(event.target.value)} />
                </FormField>
                <Button type="submit" size="sm" disabled={operation}>Enregistrer les paramètres</Button>
                </>
                )}
              </fieldset>
            </form>
          )}
        </>
      )}
      {chargement && <p role="status" className="text-sm">Relève des boîtes en lecture seule…</p>}
      {operation && <p role="status" className="text-sm">Enregistrement en cours…</p>}
      {reglages?.actif && releve && (
        <>
          <p className="text-sm text-text-muted">Jusqu’aux {releve.limite_par_dossier} derniers messages par dossier sur {releve.horizon_jours} jours.</p>
          {releve.comptes_indisponibles.length > 0 && <Alerte ton="attention">Boîtes indisponibles · {releve.comptes_indisponibles.join(', ')}.</Alerte>}
          {releve.comptes_incomplets.length > 0 && <p className="text-sm text-text-muted">Relève partielle · {releve.comptes_incomplets.join(', ')}.</p>}
          {afficherListe('Envoyés sans réponse', releve.envoyes)}
          {afficherListe('Reçus auxquels répondre', releve.recus)}
        </>
      )}
      {brouillons.length > 0 && (
        <section aria-label="Brouillons de relance" className="space-y-2">
          <h3 className="font-semibold">Brouillons de relance</h3>
          <ul className="space-y-2">
            {brouillons.map((brouillon) => (
              <li key={brouillon.id}>
                <Button size="sm" variant="secondary" disabled={operation} onClick={() => ouvrir(brouillon)}>
                  {brouillon.subject}
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </DialogShell>
  );
}
