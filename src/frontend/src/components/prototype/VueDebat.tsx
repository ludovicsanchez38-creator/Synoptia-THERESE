import { useId, useLayoutEffect, useMemo, useRef, useState, type ClipboardEvent, type DragEvent, type ReactNode } from 'react';
import { formaterCout, formaterPlafondDebat } from '../../lib/coutAffiche';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import type { EvenementDebat, MontantDebat, TourDebat } from '../../services/api/board';
import './VueDebat.css';
import { SalleDebat } from '../board/SalleDebat';
import { Button } from '../ui/Button';
import { Textarea } from '../ui/Textarea';
import { ExportDebat } from './ExportDebat';
import { CharacterPortrait } from './DecisionMissionPrototype';
import { etapesDebat, finsDebat, lireDebat, type PlaceDebat } from './filDebat';

type Vue = ReturnType<typeof lireDebat>;
export interface CommandesDebat {
  intervenir: (texte: string) => Promise<void>;
  arreter: () => Promise<void>;
  masquer?: () => void;
}

const etats = {
  table: 'À table', main: 'Main levée', parole: 'A la parole', reflexion: 'Réfléchit', absent: 'Absent',
};

function prix(local: boolean, montant?: MontantDebat, place?: PlaceDebat) {
  if (local || place?.fournisseur === 'ollama') return 'local, sans coût';
  if (place?.tarif_connu === false || montant?.tarif_connu === false) return 'tarif inconnu';
  if (!montant) return '';
  if (montant.cout_usd == null) return 'tarif inconnu';
  if (montant.cout_usd > 0 && montant.cout_usd < 0.0001) return '< 0.0001 $';
  return formaterCout(montant.cout_usd, 4);
}

function Cout({ vue }: { vue: Vue }) {
  const total = vue.cout?.total_usd;
  const montant = total != null && (total > 0 || !vue.tarifInconnu)
    ? prix(false, { cout_usd: total, tarif_connu: true }) : '';
  const bilan = vue.fin && !vue.cout ? 'Aucun coût enregistré' : montant;
  const indications = [bilan, vue.tarifInconnu && 'tarif inconnu'].filter(Boolean);
  return (
    <p aria-label="Coût du débat" className="text-sm leading-4 text-text-muted">
      {vue.ouverture.mode === 'sovereign' ? 'local, sans coût' : (
        <>
          {indications.join(montant ? ' et ' : ' · ') || 'En attente du premier coût'}
          {' · Plafond '}{formaterPlafondDebat(vue.ouverture.plafond_usd)}
        </>
      )}
    </p>
  );
}

function nom(vue: Vue, id: string) {
  return id === 'vous' ? 'Vous' : vue.parId.get(id)?.personnage ?? id;
}

function destinataire(personne: string) {
  if (personne === 'Vous') return 'à vous';
  return /^Le /.test(personne) ? 'au ' + personne.slice(3) : 'à ' + personne.replace(/^L(['’])/, 'l$1');
}

function Frise({ vue }: { vue: Vue }) {
  const etapes: TourDebat[] = vue.ouverture.mode === 'sovereign'
    ? ['table', 'relance-1', 'synthese'] : ['table', 'relance-1', 'relance-2', 'synthese'];
  const etat = vue.fin ? finsDebat[vue.fin] : [
    etapesDebat[vue.tour], vue.orateur && (vue.orateur === 'vous' ? 'Vous avez la parole' : nom(vue, vue.orateur) + ' a la parole'),
  ].filter(Boolean).join(' · ');
  return (
    <div className="shrink-0 space-y-1">
      <ol aria-label="Étapes du débat" className="flex flex-wrap gap-x-3 gap-y-1 text-sm">
        {etapes.map(tour => (
          <li key={tour} aria-current={vue.tour === tour ? 'step' : undefined}
            className={vue.tour === tour ? 'border-b-2 border-accent-fill font-semibold text-accent' : 'text-text-muted'}>
            {etapesDebat[tour]}
          </li>
        ))}
      </ol>
      <p role="status" className={vue.fin ? 'font-semibold' : 'sr-only'}>{etat}</p>
    </div>
  );
}

function Places({ vue }: { vue: Vue }) {
  const [id, choisir] = useState<string>();
  const idFiche = useId();
  const liste = useRef<HTMLDivElement>(null);
  const fiche = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    // Une mise à jour de la parole ou du coût ne déplace jamais la lecture.
    if (id) fiche.current?.scrollIntoView?.({ block: 'nearest' });
  }, [id]);
  function fermer() {
    liste.current?.querySelector<HTMLButtonElement>(`button[aria-controls="${idFiche}"]`)?.focus();
    choisir(undefined);
  }
  const place = id ? vue.parId.get(id) : undefined;
  const montant = place && prix(vue.ouverture.mode === 'sovereign', vue.cout?.detail[place.id], place);
  return (
    <div ref={liste} className="space-y-2">
      <SalleDebat places={vue.places} vousParlez={vue.orateur === 'vous'}
        onOuvrirFiche={cle => choisir(id === cle ? undefined : cle)}
        ficheOuverte={id ? { place: id, panneau: idFiche } : undefined} />
      {id && (
        <section ref={fiche} id={idFiche} aria-label={nom(vue, id)}
          className="debat-fiche rounded-md border border-border bg-surface p-2 text-sm">
          <strong>{nom(vue, id)}</strong>
          {place ? (
            <>
              <p>{libelleDuFournisseur(place.fournisseur)} · {place.modele} · {etats[place.etat]}</p>
              {place.raison && <p>{place.raison}</p>}
              {montant && <p>Coût cumulé · {montant}</p>}
            </>
          ) : <p>Tes interventions font partie du fil.</p>}
          <Button size="sm" variant="ghost" onClick={fermer}>Fermer la fiche</Button>
        </section>
      )}
    </div>
  );
}

function Journal({ vue }: { vue: Vue }) {
  const local = vue.ouverture.mode === 'sovereign';
  return (
    <div role="log" aria-label="Répliques du débat" aria-live={vue.fin ? 'off' : 'polite'}
      aria-relevant="additions" className="divide-y divide-border">
      {vue.repliques.map(r => {
        const p = vue.parId.get(r.agent);
        const annonce = r.type === 'animation' && r.issu_appel === false;
        const montant = p && !annonce && prix(local, r.cout, p);
        return (
          <article key={r.seq} data-seq={r.seq} className="flex gap-2 py-3 text-sm">
            {p && <CharacterPortrait index={p.place} className="h-8 w-8 rounded-full" />}
            <div className={p ? 'min-w-0 flex-1' : 'debat-intervention ml-10 min-w-0 flex-1 rounded-md bg-accent-tint p-3'}>
              <div className="flex flex-wrap items-baseline gap-x-2">
                <strong>{nom(vue, r.agent)}</strong>
                {p && <span className="text-text-muted">{p.modele}</span>}
                <time dateTime={r.t} className="ml-auto text-text-muted">
                  {new Date(r.t).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}
                </time>
              </div>
              {r.type === 'parole' && r.repond_a && (
                <p className="text-accent">En réponse {destinataire(nom(vue, r.repond_a))}</p>
              )}
              <p className="whitespace-pre-wrap leading-6">{r.texte}</p>
              <p className="text-text-muted">
                {'tour' in r ? etapesDebat[r.tour] : 'Intervention'}{montant && ' · ' + montant}
              </p>
            </div>
          </article>
        );
      })}
    </div>
  );
}

const LIMITE_INTERVENTION = 1200;

function etatSaisie(texte: string) {
  // Le moteur compte les caractères Unicode, maxLength les unités UTF-16.
  // Au-delà de 2 400 unités, le brouillon dépasse forcément la limite.
  const longueur = texte.length > 2 * LIMITE_INTERVENTION ? texte.length : [...texte].length;
  return {
    tropLong: longueur > LIMITE_INTERVENTION,
    limiteSaisie: texte.length + Math.max(0, LIMITE_INTERVENTION - longueur),
  };
}

function Commandes({ direct, ouverture = false, syntheseEnCours = false, termine = false }: {
  direct: CommandesDebat;
  ouverture?: boolean;
  syntheseEnCours?: boolean;
  termine?: boolean;
}) {
  const [texte, saisir] = useState('');
  const [envoi, envoyer] = useState(false);
  const [arret, arreter] = useState(false);
  const [erreur, signaler] = useState('');
  const [paroleTerminee, fermerParole] = useState(false);
  const motif = useId();
  // En direct, la fin du fil peut précéder la réponse à Envoyer.
  // Garder le refus visible sans ajouter le texte à la décision.
  if (termine) {
    return paroleTerminee ? (
      <p role="alert" className="text-sm text-error">Ta dernière intervention n’a pas été ajoutée au débat.</p>
    ) : null;
  }
  const interventionsCloses = syntheseEnCours || paroleTerminee;
  const lectureSeule = interventionsCloses || envoi || arret;
  const { tropLong, limiteSaisie } = etatSaisie(texte);
  const envoiImpossible = lectureSeule || tropLong || !texte.trim();
  const alerte = erreur || (tropLong && !interventionsCloses && 'Raccourcis ton intervention à 1 200 caractères pour l’envoyer.');

  function coller(e: ClipboardEvent<HTMLTextAreaElement>) {
    if (lectureSeule) return;
    const { value, selectionStart, selectionEnd } = e.currentTarget;
    const ajout = e.clipboardData.getData('text/plain').replace(/\r\n?/g, '\n');
    const brouillon = value.slice(0, selectionStart) + ajout + value.slice(selectionEnd);
    // Au-delà de maxLength, le navigateur couperait la fin sans prévenir.
    if (brouillon.length <= LIMITE_INTERVENTION) return;
    e.preventDefault();
    signaler('');
    saisir(brouillon);
  }

  function deposer(e: DragEvent<HTMLTextAreaElement>) {
    if (lectureSeule) return;
    const champ = e.currentTarget;
    const place = champ.value.length + e.dataTransfer.getData('text/plain').length;
    if (place <= champ.maxLength) return;
    // Seul le navigateur connaît le point de dépôt. Lui laisser insérer tout
    // le texte, puis rétablir la limite de frappe même si le dépôt est annulé.
    champ.maxLength = place;
    requestAnimationFrame(() => { champ.maxLength = etatSaisie(champ.value).limiteSaisie; });
    signaler('');
  }

  async function agir(action: 'intervenir' | 'arreter') {
    if (arret || (action === 'intervenir' && envoiImpossible)) return;
    signaler('');
    try {
      if (action === 'arreter') {
        arreter(true);
        await direct.arreter();
      } else {
        envoyer(true);
        await direct.intervenir(texte.trim());
        saisir('');
      }
    } catch (e) {
      if (action === 'arreter') arreter(false);
      // Le refus de l’intervention peut arriver avant le flux de la synthèse.
      if (action === 'intervenir' && e instanceof Error && 'status' in e && e.status === 409) {
        fermerParole(true);
      }
      signaler(e instanceof Error && e.message ? e.message : 'La demande a échoué. Réessaie.');
    } finally {
      if (action === 'intervenir') envoyer(false);
    }
  }
  return (
    <>
      {alerte ? <p id={motif} role="alert" className="text-sm text-error">{alerte}</p> : interventionsCloses && (
        <p id={motif} role="status" className="text-sm text-text-muted">
          Interventions closes.{!envoi && texte.trim() && ' Ton texte n’a pas été envoyé.'}
        </p>
      )}
      {!ouverture && <div className="flex items-center gap-2">
        <Textarea rows={1} maxLength={limiteSaisie} aria-label="Intervenir dans le débat"
          aria-describedby={interventionsCloses || alerte ? motif : undefined}
          aria-invalid={tropLong || undefined} onPaste={coller} onDrop={deposer}
          className="max-h-24 min-w-0 flex-1 text-sm"
          placeholder={syntheseEnCours ? 'Synthèse en cours' : 'Intervenir dans le débat…'}
          value={texte} readOnly={lectureSeule} onChange={e => saisir(e.target.value)} />
        <Button size="sm" aria-disabled={envoiImpossible}
          className="aria-disabled:opacity-60" onClick={() => void agir('intervenir')}>Envoyer</Button>
      </div>}
      <div className="flex flex-wrap items-center justify-between gap-1">
        {direct.masquer && <Button variant="ghost" size="sm" className="px-1" onClick={direct.masquer}>Continuer en arrière-plan</Button>}
        <Button variant="danger" size="sm" aria-disabled={arret} onClick={() => void agir('arreter')}>
          {arret ? 'Arrêt demandé…' : 'Arrêter le débat'}
        </Button>
      </div>
    </>
  );
}

export function OuvertureEnCours({ question, message, direct }: {
  question: string;
  message: string;
  direct: CommandesDebat;
}) {
  return (
    <div className="flex h-full flex-col gap-2">
      <div className="min-h-0 flex-1 overflow-y-auto [overflow-wrap:anywhere]">
        <p className="font-semibold">{question}</p>
        <p role="status">{message}</p>
      </div>
      <Commandes direct={direct} ouverture />
    </div>
  );
}

export function VueDebat({ fil, contexte, direct, children, idQuestion, message, nouvelleQuestion }: {
  message?: string | null;
  nouvelleQuestion?: () => void;
  fil: readonly EvenementDebat[];
  contexte?: string | null;
  idQuestion?: string;
  direct?: CommandesDebat;
  children?: (vue: Vue) => ReactNode;
}) {
  const vue = useMemo(() => lireDebat(fil), [fil]);
  const contenu = useRef<HTMLDivElement>(null);
  const conclusion = useRef<HTMLDivElement>(null);
  const suivre = useRef(true);
  const enDirect = Boolean(direct);
  const compact = enDirect && !vue.fin;
  // L’annonce de la synthèse laisse encore la parole. Le moteur la ferme
  // à la première réflexion de cette étape, même si on rejoint le débat ensuite.
  const syntheseEnCours = fil.some(e => e.type === 'reflexion' && e.tour === 'synthese');
  const derniere = vue.repliques.at(-1);
  useLayoutEffect(() => {
    const zone = contenu.current;
    if (!zone || !enDirect || zone.contains(document.activeElement)) return;
    // Le dirigeant peut relire une ancienne réponse sans perdre sa place.
    // Son propre envoi le ramène à sa nouvelle intervention.
    if (derniere?.type === 'intervention') suivre.current = true;
    if (!suivre.current) return;
    const afficherSuite = () => {
      if (vue.fin) {
        // Dans le petit volet, à la clôture, le défilement passe au parent
        // commun à la salle et au fil. Viser le début de la conclusion dans
        // les deux dispositions, même si la dernière parole est déjà arrivée.
        const cible = conclusion.current ?? zone.querySelector('[role="log"] article:last-child');
        cible?.scrollIntoView?.({ block: 'start' });
      } else {
        zone.scrollTop = zone.scrollHeight;
      }
    };
    // Le volet reste monté en arrière-plan, mais ne peut pas défiler
    // tant qu’il est masqué. Seule la dernière mise à jour attend le retour.
    const volet = zone.closest('[hidden]');
    if (!volet) return afficherSuite();
    const retour = new MutationObserver(() => {
      if (volet.hasAttribute('hidden')) return;
      retour.disconnect();
      if (suivre.current && !zone.contains(document.activeElement)) afficherSuite();
    });
    retour.observe(volet, { attributes: true, attributeFilter: ['hidden'] });
    return () => retour.disconnect();
  }, [derniere?.seq, derniere?.type, enDirect, vue.fin]);
  return (
    <div className="flex h-full min-h-0 flex-col gap-2 text-text [overflow-wrap:anywhere]" data-testid="debat">
      <Frise vue={vue} />
      {message && <p role="status" className="text-sm text-warning">{message}</p>}
      <div className="debat-espace min-h-0 flex-1">
        <div className={vue.fin ? 'debat-corps debat-clos' : 'debat-corps'}>
          <div className="debat-places">
            <Places vue={vue} />
          </div>
          <div ref={contenu} role="region" aria-label="Fil du débat" tabIndex={0}
            className="min-h-0 flex-1 overflow-y-auto pe-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
            onScroll={e => {
              const zone = e.currentTarget;
              suivre.current = zone.scrollHeight - zone.clientHeight - zone.scrollTop < 36;
            }}>
            <p className="text-sm text-text-muted">
              {vue.ouverture.mode === 'sovereign' ? 'Souverain' : 'Cloud'} · {new Date(vue.ouverture.t).toLocaleString('fr-FR')}
            </p>
            <p id={idQuestion} className="font-semibold">{vue.ouverture.sujet}</p>
            {contexte && <p className="whitespace-pre-wrap text-sm text-text-muted">{contexte}</p>}
            {vue.incidents.map(e => (
              <p key={e.seq} className="mb-1 text-sm text-warning">
                {etapesDebat[e.tour]} · {e.message.startsWith(nom(vue, e.agent)) ? e.message : nom(vue, e.agent) + ' · ' + e.message}
              </p>
            ))}
            <Journal vue={vue} />
            {children && <div ref={vue.synthese ? conclusion : undefined}>{children(vue)}</div>}
          </div>
        </div>
      </div>
      <footer className="shrink-0 space-y-1 border-t border-border pt-1">
        <div className={`flex items-center justify-between gap-1${compact ? '' : ' flex-wrap'}`}>
          <Cout vue={vue} />
          <ExportDebat id={vue.ouverture.debat_id} compact={compact} />
          {vue.fin && nouvelleQuestion && <Button size="sm" onClick={nouvelleQuestion}>Nouvelle question</Button>}
        </div>
        {direct && <Commandes direct={direct} syntheseEnCours={syntheseEnCours} termine={Boolean(vue.fin)} />}
      </footer>
    </div>
  );
}
