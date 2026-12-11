/**
 * THERESE v2 - File Browser Component
 *
 * Native file browser using Tauri fs API for navigating local directories.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { readDir, stat } from '@tauri-apps/plugin-fs';
import { homeDir, resolve } from '@tauri-apps/api/path';
import { open } from '@tauri-apps/plugin-dialog';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Folder,
  FolderOpen,
  File,
  FileText,
  FileCode,
  FileImage,
  FileSpreadsheet,
  FileType,
  ChevronRight,
  Home,
  HardDrive,
  RefreshCw,
  FolderUp,
  Search,
  Database,
  AlertCircle,
} from '../../lib/icones';
import { Button } from '../ui/Button';
import { cn, isTauri } from '../../lib/utils';
import { indexFile, getWorkingDirectory, listFiles, type FileMetadata } from '../../services/api';
import { useVoletFichiersStore } from '../../stores/voletFichiersStore';
import { staggerContainer, staggerItem, fadeIn } from '../../lib/animations';
import { buildBrowserPathFromParts, getParentBrowserPath, isWindowsPath, normalizeBrowserPath } from './fileBrowserPaths';
import { estIndexable } from '../../lib/formatsIndexables';
import { replierPourRecherche } from '../../lib/replierPourRecherche';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { EtatVide } from '../ui/EtatVide';
import { Etiquette } from '../ui/Etiquette';
import { Input } from '../ui/Input';

export interface FileEntry {
  name: string;
  path: string;
  isDirectory: boolean;
  isFile: boolean;
  size?: number;
  extension?: string;
}

interface FileBrowserProps {
  onFileSelect?: (file: FileEntry) => void;
  onFileIndex?: (metadata: FileMetadata) => void;
  className?: string;
}

// File icon mapping by extension
function getFileIcon(extension?: string) {
  if (!extension) return File;

  const ext = extension.toLowerCase();

  // Code files
  if (['.py', '.js', '.ts', '.tsx', '.jsx', '.html', '.css', '.scss', '.json', '.yaml', '.yml', '.sh', '.rs', '.go', '.java', '.c', '.cpp', '.h'].includes(ext)) {
    return FileCode;
  }

  // Document files
  if (['.pdf', '.doc', '.docx', '.txt', '.md', '.rtf'].includes(ext)) {
    return FileText;
  }

  // Spreadsheet files
  if (['.xls', '.xlsx', '.csv', '.tsv'].includes(ext)) {
    return FileSpreadsheet;
  }

  // Image files
  if (['.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.ico'].includes(ext)) {
    return FileImage;
  }

  // Presentation files
  if (['.ppt', '.pptx'].includes(ext)) {
    return FileType;
  }

  return File;
}

// Format file size
function formatSize(bytes?: number): string {
  if (!bytes) return '';
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  return (bytes / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
}

// Revue du 13/08/2026 : cette liste avait divergé de celle du serveur. Elle
// cachait des formats parfaitement lisibles (.pptx, .xlsx, .cfg, .tex…) et
// proposait encore .doc, que le serveur refuse — l'utilisateur cliquait, et
// l'indexation échouait. Une seule liste désormais, confrontée au backend par
// un test.
const isIndexable = estIndexable;

export function FileBrowser({ onFileSelect, onFileIndex, className }: FileBrowserProps) {
  const [currentPath, setCurrentPath] = useState<string>('');
  const [entries, setEntries] = useState<FileEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [indexingFiles, setIndexingFiles] = useState<ReadonlySet<string>>(() => new Set());
  const [indexedFiles, setIndexedFiles] = useState<Record<string, FileMetadata>>({});
  const [indexStatus, setIndexStatus] = useState<{ succes: boolean; message: string } | null>(null);
  const [pathToAuthorize, setPathToAuthorize] = useState<string | null>(null);
  const [expandedFolders] = useState<Set<string>>(new Set());
  const lectureCourante = useRef<symbol | null>(null);

  useEffect(() => {
    lectureCourante.current = Symbol();
    return () => {
      lectureCourante.current = null;
      useVoletFichiersStore.getState().poserDossierOuvert(null);
    };
  }, []);

  // Load directory contents
  const loadDirectory = useCallback(async (path: string) => {
    if (lectureCourante.current === null) return;
    const lecture = Symbol();
    lectureCourante.current = lecture;
    setCurrentPath(path);
    setLoading(true);
    setError(null);
    setPathToAuthorize(null);

    const volet = useVoletFichiersStore.getState();
    if (volet.dossierOuvert !== path) volet.poserDossierOuvert(null);

    try {
      const dirEntries = await readDir(path);
      if (lectureCourante.current !== lecture) return;

      // Map entries and get additional info
      const mappedEntries: FileEntry[] = await Promise.all(
        dirEntries.map(async (entry) => {
          const fullPath = await resolve(path, entry.name);
          let size: number | undefined;

          // Get file size for files
          if (!entry.isDirectory) {
            try {
              const fileStat = await stat(fullPath);
              size = fileStat.size;
            } catch {
              // Ignore stat errors (permission denied, etc.)
            }
          }

          const extension = entry.isDirectory ? undefined : '.' + (entry.name.split('.').pop() || '');

          return {
            name: entry.name,
            path: fullPath,
            isDirectory: entry.isDirectory || false,
            isFile: !entry.isDirectory,
            size,
            extension,
          };
        })
      );
      if (lectureCourante.current !== lecture) return;

      // Sort: folders first, then files, alphabetically
      mappedEntries.sort((a, b) => {
        if (a.isDirectory && !b.isDirectory) return -1;
        if (!a.isDirectory && b.isDirectory) return 1;
        return a.name.localeCompare(b.name);
      });

      // Filter hidden files (starting with .)
      const visibleEntries = mappedEntries.filter(e => !e.name.startsWith('.'));

      setEntries(visibleEntries);
      // Point 17 quinquies (0.91) : « ce répertoire » dans le chat.
      volet.poserDossierOuvert(path);
    } catch (err) {
      if (lectureCourante.current !== lecture) return;
      console.error('Failed to read directory:', err);
      volet.poserDossierOuvert(null);
      setError(
        `Le dossier « ${path} » n’est pas accessible. Autorise-le à nouveau pour l’ouvrir.`,
      );
      setPathToAuthorize(path);
      setEntries([]);
    } finally {
      if (lectureCourante.current === lecture) setLoading(false);
    }
  }, []);

  // 0.90.2 : un dossier créé depuis le fil apparaît dans le volet ouvert,
  // sans attendre un clic sur Actualiser. Seule une nouvelle création relit.
  const versionDuContenu = useVoletFichiersStore((etat) => etat.versionDuContenu);
  const versionLue = useRef(versionDuContenu);
  useEffect(() => {
    if (versionLue.current === versionDuContenu) return;
    versionLue.current = versionDuContenu;
    if (currentPath && isTauri()) void loadDirectory(currentPath);
  }, [versionDuContenu, currentPath, loadDirectory]);

  // L'état d'indexation survit au spinner et à la réouverture de la vue.
  useEffect(() => {
    if (!isTauri()) return;
    void listFiles(200)
      .then((files) => {
        setIndexedFiles(Object.fromEntries(files.map((file) => [file.path, file])));
      })
      .catch((err) => console.error('Failed to load indexed files:', err));
  }, []);

  // Initialize with working directory (from settings) or home directory
  useEffect(() => {
    async function init() {
      // L'exploration de fichiers repose sur l'API Tauri (homeDir, readDir),
      // absente en navigateur : sans ce garde, homeDir() jetait « Cannot read
      // properties of undefined (reading invoke) » (finding Codex 16/07). Hors
      // app native, on affiche un état clair au lieu de planter.
      if (!isTauri()) {
        // 0.90, lot 4 : un état, pas une erreur (l'alerte rouge disait une
        // panne là où il n'y a qu'une limite du navigateur).
        setLoading(false);
        return;
      }
      const ouverture = lectureCourante.current;
      try {
        const workingDir = await getWorkingDirectory().catch(() => null);
        const path = workingDir?.exists && workingDir.path ? workingDir.path : await homeDir();
        if (lectureCourante.current === ouverture) await loadDirectory(path);
      } catch (err) {
        if (lectureCourante.current !== ouverture) return;
        console.error('Failed to get home directory:', err);
        setError('Impossible de charger le répertoire personnel');
      }
    }
    init();
  }, [loadDirectory]);

  // Go up one level (BUG-086 : support backslashes Windows)
  const goUp = useCallback(async () => {
    const parentPath = getParentBrowserPath(currentPath);
    if (parentPath) {
      await loadDirectory(parentPath);
    }
  }, [currentPath, loadDirectory]);

  // Go to home
  // B-1037 : hors application native (navigateur), homeDir() rejette ; sans
  // garde ni try, la promesse rejetée remontait en exception non rattrapée.
  const goHome = useCallback(async () => {
    if (!isTauri()) return;
    try {
      const home = await homeDir();
      await loadDirectory(home);
    } catch (err) {
      console.error('Failed to get home directory:', err);
      setError('Impossible de charger le répertoire personnel');
    }
  }, [loadDirectory]);

  const actualiser = useCallback(() => {
    if (!isTauri()) return;
    void loadDirectory(currentPath);
  }, [currentPath, loadDirectory]);

  // Open folder picker
  const openFolderPicker = useCallback(async () => {
    if (!isTauri()) return;
    try {
      const selected = await open({
        title: 'Choisir un dossier',
        directory: true,
        multiple: false,
        ...(currentPath ? { defaultPath: currentPath } : {}),
      });

      if (selected && typeof selected === 'string') {
        await loadDirectory(selected);
      }
    } catch (err) {
      console.error('Folder picker error:', err);
    }
  }, [currentPath, loadDirectory]);

  // Handle file click
  const handleEntryClick = useCallback(async (entry: FileEntry) => {
    if (entry.isDirectory) {
      await loadDirectory(entry.path);
    } else {
      onFileSelect?.(entry);
    }
  }, [loadDirectory, onFileSelect]);

  // Index a file
  const handleIndexFile = useCallback(async (entry: FileEntry) => {
    if (!entry.isFile) return;

    setIndexingFiles((current) => new Set(current).add(entry.path));
    setIndexStatus(null);
    try {
      const metadata = await indexFile(entry.path);
      setIndexedFiles((current) => ({ ...current, [entry.path]: metadata }));
      const fragments = metadata.chunk_count;
      setIndexStatus({
        succes: true,
        message: fragments == null
          ? `« ${entry.name} » est indexé.`
          : `« ${entry.name} » est indexé · ${fragments} fragment${fragments > 1 ? 's' : ''}.`,
      });
      onFileIndex?.(metadata);
    } catch (err) {
      console.error('Failed to index file:', err);
      setIndexStatus({ succes: false, message: `Impossible d’indexer « ${entry.name} ».` });
    } finally {
      setIndexingFiles((current) => {
        const remaining = new Set(current);
        remaining.delete(entry.path);
        return remaining;
      });
    }
  }, [onFileIndex]);

  const requeteRepliee = replierPourRecherche(searchQuery);
  const filteredEntries = entries.filter(e =>
    replierPourRecherche(e.name).includes(requeteRepliee)
  );

  // Breadcrumb parts (normaliser backslashes Windows)
  const normalizedPath = normalizeBrowserPath(currentPath);
  const pathParts = normalizedPath.split('/').filter(Boolean);
  // B-1037 : en navigateur, les gestes qui exigent l'application sont éteints.
  const natif = isTauri();
  const dossierLu = Boolean(currentPath) && !loading && pathToAuthorize === null;
  const isWindowsCurrentPath = isWindowsPath(currentPath);

  return (
    <div className={cn('flex flex-col h-full', className)}>
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2 p-3 border-b border-border">
        <Button
          variant="ghost"
          size="icon"
          onClick={goHome}
          title="Répertoire personnel"
          aria-label="Répertoire personnel"
          disabled={!natif}
        >
          <Home className="w-4 h-4" />
        </Button>

        <Button
          variant="ghost"
          size="icon"
          onClick={goUp}
          title="Remonter"
          aria-label="Remonter"
          disabled={!getParentBrowserPath(currentPath)}
        >
          <FolderUp className="w-4 h-4" />
        </Button>

        <Button
          variant="ghost"
          size="icon"
          onClick={actualiser}
          title="Actualiser"
          aria-label="Actualiser"
          disabled={!natif || !currentPath}
        >
          <RefreshCw className={cn('w-4 h-4', loading && 'animate-spin')} />
        </Button>

        <Button
          variant="ghost"
          size="icon"
          onClick={openFolderPicker}
          title="Ouvrir un dossier"
          aria-label="Ouvrir un dossier"
          disabled={!natif}
        >
          <HardDrive className="w-4 h-4" />
        </Button>

        <div className="flex-1" />

        {/* Search */}
        <div className="w-44 max-[840px]:basis-full max-[840px]:w-full">
          <Input aria-label="Filtrer les fichiers"
            type="text"
            placeholder="Filtrer..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            icon={<Search className="w-4 h-4" />}
            disabled={!natif}
          />
        </div>
      </div>

      {/* Breadcrumb */}
      <div className="flex items-center gap-1 px-3 py-2 text-sm text-text-muted overflow-x-auto border-b border-border/30">
        <Button
          variant="ghost"
          size="sm"
          onClick={goHome}
          aria-label="Répertoire personnel (~)"
          disabled={!natif}
        >
          ~
        </Button>
        {pathParts.map((part, index) => (
          <span key={index} className="flex items-center">
            <ChevronRight className="w-3 h-3 mx-1 flex-shrink-0" />
            <Button
              variant="ghost"
              size="sm"
              onClick={() => loadDirectory(buildBrowserPathFromParts(pathParts.slice(0, index + 1), isWindowsCurrentPath))}
              className="truncate max-w-[120px]"
              title={part}
            >
              {part}
            </Button>
          </span>
        ))}
      </div>

      {/* Error message */}
      <AnimatePresence>
        {error && (
          <motion.div
            variants={fadeIn}
            initial="initial"
            animate="animate"
            exit="exit"
            className="mx-3 mt-2"
          >
            <Alerte
              icone={<AlertCircle className="w-4 h-4" />}
              action={pathToAuthorize ? (
                <Button variant="secondary" size="md" onClick={openFolderPicker}>
                  Autoriser ce dossier
                </Button>
              ) : undefined}
            >
              {error}
            </Alerte>
          </motion.div>
        )}
      </AnimatePresence>

      {indexStatus?.succes && (
        <p role="status" className="mx-3 mt-2">
          <Etiquette ton="succes">{indexStatus.message}</Etiquette>
        </p>
      )}
      {indexStatus && !indexStatus.succes && (
        <Alerte className="mx-3 mt-2" icone={<AlertCircle className="w-4 h-4" />}>
          {indexStatus.message}
        </Alerte>
      )}

      {/* File list */}
      <div className="flex-1 overflow-y-auto">
        {!natif ? (
          <EtatVide titre="Dans l’application seulement" className="flex flex-col items-center justify-center px-4 py-8">
            Les fichiers locaux sont accessibles depuis l’application THÉRÈSE.
          </EtatVide>
        ) : loading ? (
          <div className="flex items-center justify-center h-32">
            <Spinner taille="zone" className="text-accent" />
          </div>
        ) : !dossierLu ? (
          null
        ) : filteredEntries.length === 0 ? (
          <EtatVide
            titre={searchQuery ? 'Aucun résultat' : 'Dossier vide'}
            className="h-32 flex flex-col items-center justify-center"
          />
        ) : (
          <motion.div
            variants={staggerContainer}
            initial="initial"
            animate="animate"
            className="divide-y divide-border/20"
          >
            {filteredEntries.map((entry) => {
              const Icon = entry.isDirectory
                ? (expandedFolders.has(entry.path) ? FolderOpen : Folder)
                : getFileIcon(entry.extension);
              const canIndex = entry.isFile && isIndexable(entry.extension);
              const isIndexing = indexingFiles.has(entry.path);
              const indexed = indexedFiles[entry.path];

              return (
                <motion.div
                  key={entry.path}
                  variants={staggerItem}
                  className={cn(
                    'flex items-center gap-2 px-3 py-2 hover:bg-surface-2 transition-colors group',
                    isIndexing && 'opacity-50'
                  )}
                >
                  {/* B-092 : la ligne entière était une <div> animée, sans rôle
                      ni tabIndex — ni entrer dans un dossier ni choisir un
                      fichier au clavier. Le nom porte désormais un vrai bouton
                      (le survol de la ligne reste possible à la souris). */}
                  <button
                    type="button"
                    onClick={() => handleEntryClick(entry)}
                    className="flex min-w-0 flex-1 items-center gap-2 rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    aria-label={
                      entry.isDirectory
                        ? `Ouvrir le dossier ${entry.name}`
                        : `Choisir le fichier ${entry.name}`
                    }
                  >
                    {/* Icon */}
                    <div className={cn(
                      'flex-shrink-0',
                      entry.isDirectory ? 'text-accent' : 'text-text-muted'
                    )}>
                      <Icon className="w-4 h-4" />
                    </div>

                    {/* Name */}
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-text truncate">{entry.name}</p>
                      {entry.isFile && entry.size !== undefined && (
                        <p className="text-xs text-text-muted">{formatSize(entry.size)}</p>
                      )}
                      {indexed && (
                        <Etiquette ton="succes" className="mt-1">
                          Indexé
                          {indexed.chunk_count != null
                            ? ` · ${indexed.chunk_count} fragment${indexed.chunk_count > 1 ? 's' : ''}`
                            : ''}
                        </Etiquette>
                      )}
                    </div>
                  </button>

                  {/* Index button */}
                  {canIndex && (
                    <Button
                      variant="ghost"
                      size="icon"
                      className={cn(
                        'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity',
                        isIndexing && 'opacity-100'
                      )}
                      onClick={(e) => {
                        e.stopPropagation();
                        handleIndexFile(entry);
                      }}
                      disabled={isIndexing}
                      title={indexed ? "Réindexer ce fichier" : "Indexer ce fichier"}
                      aria-label={indexed ? "Réindexer ce fichier" : "Indexer ce fichier"}
                    >
                      {isIndexing ? (
                        <Spinner taille="ligne" />
                      ) : (
                        <Database className="w-3.5 h-3.5" />
                      )}
                    </Button>
                  )}

                  {/* Arrow for folders */}
                  {entry.isDirectory && (
                    <ChevronRight className="w-4 h-4 text-text-muted opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity" />
                  )}
                </motion.div>
              );
            })}
          </motion.div>
        )}
      </div>

      {/* Footer stats */}
      {natif && dossierLu && (
        <div className="px-3 py-2 border-t border-border/50 text-xs text-text-muted">
          {/* B-1450 : accents et accord (« 0 élément », « 3 éléments »). */}
          {filteredEntries.length} {filteredEntries.length > 1 ? 'éléments' : 'élément'}
          {searchQuery && ` (filtre : « ${searchQuery} »)`}
        </div>
      )}
    </div>
  );
}
