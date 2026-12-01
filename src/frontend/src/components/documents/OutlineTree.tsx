/**
 * THÉRÈSE v2 - OutlineTree (Atelier documentaire, D3)
 *
 * Trame draggable du document actif : liste triée par `order`, indentation
 * par `depth`, statuts en tags carrés theme-aware. Composant purement
 * présentationnel (props uniquement, aucun accès direct au store) - même
 * découplage que `ProjectsKanban.tsx` (le parent, ici `DocumentWorkspace`,
 * fait le pont avec `documentStore`).
 *
 * Avec @dnd-kit, le pointeur saisit toute la ligne (BUG-041). La distance
 * d’activation de 8 px distingue la sélection du glisser. Le clavier
 * dispose d’une poignée nommée à côté du bouton qui ouvre la section.
 */
import { useMemo, useState, type ReactNode } from 'react';
import { GripVertical, Plus, Sparkles } from 'lucide-react';
import {
  DndContext,
  DragOverlay,
  closestCenter,
  useSensor,
  useSensors,
  PointerSensor,
  KeyboardSensor,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { Button } from '../ui/Button';
import type { DocumentSection, SectionCreateRequest, SectionsReorderItem } from '../../services/api/documents';
import { computeReorderPayload } from './reorderPayload';
import { accessibiliteGlisserDeposer } from '../../lib/accessibiliteGlisserDeposer';
import { useDemoMask } from '../../hooks';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { EtatVide } from '../ui/EtatVide';
import { Etiquette } from '../ui/Etiquette';
import { Input } from '../ui/Input';
import { Segments } from '../ui/Segments';
import { Textarea } from '../ui/Textarea';
import { entreeValide } from '../../lib/entreeValide';

// =============================================================================
// STATUTS (tags carrés theme-aware)
// =============================================================================

const STATUS_META: Record<DocumentSection['status'], { label: string; ton: 'neutre' | 'attention' | 'succes' }> = {
  vide: { label: 'Vide', ton: 'neutre' },
  brouillon: { label: 'Brouillon', ton: 'attention' },
  validee: { label: 'Validée', ton: 'succes' },
};

function StatusTag({ status }: { status: DocumentSection['status'] }) {
  const meta = STATUS_META[status];
  return (
    <Etiquette ton={meta.ton}>
      {meta.label}
    </Etiquette>
  );
}

// =============================================================================
// PROPS
// =============================================================================

export interface OutlineTreeProps {
  sections: DocumentSection[];
  activeSectionId: string | null;
  isLoading: boolean;
  error: string | null;
  onSelect: (sectionId: string) => void;
  onReorder: (items: SectionsReorderItem[]) => void;
  onCreateSection: (payload: SectionCreateRequest) => void;
  onGenerateOutline: () => void;
}

// =============================================================================
// COMPOSANT PRINCIPAL
// =============================================================================

export function OutlineTree({
  sections,
  activeSectionId,
  isLoading,
  error,
  onSelect,
  onReorder,
  onCreateSection,
  onGenerateOutline,
}: OutlineTreeProps) {
  const { maskText } = useDemoMask();
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [addingSection, setAddingSection] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newBrief, setNewBrief] = useState('');
  const [newDepth, setNewDepth] = useState<0 | 1>(0);

  const sortedSections = useMemo(() => [...sections].sort((a, b) => a.order - b.order), [sections]);

  // B-217 : une section annoncée par son identifiant ne dit rien. Les
  // consignes anglaises de dnd-kit non plus, dans une application française.
  const accessibilite = accessibiliteGlisserDeposer(
    (id) => {
      const section = sections.find((item) => item.id === id);
      return section ? maskText(section.title) : null;
    },
  );
  const draggingSection = useMemo(
    () => sortedSections.find((s) => s.id === draggingId) ?? null,
    [sortedSections, draggingId]
  );

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 8 } }),
    useSensor(KeyboardSensor)
  );

  function handleDragStart(event: DragStartEvent) {
    setDraggingId(event.active.id as string);
  }

  function handleDragEnd(event: DragEndEvent) {
    setDraggingId(null);
    const { active, over } = event;
    if (!over) return;
    const items = computeReorderPayload(sortedSections, active.id as string, over.id as string);
    if (items) onReorder(items);
  }

  function resetForm() {
    setNewTitle('');
    setNewBrief('');
    setNewDepth(0);
    setAddingSection(false);
  }

  function handleCreateSection() {
    const title = newTitle.trim();
    if (!title) return;
    const maxOrder = sortedSections.length > 0 ? sortedSections[sortedSections.length - 1].order : 0;
    onCreateSection({ title, brief: newBrief.trim(), order: maxOrder + 10, depth: newDepth });
    resetForm();
  }

  return (
    <div className="flex flex-col h-full" data-testid="outline-tree">
      <div className="flex items-center justify-between gap-2 px-3 py-2.5 border-b border-border/40 shrink-0">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-text-muted">Trame</h2>
        <Button variant="ghost" size="sm" onClick={() => setAddingSection((v) => !v)}>
          <Plus className="w-4 h-4 mr-1" />
          Ajouter une section
        </Button>
      </div>

      {error && (
        <Alerte className="mx-3 mt-2">{error}</Alerte>
      )}

      {addingSection && (
        <div className="mx-3 mt-2 p-3 rounded-md border border-border/40 bg-surface/60 space-y-2">
          <Input
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Titre de la section"
            aria-label="Titre de la nouvelle section"
            // B-1365 : Entrée ajoute la section.
            onKeyDown={entreeValide(handleCreateSection, !newTitle.trim())}
            autoFocus
          />
          <Textarea
            value={newBrief}
            onChange={(e) => setNewBrief(e.target.value)}
            placeholder="Consigne (optionnel)"
            aria-label="Consigne de la nouvelle section"
            rows={2}
          />
          <Segments
            label="Niveau de la section"
            valeur={String(newDepth)}
            onChange={(value) => setNewDepth(value === '1' ? 1 : 0)}
            options={[
              { id: '0', label: 'Niveau 1' },
              { id: '1', label: 'Niveau 2' },
            ]}
          />
          <div className="flex items-center justify-end gap-2 pt-1">
            <Button variant="ghost" size="sm" onClick={resetForm}>
              Annuler
            </Button>
            <Button variant="primary" size="sm" onClick={handleCreateSection} disabled={!newTitle.trim()}>
              Créer
            </Button>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto py-1">
        {sortedSections.length === 0 && isLoading ? (
          /* B-627 : pendant la génération (plusieurs minutes avec un modèle
             local), l'état vide mentait. Un état de travail nommé le remplace. */
          <div role="status" className="flex flex-col items-center justify-center gap-2 py-10 px-4 text-center">
            <Spinner taille="bouton" />
            <p className="text-sm font-medium text-text">Génération de la trame en cours…</p>
            <p className="text-sm text-text-muted">Avec un modèle local, cela peut prendre plusieurs minutes. Les sections apparaîtront ici.</p>
          </div>
        ) : sortedSections.length === 0 ? (
          <EtatVide
            titre="Aucune section pour l'instant"
            action={(
              <Button variant="secondary" size="md" onClick={onGenerateOutline} disabled={isLoading}>
                {isLoading ? (
                  <Spinner taille="bouton" className="mr-1.5" />
                ) : (
                  <Sparkles className="w-4 h-4 mr-1.5" />
                )}
                Générer la trame
              </Button>
            )}
          >
            Génère une trame ou ajoute une section manuellement.
          </EtatVide>
        ) : (
          <DndContext
            sensors={sensors}
            collisionDetection={closestCenter}
            onDragStart={handleDragStart}
            onDragEnd={handleDragEnd}
            onDragCancel={() => setDraggingId(null)}
            accessibility={accessibilite}
          >
            <SortableContext items={sortedSections.map((s) => s.id)} strategy={verticalListSortingStrategy}>
              {sortedSections.map((section) => (
                <SortableSectionRow
                  key={section.id}
                  section={section}
                  isActive={section.id === activeSectionId}
                  onSelect={onSelect}
                />
              ))}
            </SortableContext>
            <DragOverlay>{draggingSection && <SectionRow section={draggingSection} isActive={false} isOverlay />}</DragOverlay>
          </DndContext>
        )}
      </div>
    </div>
  );
}

// =============================================================================
// LIGNE SORTABLE
// =============================================================================

interface SortableSectionRowProps {
  section: DocumentSection;
  isActive: boolean;
  onSelect: (sectionId: string) => void;
}

function SortableSectionRow({ section, isActive, onSelect }: SortableSectionRowProps) {
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: section.id });
  const { maskText } = useDemoMask();

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      className="cursor-grab active:cursor-grabbing"
      onPointerDown={(event) => listeners?.onPointerDown?.(event)}
    >
      <SectionRow section={section} isActive={isActive} onSelect={onSelect} poignee={
        <button type="button" ref={setActivatorNodeRef} {...attributes}
          aria-label={`Déplacer ${maskText(section.title) || 'la section'}`}
          aria-roledescription="poignée de déplacement"
          onKeyDown={(event) => listeners?.onKeyDown?.(event)}
          className="grid min-h-9 w-8 shrink-0 cursor-grab place-items-center rounded-sm text-text-muted focus-visible:outline-2 focus-visible:outline-ring active:cursor-grabbing">
          <GripVertical className="h-3.5 w-3.5" aria-hidden />
        </button>
      } />
    </div>
  );
}

// =============================================================================
// LIGNE (visuel)
// =============================================================================

interface SectionRowProps {
  section: DocumentSection;
  isActive: boolean;
  isOverlay?: boolean;
  onSelect?: (sectionId: string) => void;
  poignee?: ReactNode;
}

function SectionRow({ section, isActive, isOverlay, onSelect, poignee }: SectionRowProps) {
  const { maskText } = useDemoMask();
  const titre = maskText(section.title);
  const Ligne = isOverlay ? 'div' : 'button';
  return (
    <div
      className={`mx-2 my-0.5 flex items-center rounded-md border transition-colors ${
        isOverlay
          ? 'ring-2 ring-ring/30 bg-surface border-border'
          : isActive
          ? 'border-accent bg-accent-tint'
          : 'border-transparent hover:bg-surface/60 hover:border-border/40'
      }`}
      style={{ paddingLeft: section.depth * 16 }}
      aria-hidden={isOverlay || undefined}
    >
      {poignee ?? <GripVertical className="mx-2 h-3.5 w-3.5 shrink-0 text-text-muted" aria-hidden />}
      <Ligne type={isOverlay ? undefined : 'button'} onClick={onSelect && (() => onSelect(section.id))}
        className="flex min-w-0 flex-1 items-center gap-2 rounded-sm py-2 pr-2.5 text-left focus-visible:outline-2 focus-visible:outline-ring">
        {/* P-063 : un titre tronqué reste lisible en entier (infobulle). */}
        <span className="text-sm text-text truncate flex-1 min-w-0" title={titre}>{titre}</span>
        <StatusTag status={section.status} />
      </Ligne>
    </div>
  );
}
