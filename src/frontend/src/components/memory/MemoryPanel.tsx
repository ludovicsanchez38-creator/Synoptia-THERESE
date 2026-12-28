import { useState, useEffect, useRef, type RefObject } from 'react';
import { contactDisplayName, contactInitials } from '../prototype/prototypeReadModels';
import { X, Plus, Search, ChevronRight, Trash2, AlertCircle, Shield, Download, Upload, UserX, RefreshCw, AlertTriangle } from '../../lib/icones';
import { Spinner } from '../ui/Spinner';
import { motion, AnimatePresence } from 'framer-motion';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { BoutonNouveau } from '../ui/BoutonNouveau';
import { useDansLeVolet } from '../../lib/dansLeVolet';
import { EtatVide } from '../ui/EtatVide';
import { Etiquette } from '../ui/Etiquette';
import { Input } from '../ui/Input';
import { Ligne } from '../ui/Ligne';
import { Squelette } from '../ui/Squelette';
import { Segments } from '../ui/Segments';
import { sidebarVariants, overlayVariants } from '../../lib/animations';
import * as api from '../../services/api';
import type { MemoryScope, RGPDStatsResponse } from '../../services/api';
import { useDemoMask } from '../../hooks';
import { useStatusStore } from '../../stores/statusStore';
import { cn } from '../../lib/utils';
import { PLAFOND_CONTACTS, useContactsStore } from '../../stores/contactsStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { Z_LAYER } from '../../styles/z-layers';
import { ImportTableurModal } from './ImportTableurModal';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';

const LIBELLES_PERIMETRE: Record<MemoryScope, string> = {
  global: 'Global',
  project: 'Projet',
  conversation: 'Conversation',
};

/**
 * P-115 : où vit un contact, et comment il y entre. Une fiche créée depuis la
 * conversation appartient à son projet, ou à défaut à sa conversation
 * (memory_tools, _perimetre_de_creation) ; une fiche créée ici est globale.
 */
const AIDE_PERIMETRE =
  'Global : visible dans toutes les conversations (c’est le cas des contacts ajoutés ici). '
  + 'Projet : créé depuis une conversation rattachée à un projet, visible dans les conversations de ce projet et en mode « Tous les projets ». '
  + 'Conversation : créé ou suggéré depuis une conversation sans projet, visible dans cette conversation seulement.';

const VISIBILITE_PAR_PERIMETRE: Record<MemoryScope | 'all', string> = {
  all: 'Les conversations où un contact est disponible varient selon le périmètre de chaque fiche.',
  global: 'Ces fiches sont disponibles dans toutes les conversations.',
  project: 'Ces fiches sont disponibles dans les conversations de leur projet et en mode « Tous les projets ».',
  conversation: 'Chaque fiche est disponible uniquement dans la conversation où elle a été ajoutée.',
};

const COMMENT_Y_RANGER: Partial<Record<MemoryScope, string>> = {
  project: 'Un contact entre dans un projet quand tu le crées depuis une conversation rattachée à ce projet.',
  conversation: 'Un contact appartient à une conversation quand tu le crées, ou l’enregistres depuis une suggestion, dans une conversation sans projet.',
};

interface EtatVideContacts {
  message: string;
  /** Absent quand il n'y a aucun filtre à lever : le carnet est vraiment vide. */
  actionLabel?: string;
  /** P-093 : carnet vraiment vide, une explication et le geste de création. */
  explication?: string;
  actionKind?: 'lever-filtres' | 'nouveau-contact';
}

/**
 * B-240 : trois situations rendaient la même phrase, « Aucun contact ». Avec
 * deux cents fiches et une faute de frappe, l'écran affirmait que le carnet
 * était vide. La recherche et le périmètre sont maintenant nommés, et le
 * moyen de les lever est proposé là où l'utilisateur constate le vide.
 */
function decrireEtatVideContacts(
  recherche: string,
  perimetre: MemoryScope | 'all',
): EtatVideContacts {
  const terme = recherche.trim();
  const nomPerimetre = perimetre === 'all' ? null : LIBELLES_PERIMETRE[perimetre];

  if (terme && nomPerimetre) {
    return {
      message: `Aucun contact ne correspond à « ${terme} » dans le périmètre « ${nomPerimetre} ».`,
      actionLabel: 'Effacer les filtres',
    };
  }
  if (terme) {
    return {
      message: `Aucun contact ne correspond à « ${terme} ».`,
      actionLabel: 'Effacer la recherche',
    };
  }
  if (nomPerimetre) {
    return {
      message: `Aucun contact dans le périmètre « ${nomPerimetre} ».`,
      explication: perimetre === 'all' ? undefined : COMMENT_Y_RANGER[perimetre],
      actionLabel: 'Voir tous les périmètres',
    };
  }
  return {
    message: 'Aucun contact',
    explication: 'Ton carnet est vide. Ajoute un premier contact, ou importe un fichier vCard (.vcf) exporté de ton carnet d’adresses.',
    actionLabel: 'Nouveau contact',
    actionKind: 'nouveau-contact',
  };
}

interface MemoryPanelProps {
  isOpen?: boolean;
  onClose?: () => void;
  onNewContact?: () => void;
  onEditContact?: (contact: api.Contact) => void;
  /** Mode vue plein écran (content-swap L6) : pas de backdrop ni de tiroir fixe. */
  standalone?: boolean;
}

export function MemoryPanel({ isOpen, onClose, onNewContact, onEditContact, standalone = false }: MemoryPanelProps) {
  const dansLeVolet = useDansLeVolet();
  // En standalone (vue), le panneau est toujours « ouvert » et charge ses données.
  const effectiveOpen = standalone || !!isOpen;
  const addNotification = useStatusStore((state) => state.addNotification);
  // Contacts via le store UNIQUE (P4) ; plus de state local dupliqué.
  const {
    contacts,
    searchResults,
    fetchContacts,
    search: searchContacts,
    removeLocal,
    truncated: contactsTronques,
    error: contactsError,
  } = useContactsStore();
  const [loading, setLoading] = useState(false);
  // P-130 : l'import d'un tableur (CSV, Excel, JSON), avec aperçu.
  const [importTableurOuvert, setImportTableurOuvert] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  // P-052 : le raccourci « Rechercher dans les Contacts » demande le focus du
  // champ ; la demande est consommée ici, que le panneau soit monté avant ou
  // après elle.
  const rechercheDemandee = useNavigationStore((state) => state.memorySearchFocusRequested);
  useEffect(() => {
    if (!rechercheDemandee) return;
    const champ = document.querySelector<HTMLInputElement>('[data-testid="memory-search-input"]');
    if (!champ) return;
    champ.focus();
    useNavigationStore.getState().consumeMemorySearchFocus();
  }, [rechercheDemandee]);
  // E3-05: Scope filter state
  const [scopeFilter, setScopeFilter] = useState<MemoryScope | 'all'>('all');
  // B-780 : le périmètre était filtré côté client sur une liste déjà tronquée par
  // le serveur ; quand la liste est tronquée, le périmètre se demande au serveur.
  const [contactsDuPerimetre, setContactsDuPerimetre] = useState<api.Contact[] | null>(null);
  useEffect(() => {
    // (relecture S4) la vue plein écran passe par effectiveOpen, pas isOpen.
    if (!effectiveOpen || scopeFilter === 'all' || !contactsTronques) {
      setContactsDuPerimetre(null);
      return;
    }
    let annule = false;
    api.listContactsWithScope(0, PLAFOND_CONTACTS, scopeFilter as never)
      .then((liste) => { if (!annule) setContactsDuPerimetre(liste); })
      .catch(() => { if (!annule) setContactsDuPerimetre(null); });
    return () => { annule = true; };
  }, [effectiveOpen, scopeFilter, contactsTronques]);

  // E3-06: Delete state
  const [deleteConfirm, setDeleteConfirm] = useState<{ type: 'contact'; id: string; name: string } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // RGPD state (Phase 6)
  const [rgpdStats, setRgpdStats] = useState<RGPDStatsResponse | null>(null);
  const [rgpdAction, setRgpdAction] = useState<{
    type: 'export' | 'anonymize' | 'renew';
    contact: api.Contact;
  } | null>(null);
  const [rgpdActionLoading, setRgpdActionLoading] = useState(false);
  const [anonymizeReason, setAnonymizeReason] = useState('');
  const deleteDialogRef = useRef<HTMLDivElement>(null);
  const rgpdDialogRef = useRef<HTMLDivElement>(null);
  const rechercheRef = useRef<HTMLInputElement>(null);
  const retourSuppressionRef = useRef<HTMLDivElement | null>(null);
  const rgpdButtons = useRef(new Map<string, HTMLButtonElement>());
  const rgpdFocusReturn = useRef<string | null>(null);
  useDialogFocusTrap(deleteDialogRef, {
    active: effectiveOpen && Boolean(deleteConfirm),
    isolateBackground: true,
  });
  useDialogFocusTrap(rgpdDialogRef, {
    active: effectiveOpen && Boolean(rgpdAction),
    isolateBackground: true,
  });
  useEffect(() => {
    if (deleting) deleteDialogRef.current?.focus();
    if (rgpdActionLoading) rgpdDialogRef.current?.focus();
  }, [deleting, rgpdActionLoading]);
  useEffect(() => {
    const origine = retourSuppressionRef.current;
    if (deleteConfirm || !origine) return;
    retourSuppressionRef.current = null;
    // La ligne et son bouton ont disparu après succès ; la recherche demeure
    // un point de reprise, même lorsque le carnet est désormais vide.
    if (effectiveOpen && (document.activeElement === document.body || origine.contains(document.activeElement))) {
      rechercheRef.current?.focus();
    }
  }, [deleteConfirm, effectiveOpen]);
  useEffect(() => {
    if (rgpdAction || loading || !rgpdFocusReturn.current) return;
    // Après anonymisation/renouvellement, loadData remonte la liste. Le
    // bouton mémorisé par le piège n'existe plus : retrouver celui du contact.
    rgpdButtons.current.get(rgpdFocusReturn.current)?.focus();
    rgpdFocusReturn.current = null;
  }, [rgpdAction, loading]);
  const { enabled: demoEnabled, maskContact, populateMap } = useDemoMask();
  const vcfInputRef = { current: null as HTMLInputElement | null };

  async function handleImportVCF(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const result = await api.importVCFFile(file);
      console.log('VCF import:', result.message);
      await loadData();
      addNotification({ type: 'success', title: 'Import VCF', message: result.message });
    } catch (err) {
      console.error('VCF import failed:', err);
      // B-1381 : la raison d'un refus du moteur est dite, jamais une exception brute.
      addNotification({ type: 'error', title: 'Import VCF', message: api.messageDEchecDImportVcard(err) });
    }
    e.target.value = '';
  }

  async function handleExportVCF() {
    try {
      const result = await api.downloadVCFFile();
      addNotification({
        type: 'success',
        title: 'Export VCF',
        message:
          result === 'desktop_saved'
            ? 'Contacts exportés dans Téléchargements'
            : 'Téléchargement du fichier VCF démarré',
      });
    } catch (err: any) {
      // #150 : une seule notification, sans le message brut de l'exception.
      console.error('VCF export failed:', err);
      addNotification({ type: 'error', title: 'Export VCF', message: 'L’export a échoué. Réessaie dans un instant.' });
    }
  }

  // P-137 : l'export tableur, étapes comprises, que le moteur savait déjà faire.
  async function handleExportTableur() {
    try {
      const result = await api.downloadContactsTableur();
      addNotification({
        type: 'success',
        title: 'Export tableur',
        message:
          result === 'desktop_saved'
            ? 'Contacts exportés en tableur dans Téléchargements'
            : 'Téléchargement du tableur démarré',
      });
    } catch (err) {
      console.error('Export tableur impossible:', err);
      addNotification({ type: 'error', title: 'Export tableur', message: 'L’export a échoué. Réessaie dans un instant.' });
    }
  }

  // Load data when panel opens or scope changes
  useEffect(() => {
    if (effectiveOpen) {
      loadData();
    }
  }, [effectiveOpen]);

  // P5 : recherche sémantique débouncée quand la requête change.
  // 0.93 (Plateau, passe 7) : tant que la réponse n'est pas là, « Aucun contact ne
  // correspond » était faux, plusieurs secondes durant sur un carnet de trois cents fiches.
  const [rechercheTerminee, setRechercheTerminee] = useState('');
  useEffect(() => {
    let courante = true;
    const t = setTimeout(() => {
      searchContacts(searchQuery)
        .catch(() => undefined)
        .finally(() => {
          if (courante) setRechercheTerminee(searchQuery);
        });
    }, 250);
    return () => {
      courante = false;
      clearTimeout(t);
    };
  }, [searchQuery, searchContacts]);

  // Correctif KO Syn 1.1/1.2 : quand un modal destructif (suppression / RGPD) est
  // ouvert, Échap doit le fermer LUI, pas éjecter la vue Mémoire. On l'inscrit sur
  // la pile d'Échap (interceptée avant le retour de vue par cascade Échap de la coque).
  useEffect(() => {
    if (!deleteConfirm && !rgpdAction) return;
    return pushEscapeHandler(() => {
      if (deleting || rgpdActionLoading) return;
      if (rgpdAction) {
        setRgpdAction(null);
        setAnonymizeReason('');
      } else {
        setDeleteConfirm(null);
        setDeleteError(null);
      }
    });
  }, [deleteConfirm, rgpdAction, deleting, rgpdActionLoading]);

  async function loadData() {
    setLoading(true);
    try {
      // Contacts via le store unique (sur-ensemble) ; le scope est filtré côté client.
      const [, rgpdStatsData] = await Promise.all([
        fetchContacts(),
        api.getRGPDStats().catch(() => null), // RGPD stats (fail silently)
      ]);
      setRgpdStats(rgpdStatsData);
      // Peupler la map de remplacement pour le mode démo
      populateMap(useContactsStore.getState().contacts, []);
    } catch (error) {
      console.error('Failed to load memory data:', error);
    } finally {
      setLoading(false);
    }
  }

  // RGPD action handlers
  async function handleRGPDExport(contact: api.Contact) {
    setRgpdActionLoading(true);
    try {
      const data = await api.exportContactRGPD(contact.id);
      // Download as JSON file
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `rgpd-export-${contact.first_name || 'contact'}-${contact.id.slice(0, 8)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setRgpdAction(null);
    } catch (error) {
      console.error('RGPD export failed:', error);
      addNotification({ type: 'error', title: 'Export RGPD', message: 'L’export a échoué. Réessaie dans un instant.' });
    } finally {
      setRgpdActionLoading(false);
    }
  }

  async function handleRGPDAnonymize(contact: api.Contact, reason: string) {
    if (!reason.trim()) {
      addNotification({ type: 'warning', title: 'Anonymisation', message: 'Indique la raison de l’anonymisation.' });
      return;
    }
    setRgpdActionLoading(true);
    try {
      const result = await api.anonymizeContact(contact.id, reason);
      if (!result.success) {
        addNotification({ type: 'error', title: 'Anonymisation incomplète', message: result.message, duration: 0 });
      }
      setRgpdAction(null);
      setAnonymizeReason('');
      await loadData(); // Reload to show anonymized contact
    } catch (error) {
      console.error('RGPD anonymize failed:', error);
      addNotification({ type: 'error', title: 'Anonymisation', message: 'L’anonymisation a échoué. Réessaie dans un instant.' });
    } finally {
      setRgpdActionLoading(false);
    }
  }

  async function handleRGPDRenewConsent(contact: api.Contact) {
    setRgpdActionLoading(true);
    try {
      const result = await api.renewContactConsent(contact.id);
      addNotification({ type: 'success', title: 'Consentement', message: `Consentement renouvelé jusqu’au ${new Date(result.new_expiration).toLocaleDateString('fr-FR')}.` });
      setRgpdAction(null);
      await loadData(); // Reload to show updated expiration
    } catch (error) {
      console.error('RGPD renew consent failed:', error);
      addNotification({ type: 'error', title: 'Consentement', message: 'Le renouvellement du consentement a échoué.' });
    } finally {
      setRgpdActionLoading(false);
    }
  }

  // E3-06: Delete handlers
  async function handleDelete() {
    if (!deleteConfirm) return;

    const origine = deleteDialogRef.current;
    setDeleting(true);
    setDeleteError(null);
    try {
      const resultat = await api.deleteContactWithCascade(deleteConfirm.id, true);
      if (resultat?.deleted === false) {
        addNotification({ type: 'error', title: 'Suppression incomplète', message: resultat.message || 'Des fichiers restent à vérifier.', duration: 0 });
      }
      retourSuppressionRef.current = origine?.isConnected && origine === deleteDialogRef.current
        && origine.contains(document.activeElement) ? origine : null;
      removeLocal(deleteConfirm.id);
      setDeleteConfirm(null);
    } catch (error) {
      console.error('Failed to delete:', error);
      setDeleteError(error instanceof Error ? error.message : 'Erreur lors de la suppression');
    } finally {
      setDeleting(false);
    }
  }

  // P5 : pendant une recherche on affiche les résultats sémantiques (searchResults),
  // sinon la liste complète du store. Le scope est filtré côté client.
  const isSearching = searchQuery.trim().length > 0;
  // Un carnet chargé en entier répond tout de suite ; au-delà de deux cents fiches, seul le moteur sait.
  const rechercheEnCours = contactsTronques && isSearching && !searchResults?.length && rechercheTerminee !== searchQuery;
  const baseContacts = isSearching ? (searchResults ?? []) : (contactsDuPerimetre ?? contacts);
  const scopedContacts = scopeFilter === 'all'
    ? baseContacts
    : baseContacts.filter((c) => c.scope === scopeFilter);

  // Mode démo : masquer les contacts affichés
  const displayContacts = demoEnabled ? scopedContacts.map(c => maskContact(c)) : scopedContacts;
  // 0.94 : le carnet se lit en entier, l'écran en montre deux cents à la fois.
  const [montres, setMontres] = useState(PLAFOND_CONTACTS);
  useEffect(() => setMontres(PLAFOND_CONTACTS), [searchQuery, scopeFilter]);
  const resteAMontrer = displayContacts.length - montres;

  // B-240 : la liste ne savait pas POURQUOI elle était vide. Les deux causes
  // possibles vivent ici ; on les descend au lieu de laisser l'écran affirmer
  // que le carnet est vide.
  const etatVideContacts = decrireEtatVideContacts(searchQuery, scopeFilter);
  function leverLesFiltresContacts() {
    setSearchQuery('');
    setScopeFilter('all');
  }

  const panelBody = (
    <>
            <input
              ref={(el) => { vcfInputRef.current = el; }}
              type="file"
              accept=".vcf"
              className="hidden"
              onChange={handleImportVCF}
            />
            {/* Header - en standalone, les actions vivent ici (harmonisation
                17/07 : la barre « Nouveau contact » pleine largeur en pied de
                page était un vestige du tiroir, absurde sur une vue) */}
            <div className="flex flex-wrap items-end gap-3 px-4 pt-4 pb-2">
              <div>
                {/* B-241 : la coque `PrototypeUnifiedViewCanvas` pose déjà le titre de
                    la vue, et en fait le nom accessible de la région. Ce libellé reste
                    visible mais n'est plus un titre : deux titres de même texte, c'est
                    un plan de page qui ment. */}
                {!dansLeVolet && <p className="text-lg font-semibold text-text">Contacts</p>}
                {contactsTronques && (
                  <p role="alert" data-testid="memory-troncature" className="text-sm text-warning bg-[var(--color-warning-tint)]">
                    Liste incomplète : {contacts.length} contacts affichés, d'autres
                    existent. Cherche par le nom pour les retrouver.
                  </p>
                )}
              </div>
              {standalone ? (
                <div className="ml-auto flex flex-wrap gap-2 max-[840px]:basis-full max-[840px]:ml-0">
                  <Button
                    variant="secondary"
                    size="md"
                    onClick={() => vcfInputRef.current?.click()}
                    title="Importer des contacts (.vcf)"
                  >
                    <Upload size={18} />
                    Importer (.vcf)
                  </Button>
                  <Button
                    variant="ghost"
                    size="md"
                    onClick={handleExportVCF}
                    title="Exporter les contacts (.vcf)"
                  >
                    <Download size={18} />
                    Exporter (.vcf)
                  </Button>
                  <Button
                    variant="ghost"
                    size="md"
                    onClick={() => setImportTableurOuvert(true)}
                    title="Importer des contacts depuis un tableur (CSV, Excel ou JSON)"
                  >
                    <Upload size={18} />
                    Importer un tableur
                  </Button>
                  <Button
                    variant="ghost"
                    size="md"
                    onClick={() => void handleExportTableur()}
                    title="Exporter les contacts en tableur, avec leurs étapes"
                  >
                    <Download size={18} />
                    Exporter en tableur (.xlsx)
                  </Button>
                  <BoutonNouveau onClick={onNewContact} data-testid="memory-add-contact-btn" title="Nouveau contact">
                    Nouveau contact
                  </BoutonNouveau>
                </div>
              ) : (
                <Button variant="ghost" size="icon" onClick={onClose} aria-label="Fermer les contacts">
                  <X className="w-5 h-5" />
                </Button>
              )}
            </div>

            {/* Arbitrage A/B : Fichiers sortis en vue Indexation dédiée.
                La Mémoire ne contient plus que les Contacts (un seul sujet, pas d'onglets). */}

            {/* Search + Scope Filter */}
            {(
              <div className="p-3 border-b border-border/30 space-y-2">
                <Input
                  ref={rechercheRef}
                  type="search"
                  icon={<Search size={18} />}
                  aria-label="Retrouver un contact"
                  placeholder="Rechercher..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  data-testid="memory-search-input"
                />
                <Segments
                  label="Périmètre des contacts"
                  valeur={scopeFilter}
                  onChange={(scope) => setScopeFilter(scope as MemoryScope | 'all')}
                  options={[
                    { id: 'all', label: 'Tout' },
                    { id: 'global', label: 'Global' },
                    { id: 'project', label: 'Projet' },
                    { id: 'conversation', label: 'Conversation' },
                  ]}
                />
                <p aria-live="polite" data-testid="visibilite-perimetre-actif" className="text-sm text-text-muted">
                  {VISIBILITE_PAR_PERIMETRE[scopeFilter]}
                </p>
                <details className="text-sm text-text-muted">
                  <summary className="min-h-9 cursor-pointer py-2 font-medium">Comprendre les périmètres</summary>
                  <p data-testid="aide-perimetre">{AIDE_PERIMETRE}</p>
                </details>
              </div>
            )}

            {/* RGPD Alert Banner */}
            {rgpdStats && rgpdStats.expires_ou_bientot > 0 && (
              <div className="mx-3 mt-3 p-2.5 rounded-md text-sm text-warning bg-[var(--color-warning-tint)]">
                <div className="flex items-center gap-2">
                  <Shield className="w-4 h-4 flex-shrink-0" />
                  <span>
                    <strong>{rgpdStats.expires_ou_bientot}</strong> contact{rgpdStats.expires_ou_bientot > 1 ? 's' : ''} RGPD expire{rgpdStats.expires_ou_bientot > 1 ? 'nt' : ''} bientôt
                  </span>
                </div>
              </div>
            )}

            {/* Content */}
            {/* 0.94 : dans une fenêtre basse, la liste n'avait plus qu'une fente sous ses filtres. Toute la vue défile. */}
            <div className={cn('flex-1 overflow-y-auto', standalone && '[@media(max-height:700px)]:flex-none [@media(max-height:700px)]:overflow-visible')}>
              {/* #149 : le store dit quand la lecture a échoué ; le panneau le montre,
                  sinon un carnet en panne passe pour un carnet vide. */}
              {contactsError && !loading && (
                <Alerte
                  action={
                    <Button variant="secondary" size="md" type="button" onClick={() => void loadData()}>
                      Réessayer
                    </Button>
                  }
                >
                  {contactsError}
                </Alerte>
              )}
              {loading || rechercheEnCours ? (
                <Squelette lignes={4} className="px-4 py-4" />
              ) : (
                <>
                <ContactsList
                  contacts={displayContacts.slice(0, montres)}
                  etatVide={etatVideContacts}
                  onLeverLesFiltres={leverLesFiltresContacts}
                  onNouveauContact={onNewContact}
                  onSelect={(c) => onEditContact?.(c)}
                  onDelete={(c) => {
                    // B-1621 : bloqué en démo (la fiche réelle serait supprimée).
                    if (gesteBloqueEnDemo()) return;
                    setDeleteError(null);
                    setDeleteConfirm({
                      type: 'contact',
                      id: c.id,
                      name: [c.first_name, c.last_name].filter(Boolean).join(' ') || c.company || 'Contact'
                    });
                  }}
                  rgpdButtons={rgpdButtons}
                  onRGPDAction={(type, contact) => {
                    // B-1621 puis B-1689 : les actions RGPD sont bloquées en
                    // démo (anonymiser et renouveler écrivent sur la vraie
                    // fiche, exporter sort ses vraies données).
                    if (gesteBloqueEnDemo()) return;
                    rgpdFocusReturn.current = contact.id;
                    setRgpdAction({ type, contact });
                  }}
                />
                {resteAMontrer > 0 && (
                  <div className="flex justify-center p-4">
                    <Button variant="secondary" size="md" type="button" onClick={() => setMontres((n) => n + PLAFOND_CONTACTS)}>
                      Afficher la suite ({resteAMontrer} contact{resteAMontrer > 1 ? 's' : ''})
                    </Button>
                  </div>
                )}
                </>
              )}
            </div>

            {/* E3-06: Delete confirmation modal */}
            <AnimatePresence>
              {deleteConfirm && (
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  className={`absolute inset-0 bg-text/35 flex items-center justify-center p-4 ${Z_LAYER.MODAL_NESTED}`}
                  onClick={() => {
                    if (!deleting) { setDeleteConfirm(null); setDeleteError(null); }
                  }}
                >
                  <motion.div
                    ref={deleteDialogRef}
                    role="dialog"
                    aria-modal="true"
                    aria-label="Supprimer le contact ?"
                    aria-busy={deleting}
                    tabIndex={-1}
                    initial={{ y: 8, opacity: 0 }}
                    animate={{ y: 0, opacity: 1 }}
                    exit={{ y: 8, opacity: 0 }}
                    className="bg-surface border border-border rounded-md p-5 w-full max-w-sm"
                    onClick={(e) => e.stopPropagation()}
                    onKeyDown={(e) => {
                      if (deleting && e.key === 'Tab') e.preventDefault();
                    }}
                  >
                    <div className="flex items-center gap-3 mb-4">
                      <div className="w-10 h-10 rounded-full bg-error/20 flex items-center justify-center">
                        <AlertCircle className="w-5 h-5 text-error" />
                      </div>
                      <div>
                        <h3 className="text-base font-semibold text-text">Supprimer le contact ?</h3>
                        <p className="text-sm text-text-muted">{deleteConfirm.name}</p>
                      </div>
                    </div>
                    <p className="text-sm text-text-muted mb-4">
                      Les projets et fichiers associés seront aussi supprimés.
                    </p>
                    {deleteError && (
                      <Alerte className="mb-4" icone={<AlertCircle className="w-4 h-4" />}>{deleteError}</Alerte>
                    )}
                    <div className="flex gap-2">
                      <Button
                        variant="ghost"
                        className="flex-1"
                        onClick={() => { setDeleteConfirm(null); setDeleteError(null); }}
                        disabled={deleting}
                      >
                        Annuler
                      </Button>
                      <Button
                        variant="danger"
                        className="flex-1"
                        onClick={handleDelete}
                        disabled={deleting}
                      >
                        {deleting ? (
                          <Spinner className="text-error" />
                        ) : (
                          <>
                            <Trash2 className="w-4 h-4 mr-2" />
                            Supprimer
                          </>
                        )}
                      </Button>
                    </div>
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>

            {/* RGPD Action Modal (Phase 6) */}
            <AnimatePresence>
              {rgpdAction && (
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  className={`absolute inset-0 bg-text/35 flex items-center justify-center p-4 ${Z_LAYER.MODAL_NESTED}`}
                  onClick={() => {
                    if (!rgpdActionLoading) { setRgpdAction(null); setAnonymizeReason(''); }
                  }}
                >
                  <motion.div
                    ref={rgpdDialogRef}
                    role="dialog"
                    aria-modal="true"
                    aria-label={rgpdAction.type === 'export' ? 'Export RGPD'
                      : rgpdAction.type === 'anonymize' ? 'Anonymisation RGPD'
                        : 'Renouveler le consentement'}
                    aria-busy={rgpdActionLoading}
                    tabIndex={-1}
                    initial={{ y: 8, opacity: 0 }}
                    animate={{ y: 0, opacity: 1 }}
                    exit={{ y: 8, opacity: 0 }}
                    className="bg-surface border border-border rounded-md p-5 w-full max-w-sm"
                    onClick={(e) => e.stopPropagation()}
                    onKeyDown={(e) => {
                      if (rgpdActionLoading && e.key === 'Tab') e.preventDefault();
                    }}
                  >
                    {rgpdAction.type === 'export' && (
                      <>
                        <div className="flex items-center gap-3 mb-4">
                          <div className="w-10 h-10 rounded-full bg-accent-tint flex items-center justify-center">
                            <Download className="w-5 h-5 text-accent" />
                          </div>
                          <div>
                            <h3 className="text-base font-semibold text-text">Export RGPD</h3>
                            <p className="text-sm text-text-muted">Droit de portabilité (Art. 20)</p>
                          </div>
                        </div>
                        <p className="text-sm text-text-muted mb-4">
                          Exporter toutes les données de <strong>{contactDisplayName(rgpdAction.contact)}</strong> au format JSON.
                        </p>
                        <div className="flex gap-2">
                          <Button variant="ghost" className="flex-1" onClick={() => setRgpdAction(null)} disabled={rgpdActionLoading}>
                            Annuler
                          </Button>
                          <Button
                            variant="primary"
                            className="flex-1"
                            onClick={() => handleRGPDExport(rgpdAction.contact)}
                            disabled={rgpdActionLoading}
                          >
                            {rgpdActionLoading ? (
                              <Spinner />
                            ) : (
                              <>
                                <Download className="w-4 h-4 mr-2" />
                                Exporter
                              </>
                            )}
                          </Button>
                        </div>
                      </>
                    )}

                    {rgpdAction.type === 'anonymize' && (
                      <>
                        <div className="flex items-center gap-3 mb-4">
                          <div className="w-10 h-10 rounded-full bg-error/20 flex items-center justify-center">
                            <UserX className="w-5 h-5 text-error" />
                          </div>
                          <div>
                            <h3 className="text-base font-semibold text-text">Anonymisation RGPD</h3>
                            <p className="text-sm text-text-muted">Droit à l'oubli (Art. 17)</p>
                          </div>
                        </div>
                        <p className="text-sm text-text-muted mb-3">
                          Cette action est <strong>irréversible</strong>. Toutes les données personnelles seront remplacées par [ANONYMISÉ].
                        </p>
                        <div className="mb-4">
                          <label htmlFor="memorypanel-raison-de-l-anonymisation" className="block text-sm font-medium text-text mb-1">Raison de l'anonymisation *</label>
                          <Input id="memorypanel-raison-de-l-anonymisation"
                            type="text"
                            disabled={rgpdActionLoading}
                            value={anonymizeReason}
                            onChange={(e) => setAnonymizeReason(e.target.value)}
                            placeholder="Ex: Demande du contact, fin de relation..."
                          />
                        </div>
                        <div className="flex gap-2">
                          <Button variant="ghost" className="flex-1" onClick={() => { setRgpdAction(null); setAnonymizeReason(''); }} disabled={rgpdActionLoading}>
                            Annuler
                          </Button>
                          <Button
                            variant="danger"
                            className="flex-1"
                            onClick={() => handleRGPDAnonymize(rgpdAction.contact, anonymizeReason)}
                            disabled={rgpdActionLoading || !anonymizeReason.trim()}
                          >
                            {rgpdActionLoading ? (
                              <Spinner />
                            ) : (
                              <>
                                <UserX className="w-4 h-4 mr-2" />
                                Anonymiser
                              </>
                            )}
                          </Button>
                        </div>
                      </>
                    )}

                    {rgpdAction.type === 'renew' && (
                      <>
                        <div className="flex items-center gap-3 mb-4">
                          <div className="w-10 h-10 rounded-full bg-[var(--color-success-tint)] flex items-center justify-center">
                            <RefreshCw className="w-5 h-5 text-success" />
                          </div>
                          <div>
                            <h3 className="text-base font-semibold text-text">Renouveler le consentement</h3>
                            <p className="text-sm text-text-muted">Prolonger de 3 ans</p>
                          </div>
                        </div>
                        <p className="text-sm text-text-muted mb-4">
                          Le consentement de <strong>{contactDisplayName(rgpdAction.contact)}</strong> sera prolongé de 3 ans à partir d'aujourd'hui.
                        </p>
                        <div className="flex gap-2">
                          <Button variant="ghost" className="flex-1" onClick={() => setRgpdAction(null)} disabled={rgpdActionLoading}>
                            Annuler
                          </Button>
                          <Button
                            variant="primary"
                            className="flex-1"
                            onClick={() => handleRGPDRenewConsent(rgpdAction.contact)}
                            disabled={rgpdActionLoading}
                          >
                            {rgpdActionLoading ? (
                              <Spinner />
                            ) : (
                              <>
                                <RefreshCw className="w-4 h-4 mr-2" />
                                Renouveler
                              </>
                            )}
                          </Button>
                        </div>
                      </>
                    )}
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>

            {/* Footer - Add button (mode tiroir uniquement : en vue, les
                actions sont dans l'entête) */}
            {!standalone && (
              <div className="p-3 border-t border-border/50 space-y-2">
                <Button
                  variant="primary"
                  className="w-full"
                  onClick={onNewContact}
                  data-testid="memory-add-contact-btn-drawer"
                >
                  <Plus className="w-4 h-4 mr-2" />
                  Nouveau contact
                </Button>
                <div className="flex gap-2">
                  <Button
                    variant="ghost"
                    className="flex-1"
                    onClick={() => vcfInputRef.current?.click()}
                    title="Importer des contacts (.vcf)"
                  >
                    <Upload className="w-4 h-4 mr-2" />
                    Importer VCF
                  </Button>
                  <Button
                    variant="ghost"
                    className="flex-1"
                    onClick={() => setImportTableurOuvert(true)}
                    title="Importer des contacts depuis un tableur (CSV, Excel ou JSON)"
                  >
                    <Upload className="w-4 h-4 mr-2" />
                    Importer un tableur
                  </Button>
                  <Button
                    variant="ghost"
                    className="flex-1"
                    onClick={handleExportVCF}
                    title="Exporter les contacts (.vcf)"
                  >
                    <Download className="w-4 h-4 mr-2" />
                    Exporter VCF
                  </Button>
                  <Button
                    variant="ghost"
                    className="flex-1"
                    onClick={() => void handleExportTableur()}
                    title="Exporter les contacts en tableur, avec leurs étapes"
                  >
                    <Download className="w-4 h-4 mr-2" />
                    Exporter en tableur (.xlsx)
                  </Button>
                </div>
              </div>
            )}
      {importTableurOuvert && (
        <ImportTableurModal
          onFermer={() => setImportTableurOuvert(false)}
          onImporte={() => { void useContactsStore.getState().fetchContacts(); }}
        />
      )}
    </>
  );

  // Mode vue plein écran (L6) : pas de backdrop, pas de tiroir fixe.
  // `relative` pour que les modaux internes (suppression, RGPD) en `absolute inset-0`
  // restent cadrés sur la vue.
  if (standalone) {
    // flex-1 min-h-0, pas h-full : la back-bar « Chat » du conteneur de vue
    // ferait déborder le panneau de sa hauteur (cf. bug EmailPanel 11/06).
    return (
      <div className="relative flex-1 min-h-0 flex flex-col bg-bg [@media(max-height:700px)]:overflow-y-auto" data-testid="memory-panel">
        {panelBody}
      </div>
    );
  }

  // Mode tiroir (legacy / overlay)
  return (
    <AnimatePresence>
      {effectiveOpen && (
        <>
          {/* Backdrop */}
          <motion.div
            variants={overlayVariants}
            initial="initial"
            animate="animate"
            exit="exit"
            transition={{ duration: 0.2 }}
            className={`fixed inset-0 bg-text/35 backdrop-blur-sm ${Z_LAYER.BACKDROP}`}
            onClick={onClose}
          />

          {/* Panel */}
          <motion.div
            variants={sidebarVariants}
            initial="initial"
            animate="animate"
            exit="exit"
            data-testid="memory-panel"
            className={`fixed right-0 top-0 bottom-0 w-[420px] max-w-full bg-surface border-l border-border ${Z_LAYER.MODAL} flex flex-col`}
          >
            {panelBody}
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}

// Contacts list component
function ContactsList({
  contacts,
  etatVide,
  onLeverLesFiltres,
  onNouveauContact,
  onSelect,
  onDelete,
  onRGPDAction,
  rgpdButtons,
}: {
  contacts: api.Contact[];
  etatVide: EtatVideContacts;
  onLeverLesFiltres: () => void;
  onNouveauContact?: () => void;
  onSelect: (contact: api.Contact) => void;
  onDelete: (contact: api.Contact) => void;
  onRGPDAction: (type: 'export' | 'anonymize' | 'renew', contact: api.Contact) => void;
  rgpdButtons: RefObject<Map<string, HTMLButtonElement>>;
}) {
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);

  function ouvrirActionRGPD(type: 'export' | 'anonymize' | 'renew', contact: api.Contact) {
    // Le menu se démonte à l'ouverture : offrir au piège de focus un point
    // de retour durable, propre au contact concerné.
    rgpdButtons.current.get(contact.id)?.focus();
    onRGPDAction(type, contact);
    setOpenMenuId(null);
  }

  if (contacts.length === 0) {
    return (
      <EtatVide
        data-testid="contacts-etat-vide"
        titre={etatVide.message}
        action={
          etatVide.actionKind === 'nouveau-contact' ? (
            onNouveauContact ? (
              <Button type="button" variant="primary" size="md" onClick={onNouveauContact}>
                {etatVide.actionLabel}
              </Button>
            ) : undefined
          ) : etatVide.actionLabel ? (
            <Button variant="ghost" size="md" onClick={onLeverLesFiltres}>
              {etatVide.actionLabel}
            </Button>
          ) : undefined
        }
      >
        {etatVide.explication}
      </EtatVide>
    );
  }

  return (
    <div>
      {contacts.map((contact) => {
        // B-1443 : le nom retombe sur l'entreprise puis l'e-mail.
        const titre = contactDisplayName(contact);
        const detail = [contact.company, contact.email].filter(Boolean).join(' · ') || undefined;
        return (
          <Ligne
            key={contact.id}
            puce={contactInitials(contact)}
            titre={titre}
            detail={detail}
            onClick={() => onSelect(contact)}
            className={openMenuId === contact.id ? Z_LAYER.DROPDOWN : undefined}
            droite={
              <>
                {(contact.scope === 'project' || contact.scope === 'conversation') && (
                  <Etiquette ton="info">{LIBELLES_PERIMETRE[contact.scope]}</Etiquette>
                )}
                <RGPDBadge contact={contact} />
                <div className="relative">
                  <Button
                    ref={(button) => {
                      if (button) rgpdButtons.current.set(contact.id, button);
                      else rgpdButtons.current.delete(contact.id);
                    }}
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={(e) => { e.stopPropagation(); setOpenMenuId(openMenuId === contact.id ? null : contact.id); }}
                    className="text-text-muted"
                    aria-label="Actions RGPD"
                    title="Actions RGPD"
                  >
                    <Shield className="w-4 h-4" />
                  </Button>
                  <AnimatePresence>
                    {openMenuId === contact.id && (
                      <motion.div
                        initial={{ opacity: 0, y: -5 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -5 }}
                        className={`absolute right-0 top-full mt-1 w-56 bg-surface border border-border rounded-md ${Z_LAYER.DROPDOWN} py-1 pointer-events-auto`}
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Button
                          type="button"
                          variant="ghost"
                          size="md"
                          onClick={() => ouvrirActionRGPD('export', contact)}
                          className="w-full justify-start text-text"
                        >
                          <Download className="w-4 h-4 text-accent" />
                          Exporter (Art. 20)
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="md"
                          onClick={() => ouvrirActionRGPD('renew', contact)}
                          className="w-full justify-start text-text"
                        >
                          <RefreshCw className="w-4 h-4 text-success" />
                          Renouveler consentement
                        </Button>
                        <div className="border-t border-border/50 my-1" />
                        <Button
                          type="button"
                          variant="ghost"
                          size="md"
                          onClick={() => ouvrirActionRGPD('anonymize', contact)}
                          className="w-full justify-start text-error"
                        >
                          <UserX className="w-4 h-4" />
                          Anonymiser (Art. 17)
                        </Button>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={(e) => { e.stopPropagation(); onDelete(contact); }}
                  className="text-text-muted hover:text-error"
                  aria-label={`Supprimer ${titre === 'Contact sans nom' ? 'le contact' : titre}`}
                  title="Supprimer"
                >
                  <Trash2 className="w-4 h-4" />
                </Button>
                <ChevronRight className="w-4 h-4 text-text-muted" />
              </>
            }
          />
        );
      })}
    </div>
  );
}

// RGPD Badge component
function RGPDBadge({ contact }: { contact: api.Contact }) {
  const baseLegale = contact.rgpd_base_legale;
  const dateExpiration = contact.rgpd_date_expiration;

  if (!baseLegale) {
    return (
      <span title="Base légale RGPD non définie pour ce contact">
        <Etiquette ton="attention">RGPD ?</Etiquette>
      </span>
    );
  }

  const isExpiringSoon = dateExpiration && new Date(dateExpiration) <= new Date(Date.now() + 30 * 24 * 60 * 60 * 1000);
  const isExpired = dateExpiration && new Date(dateExpiration) < new Date();

  const fullLabels: Record<string, string> = {
    consentement: 'Consentement',
    contrat: 'Contrat',
    interet_legitime: 'Intérêt légitime',
    obligation_legale: 'Obligation légale',
  };

  const tonsBase: Record<string, 'succes' | 'info' | 'neutre'> = {
    consentement: 'succes',
    contrat: 'info',
    interet_legitime: 'neutre',
    obligation_legale: 'neutre',
  };

  const ton = isExpired ? 'erreur' : isExpiringSoon ? 'attention' : (tonsBase[baseLegale] ?? 'neutre');
  const title = `${fullLabels[baseLegale] || baseLegale}${dateExpiration ? ` - Expire le ${new Date(dateExpiration).toLocaleDateString('fr-FR')}` : ''}`;

  return (
    <span title={title}>
      <Etiquette ton={ton}>
        {fullLabels[baseLegale] || baseLegale}
        {isExpired && '!'}
        {isExpiringSoon && !isExpired && <AlertTriangle className="ml-0.5 inline h-3 w-3" aria-hidden="true" />}
      </Etiquette>
    </span>
  );
}

