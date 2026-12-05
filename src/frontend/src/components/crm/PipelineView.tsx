/**
 * THÉRÈSE v2 - Pipeline View (CRM Phase 5)
 *
 * Vue Kanban du pipeline commercial avec 8 étapes (P-132 : Perdu).
 * Drag & Drop via @dnd-kit.
 */

import { contactDisplayName } from '../prototype/prototypeReadModels';
import { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Alerte } from '../ui/Alerte';
import { Etiquette } from '../ui/Etiquette';
import { cn } from '../../lib/utils';
import {
  decompteEtapesCachees,
  defilementVersEtapesCachees,
  mentionDEtapesCachees,
  type EtapesHorsCadre,
  type MesureColonne,
} from './etapesCachees';
import { PIPELINE_ETAPES, etiquetteDEtape } from './pipelineEtapes';
import { ExplicationDuScore } from './ExplicationDuScore';
import {
  DndContext,
  DragOverlay,
  rectIntersection,
  useSensor,
  useSensors,
  PointerSensor,
  KeyboardSensor,
  useDroppable,
  type DragStartEvent,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  verticalListSortingStrategy,
  useSortable,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { accessibiliteGlisserDeposer, laCarteDe } from '../../lib/accessibiliteGlisserDeposer';
import { useDemoMask } from '../../hooks';
import type { ContactResponse } from '../../services/api';

const PIPELINE_STAGES = PIPELINE_ETAPES;

/** P-157 : pastille discrète, surface unie. Le fondu, lui, n'est pas un bouton. */
const CLASSE_INDICE =
  'inline-flex items-center rounded-full border border-border bg-surface px-3 py-1 text-sm font-medium text-text-muted shadow-sm hover:text-text';

function colonnesMesurees(grille: HTMLElement): MesureColonne[] {
  return Array.from(grille.querySelectorAll<HTMLElement>('[data-colonne]'), (colonne) => ({
    gauche: colonne.offsetLeft,
    largeur: colonne.offsetWidth,
  }));
}

interface PipelineViewProps {
  contacts: ContactResponse[];
  etatsEtape?: ReadonlyMap<string, string | null>;
  onContactClick: (contact: ContactResponse) => void;
  onStageChange: (contactId: string, newStage: string) => void;
}

export function PipelineView({ contacts, etatsEtape, onContactClick, onStageChange }: PipelineViewProps) {
  const { maskText } = useDemoMask();
  const [contactsByStage, setContactsByStage] = useState<Record<string, ContactResponse[]>>({});
  const [activeContact, setActiveContact] = useState<ContactResponse | null>(null);
  // B-1383 : la carte déposée dans une autre colonne n'y apparaît qu'après la
  // réponse du moteur, sous un autre parent : l'ancien nœud part avec le
  // focus. On retient la carte pour lui rendre le focus dans sa colonne.
  const carteDeposee = useRef<{ id: string; stage: string } | null>(null);
  const grilleRef = useRef<HTMLDivElement>(null);
  const indiceGaucheRef = useRef<HTMLButtonElement>(null);
  const indiceDroiteRef = useRef<HTMLButtonElement>(null);
  const [etapesCachees, setEtapesCachees] = useState<EtapesHorsCadre>({ aGauche: 0, aDroite: 0 });

  // B-237 : sans `coordinateGetter`, dnd-kit avance son pointeur virtuel de
  // 25 px par flèche — dans des colonnes minmax(15rem, 1fr), la carte
  // reste au-dessus d'elle-même et aucune cible n'est jamais annoncée.
  // `sortableKeyboardCoordinates` saute de conteneur en conteneur.
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 8 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );

  useEffect(() => {
    const grouped = PIPELINE_STAGES.reduce((acc, stage) => {
      acc[stage.id] = contacts.filter(c => c.stage === stage.id);
      return acc;
    }, {} as Record<string, ContactResponse[]>);

    setContactsByStage(grouped);
  }, [contacts]);

  useEffect(() => {
    const deposee = carteDeposee.current;
    if (!deposee || !contactsByStage[deposee.stage]?.some((c) => c.id === deposee.id)) return;
    carteDeposee.current = null;
    const selecteur = `[data-colonne="${echapperPourCss(deposee.stage)}"] [data-carte="${echapperPourCss(deposee.id)}"]`;
    const nouvelle = grilleRef.current?.querySelector<HTMLElement>(selecteur);
    const actif = document.activeElement as HTMLElement | null;
    // Seulement si le focus est perdu (page) ou resté sur l'ancienne carte :
    // un focus posé ailleurs entre-temps n'est pas volé.
    const focusPerdu = !actif || actif === document.body || actif.dataset.carte === deposee.id;
    if (nouvelle && focusPerdu && actif !== nouvelle) nouvelle.focus();
  }, [contactsByStage]);

  // B-237 : Échap pendant un glissé descendait toute la cascade de la coque
  // jusqu'à `collapseEmbeddedView()` — la vue CRM entière se fermait au geste
  // qui devait seulement annuler le déplacement. dnd-kit écoute sur `document`
  // et a déjà annulé quand la coque, qui écoute sur `window`, prend la main :
  // il ne reste qu'à absorber la touche. Le handler se retire à l'annulation
  // (`onDragCancel`), faute de quoi il avalerait TOUS les Échap suivants.
  useEffect(() => {
    if (!activeContact) return;
    return pushEscapeHandler(() => {});
  }, [activeContact]);

  // P-157 : l'indice suit le défilement et le redimensionnement. Tant que
  // tout tient, il n'y a rien à montrer (y compris à 1440 px).
  useEffect(() => {
    const grille = grilleRef.current;
    if (!grille) return;
    const mesurer = () => {
      const suivant = decompteEtapesCachees(
        { scrollLeft: grille.scrollLeft, clientWidth: grille.clientWidth },
        colonnesMesurees(grille),
      );
      // B-1742 : le bouton du bord atteint va disparaître. Rendre son focus à la
      // grille avant le démontage permet de poursuivre aux flèches.
      // Un focus posé ailleurs pendant le défilement reste à sa place.
      const actif = document.activeElement;
      if (
        (suivant.aGauche === 0 && actif === indiceGaucheRef.current)
        || (suivant.aDroite === 0 && actif === indiceDroiteRef.current)
      ) {
        grille.focus({ preventScroll: true });
      }
      setEtapesCachees((courant) => (
        courant.aGauche === suivant.aGauche && courant.aDroite === suivant.aDroite ? courant : suivant
      ));
    };
    mesurer();
    grille.addEventListener('scroll', mesurer, { passive: true });
    window.addEventListener('resize', mesurer);
    const observateur = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(mesurer);
    observateur?.observe(grille);
    return () => {
      grille.removeEventListener('scroll', mesurer);
      window.removeEventListener('resize', mesurer);
      observateur?.disconnect();
    };
  }, []);

  function defilerVers(cote: 'gauche' | 'droite') {
    const grille = grilleRef.current;
    if (!grille) return;
    const destination = defilementVersEtapesCachees(
      { scrollLeft: grille.scrollLeft, clientWidth: grille.clientWidth },
      colonnesMesurees(grille),
      cote,
    );
    if (destination === null) return;
    grille.scrollTo({ left: destination, behavior: 'smooth' });
  }

  /** Colonne visée par une cible de dépôt : une colonne, ou la carte survolée. */
  function stageDepuisCible(overId: string): string | null {
    const stageIds: string[] = PIPELINE_STAGES.map((s) => s.id);
    if (stageIds.includes(overId)) return overId;
    for (const stage of stageIds) {
      if (contactsByStage[stage]?.some((c) => c.id === overId)) return stage;
    }
    return null;
  }

  function nomDuContact(contactId: string): string {
    const contact = contacts.find((c) => c.id === contactId);
    if (!contact) return 'Contact';
    // B-1443 : une fiche sans nom s'appelle par son entreprise, pas « Contact ».
    return maskText(contactDisplayName(contact));
  }

  function libelleDuStage(stageId: string | null): string | null {
    return PIPELINE_STAGES.find((s) => s.id === stageId)?.label ?? null;
  }

  function handleDragStart(event: DragStartEvent) {
    const contactId = event.active.id as string;
    const contact = contacts.find((c) => c.id === contactId);
    if (contact) setActiveContact(contact);
  }

  function handleDragEnd(event: DragEndEvent) {
    setActiveContact(null);

    const { active, over } = event;
    if (!over) return;

    const contactId = active.id as string;
    if (etatsEtape?.get(contactId) === null) return;

    const targetStage = stageDepuisCible(over.id as string);

    if (!targetStage) return;

    const currentContact = contacts.find((c) => c.id === contactId);
    if (!currentContact || currentContact.stage === targetStage) return;

    carteDeposee.current = { id: contactId, stage: targetStage };
    onStageChange(contactId, targetStage);
  }

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={rectIntersection}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={() => setActiveContact(null)}
      // B-237 puis B-441 : consignes et annonces en français, par les noms,
      // depuis le jeu PARTAGÉ des trois autres tableaux (un seul lexique).
      accessibility={accessibiliteGlisserDeposer((id) => {
        const identifiant = String(id);
        const stage = libelleDuStage(identifiant);
        if (stage) return `la colonne ${stage}`;
        return contacts.some((c) => c.id === identifiant)
          ? laCarteDe(nomDuContact(identifiant))
          : null;
      })}
    >
      {/* B-1426 : la grille défile en largeur ; nommée et focalisable, elle
          défile aussi aux flèches, colonnes vides comprises.
          `relative` : offsetParent des colonnes, pour mesurer le débordement.
          0.90, lot 4 : requêtes de conteneur, pas de fenêtre. Dans le volet
          (720 px) ou une fenêtre étroite, les six étapes se rangent sur
          plusieurs lignes, sans défilement de côté ; le tableau en une ligne ne
          revient qu'à partir de 64 rem de large (volet agrandi, page). */}
      <div className="@container">
        {/* B-1756 : les indices précèdent la grille, pour que leur focus ne
            descende pas sous toutes les cartes d’une colonne dense. */}
        {(etapesCachees.aGauche > 0 || etapesCachees.aDroite > 0) && (
          <div aria-live="polite" className="mb-2 flex items-center gap-2">
            {etapesCachees.aGauche > 0 && (
              <button
                ref={indiceGaucheRef}
                type="button"
                onClick={() => defilerVers('gauche')}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter') return;
                  event.preventDefault();
                  defilerVers('gauche');
                }}
                className={CLASSE_INDICE}
              >
                {mentionDEtapesCachees(etapesCachees.aGauche, 'gauche')}
              </button>
            )}
            {etapesCachees.aDroite > 0 && (
              <button
                ref={indiceDroiteRef}
                type="button"
                onClick={() => defilerVers('droite')}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter') return;
                  event.preventDefault();
                  defilerVers('droite');
                }}
                className={cn(CLASSE_INDICE, 'ml-auto')}
              >
                {mentionDEtapesCachees(etapesCachees.aDroite, 'droite')}
              </button>
            )}
          </div>
        )}
        <div className="relative">
          <div
            ref={grilleRef}
            role="region"
            aria-label="Étapes du pipeline"
            tabIndex={0}
            data-disposition="conteneur"
            className="relative grid grid-cols-[repeat(auto-fill,minmax(14rem,1fr))] gap-3 pb-2 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-ring @5xl:grid-flow-col @5xl:grid-cols-none @5xl:auto-cols-[minmax(15rem,1fr)] @5xl:overflow-x-auto @5xl:snap-x @5xl:snap-proximity"
          >
            {PIPELINE_STAGES.map((stage) => (
              <DroppableStage key={stage.id} stage={stage} count={contactsByStage[stage.id]?.length || 0}>
                <SortableContext
                  items={(contactsByStage[stage.id] || []).map((c) => c.id)}
                  strategy={verticalListSortingStrategy}
                >
                  <AnimatePresence>
                    {contactsByStage[stage.id]?.map((contact) => (
                      <SortableContactCard
                        key={contact.id}
                        contact={contact}
                        étatÉtape={etatsEtape?.get(contact.id)}
                        onClick={() => onContactClick(contact)}
                      />
                    ))}
                  </AnimatePresence>
                </SortableContext>
              </DroppableStage>
            ))}
          </div>
          {/* P-157 : fondu du côté où des étapes restent. Le fond de page se
              confond avec les colonnes : le voile prend le jeton texte. */}
          {etapesCachees.aGauche > 0 && (
            <div
              aria-hidden="true"
              data-fondu="gauche"
              className="pointer-events-none absolute inset-y-0 left-0 w-10 bg-gradient-to-r from-text/15 to-transparent"
            />
          )}
          {etapesCachees.aDroite > 0 && (
            <div
              aria-hidden="true"
              data-fondu="droite"
              className="pointer-events-none absolute inset-y-0 right-0 w-10 bg-gradient-to-l from-text/15 to-transparent"
            />
          )}
        </div>
      </div>

      <DragOverlay>
        {activeContact && (
          <ContactCard contact={activeContact} onClick={() => {}} isOverlay />
        )}
      </DragOverlay>
    </DndContext>
  );
}

// =============================================================================
// DROPPABLE STAGE COLUMN
// =============================================================================

interface DroppableStageProps {
  stage: (typeof PIPELINE_STAGES)[number];
  count: number;
  children: React.ReactNode;
}

/** `CSS.escape` n'existe pas partout (jsdom ancien) : repli sur les guillemets. */
function echapperPourCss(valeur: string): string {
  return typeof globalThis.CSS?.escape === 'function' ? globalThis.CSS.escape(valeur) : valeur.replace(/["\\]/g, '\\$&');
}

function DroppableStage({ stage, count, children }: DroppableStageProps) {
  const { isOver, setNodeRef } = useDroppable({ id: stage.id });
  const etiquette = etiquetteDEtape(stage.id);

  return (
    <div
      ref={setNodeRef}
      data-colonne={stage.id}
      className={cn(
        // Étroit : une étape vide ne réserve plus 22 rem de haut (lot 4).
        'snap-start min-w-0 min-h-24 @5xl:min-h-[22rem] bg-surface-2 rounded-md p-2 grid gap-2 content-start',
        isOver && 'ring-2 ring-ring bg-accent-tint',
      )}
    >
      <div className="flex items-center gap-2 px-2 py-1">
        <h3>
          <Etiquette domaine={etiquette.domaine} ton={etiquette.ton}>
            {stage.label}
          </Etiquette>
        </h3>
        <span className="ml-auto text-sm font-medium text-text-muted tabular-nums">{count}</span>
      </div>
      {children}
    </div>
  );
}

// =============================================================================
// SORTABLE CONTACT CARD
// =============================================================================

interface SortableContactCardProps {
  contact: ContactResponse;
  étatÉtape?: string | null;
  onClick: () => void;
}

function SortableContactCard({ contact, étatÉtape, onClick }: SortableContactCardProps) {
  const { maskText: masquer } = useDemoMask();
  // B-877 : le conteneur triable garde pour nom le seul nom du contact ; sans
  // cela, le bouton « Ouvrir la fiche » entrerait dans son nom calculé.
  // B-1443 : sans prénom ni nom, la carte s'appelle par l'entreprise.
  const nomAccessible = masquer(contactDisplayName(contact));
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: contact.id, disabled: { draggable: étatÉtape === null, droppable: false } });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };

  return (
    <div
      ref={(node) => { setNodeRef(node); setActivatorNodeRef(node); }}
      style={style}
      {...(étatÉtape === null ? {} : attributes)}
      {...listeners}
      className="min-w-0"
      aria-label={nomAccessible}
      data-carte={contact.id}
    >
      <ContactCard
        contact={contact}
        étatÉtape={étatÉtape}
        onClick={onClick}
      />
    </div>
  );
}

// =============================================================================
// CONTACT CARD
// =============================================================================

interface ContactCardProps {
  contact: ContactResponse;
  étatÉtape?: string | null;
  onClick: () => void;
  isOverlay?: boolean;
}


function ContactCard({ contact, étatÉtape, onClick, isOverlay }: ContactCardProps) {
  const { maskText: masquer } = useDemoMask();
  return (
    <motion.div
      /* B-151 : repère par élément pour les protocoles (`qsa`). Pas sur la
         carte de survol du drag, qui doublerait le comptage. */
      data-testid={isOverlay ? undefined : 'crm-contact-item'}
      aria-grabbed={isOverlay ? true : undefined}
      layout={!isOverlay}
      initial={isOverlay ? undefined : { opacity: 0, y: 10 }}
      animate={isOverlay ? undefined : { opacity: 1, y: 0 }}
      exit={isOverlay ? undefined : { opacity: 0, y: -10 }}
      onClick={onClick}
      className={cn(
        'min-w-0 bg-surface border border-border rounded-sm p-3 text-sm',
        étatÉtape !== null && 'cursor-grab',
        isOverlay && 'outline outline-2 outline-dashed outline-accent outline-offset-2 bg-accent-tint',
      )}
    >
      {/* B-845 : en démonstration, la carte passe par le même masque que
          l'annonce de déplacement ; sinon le vrai client restait à l'écran. */}
      <div className="min-w-0 break-words font-semibold">
        {masquer(contactDisplayName(contact))}
      </div>

      {/* B-1443 : sans prénom ni nom, l'entreprise est déjà le titre. */}
      {contact.company && (contact.first_name || contact.last_name) && (
        <p className="min-w-0 text-sm text-text-muted truncate">{masquer(contact.company)}</p>
      )}

      {contact.email && (
        <p className="min-w-0 text-sm text-text-muted truncate">{masquer(contact.email)}</p>
      )}

      {étatÉtape === null && (
        <p role="status" className="mt-2 text-sm text-text-muted">Enregistrement de l’étape…</p>
      )}
      {étatÉtape && (
        <Alerte titre="L’étape du contact n’a pas été enregistrée." className="mt-2">
          {étatÉtape}
        </Alerte>
      )}

      {/* B-877 : un vrai bouton pour ouvrir la fiche au clavier ; le conteneur
          dnd-kit réserve Entrée et Espace au glisser, d'où l'arrêt de la
          propagation. Pas sur la carte de survol du drag. */}
      {!isOverlay && (
        <button
          type="button"
          onClick={(e) => { e.stopPropagation(); onClick(); }}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') e.stopPropagation(); }}
          onPointerDown={(e) => e.stopPropagation()}
          className="mt-2 inline-flex min-h-6 items-center rounded-sm border border-border px-2 text-sm text-text-muted hover:text-text focus-visible:outline-2 focus-visible:outline-accent"
        >
          Ouvrir la fiche
        </button>
      )}

      <div className="flex flex-wrap gap-2 items-center text-sm text-text-muted mt-2">
        {/* P-152 : un vrai bouton déplie l'explication (l'icône à infobulle
            n'était ni focalisable ni lue au clavier). */}
        <div className="flex flex-wrap items-center gap-1">
          <span>Score</span>
          <span className="tabular-nums font-semibold text-text">{contact.score}</span>
          <ExplicationDuScore contactId={contact.id} score={contact.score} />
        </div>

        {contact.source ? <Etiquette ton="neutre">{contact.source}</Etiquette> : null}
      </div>
    </motion.div>
  );
}
