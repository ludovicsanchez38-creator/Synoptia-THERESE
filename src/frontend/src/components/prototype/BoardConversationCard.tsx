import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { BoutonOuvrirLaVue } from './BoutonOuvrirLaVue';
import { formaterCout } from '../../lib/coutAffiche';
import { preversionMistral } from '../../lib/catalogueModeles';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  Scale,
  Globe,
  History,
  Play,
  Plus,
  ShieldCheck,
  Square,
  Trash2,
  Users,
} from '../../lib/icones';
import type {
  AdvisorInfo,
  AdvisorRole,
  BoardDecisionDetail,
  BoardDecisionResponse,
  BoardMode,
  BoardRequest,
  BoardSynthesis,
  CoutAvis,
  PreparationDebat,
} from '../../services/api/board';
import { preparerDebat as preparerDebatDuMoteur } from '../../services/api/board';
import { AccordDebat } from './AccordDebat';
import { OuvertureEnCours, VueDebat } from './VueDebat';
import { finsDebat } from './filDebat';
import { CharacterPortrait } from './DecisionMissionPrototype';
import type { BoardRunState, BoardWorkspaceData, PrototypeAdvisorState } from './usePrototypeBoardData';
import type { ReadResource } from './usePrototypeReadData';
import { grantCloudConsent } from '../../lib/consent';
import { handleRovingFocus } from '../../lib/rovingFocus';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { Carte, CarteTete } from '../ui/Carte';
import { CompactMarkdown } from '../ui/CompactMarkdown';
import { EtatVide } from '../ui/EtatVide';
import { Etiquette, type TonEtiquette } from '../ui/Etiquette';
import { FormField } from '../ui/FormField';
import { Ligne } from '../ui/Ligne';
import { Spinner } from '../ui/Spinner';
import { Squelette } from '../ui/Squelette';
import { Textarea } from '../ui/Textarea';
import { modeDuBoardParDefaut } from '../../lib/modeDuBoardParDefaut';
import { ChoixDesFournisseurs, RappelDesFournisseurs } from '../board/ChoixDesFournisseurs';
import { useFournisseursDuBoard, type VerificationAvantLancement } from '../board/useFournisseursDuBoard';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import type { ChoixDuConseiller } from '../../lib/fournisseursDuBoard';
import { NOMS_DES_CONSEILLERS } from '../../lib/fournisseursDuBoard';
import { useDansLeVolet } from '../../lib/dansLeVolet';
import { Select } from '../ui/Select';
import { tailleDuModele, useOllamaDuBoard } from '../board/useOllamaDuBoard';

/*
 * DA « Application affinée », lot 7 (11/09/2026) : la carte d'historique et
 * le canevas de Décision prennent la forme de la maquette `decision.html` en
 * consommant les primitives du lot 1. Mêmes données, mêmes états, mêmes
 * destinations ; aucun appel réseau, aucun store, aucun parcours ne change.
 * Design challengé sept fois avant le code :
 * `docs/plans/2026-09-11-da-lot7-decision-design.md`.
 */

export type BoardTarget = string | 'new-board' | 'current' | null;

const advisorOrder: AdvisorRole[] = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];
const advisorPortraits: Record<AdvisorRole, number> = {
  analyst: 1, strategist: 2, devil: 3, pragmatic: 4, visionary: 5,
};

/** La taille d'icône du lot : 18 px partout, sauf les tailles nommées du Spinner. */
const ICONE = 'h-[18px] w-[18px]';

/** La grille des avis, celle de la maquette (`decision.html:15`). */
const GRILLE_AVIS = 'grid grid-cols-[repeat(auto-fill,minmax(16rem,1fr))] gap-3';

/* Même chaîne que `TodayDashboardCard.tsx:84-85` (lot 2). Recopiée et non
   partagée : les deux écrans ne bougent pas dans le même commit. */
const CLASSE_BOUTON_VUE =
  'inline-flex h-9 items-center rounded-md border border-border bg-surface px-4 text-sm font-semibold text-text transition-colors hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-bg';

/**
 * Le conteneur des deux chargements du canevas. Il lui reste ces deux
 * appelants : les quatre autres états passent aux primitives. En colonne,
 * sans quoi le texte et les barres se rangeraient côte à côte.
 */
function StateShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-48 flex-col items-center justify-center gap-3 px-5 py-8">
      {children}
    </div>
  );
}

function ChargementDuCanevas({ texte }: { texte: string }) {
  return (
    <StateShell>
      <p role="status" className="text-sm text-text-muted">{texte}</p>
      {/* `w-full max-w-sm` : la racine d'un Squelette n'a pas de largeur
          propre, un `w-[80%]` y vaudrait 80 % de zéro sous `items-center`. */}
      <Squelette className="w-full max-w-sm" largeur="w-[80%]" />
      <Squelette className="w-full max-w-sm" largeur="w-[60%]" />
    </StateShell>
  );
}

/** La rangée de chargement de l'historique (lot 2, `TodayDashboardCard.tsx:71-81`). */
function SqueletteDeLigne() {
  return (
    <div className="grid grid-cols-[2rem_1fr_auto] items-center gap-3 border-t border-border px-4 py-3">
      <Squelette largeur="w-8" classeBarre="h-8 rounded-sm" />
      <div className="flex flex-col gap-2">
        <Squelette largeur="w-[60%]" />
        <Squelette largeur="w-[40%]" />
      </div>
      <span />
    </div>
  );
}

const LIMITE_DECISIONS_ACCUEIL = 30;

function libelleDecisionsChargees(n: number): string {
  // Revue 30/08 : l'accueil ne lit que 30 décisions. Au plafond, le
  // total réel n'est pas un fait.
  if (n >= LIMITE_DECISIONS_ACCUEIL) {
    return `${n} décisions chargées (total non mesuré)`;
  }
  return `${n} décision${n > 1 ? 's' : ''} enregistrée${n > 1 ? 's' : ''}`;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Date inconnue' : date.toLocaleString('fr-FR', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function confidenceLabel(value: string): string {
  // Revue 30/08 : la valeur mesure l'accord entre conseillers, pas
  // la solidité factuelle de la recommandation.
  if (value === 'high') return 'Consensus élevé';
  if (value === 'medium') return 'Consensus moyen';
  if (value === 'low') return 'Consensus faible';
  return value || 'Consensus inconnu';
}

/** Un consensus faible est un accord entre avis, jamais une erreur (revue 30/08). */
function tonDuConsensus(value: string): TonEtiquette {
  return value === 'high' ? 'succes' : 'neutre';
}

/** Le mode n'est affiché que s'il a été enregistré : sinon c'est un fait non mesuré. */
function segmentDeMode(mode: string | undefined, avecPrefixe: boolean): string {
  if (!mode) return '';
  const nom = mode === 'sovereign' ? 'Souverain' : 'Cloud';
  return avecPrefixe ? `Mode ${nom.toLowerCase()}` : nom;
}

/** Les segments d'une meta, séparés par « · ». */
function joindre(segments: ReactNode[]): ReactNode[] {
  const sortie: ReactNode[] = [];
  segments.forEach((segment, index) => {
    if (index > 0) sortie.push(<span key={`sep-${index}`}> · </span>);
    sortie.push(<span key={index}>{segment}</span>);
  });
  return sortie;
}

// ---------------------------------------------------------------------------
// La carte d'historique
// ---------------------------------------------------------------------------

const CLASSE_DECISION =
  '@max-[34rem]:grid-cols-[2rem_minmax(0,1fr)] @max-[34rem]:gap-y-1 @max-[34rem]:[&>div:last-child]:col-start-2 @max-[34rem]:[&>div:last-child]:flex-wrap '
  + '@max-[34rem]:[&_.truncate]:line-clamp-2 @max-[34rem]:[&_.truncate]:whitespace-normal @max-[34rem]:[&_.truncate]:text-clip';

function libellesDecision({ debat, raison, question, recommendation }: BoardDecisionResponse) {
  const etat = debat ? (raison ? finsDebat[raison] : 'Débat en cours') : null;
  // Sans synthèse, le moteur range parfois l’état dans la recommandation.
  // Rendre cette deuxième ligne à la question si elle répète exactement l’état.
  const doublon = etat && raison !== 'termine' && recommendation === etat + '.';
  return {
    titre: etat ? `${etat} · ${question}` : question,
    detail: doublon ? undefined : recommendation,
    className: doublon
      ? CLASSE_DECISION + ' [&_button.truncate]:line-clamp-2 [&_button.truncate]:whitespace-normal [&_button.truncate]:text-clip [&_button.truncate]:[overflow-wrap:anywhere]'
      : CLASSE_DECISION,
  };
}

export function BoardHistoryCard({
  resource,
  run,
  onRetry,
  onOpenDecision,
  onNewBoard,
  onOpenCurrent,
  onOpenClassic,
  titre = 'Décision',
  sansActions = false,
  idTitre = 'board-history-title',
}: {
  resource: ReadResource<BoardWorkspaceData>;
  run: BoardRunState;
  onRetry: () => void;
  onOpenDecision: (decisionId: string) => void;
  onNewBoard: () => void;
  onOpenCurrent: () => void;
  onOpenClassic?: () => void;
  /** Q6 : dans l'écran Décision, la liste s'appelle « Décisions précédentes ». */
  titre?: string;
  /** Q6 : dans l'écran Décision, le formulaire est juste au-dessus. */
  sansActions?: boolean;
  /** La colonne et l'écran Décision peuvent montrer chacun leur liste. */
  idTitre?: string;
}) {
  const decisions = resource.status === 'ready' ? resource.data.decisions : [];
  const hasCurrentRun = run.status !== 'idle';

  return (
    /* `overflow-hidden` : la dernière rangée est le dernier élément de la
       carte et son survol n'a pas de rayon (`Ligne.tsx`), il déborderait les
       coins arrondis du bas. */
    <Carte
      as="section"
      className="@container overflow-hidden"
      aria-labelledby={idTitre}
      data-testid="board-history-card"
    >
      <CarteTete
        idTitre={idTitre}
        icone={<Scale className={ICONE} />}
        titre={titre}
        meta={resource.status === 'ready'
          ? libelleDecisionsChargees(resource.data.decisions.length)
          : 'Lecture de l’historique local'}
        actions={sansActions ? undefined : (
          <>
            <Button variant="primary" size="md" className="gap-1.5" onClick={onNewBoard}>
              <Plus className={ICONE} />Nouvelle question
            </Button>
            {onOpenClassic && <BoutonOuvrirLaVue vue="board" onOuvrir={onOpenClassic} className={CLASSE_BOUTON_VUE} />}
          </>
        )}
      />

      {hasCurrentRun && (
        /* Le testid vit sur l'enveloppe : `Ligne` n'a pas de rest props. La
           rangée n'est pas peinte, un domaine colore sa puce. */
        <div data-testid="board-current-run">
          <Ligne
            domaine="prospects"
            puce={run.status === 'running'
              ? <Spinner taille="bouton" />
              : run.status === 'complete'
                ? <CheckCircle2 aria-hidden="true" className={ICONE} />
                : <AlertCircle aria-hidden="true" className={ICONE} />}
            titre={run.question}
            detail={run.phase || run.status}
            coupe
            droite={<ChevronRight aria-hidden="true" className={ICONE} />}
            onClick={onOpenCurrent}
          />
        </div>
      )}

      {resource.status === 'loading' ? (
        <>
          <div aria-hidden="true">
            <SqueletteDeLigne />
            <SqueletteDeLigne />
            <SqueletteDeLigne />
          </div>
          <p role="status" className="px-4 py-3 text-sm text-text-muted">
            Je consulte les décisions…
          </p>
        </>
      ) : resource.status === 'error' ? (
        <div className="px-4 pt-3 pb-4">
          <Alerte
            data-testid="board-history-error"
            titre="Historique indisponible"
            icone={<AlertCircle className={ICONE} />}
            action={
              <Button variant="secondary" size="md" onClick={onRetry}>
                Réessayer
              </Button>
            }
          >
            {resource.error}
          </Alerte>
        </div>
      ) : decisions.length === 0 ? (
        <EtatVide
          data-testid="board-history-empty"
          titre="Aucune décision enregistrée"
          action={sansActions ? undefined : (
            <Button variant="primary" size="md" onClick={onNewBoard}>
              Convoquer le Board
            </Button>
          )}
        >
          Une délibération ne démarrera qu’après ta confirmation.
        </EtatVide>
      ) : (
        <div>
          {decisions.map((decision) => (
            <Ligne
              key={decision.id}
              domaine="prospects"
              puce={<History aria-hidden="true" className={ICONE} />}
              {...libellesDecision(decision)}
              coupe
              droite={
                <>
                  <span className="text-sm text-text-muted">
                    {formatDate(decision.created_at)}
                    {decision.mode ? ` · ${segmentDeMode(decision.mode, false)}` : ''}
                  </span>
                  {!decision.debat && (
                    <Etiquette ton={tonDuConsensus(decision.confidence)}>
                      {confidenceLabel(decision.confidence)}
                    </Etiquette>
                  )}
                  <ChevronRight aria-hidden="true" className={ICONE} />
                </>
              }
              onClick={() => onOpenDecision(decision.id)}
            />
          ))}
        </div>
      )}
    </Carte>
  );
}

// ---------------------------------------------------------------------------
// La question et sa meta
// ---------------------------------------------------------------------------

function CarteQuestion({
  question,
  contexte,
  meta,
  idQuestion,
}: {
  question: string;
  contexte?: string | null;
  meta: ReactNode;
  /** B-1914 : la suppression d'une décision se décrit par sa question. */
  idQuestion?: string;
}) {
  return (
    /* `p-4` : `Carte` ne pose aucune marge intérieure. */
    <Carte as="section" className="p-4">
      <h3 id={idQuestion} className="text-lg font-bold leading-6">{question}</h3>
      <p className="mt-1 text-sm font-medium text-text-muted">{meta}</p>
      {contexte && (
        <p className="mt-3 border-t border-border pt-3 text-sm leading-5 text-text-muted">
          {contexte}
        </p>
      )}
    </Carte>
  );
}

/** Une carte sans texte indique « Avis non rendu », même après la fin de l’appel. */
function estRendu(advisor: PrototypeAdvisorState): boolean {
  return advisor.content.trim().length > 0;
}

function etiquetteDuRun(run: BoardRunState, completed: number): ReactNode {
  if (run.status === 'running') {
    return <Etiquette ton="info">{`Délibération en cours · ${completed}/5 avis`}</Etiquette>;
  }
  if (run.status === 'complete') {
    return <Etiquette ton="succes">Décision enregistrée</Etiquette>;
  }
  if (run.status === 'error') {
    const rendus = Object.values(run.advisors).filter(estRendu).length;
    if (rendus > 0) {
      /* Sans dénominateur : un `error` posé à la synthèse laisse cinq avis
         rendus, et « partielle · 5/5 » dirait partiel et complet à la fois. */
      return (
        <Etiquette ton="attention">
          {`Délibération partielle · ${rendus} avis rendu${rendus > 1 ? 's' : ''}`}
        </Etiquette>
      );
    }
  }
  return null;
}

function metaDuRun(run: BoardRunState, completed: number): ReactNode {
  const segments: ReactNode[] = [];
  const statut = etiquetteDuRun(run, completed);
  if (statut) segments.push(statut);
  segments.push(segmentDeMode(run.mode, true));
  segments.push('5 conseillers');
  if (run.status === 'complete' && run.decisionId) {
    segments.push(`Identifiant : ${run.decisionId}`);
  }
  return joindre(segments);
}

function metaDuDetail(decision: BoardDecisionDetail): ReactNode {
  const segments: ReactNode[] = [
    <Etiquette ton="succes">Décision enregistrée</Etiquette>,
  ];
  const mode = segmentDeMode(decision.mode, true);
  if (mode) segments.push(mode);
  const n = decision.opinions.length;
  segments.push(`${n} conseiller${n > 1 ? 's' : ''}`);
  segments.push(formatDate(decision.created_at));
  return joindre(segments);
}

// ---------------------------------------------------------------------------
// La synthèse
// ---------------------------------------------------------------------------

function TeteDeSynthese() {
  /* `CarteTete` imposerait un `h2` : le canevas en a déjà un, et la question
     est un `h3`. Mêmes classes, à la main. */
  return (
    <div className="flex flex-wrap items-center gap-3 px-4 pt-4 pb-2">
      <span
        aria-hidden="true"
        className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent-tint text-accent"
      >
        <Scale className={ICONE} />
      </span>
      <div className="min-w-0 flex-1">
        <h3>Synthèse</h3>
        <p className="text-xs font-medium text-text-muted">
          Ce que les avis ont en commun, et ce qui les sépare
        </p>
      </div>
    </div>
  );
}

function CarteSynthese({ synthesis }: { synthesis: BoardSynthesis | null }) {
  return (
    <Carte
      as="article"
      className="border-l-[3px] border-l-accent-fill"
      data-testid="board-synthesis"
    >
      <TeteDeSynthese />
      <div className="space-y-3 px-4 pb-4">
        {synthesis ? (
          <>
            <div className="flex items-start gap-3 rounded-sm bg-accent-tint p-3">
              <Check aria-hidden="true" className={`${ICONE} shrink-0 text-accent`} />
              <p className="text-sm">
                <span className="font-semibold text-accent">Recommandation : </span>
                <b className="text-accent">{synthesis.recommendation}</b>
              </p>
            </div>
            <div>
              <Etiquette ton={tonDuConsensus(synthesis.confidence)}>
                {confidenceLabel(synthesis.confidence)}
              </Etiquette>
            </div>
            <div>
              <h4 className="text-sm font-bold text-text">Consensus</h4>
              <ul className="mt-2 space-y-2 text-sm leading-5 text-text">
                {synthesis.consensus_points.map((point) => (
                  <li key={point} className="flex gap-2">
                    <CheckCircle2 aria-hidden="true" className={`${ICONE} mt-0.5 shrink-0 text-success`} />
                    {point}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h4 className="text-sm font-bold text-text">Prochaines étapes</h4>
              <ol className="mt-2 space-y-2 text-sm leading-5 text-text">
                {synthesis.next_steps.map((step, index) => (
                  <li key={step} className="flex gap-2">
                    <span className="font-bold text-domaine-prospects">{index + 1}</span>
                    {step}
                  </li>
                ))}
              </ol>
            </div>
          </>
        ) : (
          <>
            <p className="text-sm text-text-muted">
              Synthèse en préparation, elle arrive après le dernier avis.
            </p>
            <Squelette largeur="w-[80%]" />
            <Squelette largeur="w-[60%]" />
          </>
        )}
      </div>
    </Carte>
  );
}

// ---------------------------------------------------------------------------
// Les avis
// ---------------------------------------------------------------------------

/** Au-delà, un avis se replie (même geste que le Board complet de la 0.89). */
const SEUIL_DE_REPLI = 900;

function AvisRepliable({ contenu }: { contenu: string }) {
  const [ouvert, setOuvert] = useState(false);
  const id = useId();
  const long = contenu.length > SEUIL_DE_REPLI;
  return (
    <>
      <div id={id} className={long && !ouvert ? 'max-h-48 overflow-hidden' : undefined}>
        <CompactMarkdown className="mt-3 text-sm leading-6">{contenu}</CompactMarkdown>
      </div>
      {long && (
        <Button variant="ghost" size="sm" className="mt-1" aria-expanded={ouvert} aria-controls={id} onClick={() => setOuvert((o) => !o)}>
          {ouvert ? 'Réduire' : 'Voir plus'}
        </Button>
      )}
    </>
  );
}

function coutAvis(usage: CoutAvis, mode?: string): string {
  if (usage.tarif_connu != null && (mode === 'sovereign' || usage.local === true)) return 'local, sans coût';
  if (usage.tarif_connu === false) return 'tarif inconnu';
  return typeof usage.cost_eur === 'number' ? formaterCout(usage.cost_eur, 4) : '';
}

function AdvisorOpinionCard({
  mode,
  advisor,
  info,
  enCours,
}: {
  mode: BoardMode;
  advisor?: PrototypeAdvisorState;
  info: AdvisorInfo;
  enCours: boolean;
}) {
  const contenu = advisor?.content ?? '';
  const cout = advisor && coutAvis(advisor, mode);
  const aDuContenu = contenu.trim().length > 0;
  const streaming = enCours && Boolean(advisor?.isRunning);
  // 0.91 (17 quindecies) : le modèle aussi, comme dans l'historique, pour
  // distinguer deux conseillers chez un même fournisseur.
  const meta = advisor?.provider
    ? (advisor.model ? `${advisor.provider} · ${advisor.model}` : advisor.provider)
    : info.personality;
  const pastille = <span className="h-2 w-2 rounded-full bg-border" />;

  /* Table du design, premier match. Pas de Spinner hors d'un run : après une
     erreur, un conseiller reste `isRunning: true` sans que rien ne tourne. */
  const icone = streaming
    ? <Spinner taille="ligne" />
    : aDuContenu && advisor?.isComplete
      ? <CheckCircle2 aria-hidden="true" className={`${ICONE} text-success`} />
      : pastille;

  return (
    <Carte as="section" className="p-3">
      <div className="flex items-center gap-2.5">
        <CharacterPortrait index={advisorPortraits[info.role]} className="h-8 w-8 rounded-full" />
        <div className="min-w-0 flex-1">
          <strong className="block text-sm font-semibold">{info.name}</strong>
          {meta ? <p className="truncate text-sm text-text-muted">{meta}</p> : null}
        </div>
        {icone}
      </div>

      {cout && <p className="text-sm text-text-muted">{cout}</p>}
      {aDuContenu ? (
        streaming ? (
          <p className="mt-3 whitespace-pre-wrap text-sm leading-5 text-text">
            {contenu}
            <span aria-hidden="true" className="ml-1 inline-block h-3.5 w-0.5 animate-pulse bg-accent align-text-bottom" />
          </p>
        ) : (
          <AvisRepliable contenu={contenu} />
        )
      ) : enCours ? (
        <div className="mt-3 space-y-2">
          {streaming && <Etiquette ton="neutre">Réfléchit…</Etiquette>}
          <Squelette largeur="w-[80%]" />
          <Squelette largeur="w-[60%]" />
        </div>
      ) : (
        <div className="mt-3">
          <Etiquette ton="erreur">Avis non rendu</Etiquette>
        </div>
      )}
    </Carte>
  );
}

function CarteAvisSauvegarde({ opinion, mode }: { mode?: string; opinion: BoardDecisionDetail['opinions'][number] }) {
  const cout = coutAvis(opinion, mode);
  const aDuContenu = opinion.content.trim().length > 0;
  return (
    <Carte as="section" className="p-3">
      <div className="flex items-center gap-2.5">
        <CharacterPortrait index={advisorPortraits[opinion.role]} className="h-8 w-8 rounded-full" />
        <div className="min-w-0 flex-1">
          <strong className="block text-sm font-semibold">{opinion.name}</strong>
          {/* Sans cette garde, une décision enregistrée avant le suivi des
              fournisseurs afficherait « provider inconnu » sur chaque carte. */}
          {(opinion.provider || opinion.model) && (
            <p className="truncate text-sm text-text-muted">
              {opinion.provider || 'provider inconnu'} · {opinion.model || 'modèle non mesuré'}
              {opinion.tarif_connu == null && cout && ' · ' + cout}
            </p>
          )}
        </div>
      </div>
      {opinion.tarif_connu != null && cout && <p className="text-sm text-text-muted">{cout}</p>}
      {aDuContenu ? (
        <AvisRepliable contenu={opinion.content} />
      ) : (
        <div className="mt-3">
          <Etiquette ton="erreur">Avis non rendu</Etiquette>
        </div>
      )}
    </Carte>
  );
}

function Divergences({ synthesis }: { synthesis: BoardSynthesis }) {
  return (
    <section>
      <h3 className="text-base">Où les avis divergent</h3>
      {synthesis.divergence_points.length > 0 ? (
        <ul className="mt-2 space-y-2 text-sm leading-5 text-text">
          {synthesis.divergence_points.map((point) => <li key={point}>{point}</li>)}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-text-muted">Aucune divergence enregistrée.</p>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// Le run en cours
// ---------------------------------------------------------------------------

function BoardRunView({
  run,
  advisors,
  onCancel,
  onHide,
  onReset,
}: {
  run: BoardRunState;
  advisors: AdvisorInfo[];
  onCancel: () => void;
  onHide?: () => void;
  onReset: () => void;
}) {
  const coutSynthese = run.synthesisUsage && coutAvis(run.synthesisUsage, run.mode);
  const completed = Object.values(run.advisors).filter((advisor) => advisor.isComplete).length;
  const [cancelConfirmationOpen, setCancelConfirmationOpen] = useState(false);
  const enCours = run.status === 'running';
  const titreAnnulation = useId();
  const continuerRef = useRef<HTMLButtonElement>(null);
  const incident = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    // Une coupure peut survenir après les cinq avis, loin de la zone visible.
    // Ne pas reprendre le focus à la personne qui les lit.
    incident.current?.scrollIntoView?.({ block: 'center' });
  }, [run.status]);

  useEffect(() => {
    if (enCours && cancelConfirmationOpen) continuerRef.current?.focus();
  }, [enCours, cancelConfirmationOpen]);

  if (run.debat) {
    const direct = { ...run.debat, masquer: onHide };
    if (run.status === 'error') {
      return (
        <div className="flex h-full flex-col gap-2">
          <p role="alert">{run.error}</p>
          <Button onClick={onReset}>Nouvelle question</Button>
          {!!run.debat.fil.length && <VueDebat fil={run.debat.fil} contexte={run.context} />}
        </div>
      );
    }
    if (!run.debat.fil.length) {
      return <OuvertureEnCours question={run.question} message={run.error || run.phase} direct={direct} />;
    }
    return (
      <VueDebat key={run.decisionId} fil={run.debat.fil} contexte={run.context}
        direct={direct} message={run.error} nouvelleQuestion={onReset}>
        {({ synthese }) => synthese && (
          <div className="space-y-3">
            <CarteSynthese synthesis={synthese} />
            <Divergences synthesis={synthese} />
          </div>
        )}
      </VueDebat>
    );
  }

  return (
    <div className="space-y-4" data-testid="board-run-view">
      <CarteQuestion question={run.question} contexte={run.context} meta={metaDuRun(run, completed)} />

      {/* La progression reste au-dessus des cinq cartes : dans un panneau qui
          défile, le seul indicateur vivant ne doit pas tomber sous elles. */}
      {enCours && (
        /* La teinte de l'accent : c'est la seule zone vivante d'un panneau
           qui défile, elle ne doit pas se lire comme un blanc. */
        <div className="rounded-md border border-accent-cyan/30 bg-accent-tint p-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-accent" role="status">
            {run.isSearchingWeb
              ? <Globe aria-hidden="true" className={`${ICONE} animate-pulse`} />
              : <Spinner taille="bouton" />}
            {run.phase}
          </div>
          <div
            className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-label="Progression de la délibération"
            aria-valuemin={0}
            aria-valuemax={5}
            aria-valuenow={completed}
            aria-valuetext={`${completed} conseiller${completed > 1 ? 's' : ''} sur 5 terminé${completed > 1 ? 's' : ''}`}
          >
            <div
              className="h-full bg-domaine-prospects transition-[width]"
              style={{ width: `${Math.max(4, completed / 5 * 100)}%` }}
            />
          </div>
        </div>
      )}

      {/* Q6 : repris du Board complet, l'attente d'un modèle local se dit. */}
      {enCours && run.mode === 'sovereign' && (
        <p className="text-sm text-text-muted" data-testid="board-note-souveraine">
          Mode souverain : les conseillers sont interrogés un par un, sur cette machine. Un modèle local peut prendre une minute avant le premier avis.
        </p>
      )}

      {run.webSearchMessage && <p role="status" className="text-sm text-text-muted">{run.webSearchMessage}</p>}

      {(run.synthesis || enCours) && <CarteSynthese synthesis={run.synthesis} />}

      {coutSynthese && <p className="text-sm text-text-muted">Synthèse · {coutSynthese}</p>}
      <div className={GRILLE_AVIS}>{advisorOrder.map((role) => {
        const info = advisors.find((advisor) => advisor.role === role)
          || { role, name: NOMS_DES_CONSEILLERS[role], emoji: '', color: '', personality: '' };
        return <AdvisorOpinionCard key={role} mode={run.mode} advisor={run.advisors[role]} info={info} enCours={enCours} />;
      })}</div>

      {run.synthesis && <Divergences synthesis={run.synthesis} />}

      {(run.status === 'error' || run.status === 'persistence_error') && (
        <Alerte ref={incident} titre={run.status === 'persistence_error' ? 'Sauvegarde non vérifiée.' : 'Délibération incomplète.'}>
          {run.error}
          {Object.values(run.advisors).some(estRendu) && (
            <> Les avis reçus restent visibles.{run.status === 'error' && ' La sauvegarde de la décision n’est pas confirmée.'}</>
          )}
        </Alerte>
      )}
      {run.status === 'cancelled' && (
        <div className="rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-sm text-warning">
          Délibération annulée. Aucun résultat complet n’est présenté comme une décision.
        </div>
      )}

      {enCours && cancelConfirmationOpen ? (
        /* Fond `surface` : `Button danger` rend la teinte d'erreur, le geste
           destructeur disparaîtrait sur un bloc de la même teinte. */
        <div
          className="rounded-md border border-error/40 bg-surface p-3 text-sm text-text"
          data-testid="board-cancel-confirmation"
          role="group"
          aria-labelledby={titreAnnulation}
        >
          <strong id={titreAnnulation} className="text-error">Annuler la délibération engagée ?</strong>
          <p className="mt-1">
            Les appels en cours seront interrompus. Tu peux aussi masquer ce panneau et laisser le Board continuer en arrière-plan.
          </p>
          <div className="mt-3 flex justify-end gap-2">
            <Button ref={continuerRef} variant="secondary" size="md" onClick={() => { setCancelConfirmationOpen(false); onHide?.(); }}>
              Continuer en arrière-plan
            </Button>
            <Button
              variant="danger"
              size="md"
              onClick={() => { setCancelConfirmationOpen(false); onCancel(); }}
            >
              Confirmer l’annulation
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex justify-end gap-2">
          {enCours ? (
            <Button
              variant="danger"
              size="md"
              className="gap-1.5"
              onClick={() => setCancelConfirmationOpen(true)}
            >
              <Square className={`${ICONE} fill-current`} />Annuler la délibération
            </Button>
          ) : (
            <Button variant="primary" size="md" onClick={onReset}>Nouvelle question</Button>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Le formulaire
// ---------------------------------------------------------------------------

const QUESTION_TROP_COURTE = 'La question doit contenir au moins 10 caractères.';

function serviceDeSynthese(info: VerificationAvantLancement['synthese']): string {
  if (!info) return 'service principal non vérifié';
  const service = info.fournisseur === 'ollama'
    ? (info.locale == null ? 'Ollama' : info.locale ? 'Ollama local' : 'Ollama distant')
    : libelleDuFournisseur(info.fournisseur);
  return [service, info.modele].filter(Boolean).join(' · ');
}

type PreparerDebat = (demande: BoardRequest) => Promise<PreparationDebat>;
type LancerBoard = (demande: BoardRequest, carte?: PreparationDebat) => Promise<void>;

function NewBoardForm({
  advisors,
  run,
  onStart,
  preparerDebat,
}: {
  advisors: AdvisorInfo[];
  run: BoardRunState;
  onStart: LancerBoard;
  preparerDebat: PreparerDebat;
}) {
  const [question, setQuestion] = useState('');
  const [context, setContext] = useState('');
  const [mode, setMode] = useState<BoardMode>('cloud');
  // Q6 (05/12) : la sonde Ollama du Board complet. Souverain n'est proposé
  // que si Ollama répond avec un modèle local ; sinon il dit pourquoi.
  const ollama = useOllamaDuBoard();
  const souverainIndisponible = !ollama.disponible;
  // Décision du 25/09 : Souverain par défaut quand Ollama est le service
  // choisi ; un choix fait à la main n'est jamais écrasé. Q6 : comme dans
  // le Board complet, seulement si Ollama répond.
  const modeChoisiRef = useRef(false);
  const [modeSuggere, setModeSuggere] = useState<BoardMode | null>(null);
  useEffect(() => {
    let vivant = true;
    void modeDuBoardParDefaut().then((suggere) => {
      if (vivant) setModeSuggere(suggere);
    });
    return () => { vivant = false; };
  }, []);
  useEffect(() => {
    if (!modeChoisiRef.current && modeSuggere === 'sovereign' && ollama.disponible) setMode('sovereign');
  }, [modeSuggere, ollama.disponible]);
  // Le modèle local de chaque conseiller : le plus petit par défaut, déclaré
  // tel qu'il est affiché (B-110 : sinon le moteur en choisissait un autre).
  const [modelesLocaux, setModelesLocaux] = useState<Record<string, string>>({});
  useEffect(() => {
    if (mode !== 'sovereign' || ollama.modeles.length === 0) return;
    const noms = new Set(ollama.modeles.map((m) => m.name));
    const defaut = ollama.modeles[0].name;
    setModelesLocaux((avant) => {
      let change = false;
      const apres = { ...avant };
      for (const role of advisorOrder) {
        if (!apres[role] || !noms.has(apres[role])) {
          apres[role] = defaut;
          change = true;
        }
      }
      return change ? apres : avant;
    });
  }, [mode, ollama.modeles]);
  const [confirmationSnapshot, setConfirmationSnapshot] = useState<
    (BoardRequest & { advisorCount: number; synthese: string; tarifsInconnus: string[]; tarifLarge?: string; choix: ChoixDuConseiller[] | null }) | null
  >(null);
  const [error, setError] = useState<string | null>(null);
  const erreurQuestion = error === QUESTION_TROP_COURTE ? error : undefined;
  const [debat, setDebat] = useState<{ demande: BoardRequest; carte: PreparationDebat; tarifLarge?: string } | null>(null);
  const [enCours, setEnCours] = useState(false);
  const preparation = useRef<AbortController | null>(null);
  useEffect(() => () => preparation.current?.abort(), []);
  useEffect(() => {
    if (confirmationSnapshot?.mode !== 'cloud' && debat?.demande.mode !== 'cloud') return;
    function reprendre() {
      setConfirmationSnapshot(null);
      setDebat(null);
      setError('Les réglages ont changé. Prépare à nouveau ta demande pour vérifier les modèles.');
    }
    window.addEventListener('therese:llm-config-changed', reprendre);
    return () => window.removeEventListener('therese:llm-config-changed', reprendre);
  }, [confirmationSnapshot, debat]);
  const champQuestion = useRef<HTMLTextAreaElement>(null);
  const boutonDebat = useRef<HTMLButtonElement>(null);
  const descriptionDebat = useId();
  const descriptionAvis = useId();
  const titreConfirmation = useId();
  const carteAvis = useRef<HTMLDivElement>(null);
  const annulerRef = useRef<HTMLButtonElement>(null);
  const preparerRef = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    if (!confirmationSnapshot) return;
    carteAvis.current?.scrollIntoView?.({ block: 'start' });
    annulerRef.current?.focus({ preventScroll: true });
  }, [confirmationSnapshot]);

  // 0.90, lot B : en Cloud, le fournisseur de chaque conseiller parmi les
  // clés saisies, montré avant le lancement (même choix que le panneau).
  const fournisseurs = useFournisseursDuBoard(mode === 'cloud');

  function validateSnapshot(snapshot: BoardRequest): string | null {
    if (snapshot.question.trim().length < 10) {
      return QUESTION_TROP_COURTE;
    }
    if (snapshot.mode !== 'cloud' && snapshot.mode !== 'sovereign') {
      return 'Le mode de délibération figé est invalide.';
    }
    if (snapshot.mode === 'sovereign' && !ollama.disponible) {
      return 'Ollama ne répond pas : le mode Souverain en a besoin, sur cette machine. Vérifie Ollama ou passe en Cloud.';
    }
    return null;
  }

  function retourAuDebat() {
    setDebat(null);
    requestAnimationFrame(() => boutonDebat.current?.focus());
  }

  async function confirmerDebat() {
    if (!debat || enCours) return;
    const erreur = validateSnapshot(debat.demande);
    if (erreur) {
      setError(erreur);
      retourAuDebat();
      return;
    }
    setEnCours(true);
    try {
      // Le moteur consigne l’accord propre à cette carte au clic.
      await onStart(debat.demande, debat.carte);
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : 'Impossible de lancer le débat.');
      retourAuDebat();
    } finally {
      setEnCours(false);
    }
  }

  async function requestConfirmation(preparer?: PreparerDebat) {
    if (enCours || preparation.current) return;
    const snapshot: BoardRequest = {
      question: question.trim(),
      context: context.trim() || undefined,
      mode,
      ollama_models: mode === 'sovereign' ? { ...modelesLocaux } : undefined,
    };
    const validationError = validateSnapshot(snapshot);
    if (validationError) {
      setError(validationError);
      if (validationError === QUESTION_TROP_COURTE) {
        requestAnimationFrame(() => {
          // WebKitGTK coupe le haut de la saisie si seul le curseur est en vue.
          champQuestion.current?.focus({ preventScroll: true });
          champQuestion.current?.scrollIntoView?.({ block: 'center' });
        });
      }
      return;
    }
    setEnCours(true);
    setError(null);
    const controle = new AbortController();
    preparation.current = controle;
    try {
      const verification = mode === 'cloud' ? await fournisseurs.verifierAvantLancement(controle.signal) : null;
      if (controle.signal.aborted) return;
      if (verification?.erreur) {
        setError(verification.erreur);
        return;
      }
      const demande = { ...snapshot, fournisseurs: verification?.fournisseurs, modeles: verification?.modeles };
      const tarifLarge = verification?.tarifLarge;
      if (preparer) {
        const carte = await preparer(demande);
        if (verification && carte.participants.some(p => {
          const attendu = p.id === 'therese' ? verification.synthese : verification.choix?.find(c => c.role === p.id);
          return preversionMistral(p.fournisseur, p.modele)
            && (attendu?.fournisseur !== p.fournisseur || attendu.modele !== p.modele);
        })) {
          throw new Error('Les modèles ont changé. Prépare le débat à nouveau pour vérifier les destinataires.');
        }
        setDebat({ demande, carte, tarifLarge });
      } else {
        setConfirmationSnapshot({
          ...demande, advisorCount: advisors.length || 5, choix: verification?.choix ?? null,
          tarifLarge,
          tarifsInconnus: verification?.tarifsInconnus ?? [],
          synthese: mode === 'sovereign' ? 'Ollama local' : serviceDeSynthese(verification?.synthese),
        });
      }
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : 'Impossible de préparer la demande.');
    } finally {
      preparation.current = null;
      setEnCours(false);
    }
  }

  function confirmStart() {
    if (!confirmationSnapshot) return;
    const validationError = validateSnapshot(confirmationSnapshot);
    if (validationError) {
      setError(validationError);
      setConfirmationSnapshot(null);
      return;
    }
    if (confirmationSnapshot.mode === 'cloud') {
      // Consentement dédié au Board : il vaut pour l'ENSEMBLE des
      // fournisseurs configurés des conseillers (multi-fournisseurs).
      grantCloudConsent('llm', 'board', ['question', 'contexte utile', 'profil local utile', 'résultats web']);
    }
    void onStart({
      question: confirmationSnapshot.question,
      context: confirmationSnapshot.context,
      mode: confirmationSnapshot.mode,
      fournisseurs: confirmationSnapshot.mode === 'cloud' ? confirmationSnapshot.fournisseurs : undefined,
      modeles: confirmationSnapshot.mode === 'cloud' ? confirmationSnapshot.modeles : undefined,
      ollama_models: confirmationSnapshot.mode === 'sovereign' ? confirmationSnapshot.ollama_models : undefined,
    });
  }

  const classeDuMode = (actif: boolean) =>
    `rounded-md border p-3 text-left text-sm ${actif ? 'border-domaine-prospects bg-domaine-prospects-tint' : 'border-border'}`;

  return (
    <div className="space-y-4" data-testid="board-new-form">
      <fieldset
        disabled={confirmationSnapshot !== null || debat !== null || enCours}
        onChangeCapture={() => setConfirmationSnapshot(null)}
        className="contents [&:disabled>*]:opacity-70"
        data-testid="board-form-fields"
      >
        <Carte as="section" className="space-y-3 p-4">
          <FormField label="Question stratégique" htmlFor="board-question" error={erreurQuestion}>
            <Textarea
              ref={champQuestion}
              id="board-question"
              aria-label="Question stratégique"
              value={question}
              onChange={(event) => { setQuestion(event.target.value); setError(null); }}
              placeholder="Quelle décision veux-tu éclairer ?"
              className="h-28 leading-6 [@media(max-height:760px)]:h-16"
            />
          </FormField>
          <FormField label="Contexte utile, facultatif" htmlFor="board-context">
            <Textarea
              id="board-context"
              aria-label="Contexte du Board"
              value={context}
              onChange={(event) => setContext(event.target.value)}
              placeholder="Contraintes, hypothèses, chiffres ou échéance…"
              className="h-24 leading-5 [@media(max-height:760px)]:h-12"
            />
          </FormField>
        </Carte>

        <Carte as="section" className="p-4">
          <h3 id="board-mode-label" className="text-sm font-bold text-text">Mode de délibération</h3>
          <div className="mt-3 grid grid-cols-2 gap-2" role="radiogroup" aria-labelledby="board-mode-label">
            <button
              type="button"
              role="radio"
              aria-checked={mode === 'cloud'}
              tabIndex={mode === 'cloud' ? 0 : -1}
              onKeyDown={(event) => handleRovingFocus(event, '[role="radio"]', 'horizontal')}
              onClick={() => { modeChoisiRef.current = true; setMode('cloud'); }}
              className={classeDuMode(mode === 'cloud')}
            >
              <Globe aria-hidden="true" className={`${ICONE} text-domaine-prospects [@media(max-height:760px)]:hidden`} />
              <strong className="mt-2 block text-sm text-text [@media(max-height:760px)]:mt-0">Cloud</strong>
              <span className="mt-1 block text-sm leading-4 text-text-muted">Services d’IA configurés et recherche web.</span>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={mode === 'sovereign'}
              aria-disabled={souverainIndisponible || undefined}
              aria-describedby={souverainIndisponible ? 'board-souverain-raison' : undefined}
              tabIndex={mode === 'sovereign' ? 0 : -1}
              onKeyDown={(event) => handleRovingFocus(event, '[role="radio"]', 'horizontal')}
              onClick={() => {
                if (souverainIndisponible) return;
                modeChoisiRef.current = true;
                setMode('sovereign');
              }}
              className={`${classeDuMode(mode === 'sovereign')} ${souverainIndisponible ? 'cursor-not-allowed' : ''}`}
            >
              <ShieldCheck aria-hidden="true" className={`${ICONE} text-domaine-prospects [@media(max-height:760px)]:hidden`} />
              <strong className="mt-2 block text-sm text-text [@media(max-height:760px)]:mt-0">Souverain</strong>
              <span className="mt-1 block text-sm leading-4 text-text-muted">Ollama local, sans recherche web.</span>
            </button>
          </div>
          {souverainIndisponible && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <p id="board-souverain-raison" className="text-sm text-text-muted" role="status">
                {ollama.verification
                  ? 'Vérification d’Ollama…'
                  : `Souverain indisponible : ${ollama.raison ?? 'Ollama ne répond pas sur cette machine'}.`}
              </p>
              {!ollama.verification && (
                <Button variant="secondary" size="sm" onClick={ollama.verifier}>Vérifier Ollama</Button>
              )}
            </div>
          )}
        </Carte>

        {mode === 'sovereign' && ollama.modeles.length > 0 && (
          <Carte as="section" className="space-y-2 p-4" data-testid="board-modeles-locaux">
            <h3 className="text-sm font-bold text-text">Le modèle local de chaque conseiller</h3>
            <p className="text-sm text-text-muted">
              Le plus petit modèle est proposé : il demande le moins de mémoire. Un modèle plus gros répond mieux, plus lentement.
            </p>
            <ul className="space-y-2">
              {advisorOrder.map((role) => (
                <li key={role} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                  <label htmlFor={`board-modele-${role}`} className="text-sm text-text">{NOMS_DES_CONSEILLERS[role]}</label>
                  <div className="min-w-0 max-w-full flex-1 basis-56">
                    <Select
                      id={`board-modele-${role}`}
                      value={modelesLocaux[role] ?? ollama.modeles[0].name}
                      options={ollama.modeles.map((m) => ({
                        value: m.name,
                        label: tailleDuModele(m.size) ? `${m.name} (${tailleDuModele(m.size)})` : m.name,
                      }))}
                      onChange={(event) => setModelesLocaux((avant) => ({ ...avant, [role]: event.target.value }))}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </Carte>
        )}

        {mode === 'cloud' && (
          <Carte as="section" className="p-4">
            <ChoixDesFournisseurs fournisseurs={fournisseurs} />
          </Carte>
        )}

        <Carte as="section" className="p-4">
          <div className="flex items-center gap-2 text-sm font-bold text-text">
            <Users aria-hidden="true" className={`${ICONE} text-domaine-prospects`} />
            Conseillers réellement configurés
          </div>
          <div className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(min(7rem,100%),1fr))] gap-2">
            {advisorOrder.map((role) => {
              const advisor = advisors.find((item) => item.role === role);
              return (
                <div key={role} className="min-w-0 text-center [overflow-wrap:anywhere]">
                  <CharacterPortrait index={advisorPortraits[role]} className="mx-auto h-9 w-9 rounded-sm border border-text" />
                  <span className="mt-1 block text-sm text-text-muted">{advisor?.name || NOMS_DES_CONSEILLERS[role]}</span>
                  {/* Q6 : la personnalité de chacun, comme l'arc du Board complet. */}
                  {advisor?.personality && <span className="block text-xs leading-4 text-text-muted">{advisor.personality}</span>}
                </div>
              );
            })}
          </div>
        </Carte>
      </fieldset>

      {error && !erreurQuestion && <p id="board-form-error" className="text-sm font-semibold text-error" role="alert">{error}</p>}

      {debat && (
        <AccordDebat demande={debat.demande} carte={debat.carte} tarifLarge={debat.tarifLarge} enCours={enCours}
          confirmer={() => void confirmerDebat()} annuler={retourAuDebat} />
      )}

      {confirmationSnapshot && (
        <div
          ref={carteAvis}
          className="flex max-h-[min(100cqh,calc(100dvh-10rem))] min-h-44 flex-col rounded-md border border-accent-cyan/30 bg-accent-tint p-3 [overflow-wrap:anywhere]"
          data-testid="board-confirmation"
          role="group"
          aria-labelledby={titreConfirmation}
        >
          <div className="flex min-h-0 items-start gap-2 overflow-y-auto pe-1 text-sm text-accent"
            role="region" tabIndex={0} aria-label="Détail de l’avis rapide">
            <ShieldCheck aria-hidden="true" className={`${ICONE} shrink-0`} />
            <div className="min-w-0">
              <strong id={titreConfirmation}>Confirmer le lancement du Board · Avis rapide</strong>
              <p className="mt-1 font-semibold">Question : {confirmationSnapshot.question}</p>
              {confirmationSnapshot.context && <p>Contexte : {confirmationSnapshot.context}</p>}
              <p>Mode : {confirmationSnapshot.mode === 'cloud' ? 'Cloud avec recherche web' : 'Souverain via Ollama local'}</p>
              <p>Conseillers : {confirmationSnapshot.advisorCount}</p>
              <p>Synthèse par {confirmationSnapshot.synthese}</p>
              {confirmationSnapshot.tarifLarge && <p>{confirmationSnapshot.tarifLarge}</p>}
              {confirmationSnapshot.mode === 'cloud' && <RappelDesFournisseurs choix={confirmationSnapshot.choix} />}
              {confirmationSnapshot.mode === 'sovereign' && confirmationSnapshot.ollama_models && (
                <ul className="mt-1 space-y-0.5" aria-label="Modèles locaux des conseillers">
                  {advisorOrder.map((role) => (
                    <li key={role}>{NOMS_DES_CONSEILLERS[role]} : {confirmationSnapshot.ollama_models?.[role] ?? 'choisi par le moteur'}</li>
                  ))}
                </ul>
              )}
              {confirmationSnapshot.tarifsInconnus.length > 0 && (
                <p className="mt-1 font-semibold text-warning">
                  Les plafonds du jour et du mois ne comptent pas les appels à tarif inconnu
                  {' ('}{confirmationSnapshot.tarifsInconnus.join(', ')}).
                </p>
              )}
              {/* B-1463 : comme BoardPanel (B-642), le paragraphe du cloud ne
                  s'affiche plus sous un lancement 100 % local. */}
              {confirmationSnapshot.mode === 'cloud' ? (
                <p className="mt-1 font-semibold">
                  Le mode cloud transmet la question, le contexte, le profil local utile et les résultats web aux fournisseurs configurés. Jusqu’à six appels au service d’IA peuvent consommer des crédits.
                </p>
              ) : (
                <p className="mt-1 font-semibold">
                  Tout reste sur cette machine : la question, le contexte et les avis passent par Ollama en local, un conseiller après l’autre. Ollama doit être disponible ; aucun repli vers le cloud n’aura lieu.
                </p>
              )}
            </div>
          </div>
          <div className="mt-3 flex shrink-0 flex-wrap justify-end gap-2">
            <Button
              ref={annulerRef}
              variant="secondary"
              size="md"
              onClick={() => {
                setConfirmationSnapshot(null);
                requestAnimationFrame(() => preparerRef.current?.focus());
              }}
            >
              Annuler
            </Button>
            {/* `disabled` pendant un run : le filet contre un second POST. */}
            <Button
              variant="primary"
              size="md"
              className="gap-1.5"
              disabled={run.status === 'running'}
              onClick={confirmStart}
            >
              <Play className={`${ICONE} fill-current`} />Confirmer et lancer
            </Button>
          </div>
        </div>
      )}

      {!confirmationSnapshot && !debat && (
        <div className="flex flex-wrap justify-end gap-3">
          <div className="flex flex-1 basis-60 flex-col justify-between gap-2">
            <p id={descriptionDebat} className="text-sm text-text-muted">
              <strong className="text-text">Débat</strong> · {mode === 'cloud' ? 'Deux relances, 25 appels' : 'Une relance, 11 appels'} au plus. Tu peux intervenir.
            </p>
            <Button ref={boutonDebat} aria-describedby={descriptionDebat} aria-disabled={enCours}
              onClick={() => void requestConfirmation(preparerDebat)}>Préparer le débat</Button>
          </div>
          <div className="flex flex-1 basis-60 flex-col justify-between gap-2">
            <p id={descriptionAvis} className="text-sm text-text-muted">
              <strong className="text-text">Avis rapide</strong> · Cinq avis et une synthèse, six appels au plus.
            </p>
            <Button ref={preparerRef} variant="secondary" className="gap-1.5"
              aria-describedby={descriptionAvis} aria-disabled={enCours}
              onClick={() => void requestConfirmation()}>
              <Scale className={ICONE} />Préparer la délibération
            </Button>
          </div>
          {enCours && <p role="status" className="w-full text-sm text-text-muted">Vérification des destinataires…</p>}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Le détail d'une décision enregistrée
// ---------------------------------------------------------------------------

function SuppressionDeLaDecision({ onDelete, decritPar }: { onDelete: () => Promise<void>; decritPar?: string }) {
  const [confirmer, setConfirmer] = useState(false);
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const conserverRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (confirmer) conserverRef.current?.focus(); }, [confirmer]);

  async function supprimer() {
    setEnCours(true);
    setErreur(null);
    try {
      await onDelete();
    } catch (e) {
      setErreur(e instanceof Error && e.message ? e.message : 'La suppression n’a pas abouti. La décision est conservée.');
      setEnCours(false);
    }
  }

  return (
    <div className="space-y-2">
      {confirmer ? (
        <div role="group" aria-label="Confirmer la suppression" className="flex flex-wrap items-center gap-2 rounded-md border border-error/30 bg-[var(--color-error-tint)] p-3">
          <p className="flex-1 text-sm font-semibold text-error">Supprimer cette décision ? Cette action est irréversible.</p>
          <Button ref={conserverRef} variant="ghost" size="sm" onClick={() => setConfirmer(false)} disabled={enCours}>Conserver la décision</Button>
          <Button variant="danger" size="sm" onClick={() => void supprimer()} disabled={enCours}>
            {enCours ? <Spinner taille="bouton" /> : null}Supprimer définitivement
          </Button>
        </div>
      ) : (
        <div className="flex justify-end">
          {/* B-1914 : visible sans survol, et décrit par la question de la décision. */}
          <Button variant="ghost" size="sm" className="gap-1.5" onClick={() => setConfirmer(true)} aria-describedby={decritPar}>
            <Trash2 aria-hidden="true" className={ICONE} />Supprimer la décision
          </Button>
        </div>
      )}
      {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
    </div>
  );
}

function DecisionDetail({ decision, onDelete }: { decision: BoardDecisionDetail; onDelete?: (id: string) => Promise<void> }) {
  const idQuestion = useId();
  if (decision.debat) {
    const fil = decision.fil;
    if (fil?.[0]?.type !== 'ouverture') {
      return <Alerte titre="Le fil du débat est indisponible.">Rouvre la décision depuis l’historique.</Alerte>;
    }
    return (
      <div className="h-full" data-testid="board-decision-detail">
        <VueDebat key={decision.id} fil={fil} contexte={decision.context} idQuestion={idQuestion}>
          {({ synthese, fin }) => (
            <div className="space-y-3">
              {synthese && <><CarteSynthese synthesis={synthese} /><Divergences synthesis={synthese} /></>}
              {fin && onDelete && <SuppressionDeLaDecision onDelete={() => onDelete(decision.id)} decritPar={idQuestion} />}
            </div>
          )}
        </VueDebat>
      </div>
    );
  }
  const coutSynthese = decision.synthesis_usage && coutAvis(decision.synthesis_usage, decision.mode);
  return (
    <div className="space-y-4" data-testid="board-decision-detail">
      <CarteQuestion question={decision.question} contexte={decision.context} meta={metaDuDetail(decision)} idQuestion={idQuestion} />
      <CarteSynthese synthesis={decision.synthesis} />
      <div className={GRILLE_AVIS}>
        {decision.opinions.map((opinion) => (
          <CarteAvisSauvegarde key={opinion.role} mode={decision.mode} opinion={opinion} />
        ))}
      </div>
      <Divergences synthesis={decision.synthesis} />

      {decision.web_sources && decision.web_sources.length > 0 && (
        <Carte as="section" className="p-4">
          <h4 className="text-sm font-bold text-text">Extraits du moteur de recherche</h4>
          <div className="mt-3 space-y-2">
            {decision.web_sources.map((source) => (
              <a
                key={source.url}
                href={source.url}
                target="_blank"
                rel="noreferrer"
                className="flex items-start gap-2 rounded-md bg-surface-2 p-3 text-sm text-text hover:text-domaine-prospects"
              >
                <ExternalLink aria-hidden="true" className={`${ICONE} mt-0.5 shrink-0`} />
                <span>
                  <strong className="block">{source.title || source.url}</strong>
                  {source.snippet && (
                    <span className="mt-1 block text-sm leading-5 text-text-muted">{source.snippet}</span>
                  )}
                </span>
              </a>
            ))}
          </div>
        </Carte>
      )}

      {decision.synthesis_usage && (decision.synthesis_usage.provider || decision.synthesis_usage.model) && (
        <div className="rounded-md border border-accent-cyan/30 bg-accent-tint px-3 py-2 text-sm text-accent">
          Synthèse : {decision.synthesis_usage.provider || 'provider inconnu'} · {decision.synthesis_usage.model || 'modèle non mesuré'}
          {coutSynthese && ' · ' + coutSynthese}
        </div>
      )}

      {onDelete && <SuppressionDeLaDecision onDelete={() => onDelete(decision.id)} decritPar={idQuestion} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Le canevas
// ---------------------------------------------------------------------------

export function BoardWorkspaceCanvas({
  resource,
  decisionResource,
  run,
  target,
  onRetry,
  onRetryDecision,
  onStart,
  preparerDebat = preparerDebatDuMoteur,
  onCancel,
  onHide,
  onReset,
  onOpenClassic,
  onOpenDecision,
  onDelete,
}: {
  resource: ReadResource<BoardWorkspaceData>;
  decisionResource: ReadResource<BoardDecisionDetail> | null;
  run: BoardRunState;
  target: BoardTarget;
  onRetry: () => void;
  onRetryDecision: () => void;
  onStart: LancerBoard;
  preparerDebat?: PreparerDebat;
  onCancel: () => void;
  onHide?: () => void;
  onReset: () => void;
  onOpenClassic?: () => void;
  /** Q6 : l'écran Décision unique porte aussi l'historique (sous le formulaire). */
  onOpenDecision?: (decisionId: string) => void;
  /** Q6 : et la suppression d'une décision, avec confirmation (Board complet). */
  onDelete?: (decisionId: string) => Promise<void>;
}) {
  const advisors = resource.status === 'ready' ? resource.data.advisors : [];
  const showRun = run.status !== 'idle' && (target === 'current' || target === 'new-board');
  const dansLeVolet = useDansLeVolet();
  const ecranUnique = onOpenDecision !== undefined;
  const surUneDecision = !showRun && target !== 'new-board' && target !== 'current';
  const debatVisible = (showRun && run.debat) || (surUneDecision && decisionResource?.status === 'ready' && decisionResource.data.debat);

  return (
    <div className="flex h-full flex-col">
      {dansLeVolet ? (
        // Q6 : l'en-tête du volet dit « Décision » ; l'accroche reste.
        // Patrick (1 366 × 700, carte des personas du 05/12) : à moins de 760 px
        // de haut, l'accroche se retire et les champs se resserrent, pour que
        // « Qui reçoit la question » soit visible sans défiler.
        <div className="border-b border-border px-5 py-3 [@media(max-height:760px)]:hidden">
          <p className="text-sm text-text-muted">
            <strong className="font-semibold text-text">Convoque ton Board</strong> : cinq regards, leurs divergences et une synthèse sauvegardée dans l’historique local.
          </p>
        </div>
      ) : (
        /* `pr-16` : le bouton Fermer est en absolu à droite du bandeau. */
        <div className="border-b border-border px-5 py-4 pr-16">
          {/* Pas de `mt-2` : il réservait l'écart au sur-titre, parti avec le lot. */}
          <h2 className="text-xl font-bold tracking-[-0.02em] text-text">Décision</h2>
          <p className="mt-1 text-sm text-text-muted">
            Cinq regards, leurs divergences et une synthèse sauvegardée dans l’historique local.
          </p>
        </div>
      )}

      <div className={`min-h-0 flex-1 overflow-y-auto p-5 ${!showRun && !surUneDecision ? '[container-type:size]' : ''} ${debatVisible ? '[@media(max-height:600px)]:py-1' : ''}`}>
        {/* Q6 : dans l'écran Décision unique, la question reste posable même si
            l'historique ne se lit pas (comme le Board complet) : la carte des
            décisions précédentes dit alors son erreur, avec Réessayer. */}
        {!ecranUnique && resource.status === 'loading' ? (
          <ChargementDuCanevas texte="Chargement du Board…" />
        ) : !ecranUnique && resource.status === 'error' ? (
          <Alerte
            titre={resource.error ?? undefined}
            icone={<AlertCircle className={ICONE} />}
            action={<Button variant="secondary" size="md" onClick={onRetry}>Réessayer</Button>}
          />
        ) : showRun ? (
          <BoardRunView run={run} advisors={advisors} onCancel={onCancel} onHide={onHide} onReset={onReset} />
        ) : target === 'new-board' || target === 'current' ? (
          <div className="space-y-6">
            <NewBoardForm advisors={advisors} run={run} onStart={onStart} preparerDebat={preparerDebat} />
            {ecranUnique && (
              <BoardHistoryCard
                resource={resource}
                run={run}
                onRetry={onRetry}
                onOpenDecision={onOpenDecision}
                onNewBoard={onReset}
                onOpenCurrent={onReset}
                titre="Décisions précédentes"
                idTitre="board-decisions-precedentes-titre"
                sansActions
              />
            )}
          </div>
        ) : !decisionResource || decisionResource.status === 'loading' ? (
          <ChargementDuCanevas texte="Chargement de la décision…" />
        ) : decisionResource.status === 'error' ? (
          <Alerte
            titre={decisionResource.error ?? undefined}
            icone={<AlertCircle className={ICONE} />}
            action={<Button variant="secondary" size="md" onClick={onRetryDecision}>Réessayer</Button>}
          />
        ) : (
          <DecisionDetail decision={decisionResource.data} onDelete={onDelete} />
        )}
      </div>

      {ecranUnique && surUneDecision ? (
        // Q6 : d'une décision passée, on revient à la question (ou au Board en cours).
        <div className={`border-t border-border bg-surface p-4 ${debatVisible ? '[@media(max-height:600px)]:py-1.5' : ''}`}>
          <Button variant="secondary" size="md" className="gap-1.5" onClick={onReset}>
            {run.status === 'running' ? 'Revenir à la délibération en cours' : <><Plus className={ICONE} />Nouvelle question</>}
          </Button>
        </div>
      ) : onOpenClassic && !dansLeVolet ? (
        <div className="border-t border-border bg-surface p-4">
          <BoutonOuvrirLaVue vue="board" onOuvrir={onOpenClassic} className={CLASSE_BOUTON_VUE} />
        </div>
      ) : null}
    </div>
  );
}
