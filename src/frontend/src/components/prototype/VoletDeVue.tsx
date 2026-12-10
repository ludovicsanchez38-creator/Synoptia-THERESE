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
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowLeft, Calendar, FolderOpen, Mail, Maximize2, Minimize2, PanelRightClose, Scale, Users } from '../../lib/icones';
import { usePanelStore } from '../../stores/panelStore';
import type { OuvrirOrigineEcheance } from '../calendar/CalqueEcheances';
import { DansLeVolet } from '../../lib/dansLeVolet';
import { PoigneeDuVolet } from './PoigneeDuVolet';
import { isMacPlatform } from '../../lib/platform';
import { handleRovingFocus } from '../../lib/rovingFocus';
import { CLASSES_SEGMENTS, classeSegment } from '../ui/segments.classes';
import {
  LIBELLES_DES_ONGLETS_CLIENTS,
  LIBELLES_DU_VOLET,
  ONGLETS_CLIENTS,
  ONGLETS_DU_MAIL,
  raccourciAgrandir,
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
  email: <Mail size={22} aria-hidden="true" />,
  calendar: <Calendar size={22} aria-hidden="true" />,
  crm: <Users size={22} aria-hidden="true" />,
  board: <Scale size={22} aria-hidden="true" />,
  files: <FolderOpen size={22} aria-hidden="true" />,
};

/**
 * La bulle d'un bouton réduit à son picto (0.90.1) : le texte de l'attribut
 * `data-bulle`, dessiné en `::after` sous le bouton au survol et au focus
 * clavier. Rien n'est ajouté au DOM : le nom accessible du bouton ne change
 * pas et aucun texte n'est doublé. Le bouton doit être `relative`.
 */
const BULLE_COMMUNE =
  'after:pointer-events-none after:absolute after:top-[var(--haut-bulle-entete,100%)] after:z-50 after:mt-1.5 after:whitespace-nowrap after:rounded-md after:border after:border-border after:bg-surface after:px-2 after:py-1 after:text-xs after:font-semibold after:text-text after:opacity-0 after:shadow-sm after:transition-opacity hover:after:opacity-100 focus-visible:after:opacity-100';
// Bouton enfoncé : le volet ouvert porte déjà le nom, la bulle masquerait Agrandir.
export const BULLE_DU_BOUTON = `${BULLE_COMMUNE} after:left-1/2 after:-translate-x-1/2 aria-pressed:after:hidden`;
/** Pour le dernier bouton de la barre, dont la bulle centrée sortait de la fenêtre. */
export const BULLE_DU_BOUTON_A_DROITE = `${BULLE_COMMUNE} after:right-0`;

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
            data-bulle={`${LIBELLES_DU_VOLET[vue]} · ${raccourciDuVolet(vue)}`}
            onClick={(event) => onBasculer(vue, event.currentTarget)}
            className={`${BULLE_DU_BOUTON} relative flex h-9 w-9 items-center justify-center rounded-full border text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              actif ? 'border-accent bg-accent-tint text-accent' : 'border-transparent text-text-muted hover:bg-surface-2 hover:text-text'
            }`}
          >
            {ICONES_DU_VOLET[vue]}
            {/* 0.90.1 (Ludo, TG 24700 et 24776) : le picto seul, le mot dans le nom
                accessible, et une bulle au survol comme au focus clavier. */}
            <span className="sr-only">{LIBELLES_DU_VOLET[vue]}</span>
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
  // Lot 7 : le changement de taille s'annonce. Le bouton change de nom
  // (Agrandir, Réduire) : il ne porte plus `aria-pressed`, qui faisait dire
  // « Réduire, enfoncé ». Rien n'est annoncé à l'ouverture, seulement au geste.
  const [annonce, setAnnonce] = useState('');
  const agrandiPrecedent = useRef(agrandi);
  useEffect(() => {
    if (agrandiPrecedent.current === agrandi) return;
    agrandiPrecedent.current = agrandi;
    setAnnonce(agrandi ? `${libelle} agrandi, sur toute la largeur.` : `${libelle} réduit, à côté de l’écran principal.`);
  }, [agrandi, libelle]);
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
      <span role="status" className="sr-only" data-annonce-du-volet>{annonce}</span>
      <div className="ml-auto flex items-center gap-1.5">
        {!pleinePage && (
          <button
            type="button"
            onClick={onBasculerAgrandi}
            title={`${agrandi ? 'Réduire' : 'Agrandir'} (${raccourciAgrandir()})`}
            aria-keyshortcuts={isMacPlatform() ? 'Meta+Shift+Enter' : 'Control+Shift+Enter'}
            className={BOUTON_D_EN_TETE}
          >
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
      {/* 0.91 (17 ter) : la poignée de largeur, à côté de la conversation
          seulement. Elle est en `absolute` : elle se place sur le bord gauche
          du cadre `relative` (`classeDuCadre`), pas dans l'en-tête, et couvre
          toute la hauteur du volet. Après Fermer dans l'ordre de tabulation. */}
      {!agrandi && !pleinePage && <PoigneeDuVolet />}
    </div>
  );
}

export interface OngletDuVolet<T extends string> {
  id: T;
  libelle: string;
}

/**
 * La rangée d'onglets d'un volet (Clients ; Mail au lot 4, Q7), juste sous son
 * en-tête : de vrais onglets (flèches, Début, Fin), qui commandent la zone de
 * la vue. Un seul onglet visible (les autres modules masqués) : pas de rangée.
 */
export function OngletsDuVolet<T extends string>({
  libelle,
  onglets,
  actif,
  idPanneau,
  onChoisir,
  prefixeId = 'volet-onglet',
}: {
  libelle: string;
  onglets: readonly OngletDuVolet<T>[];
  actif: T;
  idPanneau: string;
  onChoisir: (onglet: T) => void;
  /** Deux rangées peuvent coexister (la Rédaction gardée, masquée) : des identifiants distincts. */
  prefixeId?: string;
}) {
  if (onglets.length < 2) return null;
  return (
    <div className="shrink-0 border-b border-border bg-surface px-3 py-1.5">
      <div role="tablist" aria-label={libelle} className={CLASSES_SEGMENTS}>
        {onglets.map((o) => {
          const choisi = o.id === actif;
          return (
            <button
              key={o.id}
              id={`${prefixeId}-${o.id}`}
              type="button"
              role="tab"
              aria-selected={choisi}
              aria-controls={idPanneau}
              tabIndex={choisi ? 0 : -1}
              data-onglet={o.id}
              onKeyDown={(event) => handleRovingFocus(event, '[role="tab"]', 'horizontal')}
              onClick={() => { if (!choisi) onChoisir(o.id); }}
              className={`${classeSegment(choisi)} font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring`}
            >
              {o.libelle}
            </button>
          );
        })}
      </div>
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
  onRedaction,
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
  /** Q7 de Ludo (05/12) : le volet Mail a deux onglets, Rédaction et Boîte. */
  onRedaction?: () => void;
}) {
  const openNewContact = usePanelStore((state) => state.openNewContact);
  const openEditContact = usePanelStore((state) => state.openEditContact);
  const ongletsVisibles = ongletsClients ?? ONGLETS_CLIENTS;
  const ongletsMail = vue === 'email' && onRedaction !== undefined;
  const avecOnglets = (vue === 'crm' && ongletsVisibles.length > 1) || ongletsMail;
  const ongletActif = ongletsMail ? 'boite' : ongletClients;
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
      />
      {ongletsMail && (
        <OngletsDuVolet
          libelle="Mail"
          onglets={ONGLETS_DU_MAIL}
          actif="boite"
          idPanneau="volet-de-vue-panneau"
          onChoisir={(onglet) => { if (onglet === 'redaction') onRedaction?.(); }}
        />
      )}
      {avecOnglets && !ongletsMail && (
        <OngletsDuVolet
          libelle="Clients"
          onglets={ongletsVisibles.map((id) => ({ id, libelle: LIBELLES_DES_ONGLETS_CLIENTS[id] }))}
          actif={ongletClients}
          idPanneau="volet-de-vue-panneau"
          onChoisir={onOngletClients}
        />
      )}
      <div
        id="volet-de-vue-panneau"
        role={avecOnglets ? 'tabpanel' : undefined}
        aria-labelledby={avecOnglets ? `volet-onglet-${ongletActif}` : undefined}
        className="flex min-h-0 flex-1 flex-col overflow-hidden"
      >
        <DansLeVolet.Provider value>
          <Suspense fallback={<div role="status" className="grid h-full place-items-center text-sm text-text-muted">Chargement…</div>}>
            {vue === 'email' && <EmailPanel standalone />}
            {vue === 'calendar' && <CalendarPanel standalone onOuvrirOrigine={onOuvrirOrigineEcheance} />}
            {vue === 'crm' && ongletClients !== 'contacts' && <CRMPanel standalone />}
            {vue === 'crm' && ongletClients === 'contacts' && (
              <MemoryPanel standalone onNewContact={openNewContact} onEditContact={openEditContact} />
            )}
            {vue === 'files' && <div className="h-full overflow-auto p-4"><FileBrowser /></div>}
          </Suspense>
        </DansLeVolet.Provider>
      </div>
    </aside>
  );
}
