/* eslint-disable react-refresh/only-export-components -- prototype catalogue and its visual browser intentionally share one module */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { motion, useIsPresent } from 'framer-motion';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { handleRovingFocus } from '../../lib/rovingFocus';
import {
  Bell,
  Bot,
  Brain,
  Briefcase,
  Calculator,
  Calendar,
  CalendarCheck,
  CheckCircle2,
  Database,
  FileText,
  Gauge,
  Gavel,
  Presentation,
  Globe,
  HardDrive,
  Image,
  Key,
  ListTodo,
  Mail,
  Mic,
  Plug,
  Receipt,
  Scale,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  UserCheck,
  Users,
  Variable,
  Workflow,
  X,
  type LucideIcon,
} from '../../lib/icones';
import type { AppView } from '../../stores/navigationStore';
import * as api from '../../services/api';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { estModeleOllamaCloud } from '../../lib/ollamaCloud';
import type { DeepLinkAction, SettingsTab } from '../../lib/deepLinks';
import { Button } from '../ui/Button';
import { EtatVide } from '../ui/EtatVide';
import { Input } from '../ui/Input';
import { cn } from '../../lib/utils';
import { CLASSES_GROUPE_CAPACITE, EXPLICATION_DU_TYPE, classesTypeCapacite, typeCapacite } from './typeCapacite';
import { replierPourRecherche } from '../../lib/replierPourRecherche';
import { capaciteVisible } from '../../lib/modulesInterface';
import { usePersonalisationStore } from '../../stores/personalisationStore';

export type CapabilityGroupId = 'organize' | 'business' | 'create' | 'decide' | 'automate' | 'control';
export type PrototypeScenario = 'today' | 'memory' | 'email' | 'meeting' | 'invoice' | 'board' | 'atelier';
export type CapabilityDestination =
  | { kind: 'view'; view: AppView }
  | { kind: 'connexion'; service: 'microsoft' | 'gmail' | 'agenda' | 'odoo' | 'odoo-complet' }
  | { kind: 'action'; action: DeepLinkAction; settingsTab?: SettingsTab }
  | { kind: 'prompt' }
  | { kind: 'calculator' }
  | { kind: 'deliverables' }
  | { kind: 'competences' }
  | { kind: 'images' }
  | { kind: 'follow-ups' }
  | { kind: 'voice' }
  | { kind: 'pending'; reason: string };

export interface CapabilityItem {
  id: string;
  group: CapabilityGroupId;
  title: string;
  titrePalette?: string;
  description: string;
  features: string[];
  keywords: string[];
  prompt: string;
  icon: LucideIcon;
  scenario?: PrototypeScenario;
  destination?: CapabilityDestination;
}

interface CapabilityGroup {
  id: CapabilityGroupId;
  title: string;
  description: string;
  icon: LucideIcon;
}

export const capabilityGroups: CapabilityGroup[] = [
  {
    id: 'organize',
    title: 'Organiser mon quotidien',
    description: 'Voir l’essentiel et transformer les informations entrantes en actions.',
    icon: Calendar,
  },
  {
    id: 'business',
    title: 'Développer mon activité',
    description: 'Suivre les personnes, les projets et le cycle commercial de bout en bout.',
    icon: Briefcase,
  },
  {
    id: 'create',
    title: 'Créer et produire',
    description: 'Passer d’une idée à un livrable utilisable, dans le bon format.',
    icon: FileText,
  },
  {
    id: 'decide',
    title: 'Comprendre et décider',
    description: 'Chercher, vérifier, comparer et éclairer une décision importante.',
    icon: Scale,
  },
  {
    id: 'automate',
    title: 'Automatiser et déléguer',
    description: 'Faire exécuter des tâches répétitives par des actions, outils et agents.',
    icon: Workflow,
  },
  {
    id: 'control',
    title: 'Maîtriser Thérèse',
    description: 'Garder la main sur les données, les modèles, les coûts et le comportement.',
    icon: ShieldCheck,
  },
];

export const capabilities: CapabilityItem[] = [
  { id: 'agent-memory', group: 'organize', title: 'Mémoire',
    description: 'Les préférences, faits, décisions et corrections que Thérèse retient pour toi.',
    features: ['Relire les fiches', 'Corriger ou effacer', 'Voir la source et la portée'],
    keywords: ['mémoire', 'fiches', 'préférences', 'corrections'], prompt: '', icon: Brain,
    destination: { kind: 'view', view: 'agent_memory' } },
  {
    id: 'daily-brief', group: 'organize', title: 'Brief du jour', icon: CalendarCheck, scenario: 'today',
    description: 'Regrouper rendez-vous, urgences, relances et notifications dans une seule vue, ou recevoir ce point à l’heure choisie.',
    features: ['Dashboard', 'Notifications', 'Relances'],
    keywords: ['aujourd’hui', 'priorités', 'alertes', 'point du matin', 'briefing', 'rappel', 'programmer', 'quotidien'],
    prompt: "Qu’est-ce qui demande mon attention aujourd’hui ?",
  },
  {
    // P-128 : la carte porte le nom de l'écran qu'elle ouvre (le mode « Écrire »).
    id: 'email', group: 'organize', title: 'Écrire un e-mail', icon: Mail, scenario: 'email',
    description: 'Lire les messages et préparer des réponses avec le contexte de la relation.',
    features: ['IMAP/Gmail', 'Brouillons', 'Signatures'], keywords: ['email', 'e-mail', 'mail', 'message', 'réponse'],
    prompt: 'Résume mes messages prioritaires et prépare les réponses nécessaires.',
  },
  {
    // P-128 : ouvrait « Préparer un rendez-vous » sous le nom « Agenda ».
    id: 'calendar', group: 'organize', title: 'Préparer un rendez-vous', icon: Calendar, scenario: 'meeting',
    description: 'Préparer les rendez-vous et créer des événements sans changer d’écran.',
    features: ['CalDAV/Google', 'Ajout rapide', 'Import/Export ICS'], keywords: ['agenda', 'calendrier', 'rendez-vous', 'événement', 'séance'],
    prompt: 'Prépare mon prochain rendez-vous et rassemble le contexte utile.',
  },
  {
    id: 'connecter-agenda', group: 'organize', title: 'Brancher un agenda', icon: Calendar,
    description: 'Choisis le service qui héberge ton calendrier en ligne.',
    features: ['Google Agenda', 'CalDAV'], keywords: ['agenda', 'calendrier', 'google calendar', 'icloud', 'nextcloud'],
    prompt: '', destination: { kind: 'connexion', service: 'agenda' },
  },
  {
    id: 'connecter-outlook', group: 'organize', title: 'Connecter Outlook', icon: Mail,
    description: 'Branche le courrier et le calendrier de ton compte Microsoft professionnel ou personnel.',
    features: ['Microsoft 365', 'Outlook.com'], keywords: ['outlook', 'microsoft 365', 'outlook.com', 'office 365', 'hotmail'],
    prompt: '', destination: { kind: 'connexion', service: 'microsoft' },
  },
  {
    id: 'connecter-gmail', group: 'organize', title: 'Connecter Gmail', icon: Mail,
    description: 'Ouvre la configuration OAuth de ton compte Google.',
    features: ['Gmail OAuth'], keywords: ['gmail', 'google workspace'],
    prompt: '', destination: { kind: 'connexion', service: 'gmail' },
  },
  {
    id: 'tasks', group: 'organize', title: 'Tâches', icon: ListTodo,
    description: 'Créer, prioriser et terminer les actions issues des conversations.',
    features: ['Création', 'Priorités', 'Complétion'], keywords: ['todo', 'action', 'liste'],
    prompt: 'Transforme cette conversation en liste de tâches priorisée.', destination: { kind: 'view', view: 'tasks' },
  },
  {
    id: 'attention', group: 'organize', title: 'Relances et alertes', icon: Bell,
    description: 'Faire remonter ce qui risque d’être oublié avant que cela devienne urgent.',
    features: ['Création depuis un email', 'Échéances', 'Suivi et complétion'], keywords: ['relance', 'retard', 'échéance', 'sans réponse'],
    prompt: 'Montre-moi les relances et échéances à traiter cette semaine.', destination: { kind: 'follow-ups' },
  },

  {
    id: 'contacts-memory', group: 'business', title: 'Contacts', icon: Users, scenario: 'memory',
    description: 'Retrouver les personnes, notes et éléments de contexte sans chercher dans plusieurs modules.',
    features: ['Recherche hybride', 'Scopes', 'Extraction d’entités'], keywords: ['contact', 'mémoire', 'notes', 'client', 'clients', 'clientes', 'carnet', 'fiche', 'fiches', 'importer', 'import', 'vcf', 'csv', 'excel', 'exporter'],
    prompt: 'Retrouve tout ce que je sais sur cette personne et résume la relation.',
  },
  {
    id: 'crm', group: 'business', title: 'Pipeline', icon: UserCheck,
    titrePalette: 'Prospects et opportunités',
    description: 'Suivre prospects, activités et étapes commerciales depuis la conversation.',
    features: ['Scoring', 'Pipeline', 'Activités'], keywords: ['crm', 'prospect', 'opportunité', 'importer', 'import', 'vcf', 'csv', 'excel'],
    prompt: 'Analyse mon pipeline et indique les opportunités à faire avancer.', destination: { kind: 'view', view: 'crm' },
  },
  {
    id: 'connecter-odoo', group: 'business', title: 'Connecter Odoo', icon: Plug,
    titrePalette: 'Connecter Odoo 19 par le Pont',
    description: 'Ouvre le Pont Odoo, pour Odoo 19 seulement : la fiche d’un client à la fois.',
    features: ['Fiche client Odoo'], keywords: ['odoo', 'pont odoo', 'erp'],
    prompt: '', destination: { kind: 'connexion', service: 'odoo' },
  },
  {
    // 0.91 (Ludo, carte val-2026-12-07-14, q2) : le Pont ne vaut que pour
    // Odoo 19 ; « Odoo » dans Rechercher propose aussi le préréglage du
    // catalogue (`uvx mcp-server-odoo`).
    id: 'connecter-odoo-complet', group: 'business', title: 'Odoo, connecteur complet', icon: Plug,
    description: 'Ouvre le catalogue des connecteurs sur Odoo, pour une autre version qu’Odoo 19, avec les droits de ta clé API.',
    features: ['Connecteur Odoo du catalogue'], keywords: ['odoo', 'erp', 'connecteur odoo', 'odoo 18'],
    prompt: '', destination: { kind: 'connexion', service: 'odoo-complet' },
  },
  {
    id: 'projects', group: 'business', title: 'Projets', icon: Briefcase,
    description: 'Relier objectifs, contacts, budget, documents et tâches dans un même contexte.',
    features: ['Kanban', 'Budgets', 'Contacts liés'], keywords: ['projet', 'kanban', 'avancement'],
    prompt: 'Fais le point sur mes projets et signale les prochains blocages.', destination: { kind: 'view', view: 'projects' },
  },
  {
    // B-567 : la palette portait « Devis et factures » deux fois (canevas et
    // liste). Le canevas se nomme par son travail, comme TITRES_ETABLI.
    id: 'billing', group: 'business', title: 'Facturer un client', icon: Receipt, scenario: 'invoice',
    description: 'Créer, vérifier et suivre les documents commerciaux avec validation avant envoi.',
    features: ['Devis/Factures/Avoirs', 'PDF conforme', 'Multi-devises'], keywords: ['devis', 'facture', 'paiement'],
    prompt: 'Crée un devis à partir de cette relation et montre-le-moi avant validation.',
  },
  {
    id: 'deliverables', group: 'business', title: 'Livrables et suivi client', icon: CheckCircle2,
    description: 'Relier ce qui a été promis, livré, facturé et reste à faire.',
    features: ['Livrables', 'Tâches restantes', 'Facturation du contact'], keywords: ['livraison', 'client', 'suivi'],
    prompt: 'Résume les livrables, factures et prochaines actions de ce client.', destination: { kind: 'deliverables' },
  },

  {
    id: 'document-workshop', group: 'create', title: 'Rédiger un document', icon: FileText,
    description: 'Construire propositions, dossiers et rapports structurés dans un document éditable.',
    features: ['Trame', 'Sections', 'Réécriture'], keywords: ['document', 'rapport', 'proposition'],
    prompt: 'Aide-moi à construire un document structuré à partir de mes sources.', destination: { kind: 'view', view: 'documents' },
  },
  {
    id: 'office', group: 'create', title: 'Word, PowerPoint et Excel', icon: Presentation,
    description: 'Produire directement un fichier Office exploitable dans le format adapté.',
    features: ['DOCX', 'PPTX', 'XLSX'], keywords: ['word', 'powerpoint', 'excel', 'office'],
    prompt: 'Produis le livrable Office adapté à mon besoin et montre-moi un aperçu.', destination: { kind: 'action', action: 'guided.open' },
  },
  {
    id: 'images', group: 'create', title: 'Images', icon: Image,
    description: 'Générer un visuel, choisir le moteur et retrouver l’historique des créations.',
    features: ['Génération confirmée', 'Choix du moteur', 'Historique réel'], keywords: ['visuel', 'photo', 'illustration'],
    prompt: 'Crée un visuel à partir de cette idée et respecte mon contexte de marque.', destination: { kind: 'images' },
  },
  {
    id: 'voice', group: 'create', title: 'Voix et transcription', icon: Mic,
    description: 'Dicter une demande ou transformer un enregistrement en texte exploitable.',
    features: ['Dictée', 'Import audio', 'Whisper et Piper'], keywords: ['audio', 'micro', 'transcription'],
    prompt: 'Transcris cet enregistrement puis extrais les décisions et actions.', destination: { kind: 'voice' },
  },
  {
    id: 'prompts-variables', group: 'create', title: 'Modèles et variables', icon: Variable,
    description: 'Réutiliser les meilleures formulations sans recopier les informations métier.',
    features: ['Bibliothèque de prompts', 'Variables', 'Commandes personnalisées'], keywords: ['template', 'modèle', 'commande'],
    prompt: 'Aide-moi à créer un modèle réutilisable avec les bonnes variables.', destination: { kind: 'action', action: 'prompt-library.open' },
  },

  {
    id: 'web-research', group: 'decide', title: 'Recherche web', icon: Globe,
    description: 'Chercher l’information actuelle et conserver des sources vérifiables.',
    features: ['Brave/SearXNG/DDG', 'Recherche approfondie', 'Citations'], keywords: ['web', 'internet', 'actualité'],
    prompt: 'Fais une recherche actuelle et cite précisément les sources utilisées.', destination: { kind: 'prompt' },
  },
  {
    id: 'files-rag', group: 'decide', title: 'Fichiers', icon: HardDrive,
    description: 'Indexer et interroger les documents locaux avec recherche sémantique.',
    features: ['Indexation', 'RAG', 'PDF/DOCX/Texte'], keywords: ['fichier', 'pdf', 'indexation'],
    prompt: 'Analyse mes fichiers locaux sur ce sujet et relie les informations utiles.', destination: { kind: 'view', view: 'files' },
  },
  {
    id: 'decision-board', group: 'decide', title: 'Décision', icon: Scale, scenario: 'board',
    description: 'Faire confronter cinq regards avant de prendre une décision importante.',
    features: ['5 conseillers', 'Consensus', 'Divergences'], keywords: ['board', 'décision', 'conseillers'],
    prompt: 'Convoque le Board pour analyser cette décision et expliciter les divergences.',
  },
  {
    id: 'calculators', group: 'decide', title: 'Calculateurs', icon: Calculator,
    description: 'Tester rapidement la viabilité ou la priorité d’une option.',
    features: ['ROI', 'ICE/RICE', 'VAN/Seuil de rentabilité'], keywords: ['calcul', 'rentabilité', 'priorité'],
    prompt: 'Calcule la rentabilité de cette option et explique les hypothèses.', destination: { kind: 'calculator' },
  },
  {
    id: 'legal', group: 'decide', title: 'Références juridiques', icon: Gavel,
    description: 'Mobiliser le corpus vérifié et signaler clairement les points à confirmer.',
    features: ['Corpus juridique', 'Références vérifiées', 'Relecture humaine'], keywords: ['juridique', 'loi', 'clause'],
    prompt: 'Analyse ce point juridique avec des références vérifiables et signale les incertitudes.', destination: { kind: 'prompt' },
  },

  {
    id: 'actions', group: 'automate', title: 'Actions et relances', icon: Workflow,
    description: 'Lancer un rapport, une relance ou un audit et suivre son exécution.',
    features: ['Actions guidées', 'Suivi d’exécution', 'Résultat vérifiable'], keywords: ['action', 'rapport', 'audit'],
    prompt: 'Prépare une action automatisée pour ce besoin et demande ma validation avant exécution.', destination: { kind: 'action', action: 'actions.open' },
  },
  {
    id: 'agents', group: 'automate', title: 'Améliorer THÉRÈSE', icon: Bot, scenario: 'atelier',
    description: 'Confier une mission à l’Atelier et vérifier le résultat avant de l’appliquer.',
    features: ['Missions', 'Plan', 'Revue de code'], keywords: ['katia', 'zézette', 'agent'],
    prompt: 'Transforme ce besoin en mission cadrée pour l’Atelier et montre-moi le plan.',
  },
  {
    id: 'mcp', group: 'automate', title: 'Connecteurs', icon: Plug,
    description: 'Retrouver les outils reliés à Thérèse et vérifier leurs accès.',
    features: ['Fichiers', 'Outlook', 'Agenda', 'Odoo'], keywords: ['mcp', 'connecteur', 'notion', 'slack'],
    prompt: 'Trouve le connecteur adapté à ce besoin et explique les permissions nécessaires.', destination: { kind: 'action', action: 'settings.open', settingsTab: 'tools' },
  },
  {
    id: 'skills-commands', group: 'automate', title: 'Compétences', icon: Sparkles,
    description: 'Découvrir les compétences de Thérèse et les essayer sur des exemples.',
    features: ['Préparer une relance', 'Mes commandes'], keywords: ['skill', 'slash', 'workflow'],
    prompt: '', destination: { kind: 'competences' },
  },

  {
    id: 'providers', group: 'control', title: 'Services d’IA', icon: SlidersHorizontal,
    description: 'Laisser Thérèse choisir le bon modèle ou imposer un service d’IA pour un usage.',
    features: ['Plusieurs services d’IA', 'Ollama local', 'Fallback'], keywords: ['claude', 'gpt', 'gemini', 'mistral'],
    prompt: 'Montre-moi quel modèle est utilisé pour chaque usage et pourquoi.', destination: { kind: 'action', action: 'settings.open', settingsTab: 'ai' },
  },
  {
    id: 'privacy', group: 'control', title: 'Données et RGPD', icon: ShieldCheck,
    description: 'Exporter, anonymiser et maîtriser ce qui est conservé ou transmis.',
    features: ['Export Art. 20', 'Anonymisation Art. 17', 'Consentement'], keywords: ['rgpd', 'export', 'anonymiser'],
    prompt: 'Montre-moi les données concernées et les options RGPD disponibles.', destination: { kind: 'action', action: 'settings.open', settingsTab: 'privacy' },
  },
  {
    id: 'security', group: 'control', title: 'Sécurité locale', icon: Key,
    description: 'Voir où résident les données, les clés et ce qui quitte la machine.',
    features: ['Secrets chiffrés', 'Trousseau système', 'Local/Cloud visible'], keywords: ['chiffrement', 'clé', 'local'],
    prompt: 'Explique précisément où sont stockées mes données et ce qui est transmis.', destination: { kind: 'action', action: 'settings.open', settingsTab: 'privacy' },
  },
  {
    id: 'usage', group: 'control', title: 'Coûts, limites et performance', icon: Gauge,
    description: 'Estimer le coût, contrôler les limites et suivre la consommation.',
    features: ['Estimation', 'Limites', 'Statistiques'], keywords: ['coût', 'token', 'usage', 'performance'],
    prompt: 'Résume ma consommation, mes limites et les optimisations possibles.', destination: { kind: 'action', action: 'settings.open', settingsTab: 'advanced' },
  },
  {
    id: 'profile', group: 'control', title: 'Profil et espace de travail', icon: Settings,
    description: 'Centraliser les infos de ta société, le dossier local et le contexte personnel.',
    features: ['Profil/SIRET/NDA', 'Dossier de travail', 'Consignes de Thérèse'], keywords: ['profil', 'siret', 'contexte'],
    prompt: 'Vérifie que mon profil et mon espace de travail sont correctement configurés.', destination: { kind: 'action', action: 'settings.open', settingsTab: 'profile' },
  },
  {
    id: 'personalization', group: 'control', title: 'Personnalisation', icon: UserCheck,
    description: 'Adapter l’interface, son démarrage et le niveau de fonctions visibles.',
    features: ['Mode standard/contributeur', 'Accessibilité', 'Démarrage'], keywords: ['personnaliser', 'préférences', 'mode'],
    prompt: 'Aide-moi à ajuster l’interface de Thérèse à ma façon de travailler.',
    destination: { kind: 'action', action: 'settings.open', settingsTab: 'advanced' },
  },
];

export const featuredCapabilities = ['daily-brief', 'email', 'contacts-memory', 'billing', 'decision-board', 'agents', 'document-workshop', 'web-research'];

export function CapabilityCenter({
  onClose,
  onChoose,
}: {
  onClose: () => void;
  onChoose: (capability: CapabilityItem) => void;
}) {
  const [selectedGroup, setSelectedGroup] = useState<CapabilityGroupId>('organize');
  const [query, setQuery] = useState('');
  const [afficherLesModulesMasques, setAfficherLesModulesMasques] = useState(false);
  const modulesMasques = usePersonalisationStore((etat) => etat.modulesMasques);
  const catalogue = useMemo(() => afficherLesModulesMasques
    ? capabilities
    : capabilities.filter((item) => capaciteVisible(item.id, modulesMasques)),
  [afficherLesModulesMasques, modulesMasques]);
  const dialogRef = useRef<HTMLElement>(null);
  const isPresent = useIsPresent();
  useDialogFocusTrap(dialogRef, { active: isPresent, onEscape: onClose, isolateBackground: true });

  const rechercheActive = query.trim().length > 0;
  const visibleCapabilities = useMemo(() => {
    // P-114 / P-129 : accents et casse repliés des deux côtés (« echeance »
    // trouve « échéance »), et des mots-clés qui disent les mots des gens.
    const normalized = replierPourRecherche(query.trim());
    if (!normalized) return catalogue.filter((item) => item.group === selectedGroup);
    return catalogue.filter((item) =>
      replierPourRecherche([item.title, item.description, ...item.features, ...item.keywords].join(' ')).includes(normalized),
    );
  }, [query, selectedGroup, catalogue]);

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-[70] flex items-center justify-center bg-text/35 p-2 backdrop-blur-[4px] sm:p-5"
      onClick={onClose}
    >
      <motion.section
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="capability-center-title"
        tabIndex={-1}
        initial={{ y: 18, scale: 0.985 }}
        animate={{ y: 0, scale: 1 }}
        exit={{ y: 18, scale: 0.985 }}
        transition={{ duration: 0.2 }}
        onClick={(event) => event.stopPropagation()}
        className="flex h-[calc(100vh-1rem)] w-full max-w-[1120px] flex-col overflow-hidden rounded-md border border-border bg-surface shadow-lg sm:h-[min(760px,88vh)] sm:rounded-md"
      >
        <header className="flex items-start gap-3 border-b border-border px-4 py-4 sm:gap-5 sm:px-6 sm:py-5">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 id="capability-center-title" tabIndex={-1} className="outline-none">Capacités</h2>
              <span className="text-sm font-semibold text-text-muted">{catalogue.length} capacité{catalogue.length > 1 ? 's' : ''}</span>
            </div>
          </div>
          <Button variant="ghost" size="icon" type="button" onClick={onClose} aria-label="Fermer les capacités">
            <X className="h-[18px] w-[18px]" />
          </Button>
        </header>

        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
          <nav role="tablist" className="flex w-full shrink-0 gap-1 overflow-x-auto border-b border-border bg-surface-2 p-2 md:block md:w-[250px] md:overflow-y-auto md:border-b-0 md:border-r md:p-3" aria-label="Intentions">
            {capabilityGroups.map((group, index) => {
              const Icon = group.icon;
              const selected = selectedGroup === group.id && !query;
              const n = catalogue.filter((item) => item.group === group.id).length;
              return (
                <button
                  key={group.id}
                  id={`capability-group-${group.id}`}
                  type="button"
                  role="tab"
                  // B-857 : pendant une recherche l'onglet ne filtre plus rien ;
                  // l'attribut suit la même règle que la mise en avant visuelle.
                  aria-selected={selected}
                  aria-controls="capability-results-panel"
                  // B-2064 : sans sélection pendant la recherche, le premier
                  // onglet reste un point d’entrée clavier dans la liste.
                  tabIndex={selected || (Boolean(query) && index === 0) ? 0 : -1}
                  onKeyDown={(event) => handleRovingFocus(
                    event,
                    '[role="tab"]',
                    event.key === 'ArrowUp' || event.key === 'ArrowDown' ? 'vertical' : 'horizontal',
                  )}
                  onClick={() => {
                    setSelectedGroup(group.id);
                    setQuery('');
                  }}
                  className={`flex min-h-11 shrink-0 items-center gap-2 rounded-md px-3 py-2 text-left md:mb-1 md:w-full md:gap-3 md:py-3 ${selected ? 'bg-surface shadow-sm ring-1 ring-border' : 'hover:bg-surface/75'}`}
                >
                  <span className={cn('grid h-8 w-8 place-items-center rounded-full', CLASSES_GROUPE_CAPACITE[group.id])}>
                    <Icon className="h-[18px] w-[18px]" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold text-text">{group.title}</span>
                    <span className="mt-0.5 hidden text-sm text-text-muted md:block">{n} capacité{n > 1 ? 's' : ''}</span>
                  </span>
                </button>
              );
            })}
          </nav>

          <div id="capability-results-panel" role="tabpanel" aria-labelledby={rechercheActive ? undefined : `capability-group-${selectedGroup}`} aria-label={rechercheActive ? 'Résultats de la recherche' : undefined} className="flex min-w-0 flex-1 flex-col">
            <div className="border-b border-border px-4 py-3 sm:px-5 sm:py-4">
              <Input
                data-dialog-autofocus
                type="search"
                icon={<Search className="h-[18px] w-[18px]" />}
                aria-label="Rechercher une capacité"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Chercher une capacité, un résultat ou un outil…"
                className="bg-surface-2"
              />
              {modulesMasques.length > 0 && (
                <label className="mt-2 flex min-h-8 cursor-pointer items-center gap-2 text-sm text-text">
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0 accent-accent"
                    checked={afficherLesModulesMasques}
                    onChange={(event) => setAfficherLesModulesMasques(event.target.checked)}
                  />
                  Afficher les modules masqués
                </label>
              )}
            </div>

            <div className="flex-1 overflow-y-auto bg-bg p-3 sm:p-5">
              <div className="sr-only" role="status" aria-live="polite">{visibleCapabilities.length} capacité{visibleCapabilities.length > 1 ? 's' : ''} affichée{visibleCapabilities.length > 1 ? 's' : ''}</div>
              {visibleCapabilities.length === 0 ? (
                <EtatVide titre="Aucune capacité trouvée">
                  {modulesMasques.length > 0 && !afficherLesModulesMasques
                    ? 'Tu peux inclure les modules masqués dans ce catalogue.'
                    : 'Essaie avec le résultat souhaité, par exemple « devis » ou « analyser ».'}
                </EtatVide>
              ) : (
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  {visibleCapabilities.map((capability) => {
                    const Icon = capability.icon;
                    const type = typeCapacite(capability);
                    return (
                      <button
                        key={capability.id}
                        type="button"
                        onClick={() => onChoose(capability)}
                        className="grid w-full grid-cols-[1fr_auto] gap-x-2 gap-y-0.5 rounded-sm border border-border bg-surface px-3 py-2.5 text-left hover:bg-surface-2"
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <span className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-full', CLASSES_GROUPE_CAPACITE[capability.group])}>
                            <Icon className="h-[18px] w-[18px]" />
                          </span>
                          <b className="truncate text-sm font-semibold">{capability.title}</b>
                        </span>
                        <span className={classesTypeCapacite(type)} title={EXPLICATION_DU_TYPE[type]}>{type}</span>
                        <span className="col-span-2 text-sm text-text-muted">{capability.description}</span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <footer className="border-t border-border px-4 py-3 text-sm text-text-muted">
              {/* P-128 : ce que chaque type ouvre, pas seulement comment il s'ouvre. */}
              {EXPLICATION_DU_TYPE.Vue} {EXPLICATION_DU_TYPE.Parcours} {EXPLICATION_DU_TYPE['Demande relue']}
            </footer>
          </div>
        </div>
      </motion.section>
    </motion.div>
  );
}

function TrustRow({ icon, title, value }: { icon: ReactNode; title: string; value: string }) {
  return (
    <div className="flex items-start gap-3 rounded-md px-2 py-2.5 hover:bg-surface-2">
      <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-sm bg-accent-tint text-accent">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-text">{title}</span>
        <span className="mt-0.5 block text-sm leading-5 text-text-muted">{value}</span>
      </span>
    </div>
  );
}

type EtatDeConfiance =
  | { statut: 'lecture' }
  | { statut: 'illisible' }
  | { statut: 'lu'; llm: api.LLMConfig; rechercheWeb: boolean | null };

/**
 * P-118 : « mes notes partent-elles ? » La réponse dépend du service actif et
 * de la recherche web, lus au moment d'ouvrir le panneau, jamais supposés.
 */
function phrasesDeLEtat(etat: EtatDeConfiance): string[] {
  if (etat.statut === 'lecture') return ['Vérification du service d’IA actif…'];
  if (etat.statut === 'illisible') return ['Impossible de lire le service d’IA actif. Ouvre Paramètres pour le vérifier.'];
  const { llm, rechercheWeb } = etat;
  const phrases: string[] = [];
  if (!llm.available) {
    phrases.push('Aucun service d’IA n’est prêt : THÉRÈSE ne peut pas encore répondre.');
  } else if (llm.provider === 'ollama' && !estModeleOllamaCloud(llm.model)) {
    phrases.push(`Ton assistante répond en local avec ${llm.model}. Tes messages ne quittent pas ta machine.`);
  } else {
    const service = llm.provider === 'ollama' ? 'Ollama Cloud' : libelleDuFournisseur(llm.provider);
    phrases.push(`Ton assistante répond avec ${service} (${llm.model}), un service en ligne : tes messages lui sont envoyés.`);
    phrases.push('Le contexte utile à la réponse peut aussi lui être envoyé, par exemple des éléments de ta mémoire, de tes mails, de ton agenda ou de tes documents, selon tes réglages et tes accords.');
  }
  if (rechercheWeb === true) phrases.push('La recherche web est active : tes recherches partent vers le moteur de recherche.');
  if (rechercheWeb === false) phrases.push('La recherche web est coupée.');
  return phrases;
}

export function TrustCenter({
  onClose,
  onOpenPrivacy,
  onOpenAdvanced,
  ancrage = 'haut-droite',
}: {
  onClose: () => void;
  onOpenPrivacy: () => void;
  onOpenAdvanced: () => void;
  /** 0.90 : ouvert depuis le bas de la barre de gauche (q6), il s'y ancre. */
  ancrage?: 'haut-droite' | 'bas-gauche';
}) {
  const dialogRef = useRef<HTMLElement>(null);
  const isPresent = useIsPresent();
  useDialogFocusTrap(dialogRef, { active: isPresent, onEscape: onClose, isolateBackground: true });
  const [etat, setEtat] = useState<EtatDeConfiance>({ statut: 'lecture' });
  useEffect(() => {
    let vivant = true;
    void Promise.allSettled([api.getLLMConfig(), api.getWebSearchStatus()]).then(([llm, web]) => {
      if (!vivant) return;
      if (llm.status === 'rejected') {
        setEtat({ statut: 'illisible' });
        return;
      }
      setEtat({ statut: 'lu', llm: llm.value, rechercheWeb: web.status === 'fulfilled' ? web.value.enabled : null });
    });
    return () => { vivant = false; };
  }, []);

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-[65]"
      onClick={onClose}
    >
      <motion.section
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Centre de confiance"
        tabIndex={-1}
        initial={{ y: -8, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        exit={{ y: -8, opacity: 0 }}
        onClick={(event) => event.stopPropagation()}
        // B-1415 : borné à la fenêtre ; seul le corps défile, l'en-tête et les
        // boutons du pied restent visibles.
        className={`absolute left-4 right-4 flex max-h-[calc(100dvh-78px)] flex-col overflow-hidden rounded-md border border-border bg-surface shadow-lg ${
          ancrage === 'bas-gauche'
            ? 'bottom-4 sm:right-auto sm:left-[calc(var(--largeur-barre,3.5rem)+0.5rem)] sm:w-[360px]'
            : 'top-[62px] sm:left-auto sm:w-[360px]'
        }`}
      >
        <div className="flex shrink-0 items-start gap-3 border-b border-border bg-accent-tint px-4 py-4">
          <span className="grid h-9 w-9 place-items-center rounded-full bg-surface text-accent shadow-sm">
            <ShieldCheck className="h-[18px] w-[18px]" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-text">Centre de confiance</div>
            <div className="mt-0.5 text-xs leading-4 text-text-muted">Thérèse explique ce qu’elle utilise avant d’agir.</div>
          </div>
          <Button type="button" variant="ghost" size="icon" data-dialog-autofocus onClick={onClose} aria-label="Fermer le centre de confiance">
            <X className="h-3.5 w-3.5" />
          </Button>
        </div>
        <div data-testid="confiance-corps" className="min-h-0 flex-1 overflow-y-auto">
        <div
          data-testid="confiance-etat-actuel"
          role="status"
          className="border-b border-border px-4 py-3 text-sm leading-5 text-text"
        >
          {phrasesDeLEtat(etat).map((phrase) => <p key={phrase}>{phrase}</p>)}
        </div>
        <div className="p-2">
          <TrustRow icon={<Database className="h-3.5 w-3.5" />} title="Données" value="Tes contacts, projets et conversations sont conservés sur ta machine. Les clés que tu enregistres dans THÉRÈSE sont chiffrées sur cet ordinateur." />
          <TrustRow icon={<SlidersHorizontal className="h-3.5 w-3.5" />} title="Modèles" value="Le service d’IA et le modèle se choisissent dans Paramètres ; un modèle local est possible avec Ollama." />
          <TrustRow icon={<Globe className="h-3.5 w-3.5" />} title="Ce qui sort de ta machine" value="Dans la conversation, THÉRÈSE demande ta confirmation avant d’agir (envoyer un e-mail, poser un rendez-vous, chercher sur le web, créer un contact ou un document, utiliser un connecteur). Décision, la recherche approfondie et Améliorer THÉRÈSE cherchent encore sur le web sans demander ; l’interrupteur de Paramètres > Services les coupe." />
          <TrustRow icon={<Gauge className="h-3.5 w-3.5" />} title="Coûts et limites" value="Seules les consommations réellement mesurées sont présentées comme telles." />
          <TrustRow icon={<ShieldCheck className="h-3.5 w-3.5" />} title="RGPD" value="Export global et droits par contact accessibles depuis Confidentialité et le CRM." />
        </div>
        </div>
        <div className="grid shrink-0 grid-cols-2 gap-2 border-t border-border bg-surface-2 p-3">
          <Button type="button" variant="secondary" onClick={onOpenPrivacy}>Confidentialité</Button>
          <Button type="button" onClick={onOpenAdvanced}>Paramètres</Button>
        </div>
      </motion.section>
    </motion.div>
  );
}
