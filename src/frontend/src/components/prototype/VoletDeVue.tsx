/**
 * THÉRÈSE 0.90, lot 3 : le volet de droite.
 *
 * Choix de Ludo (05/12/2026) : cinq boutons en haut à droite (q1 de la carte
 * 04, « CRM » devenu « Clients », q3 de la carte 05), une vue à la fois dans
 * un volet à droite de la conversation, avec Agrandir (q2), et sous 1 280 px
 * une pleine page avec un bouton Retour (q7). Les parcours Écrire, Retrouver,
 * Préparer et Décider s'ouvrent dans le volet de leur vue (q2 de la carte 05) :
 * même cadre, même en-tête au nom du bouton.
 *
 * Les vues sont celles de la 0.89, montées telles quelles (mode `standalone`,
 * comme dans `PrototypeUnifiedViewCanvas`). Leurs retouches internes (Agenda
 * en semaine, Pipeline en liste…) sont pour le lot 4.
 */
import { lazy, Suspense, useEffect, useRef, type ReactNode } from 'react';
import { ArrowLeft, Calendar, FolderOpen, Mail, Maximize2, Minimize2, PanelRightClose, Scale, Users } from 'lucide-react';
import { usePanelStore } from '../../stores/panelStore';
import type { OuvrirOrigineEcheance } from '../calendar/CalqueEcheances';
import {
  LIBELLES_DU_VOLET,
  raccourciDuVolet,
  VUES_DU_VOLET,
  type OngletClients,
  type VueDuVolet,
  classeDuCadre,
} from './surfacesDeLaCoque';

const EmailPanel = lazy(() => import('../email').then((m) => ({ default: m.EmailPanel })));
const CalendarPanel = lazy(() => import('../calendar').then((m) => ({ default: m.CalendarPanel })));
const CRMPanel = lazy(() => import('../crm').then((m) => ({ default: m.CRMPanel })));
const MemoryPanel = lazy(() => import('../memory/MemoryPanel').then((m) => ({ default: m.MemoryPanel })));
const FileBrowser = lazy(() => import('../files/FileBrowser').then((m) => ({ default: m.FileBrowser })));

const ICONES_DU_VOLET: Record<VueDuVolet, ReactNode> = {
  email: <Mail className="h-4 w-4" aria-hidden="true" />,
  calendar: <Calendar className="h-4 w-4" aria-hidden="true" />,
  crm: <Users className="h-4 w-4" aria-hidden="true" />,
  board: <Scale className="h-4 w-4" aria-hidden="true" />,
  files: <FolderOpen className="h-4 w-4" aria-hidden="true" />,
};

/** Les cinq boutons du haut à droite. */
export function BoutonsDuVolet({
  vues = VUES_DU_VOLET,
  vueAffichee,
  onBasculer,
}: {
  /** Les boutons dont le module n'est pas masqué, dans l'ordre fixe. */
  vues?: readonly VueDuVolet[];
  vueAffichee: VueDuVolet | null;
  onBasculer: (vue: VueDuVolet, declencheur: HTMLButtonElement) => void;
}) {
  return (
    <div role="group" aria-label="Vues" className="flex items-center gap-1">
      {vues.map((vue) => {
        const actif = vueAffichee === vue;
        return (
          <button
            key={vue}
            type="button"
            data-entree={`volet:${vue}`}
            aria-pressed={actif}
            title={`${LIBELLES_DU_VOLET[vue]} (${raccourciDuVolet(vue)})`}
            onClick={(event) => onBasculer(vue, event.currentTarget)}
            className={`flex h-9 items-center gap-1.5 rounded-full border px-2.5 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              actif ? 'border-accent bg-accent-tint text-accent' : 'border-transparent text-text-muted hover:bg-surface-2 hover:text-text'
            }`}
          >
            {ICONES_DU_VOLET[vue]}
            {/* Sous 1 100 px le mot reste dans le nom accessible (même règle que B-761). */}
            <span className="max-[1100px]:sr-only">{LIBELLES_DU_VOLET[vue]}</span>
          </button>
        );
      })}
    </div>
  );
}

const BOUTON_D_EN_TETE =
  'inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 text-sm font-semibold text-text-muted hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

/**
 * L'en-tête unique d'un volet : le nom du bouton, Agrandir ou Réduire, Fermer ;
 * en pleine page, Retour. Le titre reçoit le focus à l'ouverture et à chaque
 * changement de vue.
 */
export function EnTeteDuVolet({
  vue,
  titreId,
  agrandi,
  pleinePage,
  onBasculerAgrandi,
  onFermer,
  children,
}: {
  vue: VueDuVolet;
  titreId: string;
  agrandi: boolean;
  pleinePage: boolean;
  onBasculerAgrandi: () => void;
  onFermer: () => void;
  /** Ce que la vue ajoute à l'en-tête (les onglets de Clients). */
  children?: ReactNode;
}) {
  const titreRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    titreRef.current?.focus({ preventScroll: true });
  }, [vue]);
  const libelle = LIBELLES_DU_VOLET[vue];
  return (
    // Une div, pas un <header> : la bannière de la page reste unique.
    <div className="flex h-12 shrink-0 items-center gap-2 border-b border-border bg-surface px-3">
      {pleinePage && !agrandi && (
        <button type="button" onClick={onFermer} aria-label={`Retour : fermer ${libelle}`} className={BOUTON_D_EN_TETE}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Retour
        </button>
      )}
      <h2 ref={titreRef} id={titreId} tabIndex={-1} data-dialog-autofocus className="-mx-1 flex items-center gap-2 rounded-sm px-1 py-0.5 text-sm font-semibold text-text outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <span className="text-accent">{ICONES_DU_VOLET[vue]}</span>
        {libelle}
      </h2>
      {children}
      <div className="ml-auto flex items-center gap-1.5">
        {!pleinePage && (
          <button type="button" onClick={onBasculerAgrandi} aria-pressed={agrandi} className={BOUTON_D_EN_TETE}>
            {agrandi ? <Minimize2 className="h-4 w-4" aria-hidden="true" /> : <Maximize2 className="h-4 w-4" aria-hidden="true" />}
            <span>{agrandi ? 'Réduire' : 'Agrandir'}</span>
          </button>
        )}
        {(!pleinePage || agrandi) && (
          <button type="button" onClick={onFermer} aria-label={`Fermer ${libelle}`} title={`Fermer ${libelle} (Échap)`} className={BOUTON_D_EN_TETE}>
            <PanelRightClose className="h-4 w-4" aria-hidden="true" />
            <span>Fermer</span>
          </button>
        )}
      </div>
    </div>
  );
}

/** Les onglets du volet Clients : le Pipeline et les Contacts de la 0.89. */
export function OngletsClients({
  onglet,
  onglets = ['pipeline', 'contacts'],
  onChoisir,
}: {
  onglet: OngletClients;
  onglets?: readonly OngletClients[];
  onChoisir: (onglet: OngletClients) => void;
}) {
  // Un seul onglet visible (l'autre module est masqué) : pas de sélecteur.
  if (onglets.length < 2) return null;
  return (
    <div role="group" aria-label="Clients" className="ml-2 flex items-center gap-1 rounded-full border border-border bg-surface-2 p-0.5">
      {onglets.map((o) => (
        <button
          key={o}
          type="button"
          aria-pressed={onglet === o}
          onClick={() => onChoisir(o)}
          className={`rounded-full px-3 py-1 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
            onglet === o ? 'bg-surface text-text shadow-sm' : 'text-text-muted hover:text-text'
          }`}
        >
          {o === 'pipeline' ? 'Pipeline' : 'Contacts'}
        </button>
      ))}
    </div>
  );
}

/** Le volet d'une vue (Mail, Agenda, Clients, Fichiers). Décision est monté à part, pour durer. */
export function VoletDeVue({
  vue,
  agrandi,
  pleinePage,
  ongletClients,
  ongletsClients,
  onOngletClients,
  onBasculerAgrandi,
  onFermer,
  onOuvrirOrigineEcheance,
}: {
  vue: Exclude<VueDuVolet, 'board'>;
  agrandi: boolean;
  pleinePage: boolean;
  ongletClients: OngletClients;
  ongletsClients?: readonly OngletClients[];
  onOngletClients: (onglet: OngletClients) => void;
  onBasculerAgrandi: () => void;
  onFermer: () => void;
  onOuvrirOrigineEcheance?: OuvrirOrigineEcheance;
}) {
  const openNewContact = usePanelStore((state) => state.openNewContact);
  const openEditContact = usePanelStore((state) => state.openEditContact);
  return (
    <aside
      role="region"
      aria-labelledby="volet-de-vue-titre"
      data-testid="volet-de-vue"
      data-vue={vue}
      data-agrandi={agrandi || pleinePage ? 'true' : 'false'}
      className={classeDuCadre(agrandi || pleinePage)}
    >
      <EnTeteDuVolet
        vue={vue}
        titreId="volet-de-vue-titre"
        agrandi={agrandi}
        pleinePage={pleinePage}
        onBasculerAgrandi={onBasculerAgrandi}
        onFermer={onFermer}
      >
        {vue === 'crm' && <OngletsClients onglet={ongletClients} onglets={ongletsClients} onChoisir={onOngletClients} />}
      </EnTeteDuVolet>
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <Suspense fallback={<div role="status" className="grid h-full place-items-center text-sm text-text-muted">Chargement…</div>}>
          {vue === 'email' && <EmailPanel standalone />}
          {vue === 'calendar' && <CalendarPanel standalone onOuvrirOrigine={onOuvrirOrigineEcheance} />}
          {vue === 'crm' && ongletClients === 'pipeline' && <CRMPanel standalone />}
          {vue === 'crm' && ongletClients === 'contacts' && (
            <MemoryPanel standalone onNewContact={openNewContact} onEditContact={openEditContact} />
          )}
          {vue === 'files' && <div className="h-full overflow-auto p-4"><FileBrowser /></div>}
        </Suspense>
      </div>
    </aside>
  );
}
