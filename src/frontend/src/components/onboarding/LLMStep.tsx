import { useRechercheModeles } from '../llm/RechercheModeles';
import { ConnexionChatGPT } from '../llm/ConnexionChatGPT';
import { GuidePremierServiceIA } from '../llm/GuidePremierServiceIA';
/**
 * THERESE v2 - LLM Step
 *
 * Third step of the onboarding wizard - Configure LLM provider and API key.
 */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Cpu, Key, Check, AlertCircle, Eye, EyeOff, AlertTriangle } from '../../lib/icones';
import * as api from '../../services/api';
import { TEXTES_ONBOARDING } from './textes';
import { FOURNISSEURS as PROVIDERS, chargerCatalogue, selectionApresCatalogue, modeleParDefaut, type ModeleDecore } from '../../lib/catalogueModeles';
import { nettoyerCle } from '../../lib/cleApi';
import { ETATS_CLE_BLOQUANTS } from '../../services/api/config';
import { Button } from '../ui/Button';
import { LocalModelFeasibility } from '../llm/LocalModelFeasibility';
import { assessLocalModelFeasibility } from '../llm/modelFeasibility';
import { handleRovingFocus } from '../../lib/rovingFocus';
import { estModeleOllamaCloud } from '../../lib/ollamaCloud';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';

interface LLMStepProps {
  onNext: (provider: api.LLMProvider | null, destination?: string) => void;
  onBack: () => void;
  /** Service retenu à un passage précédent (Continuer, puis Retour) : il reste choisi. */
  choixPrecedent?: api.LLMProvider | null;
}

interface EtatFournisseur {
  saisie: string;
  saving: boolean;
  saved: boolean;
  verification: { etat: string; message: string } | null;
  error: string | null;
  // B-246 : l'erreur de clé appartient au champ ; celle de configuration
  // reste dans le bandeau général, même si le champ n'est plus affiché.
  erreurDuChampCle: boolean;
}

interface DemandeCle {
  numero: number;
  saving: boolean;
}

const ETAT_FOURNISSEUR_INITIAL: EtatFournisseur = {
  saisie: '', saving: false, saved: false, verification: null,
  error: null, erreurDuChampCle: false,
};

// Catalogue centralisé (dette 0.43.4) : l'onboarding déclarait sa PROPRE copie
// des fournisseurs et elle divergeait déjà des Réglages - gpt-5.3-codex y était
// encore proposé, retiré partout ailleurs. Une seule copie statique de repli
// (lib/catalogueModeles), la liste dynamique vient du backend.

const LLM_SETUP_TIMEOUT_MS = 10_000;

function withTimeout<T>(promise: Promise<T>, timeoutMs: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timeoutId = setTimeout(
      () => reject(new Error('La vérification des modèles prend trop de temps.')),
      timeoutMs,
    );
    promise.then(
      (value) => {
        clearTimeout(timeoutId);
        resolve(value);
      },
      (error: unknown) => {
        clearTimeout(timeoutId);
        reject(error);
      },
    );
  });
}

/**
 * Ce que l'écran a le droit d'affirmer sur une clé déjà en place (B-239).
 *
 * « Chiffrée localement » est un FAIT sur un objet stocké : il ne vaut que pour
 * une clé confiée à l'application. Une clé lue dans l'environnement n'a jamais
 * été reçue ni chiffrée, et l'utilisatrice qui lit l'ancienne phrase en déduit
 * qu'elle peut retirer la variable de son shell. Origine inconnue (serveur plus
 * ancien) : on constate la présence, on n'invente pas la provenance.
 */
function mentionOrigineCle(origine: string | undefined): string {
  if (origine === 'coffre') return 'Clé API configurée (chiffrée localement)';
  if (origine === 'environnement') {
    return "Clé API lue dans une variable d'environnement (ni stockée ni chiffrée par Thérèse)";
  }
  return 'Clé API configurée';
}

// 0.91 (plan, point 3 ; Ludo, TG 24490) : Mistral est proposé en premier à la
// mise en route : en tête de liste, présélectionné et recommandé. Ollama
// détecté garde sa place devant lui (P-111) ; les Réglages gardent leur ordre.
const FOURNISSEUR_PROPOSE_D_ABORD: api.LLMProvider = 'mistral';
const FOURNISSEURS_MISE_EN_ROUTE = [
  ...PROVIDERS.filter((p) => p.id === FOURNISSEUR_PROPOSE_D_ABORD),
  ...PROVIDERS.filter((p) => p.id !== FOURNISSEUR_PROPOSE_D_ABORD),
];

/**
 * Ludo, carte val-2026-12-07-14 q5 : « Proposer d'abord le fournisseur dont
 * la clé existe, Mistral sinon ». Plusieurs clés : Mistral s'il en a une,
 * sinon le premier dans l'ordre affiché. Aucune clé : null (Mistral par défaut).
 */
function fournisseurAvecCle(cles: Record<string, boolean>): api.LLMProvider | null {
  const avecCle = FOURNISSEURS_MISE_EN_ROUTE.filter((p) => p.id !== 'ollama' && cles[p.id] === true);
  if (avecCle.some((p) => p.id === FOURNISSEUR_PROPOSE_D_ABORD)) return FOURNISSEUR_PROPOSE_D_ABORD;
  return avecCle[0]?.id ?? null;
}

export function LLMStep({ onNext, onBack, choixPrecedent = null }: LLMStepProps) {
  const [selectedProvider, setSelectedProvider] = useState<api.LLMProvider>(choixPrecedent ?? FOURNISSEUR_PROPOSE_D_ABORD);
  // P-111 : Ollama détecté est proposé d'office, jamais contre un choix déjà fait.
  const fournisseurChoisiParLUtilisateur = useRef(choixPrecedent !== null);
  // Une clé déjà enregistrée désigne le fournisseur proposé ; Ollama détecté
  // ne le remplace pas d'office (il garde sa place en tête de liste).
  const fournisseurDesigneParUneCle = useRef(false);
  // La LISTE des modèles cloud vient du backend ; le repli statique ne sert
  // que si la route échoue. En onboarding rien n'est encore enregistré : si le
  // modèle sélectionné n'existe pas dans la liste fraîche, on prend le premier.
  const [catalogueEnChargement, setCatalogueEnChargement] = useState(choixPrecedent !== 'ollama');
  const [catalogueDynamique, setCatalogueDynamique] = useState<ModeleDecore[] | null>(null);
  // Adresse d'espace de travail Qwen : sans elle, le fournisseur ne peut pas
  // fonctionner - elle fait donc partie du parcours, pas d'un réglage caché.
  const [baseUrlInput, setBaseUrlInput] = useState('');
  // Revue dette : l'arrivée du catalogue dynamique corrigeait la sélection
  // même quand l'utilisateur venait de choisir un modèle à la main - un
  // reclassement silencieux, précisément ce qu'on corrige partout ailleurs.
  const modeleChoisiParLUtilisateur = useRef(false);
  const [selectedModel, setSelectedModel] = useState(() => modeleParDefaut(choixPrecedent ?? FOURNISSEUR_PROPOSE_D_ABORD));
  // B-2058 : saisie, attente et résultats appartiennent au fournisseur qui
  // les a lancés, même quand on en consulte un autre avant leur résolution.
  const [etatsFournisseurs, setEtatsFournisseurs] = useState<Partial<Record<api.LLMProvider, EtatFournisseur>>>({});
  const {
    saisie: apiKeyInput, saving, saved, verification, error, erreurDuChampCle,
  } = etatsFournisseurs[selectedProvider] ?? ETAT_FOURNISSEUR_INITIAL;
  const demandesCleRef = useRef<Partial<Record<api.LLMProvider, DemandeCle>>>({});
  const formulaireCleRef = useRef<HTMLDivElement>(null);
  const cleConfigureeRef = useRef<HTMLDivElement>(null);
  const focusCleApresEnregistrement = useRef<api.LLMProvider | null>(null);
  const [showApiKey, setShowApiKey] = useState(false);
  const [apiKeys, setApiKeys] = useState<Record<string, boolean>>({});
  // B-239 : d'où sort la clé. Le booléen ci-dessus dit qu'elle existe, jamais
  // si elle a été confiée à l'application (coffre, chiffrée) ou simplement lue
  // dans l'environnement - l'écran affirmait le chiffrement dans les deux cas.
  const [origineDesCles, setOrigineDesCles] = useState<Record<string, string>>({});
  const [ollamaStatus, setOllamaStatus] = useState<api.OllamaStatus | null>(null);
  // BUG-169 : on garde la CAPACITÉ du modèle, pas seulement son nom. Un modèle
  // sans appel d'outils ne peut ni créer un contact, ni poser un rendez-vous.
  // Le masquer laisserait une liste vide sans explication ; on le montre
  // désactivé, avec son motif.
  const [ollamaModels, setOllamaModels] = useState<
    { nom: string; gereLesOutils: boolean; motif?: string | null }[]
  >([]);
  const [systemResources, setSystemResources] = useState<api.SystemResources | null>(null);
  const [configuring, setConfiguring] = useState(false);
  const reverificationDesactivee = configuring || Object.values(etatsFournisseurs).some((etat) => etat?.saving);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const loadRequestRef = useRef(0);
  // B-068 : le retour visuel « clé enregistrée » s'efface au bout de 3 s ; le
  // minuteur doit mourir avec l'étape.
  const effacerLeSauveRef = useRef<Partial<Record<api.LLMProvider, ReturnType<typeof setTimeout>>>>({});
  const configuringRef = useRef(false);
  // B-607 : un fournisseur enregistré dans CETTE étape (Continuer, puis Retour)
  // doit être défait si l'on choisit finalement « Configurer plus tard ».

  function modifierEtatFournisseur(fournisseur: api.LLMProvider, changement: Partial<EtatFournisseur>, demande?: DemandeCle) {
    setEtatsFournisseurs((precedents) => {
      // Une nouvelle clé peut avoir été saisie après un rechargement du coffre.
      // Le verdict ou le minuteur de l'ancienne demande ne doit pas la remplacer.
      if (demande && demandesCleRef.current[fournisseur] !== demande) return precedents;
      return {
        ...precedents,
        [fournisseur]: { ...(precedents[fournisseur] ?? ETAT_FOURNISSEUR_INITIAL), ...changement },
      };
    });
  }

  const loadState = useCallback(async () => {
    // B-2058 : une nouvelle sonde pourrait sélectionner Ollama d'office
    // pendant que la configuration d'un autre fournisseur attend sa réponse.
    // La réponse d'une lecture lancée pendant une écriture peut arriver
    // après la confirmation et masquer la clé que l'on vient d'enregistrer.
    if (configuringRef.current || Object.values(demandesCleRef.current).some((demande) => demande?.saving)) return;
    const activeRequest = ++loadRequestRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      // La forme complète (clés + origines) vient de la MÊME requête que le
      // booléen : lire l'origine ne coûte pas un aller-retour de plus.
      const [cles, ollamaStatusData, systemResourcesData] = await withTimeout(Promise.all([
        api.getApiKeysWithCorrupted(),
        api.getOllamaStatus(),
        api.getSystemResources().catch(() => null),
      ]), LLM_SETUP_TIMEOUT_MS);
      if (activeRequest !== loadRequestRef.current) return;
      setApiKeys(cles.keys);
      setOrigineDesCles(cles.sources ?? {});
      const designe = fournisseurChoisiParLUtilisateur.current ? null : fournisseurAvecCle(cles.keys);
      fournisseurDesigneParUneCle.current = designe !== null;
      if (designe) {
        setSelectedProvider(designe);
        setSelectedModel(modeleParDefaut(designe));
      }
      setOllamaStatus(ollamaStatusData);
      setSystemResources(systemResourcesData);
      setOllamaModels(
        ollamaStatusData.available
          ? ollamaStatusData.models.map((model) => ({
              nom: model.name,
              // Un modèle inconnu du serveur est présumé capable : Ollama
              // accepte n'importe quel modèle, y compris construit localement.
              gereLesOutils: model.gere_les_outils !== false,
              motif: model.motif_indisponible,
            }))
          : [],
      );
    } catch (err) {
      if (activeRequest !== loadRequestRef.current) return;
      console.error('Failed to load LLM state:', err);
      setLoadError(
        err instanceof Error && err.message.includes('trop de temps')
          ? `${err.message} Tu peux réessayer ou configurer plus tard.`
          : 'Impossible de vérifier les modèles disponibles. Tu peux réessayer ou configurer plus tard.',
      );
    } finally {
      if (activeRequest === loadRequestRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadState();
    return () => { loadRequestRef.current += 1; };
  }, [loadState]);

  useEffect(() => () => {
    demandesCleRef.current = {};
    Object.values(effacerLeSauveRef.current).forEach(clearTimeout);
  }, []);

  const currentProviderConfig = PROVIDERS.find(p => p.id === selectedProvider);
  const hasApiKey = apiKeys[selectedProvider] === true;
  const cleOpenRouter = selectedProvider === 'openrouter' && hasApiKey;
  const needsApiKey = selectedProvider !== 'ollama' && selectedProvider !== 'chatgpt';

  useLayoutEffect(() => {
    if (focusCleApresEnregistrement.current !== selectedProvider || !hasApiKey) return;
    focusCleApresEnregistrement.current = null;
    cleConfigureeRef.current?.focus();
  }, [hasApiKey, selectedProvider]);

  const availableModels: {
    id: string;
    name: string;
    badge?: string;
    indisponible?: boolean;
    motif?: string | null;
  }[] = selectedProvider === 'ollama'
    ? ollamaModels.map((m) => ({
        id: m.nom,
        name: m.nom,
        badge: [
          estModeleOllamaCloud(m.nom) ? 'Ollama Cloud, en ligne' : null,
          m.gereLesOutils ? null : 'Sans actions',
        ].filter(Boolean).join(', ') || undefined,
        indisponible: !m.gereLesOutils,
        motif: m.motif,
      }))
    : catalogueDynamique ?? (currentProviderConfig?.models || []);

  const { champ, visibles } = useRechercheModeles(selectedProvider, availableModels, selectedModel);

  async function handleSaveApiKey() {
    const fournisseur = selectedProvider;
    // Le bouton est désactivé pendant l'écriture ; Entrée doit respecter
    // le même verrou, y compris avant le prochain rendu React.
    if (demandesCleRef.current[fournisseur]?.saving) return;
    // Audit bêta 27/10 (A2-22) : contrôle et envoi sur la saisie nettoyée.
    const cle = nettoyerCle(apiKeyInput);
    if (!cle) {
      modifierEtatFournisseur(fournisseur, { erreurDuChampCle: true, error: 'Entre une clé API' });
      return;
    }

    const providerConfig = PROVIDERS.find(p => p.id === selectedProvider);
    if (providerConfig?.keyPrefix && !cle.startsWith(providerConfig.keyPrefix)) {
      modifierEtatFournisseur(fournisseur, {
        erreurDuChampCle: true, error: `La clé API doit commencer par "${providerConfig.keyPrefix}"`,
      });
      return;
    }

    const formulaire = formulaireCleRef.current;
    const focusDansLeFormulaire = formulaire?.contains(document.activeElement);
    const demande = { numero: (demandesCleRef.current[fournisseur]?.numero ?? 0) + 1, saving: true };
    demandesCleRef.current[fournisseur] = demande;
    modifierEtatFournisseur(fournisseur, {
      saving: true, saved: false, verification: null, erreurDuChampCle: false, error: null,
    }, demande);

    try {
      await api.setApiKey(fournisseur, cle);
      if (demandesCleRef.current[fournisseur] !== demande) return;
      // L'enregistrement fait disparaître la saisie et le bouton. Relayer
      // leur focus seulement si la personne est restée sur ce formulaire.
      const actif = document.activeElement;
      if (focusDansLeFormulaire && formulaire === formulaireCleRef.current
        && (formulaire?.contains(actif) || actif === document.body)) {
        focusCleApresEnregistrement.current = fournisseur;
      }
      modifierEtatFournisseur(fournisseur, { saved: true, saisie: '' }, demande);
      setApiKeys(prev => ({ ...prev, [fournisseur]: true }));
      // Une clé qu'on vient d'enregistrer EST passée par le coffre : sans cette
      // ligne, l'écran retomberait sur la formule prudente juste après une
      // saisie réussie.
      setOrigineDesCles(prev => ({ ...prev, [fournisseur]: 'coffre' }));
      clearTimeout(effacerLeSauveRef.current[fournisseur]);
      effacerLeSauveRef.current[fournisseur] = setTimeout(
        () => modifierEtatFournisseur(fournisseur, { saved: false }, demande), 3000,
      );
      void verifierLaCle(fournisseur, demande);
    } catch (err) {
      modifierEtatFournisseur(fournisseur, {
        erreurDuChampCle: true,
        error: err instanceof Error ? err.message : 'Erreur lors de la sauvegarde',
      }, demande);
    } finally {
      demande.saving = false;
      modifierEtatFournisseur(fournisseur, { saving: false }, demande);
    }
  }

  useEffect(() => {
    setCatalogueDynamique(null);
    setCatalogueEnChargement(needsApiKey);
    if (!needsApiKey) return;
    let annule = false;
    void chargerCatalogue(selectedProvider).then((modeles) => {
      if (annule || !modeles) return;
      setCatalogueDynamique(modeles);
      setSelectedModel((actuel) =>
        selectionApresCatalogue(actuel, modeles, modeleChoisiParLUtilisateur.current),
      );
    }).finally(() => {
      if (!annule) setCatalogueEnChargement(false);
    });
    return () => { annule = true; };
  }, [selectedProvider, needsApiKey, cleOpenRouter]);

  // B-1211 : Ollama choisi avant que ses modèles ne soient chargés (sonde
  // lente puis « Réessayer la vérification ») : le modèle retenu restait
  // celui du fournisseur précédent, le menu en montrait un autre et
  // « Continuer » restait grisé. À chaque liste chargée, même règle que
  // handleSelectProvider, sauf choix explicite de l'utilisateur.
  // B-1341 : parmi les modèles locaux capables d'agir, préférer ceux que la
  // RAM permet ; l'écran déconseillait le modèle qu'il venait de choisir.
  const modelesLocauxCapables = useMemo(
    () => ollamaModels.filter((m) => !estModeleOllamaCloud(m.nom) && m.gereLesOutils),
    [ollamaModels],
  );
  const modeleLocalQuiTient = useMemo(
    () => modelesLocauxCapables.find((m) =>
      assessLocalModelFeasibility(
        ollamaStatus?.models.find((model) => model.name === m.nom),
        systemResources,
      ).status !== 'too-large')?.nom ?? '',
    [modelesLocauxCapables, ollamaStatus, systemResources],
  );
  const modeleLocalParDefaut = useCallback(
    (): string => modeleLocalQuiTient || (modelesLocauxCapables[0]?.nom ?? ''),
    [modeleLocalQuiTient, modelesLocauxCapables],
  );

  // P-111 : le seul choix qui tient la promesse « Données locales » était le
  // 14e sur 14. Ollama qui répond passe en tête ; il n'est choisi d'office que
  // si un modèle local capable d'agir tient en mémoire, et jamais contre un
  // choix de l'utilisateur.
  const ollamaEnTete = ollamaStatus?.available === true;
  // B-1936 : la promesse « sur ta machine » ne tient pas pour le modèle
  // choisi quand celui-ci est un Ollama Cloud (requêtes vers ollama.com).
  const modeleOllamaEnLigne = selectedProvider === 'ollama' && estModeleOllamaCloud(selectedModel);
  const fournisseursAffiches = useMemo(
    () => (ollamaEnTete
      ? [
        ...FOURNISSEURS_MISE_EN_ROUTE.filter((p) => p.id === 'ollama'),
        ...FOURNISSEURS_MISE_EN_ROUTE.filter((p) => p.id !== 'ollama'),
      ]
      : FOURNISSEURS_MISE_EN_ROUTE),
    [ollamaEnTete],
  );
  useEffect(() => {
    if (loading || configuring || fournisseurChoisiParLUtilisateur.current) return;
    if (fournisseurDesigneParUneCle.current) return;
    if (!ollamaEnTete || !modeleLocalQuiTient) return;
    setSelectedProvider('ollama');
  }, [loading, configuring, ollamaEnTete, modeleLocalQuiTient]);

  useEffect(() => {
    if (selectedProvider !== 'ollama' || modeleChoisiParLUtilisateur.current) return;
    if (ollamaModels.some((m) => m.nom === selectedModel)) return;
    setSelectedModel(modeleLocalParDefaut());
  }, [ollamaModels, selectedProvider, selectedModel, modeleLocalParDefaut]);

  async function verifierLaCle(fournisseur: api.LLMProvider, demande: DemandeCle) {
    modifierEtatFournisseur(fournisseur, {
      verification: { etat: 'en_cours', message: 'Vérification de la clé auprès du service…' },
    }, demande);
    try {
      const resultat = await api.verifierCle(fournisseur);
      modifierEtatFournisseur(fournisseur, {
        verification: { etat: resultat.etat, message: resultat.message },
      }, demande);
    } catch {
      // Vérification indisponible : la clé reste enregistrée, rien n'est affirmé.
      modifierEtatFournisseur(fournisseur, { verification: null }, demande);
    }
  }

  async function handleSelectProvider(provider: api.LLMProvider) {
    if (configuringRef.current) return;
    setSelectedProvider(provider);
    fournisseurChoisiParLUtilisateur.current = true;
    modeleChoisiParLUtilisateur.current = false;

    const providerConfig = PROVIDERS.find(p => p.id === provider);
    const defaultModel = providerConfig?.models[0]?.id || '';

    if (provider === 'ollama' && ollamaModels.length > 0) {
      // Ne jamais pré-sélectionner un modèle incapable d'agir : c'est ce qui a
      // fait attendre 3 min 26 s au testeur pour une réponse dégradée.
      // B-1156 : jamais un modèle Ollama Cloud par défaut sous « 100% local ».
      // B-1173 : sans modèle local capable, rien n'est présélectionné (ni le
      // modèle grisé, ni le modèle Cloud) ; l'utilisateur choisit lui-même.
      setSelectedModel(modeleLocalParDefaut());
      return;
    }

    if (defaultModel) {
      setSelectedModel(defaultModel);
    }
  }

  async function handlePlusTard() {
    // #162 : un seul écrivain pour l'effacement, le wizard (B-607), qui en
    // rapporte l'échec au récapitulatif. Ici, on transmet seulement le choix.
    // Revue Grok 0.70.0 (P1) : le wizard attend le serveur ; tant qu'il n'a pas
    // répondu, le bouton reste inactif, sinon deux clics sautaient l'étape
    // Sécurité.
    if (configuringRef.current) return;
    configuringRef.current = true;
    setConfiguring(true);
    try {
      await onNext(null);
    } finally {
      configuringRef.current = false;
      setConfiguring(false);
    }
  }

  async function handleContinue() {
    if (configuringRef.current) return;
    configuringRef.current = true;
    setConfiguring(true);
    modifierEtatFournisseur(selectedProvider, { erreurDuChampCle: false, error: null });
    try {
      await api.setLLMConfig(
        selectedProvider,
        selectedModel,
        undefined,
        selectedProvider === 'qwen' ? baseUrlInput.trim() : undefined,
      );
      onNext(selectedProvider);
    } catch (err) {
      modifierEtatFournisseur(selectedProvider, {
        error: err instanceof Error ? err.message : 'Erreur lors de la configuration',
      });
      configuringRef.current = false;
      setConfiguring(false);
    }
  }

  const canContinue = selectedProvider === 'ollama'
    ? Boolean(
        ollamaStatus?.available
        // B-1173 : c'est le modèle CHOISI qui doit savoir agir.
        && ollamaModels.some((m) => m.nom === selectedModel && m.gereLesOutils),
      )
    : hasApiKey
      // L'adresse Qwen n'est pas optionnelle : continuer sans elle livrerait
      // un fournisseur configuré incapable de répondre.
      && (selectedProvider !== 'qwen' || /^https?:\/\//.test(baseUrlInput.trim()));
  const serviceConfigure = canContinue && selectedModel
    && (!verification || !ETATS_CLE_BLOQUANTS.has(verification.etat))
    ? {
        nom: currentProviderConfig?.name ?? selectedProvider,
        modele: availableModels.find((modele) => modele.id === selectedModel)?.name ?? selectedModel,
      }
    : undefined;

  return (
    <motion.div
      initial={{ opacity: 0, x: 50 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -50 }}
      transition={{ duration: 0.3 }}
      className="flex flex-col px-8 py-6 h-full overflow-y-auto"
    >
      {!loading && catalogueEnChargement && (
        <p role="status" className="mb-3 flex items-center gap-2 text-sm text-text-muted">
          <Spinner taille="ligne" />
          Actualisation de la liste des modèles…
        </p>
      )}

      {/* Header */}
      <div className="flex items-center gap-3 mb-6">
        <div className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-tint">
          <Cpu className="h-5 w-5 text-accent" />
        </div>
        <div>
          <h2 className="text-xl font-semibold text-text">{TEXTES_ONBOARDING.choixServiceIA.titre}</h2>
          <p className="text-sm text-text-muted">{TEXTES_ONBOARDING.choixServiceIA.sousTitre}</p>
        </div>
      </div>

      {loading ? (
        <div className="flex h-64 flex-col items-center justify-center gap-3" role="status">
          <Spinner taille="zone" className="text-accent-cyan-ink" />
          <p className="text-sm text-text-muted">Vérification des modèles disponibles…</p>
        </div>
      ) : (
      <>
      <GuidePremierServiceIA
        provider={selectedProvider}
        serviceConfigure={serviceConfigure}
        onRetest={() => void loadState()}
        retesting={reverificationDesactivee}
      />

      <ConnexionChatGPT actif={selectedProvider === 'chatgpt'}
        onChoix={(config) => onNext('chatgpt', config.consent_provider ?? undefined)} />

      {/* Provider Selection */}
      {/* BUG-100 : pas de plafond de hauteur sur cette liste. Avec 10 providers et la
          barre de défilement masquée par défaut sur macOS, un conteneur trop court
          cachait Ollama (le dernier provider). */}
      <div
        role="radiogroup"
        aria-label="Choix du service d’IA"
        className="space-y-2 mb-6"
      >
        {fournisseursAffiches.map((provider) => {
          // B-514 : « jamais mesuré » (statut null : délai dépassé, réseau) n'est
          // pas « mesuré indisponible ». Le premier laisse choisir Ollama, avec un badge.
          const ollamaNonMesure = provider.id === 'ollama' && ollamaStatus === null;
          const isAvailable = provider.id === 'ollama' ? (ollamaStatus === null ? true : ollamaStatus.available) : true;
          const providerHasKey = apiKeys[provider.id] === true;
          const isSelected = selectedProvider === provider.id;

          return (
            <button
              key={provider.id}
              role="radio"
              aria-checked={isSelected}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => handleSelectProvider(provider.id)}
              onKeyDown={(event) => handleRovingFocus(event, '[role="radio"]', 'vertical')}
              disabled={configuring || (!isAvailable && provider.id === 'ollama')}
              className={`flex min-h-9 w-full items-center gap-3 rounded-md border p-3 text-left text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-ring ${
                isSelected
                  ? 'bg-accent-tint border-accent'
                  : 'bg-surface border-border hover:bg-surface-2'
              } ${!isAvailable && provider.id === 'ollama' ? 'opacity-50 cursor-not-allowed' : ''}`}
            >
              <div
                className={`w-4 h-4 rounded-full border-2 flex items-center justify-center shrink-0 ${
                  isSelected
                    ? 'border-accent-cyan bg-accent-cyan'
                    : 'border-border'
                }`}
              >
                {isSelected && (
                  <div className="w-1.5 h-1.5 rounded-full bg-background" />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-sm font-medium text-text">{provider.name}</span>
                  {provider.id === FOURNISSEUR_PROPOSE_D_ABORD && (
                    <span className="rounded-sm bg-accent-tint px-2 py-0.5 text-sm font-medium text-accent-cyan-ink">
                      {ollamaEnTete ? 'Recommandé en ligne' : 'Recommandé'}
                    </span>
                  )}
                  {provider.id === 'ollama' && ollamaEnTete && !modeleOllamaEnLigne && (
                    <span className="rounded-sm bg-[var(--color-success-tint)] px-2 py-0.5 text-sm font-medium text-success">
                      Tes données restent sur ta machine
                    </span>
                  )}
                  {provider.id === 'ollama' && !isAvailable && (
                    <span className="rounded-sm bg-[var(--color-error-tint)] px-2 py-0.5 text-sm font-medium text-error">
                      Non disponible
                    </span>
                  )}
                  {ollamaNonMesure && (
                    <span className="rounded-sm bg-[var(--color-warning-tint)] px-2 py-0.5 text-sm font-medium text-warning">
                      Non vérifié
                    </span>
                  )}
                </div>
                <p className="mt-0.5 text-sm text-text-muted">{provider.description}</p>
              </div>
              {provider.id !== 'ollama' && (
                <div className={`shrink-0 ${providerHasKey ? 'text-success' : 'text-text-muted'}`}>
                  {providerHasKey ? <Check className="w-4 h-4" /> : <Key className="w-4 h-4" />}
                </div>
              )}
            </button>
          );
        })}
      </div>

      {/* BUG-166. Le bouton de revérification ci-dessous n'apparaissait qu'en
          cas d'ERREUR. Or un Ollama simplement pas encore lancé ne produit
          aucune erreur : il répond proprement « indisponible ». Le testeur
          voyait donc Ollama grisé, sans aucun moyen de revérifier après l'avoir
          démarré — il fallait relancer tout l'assistant. On propose la
          revérification dès qu'Ollama est absent, erreur ou pas. */}
      {!loadError && ollamaStatus && !ollamaStatus.available && (
        <section aria-label="Disponibilité d’Ollama" className="mb-6 rounded-md border border-border bg-surface px-3 py-3">
          <p className="text-sm text-text-muted">
            Ollama est indisponible. Pour utiliser Ollama, démarre-le puis revérifie sa disponibilité.
          </p>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void loadState()}
            disabled={reverificationDesactivee}
            className="mt-3"
          >
            Revérifier la disponibilité
          </Button>
        </section>
      )}

      {/* API Key Input (not for Ollama) */}
      {needsApiKey && selectedProvider && (
        <div className="space-y-3 mb-6 pt-4 border-t border-border/30">
          {hasApiKey ? (
            <div
              ref={cleConfigureeRef}
              tabIndex={-1}
              role="group"
              aria-labelledby="llm-cle-configuree"
              className="flex items-center gap-2 px-3 py-2 bg-[var(--color-success-tint)] border border-success/40 rounded-md"
            >
              <Check className="w-4 h-4 text-success" />
              <span id="llm-cle-configuree" className="text-sm text-success" data-testid="llm-origine-cle">
                {mentionOrigineCle(origineDesCles[selectedProvider])}
              </span>
            </div>
          ) : (
            <>
              <div key={selectedProvider} ref={formulaireCleRef} className="flex gap-2">
                <div className="relative flex-1">
                  <label htmlFor="llm-api-key" className="sr-only">Clé API {currentProviderConfig?.name}</label>
                  <Input
                    id="llm-api-key"
                    aria-invalid={erreurDuChampCle && error ? true : undefined}
                    aria-describedby={erreurDuChampCle && error ? 'llm-api-key-erreur' : undefined}
                    type={showApiKey ? 'text' : 'password'}
                    value={apiKeyInput}
                    onChange={(e) => {
                      modifierEtatFournisseur(selectedProvider, {
                        saisie: e.target.value, erreurDuChampCle: false, error: null, verification: null,
                      });
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && apiKeyInput.trim()) {
                        handleSaveApiKey();
                      }
                    }}
                    placeholder={currentProviderConfig?.keyPlaceholder || 'Clé API...'}
                    className="pr-10 font-mono"
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    type="button"
                    onClick={() => setShowApiKey(!showApiKey)}
                    aria-label={showApiKey ? 'Masquer la clé API' : 'Afficher la clé API'}
                    aria-pressed={showApiKey}
                    className="absolute right-0 top-1/2 -translate-y-1/2"
                  >
                    {showApiKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </Button>
                </div>
                <Button
                  variant="primary"
                  onClick={handleSaveApiKey}
                  disabled={saving || !apiKeyInput.trim()}
                >
                  {saving ? <Spinner taille="bouton" /> : 'Sauver'}
                </Button>
              </div>

              {erreurDuChampCle && error && (
                <p
                  id="llm-api-key-erreur"
                  role="alert"
                  className="flex items-center gap-2 text-sm text-error"
                >
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  {error}
                </p>
              )}

              {currentProviderConfig?.consoleUrl && (
                <p className="text-sm text-text-muted">
                  Obtiens ta clé sur{' '}
                  <a
                    href={currentProviderConfig.consoleUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-accent-cyan-ink hover:underline"
                  >
                    {new URL(currentProviderConfig.consoleUrl).hostname}
                  </a>
                </p>
              )}
            </>
          )}

          {saved && !verification && (
            <div className="flex items-center gap-2 text-sm text-success">
              <Check className="w-3 h-3" />
              Clé API enregistrée
            </div>
          )}
          {verification && (
            <p
              role={ETATS_CLE_BLOQUANTS.has(verification.etat) ? 'alert' : 'status'}
              data-testid="verification-cle"
              data-etat={verification.etat}
              className={`text-sm ${
                ETATS_CLE_BLOQUANTS.has(verification.etat)
                  ? 'text-error'
                  : verification.etat === 'acceptee' || verification.etat === 'limite'
                    ? 'text-success'
                    : 'text-text-muted'
              }`}
            >
              {verification.message}
            </p>
          )}
        </div>
      )}

      {/* Adresse d'espace de travail Qwen (dette 0.43.4) : l'URL contient
          l'identifiant du compte - sans elle, le fournisseur ne répond pas. */}
      {selectedProvider === 'qwen' && (
        <FormField
          label="Adresse de ton espace de travail"
          htmlFor="qwen-base-url"
          description="Dans Alibaba Model Studio, copie l'adresse « compatible-mode/v1 » de ton espace de travail. Elle est indispensable pour continuer."
          className="mb-6"
        >
          <Input
            id="qwen-base-url"
            type="url"
            value={baseUrlInput}
            onChange={(e) => setBaseUrlInput(e.target.value)}
            placeholder="https://ton-espace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
          />
        </FormField>
      )}

      {/* Model Selection */}
      {availableModels.length > 0 && (
        <div className="mb-6">
          <label htmlFor="llm-model" className="text-sm text-text-muted mb-2 block">Modèle</label>
          {champ}
          <select
            id="llm-model"
            value={selectedModel}
            onChange={(e) => {
              modeleChoisiParLUtilisateur.current = true;
              setSelectedModel(e.target.value);
            }}
            className="w-full px-4 py-2.5 bg-background/60 border border-border/50 rounded-md text-sm text-text focus:outline-none focus:ring-2 focus:ring-ring transition-colors"
          >
            {selectedModel === '' && <option value="" disabled>Choisis un modèle</option>}
            {visibles.map((model) => (
              <option key={model.id} value={model.id} disabled={model.indisponible}>
                {model.name} {model.badge ? `(${model.badge})` : ''}
              </option>
            ))}
          </select>

          {/* BUG-169 : le motif, dit à l'utilisateur plutôt que gardé pour le
              code. Un modèle qui disparaît sans explication est le défaut qu'on
              corrige partout ailleurs dans cette version ; un modèle désactivé
              sans raison visible en serait la moitié. */}
          {availableModels.some((model) => model.indisponible) && (
            <p className="mt-2 text-xs text-text-muted">
              {availableModels.find((model) => model.indisponible)?.motif
                ?? "Certains modèles installés ne savent pas déclencher d'actions : "
                   + 'ils sont grisés.'}
            </p>
          )}

          {selectedProvider === 'ollama' && (
            <div className="mt-3">
              <LocalModelFeasibility
                model={ollamaStatus?.models.find((model) => model.name === selectedModel)}
                resources={systemResources}
              />
            </div>
          )}
        </div>
      )}

      {/* Error */}
      {loadError && (
        <Alerte
          ton="attention"
          className="mb-6"
          icone={<AlertCircle className="h-4 w-4 text-warning" />}
          action={<Button variant="secondary" size="sm" onClick={() => void loadState()} disabled={reverificationDesactivee}>Réessayer la vérification</Button>}
        >{loadError}</Alerte>
      )}
      {error && !erreurDuChampCle && (
        <Alerte className="mb-6" icone={<AlertCircle className="h-4 w-4 text-error" />}>{error}</Alerte>
      )}

      {/* Warning if no API key configured */}
      {needsApiKey && !hasApiKey && (
        <div className="mb-4 flex items-center gap-2 rounded-md border border-warning/30 bg-[var(--color-warning-tint)] px-4 py-3">
          <AlertTriangle aria-hidden="true" className="h-4 w-4 shrink-0 text-warning" />
          <span className="text-sm text-text">Tu peux déjà utiliser Tâches. Pour obtenir des réponses de l’IA, choisis un forfait ChatGPT, configure une clé ou utilise Ollama.</span>
        </div>
      )}

      {/* Footer */}
      <div className="flex flex-wrap justify-between gap-3 border-t border-border pt-4">
        <Button variant="ghost" onClick={onBack} disabled={configuring} data-testid="onboarding-prev-btn">
          Retour
        </Button>
        <div className="flex flex-wrap gap-3 max-[840px]:basis-full">
          <Button variant="ghost" onClick={() => void handlePlusTard()} disabled={configuring} data-testid="onboarding-skip-btn">
            Configurer plus tard
          </Button>
          <Button
            variant="primary"
            onClick={handleContinue}
            disabled={configuring || !canContinue}
            title={!canContinue ? 'Configure une clé API, démarre Ollama ou choisis « Configurer plus tard »' : undefined}
            data-testid="onboarding-next-btn"
          >
            {configuring ? 'Configuration…' : 'Continuer'}
          </Button>
        </div>
      </div>
      </>
      )}
    </motion.div>
  );
}
