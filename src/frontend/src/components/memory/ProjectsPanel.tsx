/**
 * THÉRÈSE v2 - ProjectsPanel (vue Projets dédiée)
 *
 * Restaure la surface de gestion des projets perdue lors de la refonte nav 0.20
 * (BUG-104 : le bouton « Projet » du header ouvrait les Contacts, et le kanban
 * des projets n'était plus rendu nulle part). Liste + kanban par statut avec
 * drag & drop, création/édition via ProjectModal, suppression avec confirmation.
 *
 * DA « Application affinée », lot 6 (11/09/2026) : en-tête sans pastille,
 * quatre états sur les primitives, pleine largeur de la coque au lieu d'une
 * largeur maison, comme les autres panneaux (CRM, Factures, Agenda, Mémoire).
 * Pas « la colonne de 56 rem » : `--container-colonne` n'est consommé que par
 * la colonne de conversation (`ConversationCanvasPrototype.tsx:1688`), l'autre
 * branche du ternaire, et la coque ne borne rien
 * (`PrototypeUnifiedViewCanvas.tsx:50`).
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Plus, Search } from 'lucide-react';
import * as api from '../../services/api';
import type { Project } from '../../services/api';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { Carte } from '../ui/Carte';
import { EtatVide } from '../ui/EtatVide';
import { Input } from '../ui/Input';
import { replierPourRecherche } from '../../lib/replierPourRecherche';
import { Squelette } from '../ui/Squelette';
import { Z_LAYER } from '../../styles/z-layers';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { useDemoMask } from '../../hooks/useDemoMask';
import { useStatusStore } from '../../stores/statusStore';
import { ProjectsKanban } from './ProjectsKanban';
import { ProjectModal } from './ProjectModal';
import { ConfirmationSuppressionProjet } from './ConfirmationSuppressionProjet';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';

/**
 * B-098 : plafond DUR du GET projets (`limit` borné à 200 côté serveur, 201
 * est refusé en 422). Atteint, l'écran ne peut pas connaître le nombre réel :
 * il le dit, au lieu de présenter 200 comme un total. Même motif que
 * PLAFOND_CONTACTS et que les fichiers de projet.
 */
const PLAFOND_PROJETS = 200;

export function ProjectsPanel() {
  const { maskText } = useDemoMask();
  const [projects, setProjects] = useState<Project[]>([]);
  const [listeTronquee, setListeTronquee] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Project | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null);
  // P-123 : avec quinze projets, une liste qui ne se filtre pas ne se parcourt plus.
  const [filtre, setFiltre] = useState('');
  const projetsAffiches = useMemo(() => {
    const terme = replierPourRecherche(filtre.trim());
    if (!terme) return projects;
    return projects.filter((projet) => replierPourRecherche(
      [projet.name, projet.description ?? '', ...(projet.tags ?? [])].join(' '),
    ).includes(terme));
  }, [projects, filtre]);
  // B-402 : la confirmation piège le focus comme ProjectModal ; Tab fuyait vers le kanban sous le voile.
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(dialogRef, { active: Boolean(deleteTarget) });
  const addNotification = useStatusStore((s) => s.addNotification);
  const lectureCourante = useRef(0);

  const load = useCallback(async () => {
    const lecture = ++lectureCourante.current;
    setLoading(true);
    try {
      const data = await api.listProjects(0, PLAFOND_PROJETS);
      if (lecture !== lectureCourante.current) return;
      setProjects(data);
      setListeTronquee(data.length >= PLAFOND_PROJETS);
      setError(null);
    } catch (err) {
      if (lecture !== lectureCourante.current) return;
      console.error('Failed to load projects:', err);
      // Le drapeau tombe avec la liste : rien ne doit survivre pour décrire
      // des données qui ne sont plus là (leçon B-009 côté factures).
      setListeTronquee(false);
      setError('Impossible de charger les projets.');
    } finally {
      if (lecture === lectureCourante.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // F2 (revue) : la modale projet GLOBALE (⌘K « Ajouter un projet », palette) est
  // pilotée par panelStore, hors de cette vue. On se resynchronise quand elle signale
  // un changement, sinon une création via ⌘K n'apparaîtrait pas tant qu'on reste ici.
  useEffect(() => {
    const onChanged = () => load();
    window.addEventListener('therese:memory-changed', onChanged);
    return () => window.removeEventListener('therese:memory-changed', onChanged);
  }, [load]);

  // F1 (revue) : nos overlays sont en state local (non pilotés par panelStore), donc
  // invisibles pour cascade Échap de la coque → Échap éjectait la vue SOUS la modale. On les
  // enregistre sur la pile Échap unifiée (LIFO) tant qu'ils sont ouverts.
  useEffect(() => {
    if (!deleteTarget) return;
    return pushEscapeHandler(() => setDeleteTarget(null));
  }, [deleteTarget]);

  const handleNew = useCallback(() => {
    setEditing(null);
    setModalOpen(true);
  }, []);

  const handleSelect = useCallback((project: Project) => {
    setEditing(project);
    setModalOpen(true);
  }, []);

  const handleSaved = useCallback(() => {
    setModalOpen(false);
    setEditing(null);
    load();
  }, [load]);

  const handleStatusChange = useCallback(
    async (projectId: string, newStatus: string) => {
      // B-1621 : déplacer un projet réel est bloqué en démo.
      if (gesteBloqueEnDemo()) return;
      // Optimiste : on déplace la carte tout de suite, on resynchronise si échec.
      setProjects((prev) =>
        prev.map((p) => (p.id === projectId ? { ...p, status: newStatus } : p))
      );
      try {
        await api.updateProject(projectId, { status: newStatus });
      } catch (err) {
        console.error('Failed to update project status:', err);
        // B-428 : la carte revenait en place sans un mot.
        addNotification({ type: 'error', title: 'Statut non modifié', message: 'Le serveur a refusé le changement de statut ; la carte est revenue à sa place.' });
        load();
      }
    },
    [load, addNotification]
  );

  const confirmDelete = useCallback(async () => {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    setDeleteTarget(null);
    try {
      const resultat = await api.deleteProject(id);
      if (resultat?.deleted === false) {
        addNotification({ type: 'error', title: 'Suppression incomplète', message: resultat.message || 'Des fichiers restent à vérifier.', duration: 0 });
      }
      setProjects((prev) => prev.filter((p) => p.id !== id));
    } catch (err) {
      console.error('Failed to delete project:', err);
      addNotification({ type: 'error', title: 'Projet non supprimé', message: 'Le serveur a refusé la suppression ; le projet est toujours là.' });
      load();
    }
  }, [deleteTarget, load, addNotification]);

  return (
    <div className="flex-1 min-w-0 overflow-y-auto">
      <div className="px-4 py-4">
        {/* En-tête */}
        <div className="flex flex-wrap items-end gap-3 mb-3">
          <div className="min-w-0">
            {/* B-241 : la coque `PrototypeUnifiedViewCanvas` pose déjà le titre de
                la vue, et en fait le nom accessible de la région. Ce libellé reste
                visible mais n'est plus un titre : deux titres de même texte, c'est
                un plan de page qui ment. */}
            <p className="text-lg font-semibold text-text">Projets</p>
            <p className="text-sm text-text-muted">
              {projects.length}{listeTronquee ? '+' : ''} projet{projects.length > 1 ? 's' : ''}
            </p>
          </div>
          <Button variant="primary" size="md" className="ml-auto max-[840px]:basis-full max-[840px]:ml-0" onClick={handleNew} data-testid="nouveau-projet-entete">
            <Plus className="h-[18px] w-[18px] mr-2" />
            Nouveau projet
          </Button>
        </div>

        {/* La troncature n'est pas une erreur : la liste affichée est juste,
            elle est seulement incomplète. Pas d'`Alerte`, réservée à la panne. */}
        {listeTronquee && (
          <p role="alert" className="text-sm text-warning px-4 py-2 bg-[var(--color-warning-tint)] rounded-sm mb-3">
            Liste incomplète : seuls les {PLAFOND_PROJETS} premiers projets
            sont affichés, d'autres existent.
          </p>
        )}

        {/* Contenu */}
        {loading ? (
          <div>
            {[0, 1, 2].map((i) => (
              <div key={i} aria-hidden="true" className="flex gap-3 items-center px-4 py-3 border-t border-border">
                <Squelette largeur="w-8" classeBarre="h-8 rounded-sm" />
                <div className="flex-1 min-w-0 flex flex-col gap-2">
                  <Squelette largeur="w-[60%]" />
                  <Squelette largeur="w-[40%]" />
                </div>
              </div>
            ))}
            {/* Frère des rangées muettes : coller ce texte dans l'une d'elles
                ferait tomber l'annonce. */}
            <p role="status" className="px-4 py-3 text-sm text-text-muted">
              Chargement des projets…
            </p>
          </div>
        ) : error ? (
          <Alerte
            titre={error}
            icone={<AlertCircle className="h-[18px] w-[18px]" />}
            action={(
              <Button variant="secondary" size="md" onClick={load}>
                Réessayer
              </Button>
            )}
          />
        ) : projects.length === 0 ? (
          /* P-064 : comme Documents, l'état vide explique et propose le geste. */
          <EtatVide
            data-testid="projets-etat-vide"
            titre="Aucun projet"
            action={(
              <Button type="button" variant="primary" size="md" onClick={handleNew} data-testid="nouveau-projet-etat-vide">
                <Plus className="h-[18px] w-[18px] mr-2" />
                Nouveau projet
              </Button>
            )}
          >
            Crée ton premier projet pour rassembler les conversations, documents, tâches et contacts d’une même affaire.
          </EtatVide>
        ) : (
          <>
          <div className="mb-3">
            <Input
              type="search"
              icon={<Search size={18} />}
              aria-label="Filtrer les projets"
              placeholder="Filtrer par nom, description ou tag…"
              value={filtre}
              onChange={(event) => setFiltre(event.target.value)}
            />
          </div>
          {projetsAffiches.length === 0 ? (
            <EtatVide
              titre={`Aucun projet ne correspond à « ${filtre.trim()} ».`}
              action={(
                <Button type="button" variant="secondary" size="md" onClick={() => setFiltre('')}>
                  Effacer le filtre
                </Button>
              )}
            />
          ) : (
          <Carte as="section" className="overflow-hidden">
            <ProjectsKanban
              projects={projetsAffiches}
              onSelect={handleSelect}
              onDelete={(projet) => { if (!gesteBloqueEnDemo()) setDeleteTarget(projet); }}
              onStatusChange={handleStatusChange}
            />
          </Carte>
          )}
          </>
        )}
      </div>

      {/* Modale création / édition */}
      <ProjectModal
        isOpen={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setEditing(null);
        }}
        onSaved={handleSaved}
        project={editing}
        // B-1491 : la fenêtre tient seule son Échap. Un gestionnaire de la vue,
        // empilé après le sien, fermait sans poser la question de B-1392.
        fermerSiIntact
      />

      {/* Confirmation de suppression */}
      {deleteTarget && (
        <div
          className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center bg-text/35 p-4`}
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-project-title"
          ref={dialogRef}
        >
          <div className="w-full max-w-sm rounded-md border border-border bg-surface p-5">
            {/* P-148 (constat 8) : la même confirmation que la fenêtre du
                projet, qui dit ce que la suppression emporte. */}
            <ConfirmationSuppressionProjet
              variante="dialogue"
              titreId="delete-project-title"
              projetId={deleteTarget.id}
              nom={maskText(deleteTarget.name)}
              onAnnuler={() => setDeleteTarget(null)}
              onConfirmer={confirmDelete}
            />
          </div>
        </div>
      )}
    </div>
  );
}
