/**
 * THÉRÈSE v2 - Tasks Panel
 *
 * Panel principal pour gérer les tâches.
 * Phase 3 - Tasks/Todos
 *
 * DA « Application affinée », lot 6 (11/09/2026) : l'en-tête, les filtres et
 * les états prennent la forme de la maquette `projets.html` en consommant les
 * primitives du lot 1. Mêmes données, mêmes états, mêmes destinations.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { X, Plus, RefreshCw, Filter, AlertCircle } from 'lucide-react';
import { useContactsStore } from '../../stores/contactsStore';
import { useTachesFiltrees, useTaskStore, type FiltresRetires } from '../../stores/taskStore';
import { TaskKanban } from './TaskKanban';
import { TaskList } from './TaskList';
import { TaskForm } from './TaskForm';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { Segments } from '../ui/Segments';
import { Select } from '../ui/Select';
import { Squelette } from '../ui/Squelette';
import { useDemoMask } from '../../hooks';
import * as api from '../../services/api';
import { Z_LAYER } from '../../styles/z-layers';
import { sortieRetenueParUneSaisie } from '../../lib/saisieEnCours';

interface TasksPanelProps {
  isOpen?: boolean;
  onClose?: () => void;
  standalone?: boolean;
}

const OPTIONS_STATUT = [
  { value: '', label: 'Tous les statuts' },
  { value: 'todo', label: 'À faire' },
  { value: 'in_progress', label: 'En cours' },
  { value: 'done', label: 'Terminé' },
  { value: 'cancelled', label: 'Annulé' },
];

const OPTIONS_PRIORITE = [
  { value: '', label: 'Toutes les priorités' },
  { value: 'urgent', label: 'Urgent' },
  { value: 'high', label: 'Haute' },
  { value: 'medium', label: 'Moyenne' },
  { value: 'low', label: 'Basse' },
];

function libelleDe(options: { value: string; label: string }[], valeur: string): string {
  return options.find((o) => o.value === valeur)?.label ?? valeur;
}

/**
 * Revue P-148, constat 8 : ce qu'un geste venu d'ailleurs a retiré, en clair.
 * Passe 2, constat 2 : l'étiquette et la recherche, textes saisis qui peuvent
 * nommer un client, passent par le masque de démonstration.
 */
function annonceDesFiltresRetires(retires: FiltresRetires, masquer: (texte: string) => string): string {
  const noms = [
    retires.statut ? `statut « ${libelleDe(OPTIONS_STATUT, retires.statut)} »` : '',
    retires.priorite ? `priorité « ${libelleDe(OPTIONS_PRIORITE, retires.priorite)} »` : '',
    retires.etiquette ? `étiquette « ${masquer(retires.etiquette)} »` : '',
    retires.recherche ? `recherche « ${masquer(retires.recherche)} »` : '',
  ].filter(Boolean);
  return `Filtres précédents retirés : ${noms.join(', ')}.`;
}

/** Trois rangées muettes pendant le premier chargement (§ 8 du design). */
function RangeesSquelette() {
  return (
    <>
      {[0, 1, 2].map((i) => (
        <div key={i} aria-hidden="true" className="flex gap-3 items-center px-4 py-3 border-t border-border">
          <Squelette largeur="w-8" classeBarre="h-8 rounded-sm" />
          <div className="flex-1 min-w-0 flex flex-col gap-2">
            <Squelette largeur="w-[60%]" />
            <Squelette largeur="w-[40%]" />
          </div>
        </div>
      ))}
    </>
  );
}

export function TasksPanel({ isOpen, onClose, standalone = false }: TasksPanelProps) {
  const {
    tasks,
    viewMode,
    filterStatus,
    filterPriority,
    filterProjectId,
    isTaskFormOpen,
    currentTaskId,
    setTasks,
    setCurrentTask,
    setIsTaskFormOpen,
    setViewMode,
    setFilterStatus,
    setFilterPriority,
    setFilterProjectId,
    filterTag,
    setFilterTag,
    filtresRetires,
  } = useTaskStore();

  const { enabled: demoEnabled, populateMap, maskProject, maskText } = useDemoMask();

  const nombreDeTachesAffichees = useTachesFiltrees().length;
  const hasCachedTasks = nombreDeTachesAffichees > 0;
  const [loading, setLoading] = useState(!hasCachedTasks);
  const [listeIncomplete, setListeIncomplete] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const lectureCourante = useRef(0);
  // P-148 : un filtre de projet (posé par « Voir les tâches » d'un projet)
  // déplie les filtres ; replié, il filtrait la liste sans le dire.
  const [showFilters, setShowFilters] = useState(() => Boolean(filterProjectId));
  useEffect(() => {
    if (filterProjectId) setShowFilters(true);
  }, [filterProjectId]);
  // BUG-118 : filtres par projet (déjà supporté côté store/backend, UI manquante)
  // et par tag (filtré côté client, absent de l'API tâches).
  const [projects, setProjects] = useState<api.Project[]>([]);
  const [availableTags, setAvailableTags] = useState<string[]>([]);
  // Revue P-148, constat 8 (B-1543) : l'étiquette vit dans le store, pour que
  // « Voir les tâches » d'un projet la remette à zéro sur une vue déjà montée.
  // Elle garde la durée de vie de l'ancien état local : quitter la vue l'oublie.
  // L'annonce des filtres retirés, elle, survit au démontage : sous
  // StrictMode, le démontage simulé du premier rendu l'aurait effacée.
  useEffect(() => () => { useTaskStore.setState({ filterTag: null }); }, []);
  // B-1432 : les tags proposés suivent aussi les tâches affichées (une tâche
  // créée ou modifiée dans l'écran), et gardent le tag du filtre actif pour
  // qu'il reste lisible et révocable.
  const tagsProposes = useMemo(
    () => [...new Set([
      ...availableTags,
      ...tasks.flatMap((t) => t.tags ?? []),
      ...(filterTag ? [filterTag] : []),
    ])].sort(),
    [availableTags, tasks, filterTag],
  );

  const effectiveOpen = standalone || isOpen;

  // À la fermeture ou au changement de filtre, la lecture précédente
  // ne peut plus modifier la liste du panneau.
  useEffect(() => {
    if (!effectiveOpen) return;
    void loadTasks();
    return () => { lectureCourante.current += 1; };
  }, [effectiveOpen, filterStatus, filterPriority, filterProjectId, filterTag]);

  // P-151 : la ligne et la carte nomment la personne liée ; le carnet doit
  // être lu, même si la vue Contacts n'a pas encore été ouverte.
  useEffect(() => {
    if (!effectiveOpen) return;
    const carnet = useContactsStore.getState();
    if (!carnet.loaded && !carnet.loading) void carnet.fetchContacts().catch(() => {});
  }, [effectiveOpen]);

  // BUG-118 : liste des projets pour le filtre par projet
  const [projetsLus, setProjetsLus] = useState(false);
  useEffect(() => {
    if (!effectiveOpen) return;
    api.listProjects()
      .then(setProjects)
      .catch(() => setProjects([]))
      .finally(() => setProjetsLus(true));
  }, [effectiveOpen]);

  // Revue P-148, constat 9 : la liste s'arrête aux 50 projets les plus
  // récents. Un projet filtré qui n'y figure pas est lu à part ; sans lui, le
  // sélecteur natif retombait sur « Tous les projets » sur une liste filtrée.
  const projetFiltreHorsListe = Boolean(filterProjectId) && !projects.some((p) => p.id === filterProjectId);
  const [projetLuAPart, setProjetLuAPart] = useState<{ id: string; name: string } | null>(null);
  useEffect(() => {
    if (!effectiveOpen || !projetsLus || !filterProjectId || !projetFiltreHorsListe) return;
    let vivant = true;
    api.getProject(filterProjectId)
      .then((projet) => { if (vivant) setProjetLuAPart({ id: projet.id, name: projet.name }); })
      .catch(() => {});
    return () => { vivant = false; };
  }, [effectiveOpen, projetsLus, filterProjectId, projetFiltreHorsListe]);

  // Populate demo replacement map when demo mode is enabled
  useEffect(() => {
    if (!effectiveOpen || !demoEnabled) return;

    Promise.all([api.listContacts(), api.listProjects()])
      .then(([contacts, projects]) => {
        populateMap(contacts, projects);
      })
      .catch((err) => {
        console.error('Failed to load contacts/projects for demo mask:', err);
      });
  }, [effectiveOpen, demoEnabled, populateMap]);

  // B-1420 : « Rafraîchir les tâches » relisait sans rien montrer. Le bouton
  // est occupé pendant la relecture, puis l'heure de la relecture s'affiche ;
  // un échec garde son propre message (B-532).
  const [relectureEnCours, setRelectureEnCours] = useState(false);
  const [relueA, setRelueA] = useState<string | null>(null);

  async function loadTasks(rafraichissement = false): Promise<void> {
    const lecture = ++lectureCourante.current;
    setRelectureEnCours(rafraichissement);
    if (rafraichissement) setRelueA(null);
    setLoading(!hasCachedTasks);
    setError(null);

    try {
      const params: any = {};
      if (filterStatus) params.status = filterStatus;
      if (filterPriority) params.priority = filterPriority;
      if (filterProjectId) params.project_id = filterProjectId;

      // Une écriture confirmée pendant la requête peut rendre sa réponse périmée.
      let result: api.Task[];
      let revision: number;
      do {
        revision = useTaskStore.getState().revisionDesMutations;
        result = await api.listTasks(params);
        if (lecture !== lectureCourante.current) return;
      } while (revision !== useTaskStore.getState().revisionDesMutations);
      // Revue P-148, constat 10 : une seule page est lue. Au plafond, la
      // liste est peut-être tronquée, et la vue le dit.
      setListeIncomplete(result.length >= api.PLAFOND_TACHES);
      // BUG-118 : tags disponibles calculés sur le résultat serveur (avant filtre
      // tag), puis filtrage tag côté client (l'API tâches ne connaît pas les tags).
      setAvailableTags([...new Set(result.flatMap((t) => t.tags ?? []))].sort());
      const visible = filterTag
        ? result.filter((t) => (t.tags ?? []).includes(filterTag))
        : result;
      setTasks(visible);
      if (rafraichissement) {
        setRelueA(new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }));
      }
    } catch (err: any) {
      if (lecture !== lectureCourante.current) return;
      console.error('Failed to load tasks:', err);
      // B-532 : un échec de rechargement se dit même avec une liste en cache,
      // qui peut être périmée.
      setError(hasCachedTasks ? 'Impossible de rafraîchir les tâches : la liste affichée peut être périmée.' : 'Impossible de charger les tâches');
    } finally {
      if (lecture === lectureCourante.current) {
        setLoading(false);
        setRelectureEnCours(false);
      }
    }
  }

  function handleNewTask() {
    // B-989 : en modification, une tâche modifiée retient ce changement de
    // fiche (la question d'abandon est posée) ; sinon le formulaire repart
    // vierge. En création, le bouton ne change rien et ne demande rien.
    if (isTaskFormOpen && currentTaskId && sortieRetenueParUneSaisie()) return;
    setCurrentTask(null);
    setIsTaskFormOpen(true);
  }

  if (!effectiveOpen) return null;

  const tasksHeader = (
    <div className="flex flex-wrap items-end gap-3 px-4 pt-4 pb-2">
      <div className="min-w-0">
        {/* B-241 : la coque `PrototypeUnifiedViewCanvas` pose déjà le titre de
            la vue, et en fait le nom accessible de la région. Ce libellé reste
            visible mais n'est plus un titre : deux titres de même texte, c'est
            un plan de page qui ment. */}
        <p className="text-lg font-semibold text-text">Tâches</p>
        <p className="text-sm text-text-muted">{nombreDeTachesAffichees} tâche{nombreDeTachesAffichees > 1 ? 's' : ''}</p>
      </div>

      <div className="ml-auto flex flex-wrap items-center gap-2 max-[840px]:basis-full max-[840px]:ml-0">
        {/* Lot 6 : la bascule de vue est un groupe de segments nommé. Les ids
            du store ne bougent pas ; les libellés sont ceux de la maquette. */}
        <Segments
          label="Vue des tâches"
          options={[
            { id: 'kanban', label: 'Colonnes' },
            { id: 'list', label: 'Liste' },
          ]}
          valeur={viewMode}
          onChange={(id) => setViewMode(id as 'kanban' | 'list')}
        />

        {/* B-209 : une commande réduite à son icône n'a aucun nom à annoncer.
            Le libellé va sur le bouton, pas sur l'icône décorative.
            L'état actif reste VISIBLE : `aria-expanded` ne parle qu'au lecteur
            d'écran, et la rangée dépliée est plus bas dans la page. Classe
            d'état conservée de l'écran d'avant. */}
        <Button
          variant="secondary"
          size="md"
          className={showFilters ? 'bg-accent-tint text-accent-cyan-ink hover:bg-accent-tint' : undefined}
          aria-label="Filtrer les tâches"
          aria-expanded={showFilters}
          onClick={() => setShowFilters(!showFilters)}
        >
          <Filter className="h-[18px] w-[18px] mr-2" />
          Filtrer
        </Button>

        <Button
          variant="ghost"
          size="icon"
          aria-label="Rafraîchir les tâches"
          aria-busy={relectureEnCours}
          disabled={relectureEnCours}
          onClick={() => void loadTasks(true)}
        >
          <RefreshCw className={`h-[18px] w-[18px] ${relectureEnCours ? 'animate-spin' : ''}`} />
        </Button>
        {relueA && (
          <p role="status" className="text-sm text-text-muted">Liste relue à {relueA}</p>
        )}

        <Button variant="primary" size="md" onClick={handleNewTask}>
          <Plus className="h-[18px] w-[18px] mr-2" />
          Nouvelle tâche
        </Button>

        {!standalone && (
          <Button variant="ghost" size="icon" aria-label="Fermer les tâches" onClick={onClose}>
            <X className="h-[18px] w-[18px]" />
          </Button>
        )}
      </div>
    </div>
  );

  const tasksFilters = showFilters ? (
    <div className="flex flex-wrap items-center gap-3 px-4 py-3 border-b border-border">
      <Select
        aria-label="Filtrer par statut"
        value={filterStatus || ''}
        onChange={(e) => setFilterStatus(e.target.value || null)}
        options={OPTIONS_STATUT}
        className="w-auto"
      />

      <Select
        aria-label="Filtrer par priorité"
        value={filterPriority || ''}
        onChange={(e) => setFilterPriority(e.target.value || null)}
        options={OPTIONS_PRIORITE}
        className="w-auto"
      />

      {(projects.length > 0 || filterProjectId) && (
        <Select
          aria-label="Filtrer par projet"
          value={filterProjectId || ''}
          onChange={(e) => setFilterProjectId(e.target.value || null)}
          options={[
            { value: '', label: 'Tous les projets' },
            // Revue P-148, constat 1 : déplié dès qu'un projet est filtré, le
            // sélecteur montrait le vrai nom en démonstration.
            ...projects.map((p) => ({ value: p.id, label: maskProject({ id: p.id, name: p.name }).name })),
            ...(filterProjectId && projetFiltreHorsListe
              ? [{
                  value: filterProjectId,
                  label: projetLuAPart?.id === filterProjectId
                    ? maskProject({ id: projetLuAPart.id, name: projetLuAPart.name }).name
                    : 'Projet filtré',
                }]
              : []),
          ]}
          className="w-auto"
        />
      )}

      {tagsProposes.length > 0 && (
        <Select
          aria-label="Filtrer par étiquette"
          value={filterTag || ''}
          onChange={(e) => setFilterTag(e.target.value || null)}
          options={[
            { value: '', label: 'Tous les tags' },
            // Passe 2, constat 2 : le libellé est masqué en démonstration,
            // la valeur reste la vraie étiquette (c'est elle qui filtre).
            ...tagsProposes.map((t) => ({ value: t, label: maskText(t) })),
          ]}
          className="w-auto"
        />
      )}

      {filtresRetires && (
        <p role="status" className="basis-full text-sm text-text-muted">
          {annonceDesFiltresRetires(filtresRetires, maskText)}
        </p>
      )}

      {(filterStatus || filterPriority || filterProjectId || filterTag) && (
        <Button
          variant="ghost"
          size="md"
          onClick={() => {
            setFilterStatus(null);
            setFilterPriority(null);
            setFilterProjectId(null);
            setFilterTag(null);
          }}
        >
          Réinitialiser
        </Button>
      )}
    </div>
  ) : null;

  const tasksContent = (
    <>
      {/* B-532 et revue v4 du design : le bandeau est un FRÈRE de la cascade,
          jamais une branche qui l'exclut - sinon un échec de rafraîchissement
          effacerait le formulaire ouvert ou la liste en cache. */}
      {error && (
        <Alerte className="mx-4 mt-2" icone={<AlertCircle className="h-[18px] w-[18px]" />}>
          {error}
        </Alerte>
      )}
      {/* Revue P-148, passe 2, constat 4 : au plafond exact, la liste peut
          être complète. La route borne `limit` à 1 000 : un surplus d'une
          tâche ne peut pas être demandé, la vue dit donc ce qu'elle sait. */}
      {listeIncomplete && (
        <p role="status" className="mx-4 mt-2 text-sm text-text-muted">
          Liste peut-être incomplète : {api.PLAFOND_TACHES.toLocaleString('fr-FR')} tâches chargées, le plafond d’une page.
        </p>
      )}

      <div className="flex-1 overflow-hidden">
        {/* B-988 : un chargement (rafraîchir, filtrer) ne démonte jamais un
            formulaire ouvert : la saisie en cours disparaissait sans question. */}
        {loading && !isTaskFormOpen ? (
          <RangeesSquelette />
        ) : isTaskFormOpen ? (
          <TaskForm />
        ) : viewMode === 'kanban' ? (
          <TaskKanban />
        ) : (
          <TaskList />
        )}
      </div>
    </>
  );

  // Mode standalone : pleine page
  if (standalone) {
    // flex-1 min-h-0, pas h-full : la back-bar « Chat » du conteneur de vue
    // ferait déborder le panneau de sa hauteur (cf. bug EmailPanel 11/06).
    return (
      <div className="flex-1 min-h-0 flex flex-col bg-bg" data-testid="tasks-panel">
        {tasksHeader}
        {tasksFilters}
        {tasksContent}
      </div>
    );
  }

  // Mode modal
  return (
    <AnimatePresence>
      <div className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center`}>
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          // Lot 6 : le voile de la coque DA, pas une palette Tailwind brute.
          className="absolute inset-0 bg-text/35 backdrop-blur-md"
          onClick={onClose}
        />

        <motion.div
          role="dialog"
          aria-modal="true"
          aria-label="Tâches"
          data-testid="tasks-panel"
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.95 }}
          className="relative w-full h-full max-w-7xl max-h-[90vh] mx-4 bg-surface border border-border rounded-md shadow-lg overflow-hidden flex flex-col"
          onClick={(e) => e.stopPropagation()}
        >
          {tasksHeader}
          {tasksFilters}
          {tasksContent}
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
