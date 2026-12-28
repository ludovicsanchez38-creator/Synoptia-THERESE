/**
 * Démarrage et accords (correctifs 0.83, parcours e2e 07).
 *
 * Le lot confidentialité a inséré `synchroniserConsentements()` dans la
 * boucle de démarrage. Un import refusé y faisait échouer toute la tentative,
 * relancée cinq fois, puis la vérification de mise en route était sautée.
 * Une synchronisation des accords en échec ne bloque plus le démarrage : elle
 * est journalisée et retentée au démarrage suivant, le cache local intact.
 *
 * Les autres chemins de la séquence (cloisonnement, profil changé, moteur
 * injoignable, fin de l'assistant) sont rejoués ici pour vérifier qu'ils
 * n'ont pas bougé.
 */
import { StrictMode } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const chargementCanevas = vi.hoisted(() => ({ attente: null as Promise<void> | null }));

vi.mock('./components/onboarding', () => ({
  OnboardingWizard: ({ isOpen, onComplete }: { isOpen: boolean; onComplete: () => void }) =>
    isOpen ? <button type="button" onClick={onComplete}>Terminer la configuration</button> : null,
}));
vi.mock('./components/prototype/ConversationCanvasPrototype', () => ({
  ConversationCanvasPrototype: () => {
    if (chargementCanevas.attente) throw chargementCanevas.attente;
    return <main data-testid="canevas-double" id="main-content" />;
  },
}));
vi.mock('./components/actions', () => ({ ActionPanel: () => null }));
vi.mock('./components/app/CommonToolConfirmationLayer', () => ({ CommonToolConfirmationLayer: () => null }));
vi.mock('./components/app/ExternalActionConfirmation', () => ({
  PrototypeExternalActionConfirmationProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
vi.mock('./components/ui/Notifications', () => ({ Notifications: () => null }));
vi.mock('./components/ui/UpdateBanner', () => ({ UpdateBanner: () => null }));
vi.mock('./components/ui/SidecarStatusBanner', () => ({ SidecarStatusBanner: () => null }));
vi.mock('./hooks/useHealthCheck', () => ({ useHealthCheck: vi.fn() }));
vi.mock('./lib/capacites/generation', () => ({
  controlerGenerationAuDemarrage: vi.fn().mockResolvedValue(undefined),
}));
vi.mock('./lib/profileStorageIsolation', () => ({
  isolateDataProfilePersistence: vi.fn(),
}));
vi.mock('./services/api/courrierEnAttente', () => ({ lireRappelCourrier: vi.fn().mockResolvedValue(null) }));
vi.mock('./lib/consentSync', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./lib/consentSync')>()),
  synchroniserConsentements: vi.fn(),
}));
vi.mock('./services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./services/api')>()),
  initializeAuth: vi.fn(),
  getStats: vi.fn(),
  getOnboardingStatus: vi.fn(),
  getLLMConfig: vi.fn(),
  getFournisseursDuBoard: vi.fn(),
  getOllamaStatus: vi.fn(),
  setLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  setPreference: vi.fn().mockResolvedValue(undefined),
}));

import { installLocalStorageStub } from './test/localStorage-stub';
import App from './App';
import * as core from './services/api/core';
import * as documents from './services/api/documents';
import { generateEmailResponse, generateNewEmail } from './services/api/email';
import { lireDestinationSynthese } from './services/api/meetingNotes';
import { generateTemplate } from './services/api/commands-v3';
import { executeSkill } from './services/api/skills';
import { AgentSession } from './components/atelier/AgentSession';
import { BoardWorkspaceCanvas } from './components/prototype/BoardConversationCard';
import { categoriesDebat } from './components/prototype/filDebat';
import { CLE_DES_MODELES, CLE_DU_CHOIX, ORDRE_DES_CONSEILLERS } from './lib/fournisseursDuBoard';
import * as agents from './services/api/agents';
import { RFCChat } from './components/rfc/RFCChat';
import * as api from './services/api';
import { servicesAncienAccord, synchroniserConsentements } from './lib/consentSync';
import { isolateDataProfilePersistence } from './lib/profileStorageIsolation';
import { controlerGenerationAuDemarrage } from './lib/capacites/generation';
import { lireRappelCourrier } from './services/api/courrierEnAttente';

const synchro = vi.mocked(synchroniserConsentements);
const statut = vi.mocked(api.getOnboardingStatus);
const isolation = vi.mocked(isolateDataProfilePersistence);

describe('Démarrage : la synchronisation des accords ne bloque jamais la mise en route', () => {
  let avertissements: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.initializeAuth).mockResolvedValue(undefined);
    vi.mocked(api.getStats).mockResolvedValue({ data_dir: '/profils/test' } as Awaited<ReturnType<typeof api.getStats>>);
    isolation.mockReturnValue('unchanged');
    synchro.mockResolvedValue([]);
    statut.mockResolvedValue({ completed: true } as Awaited<ReturnType<typeof api.getOnboardingStatus>>);
    avertissements = vi.spyOn(console, 'warn').mockImplementation(() => {});
  });

  afterEach(() => {
    avertissements.mockRestore();
    chargementCanevas.attente = null;
  });

  it('accords synchronisés : la mise en route est vérifiée une fois et l’assistant s’ouvre si elle manque', async () => {
    statut.mockResolvedValue({ completed: false } as Awaited<ReturnType<typeof api.getOnboardingStatus>>);
    render(<App />);

    expect(await screen.findByRole('button', { name: 'Terminer la configuration' })).toBeInTheDocument();
    expect(synchro).toHaveBeenCalledTimes(1);
    expect(statut).toHaveBeenCalledTimes(1);
  });

  it('import refusé : le démarrage continue, une seule tentative, et l’assistant s’ouvre quand même', async () => {
    synchro.mockRejectedValue(new Error('Écriture non autorisée par ce scénario de contrôle.'));
    statut.mockResolvedValue({ completed: false } as Awaited<ReturnType<typeof api.getOnboardingStatus>>);
    render(<App />);

    expect(await screen.findByRole('button', { name: 'Terminer la configuration' }, { timeout: 3000 })).toBeInTheDocument();
    expect(synchro).toHaveBeenCalledTimes(1);
    expect(api.initializeAuth).toHaveBeenCalledTimes(1);
    expect(statut).toHaveBeenCalledTimes(1);
    expect(avertissements).toHaveBeenCalledWith(
      expect.stringContaining('accords'), expect.objectContaining({ message: expect.stringContaining('Écriture non autorisée') }));
  });

  it('import refusé, mise en route faite : l’application s’ouvre sans assistant', async () => {
    synchro.mockRejectedValue(new Error('Moteur indisponible'));
    render(<App />);

    expect(await screen.findByTestId('canevas-double', {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Terminer la configuration' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Aller au contenu principal' })).toHaveAttribute('href', '#main-content');
    expect(synchro).toHaveBeenCalledTimes(1);
    expect(statut).toHaveBeenCalledTimes(1);
  });

  it('attend que la coque puisse ouvrir le Courrier avant de proposer le rappel du matin', async () => {
    let rendreLeCanevas!: () => void;
    chargementCanevas.attente = new Promise((resolve) => { rendreLeCanevas = resolve; });
    render(<App />);

    expect(await screen.findByRole('link', { name: 'Aller au contenu principal' })).toBeVisible();
    expect(screen.queryByTestId('canevas-double')).not.toBeInTheDocument();
    expect(lireRappelCourrier).not.toHaveBeenCalled();

    await act(async () => {
      chargementCanevas.attente = null;
      rendreLeCanevas();
    });
    expect(await screen.findByTestId('canevas-double')).toBeVisible();
    expect(lireRappelCourrier).toHaveBeenCalledOnce();
  });

  it('fin de l’assistant : il se ferme et la mise en route est mémorisée', async () => {
    statut.mockResolvedValue({ completed: false } as Awaited<ReturnType<typeof api.getOnboardingStatus>>);
    render(<App />);
    const terminer = await screen.findByRole('button', { name: 'Terminer la configuration' });

    await act(async () => { fireEvent.click(terminer); });

    expect(screen.queryByRole('button', { name: 'Terminer la configuration' })).not.toBeInTheDocument();
    expect(localStorage.setItem).toHaveBeenCalledWith('therese-onboarding-done', 'true');
  });

  it('vérifie les capacités une seule fois dans la page qui garde le profil', async () => {
    isolation.mockReturnValueOnce('switched');
    const depart = render(<StrictMode><App /></StrictMode>);
    await waitFor(() => expect(isolation).toHaveBeenCalledOnce());
    await vi.dynamicImportSettled();
    expect(controlerGenerationAuDemarrage).not.toHaveBeenCalled();

    depart.unmount();
    render(<StrictMode><App /></StrictMode>);
    expect(await screen.findByTestId('canevas-double')).toBeVisible();
    await waitFor(() => expect(controlerGenerationAuDemarrage).toHaveBeenCalledOnce());
  });

  it('profil changé : la page se recharge sans synchroniser ni vérifier la mise en route', async () => {
    isolation.mockReturnValue('switched');
    render(<App />);

    await waitFor(() => expect(isolation).toHaveBeenCalledTimes(1));
    await act(async () => { await Promise.resolve(); });
    expect(synchro).not.toHaveBeenCalled();
    expect(statut).not.toHaveBeenCalled();
    expect(screen.queryByTestId('canevas-double')).not.toBeInTheDocument();
  });

  it('en mode strict, le premier démarrage ne lit ni les accords ni le statut pendant le rechargement du profil', async () => {
    // Le changement de profil écrit le nouveau marqueur avant la navigation.
    // Une deuxième séquence engagée sur le document sortant lit alors « inchangé ».
    isolation.mockReturnValueOnce('switched').mockReturnValue('unchanged');
    render(<StrictMode><App /></StrictMode>);

    await waitFor(() => expect(isolation).toHaveBeenCalled());
    await act(async () => { await Promise.resolve(); });
    expect(synchro).not.toHaveBeenCalled();
    expect(statut).not.toHaveBeenCalled();
    expect(isolation).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('canevas-double')).not.toBeInTheDocument();
  });

  it('cloisonnement impossible : écran d’arrêt, aucune synchronisation, bouton « Relancer »', async () => {
    isolation.mockImplementation(() => { throw new Error('Dossier illisible'); });
    const erreurs = vi.spyOn(console, 'error').mockImplementation(() => {});
    const reload = vi.fn();
    vi.stubGlobal('location', { ...window.location, reload });
    try {
      render(<App />);

      expect(await screen.findByRole('heading', { name: 'Cloisonnement du profil impossible' })).toBeInTheDocument();
      expect(synchro).not.toHaveBeenCalled();
      expect(statut).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole('button', { name: 'Relancer' }));
      expect(reload).toHaveBeenCalledTimes(1);
    } finally {
      vi.unstubAllGlobals();
      erreurs.mockRestore();
    }
  });

  it('moteur injoignable cinq fois : ni assistant ni synchronisation, l’application s’ouvre', async () => {
    vi.mocked(api.getStats).mockRejectedValue(new Error('Moteur injoignable'));
    const erreurs = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<App />);

    expect(await screen.findByTestId('canevas-double', {}, { timeout: 9000 })).toBeInTheDocument();
    expect(api.initializeAuth).toHaveBeenCalledTimes(5);
    expect(synchro).not.toHaveBeenCalled();
    expect(statut).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Terminer la configuration' })).not.toBeInTheDocument();
    erreurs.mockRestore();
  }, 15_000);
});

describe('Relecture unique de l’accord de mise en route', () => {
  function preparer(version: string, purpose: 'llm' | 'documents' = 'llm', provider = 'mistral') {
    const accord = { purpose, provider, timestamp: '2026-12-01', dataCategories: ['messages', 'contexte utile'], textVersion: version };
    localStorage.setItem('therese-cloud-consent', JSON.stringify({ version: '2', grants: { choix: accord } }));
    return servicesAncienAccord({ grants: [accord], history: [{ purpose, provider, granted: true,
      text_version: version, data_categories: JSON.stringify(accord.dataCategories) }] });
  }
  beforeEach(() => {
    installLocalStorageStub();
    vi.clearAllMocks();
    vi.mocked(api.initializeAuth).mockResolvedValue(undefined);
    vi.mocked(api.getStats).mockResolvedValue({ data_dir: '/profils/test' } as Awaited<ReturnType<typeof api.getStats>>);
    isolation.mockReturnValue('unchanged');
    synchro.mockResolvedValue([]);
    statut.mockResolvedValue({ completed: true, completed_at: null });
  });

  it.each(['2', '3'])('montre le texte après synchronisation de la version %s sans valider à nouveau', async version => {
    synchro.mockImplementation(async () => preparer(version));
    const premier = render(<App />);
    const avis = await screen.findByRole('dialog', { name: 'Ton accord pour les services d’IA' });
    expect(avis).toHaveTextContent("J'accepte que THÉRÈSE envoie mes demandes à Mistral");
    expect(avis).toHaveTextContent('Tu peux retirer cet accord dans Paramètres, Sécurité et confidentialité.');
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    const cache = localStorage.getItem('therese-cloud-consent');
    expect(api.setPreference).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Fermer' }));
    await waitFor(() => expect(avis).not.toBeInTheDocument());
    expect(api.setPreference).toHaveBeenCalledTimes(1);
    expect(api.setPreference).toHaveBeenCalledWith('accord_messages_4_lu', true, 'onboarding');
    expect(localStorage.getItem('therese-cloud-consent')).toBe(cache);
    premier.unmount();
    statut.mockResolvedValue({ completed: true, completed_at: null, accord_messages_4_lu: true });
    render(<App />);
    await screen.findByTestId('canevas-double');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it.each([['4', 'llm', 'mistral'], ['3', 'documents', 'mistral'], ['3', 'llm', 'board']] as const)(
    'ne sollicite pas le profil pour la version %s, finalité %s et service %s', async (version, purpose, service) => {
      synchro.mockImplementationOnce(async () => preparer(version, purpose, service));
      render(<App />);
      await screen.findByTestId('canevas-double');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(api.setPreference).not.toHaveBeenCalled();
    });
});

describe('Préversion de Mistral à la mise à jour', () => {
  const flash = 'mistral-5-0-flash';
  beforeEach(() => {
    installLocalStorageStub();
    vi.clearAllMocks();
    vi.mocked(api.getStats).mockResolvedValue({ data_dir: '/profils/test' } as Awaited<ReturnType<typeof api.getStats>>);
    isolation.mockReturnValue('unchanged');
    synchro.mockResolvedValue([]);
    statut.mockResolvedValue({ completed: true, completed_at: null, preversion_mistral: flash });
  });

  it('attend la fermeture de l’ancien accord et ne choisit rien sur Échap', async () => {
    synchro.mockResolvedValue(['mistral']);
    render(<StrictMode><App /></StrictMode>);
    await screen.findByRole('dialog', { name: 'Ton accord pour les services d’IA' });
    expect(screen.queryByText('Garder 5 Flash')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Fermer' }));
    await screen.findByRole('button', { name: 'Garder 5 Flash' });
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
    expect(screen.getByRole('dialog')).toHaveAccessibleDescription(/même si tu as refusé/);
    expect(screen.getByRole('heading', { name: 'Ton modèle Mistral' })).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(api.setLLMConfig).not.toHaveBeenCalled();
  });

  it.each(['Garder 5 Flash', 'Passer à Mistral Large 4.0'])('enregistre seulement le clic sur %s', async libelle => {
    const cible = libelle.startsWith('Garder') ? flash : 'mistral-large-4-0';
    vi.mocked(api.setLLMConfig).mockResolvedValue({
      provider: 'mistral', model: cible, choix_mistral_fait: true, available_models: [flash, 'mistral-large-4-0'],
    });
    render(<App />);
    const bouton = await screen.findByRole('button', { name: libelle });
    expect(api.setLLMConfig).not.toHaveBeenCalled();
    fireEvent.click(bouton);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(api.setLLMConfig).toHaveBeenCalledTimes(1);
    expect(api.setLLMConfig).toHaveBeenCalledWith('mistral', cible, undefined, undefined, undefined, flash);
    expect(api.setPreference).not.toHaveBeenCalled();
  });

  it('aucun avis de mise à jour pendant ou juste après la mise en route', async () => {
    statut.mockResolvedValue({ completed: false, completed_at: null, preversion_mistral: flash });
    render(<App />);
    fireEvent.click(await screen.findByText('Terminer la configuration'));
    await screen.findByTestId('canevas-double');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('Première demande hors de la conversation', () => {
  const flash = 'mistral-5-0-flash';
  const config = { provider: 'mistral' as const, model: flash, available_models: [flash] };
  beforeEach(() => {
    installLocalStorageStub();
    vi.clearAllMocks();
    vi.mocked(api.getStats).mockResolvedValue({ data_dir: '/profils/test' } as Awaited<ReturnType<typeof api.getStats>>);
    isolation.mockReturnValue('unchanged');
    synchro.mockResolvedValue([]);
    statut.mockResolvedValue({ completed: true, completed_at: null, preversion_mistral: flash });
    vi.mocked(api.getLLMConfig).mockResolvedValue(config);
    vi.spyOn(core, 'request').mockResolvedValue({});
    vi.spyOn(core, 'apiFetch').mockResolvedValue(new Response('{}'));
  });

  afterEach(() => { vi.restoreAllMocks(); });

  async function ouvrirSansChoisir() {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Fermer sans choisir' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    vi.mocked(core.request).mockClear();
    vi.mocked(core.apiFetch).mockClear();
  }

  it.each([
    ['une trame', () => documents.generateOutline('doc')],
    ['une section', () => documents.draftSection('section', 'Précise les dates').next()],
    ['un résumé de section', () => documents.validateSection('section')],
    ['un fichier', () => executeSkill('docx', { prompt: 'Prépare le bilan' })],
    ['une réponse', () => generateEmailResponse('lettre', 'compte')],
    ['un nouveau courrier', () => generateNewEmail(null, { intent: 'Préviens du retard' })],
    ['une commande', () => generateTemplate({ brief: 'Présente le projet' })],
    ['une synthèse de rendez-vous', () => lireDestinationSynthese(new AbortController().signal)],
  ] as const)('après fermeture, attend le choix pour %s', async (_nom, lancer) => {
    await ouvrirSansChoisir();
    const resultat = lancer().catch(erreur => erreur);
    await act(async () => {});
    expect(core.request).not.toHaveBeenCalled();
    expect(core.apiFetch).not.toHaveBeenCalled();
    expect(api.getLLMConfig).toHaveBeenCalledWith({ sansCatalogue: true });
    fireEvent.keyDown(screen.getByRole('dialog', { name: 'Avant ta première demande' }), { key: 'Escape' });
    expect(await resultat).toEqual(expect.objectContaining({ message: expect.stringContaining('Aucune demande envoyée') }));
    expect(api.setLLMConfig).not.toHaveBeenCalled();
    expect(core.request).not.toHaveBeenCalled();
    expect(core.apiFetch).not.toHaveBeenCalled();
  });

  it('la trame part une seule fois après le clic et la suivante ne redemande rien', async () => {
    await ouvrirSansChoisir();
    const choix = { ...config, choix_mistral_fait: true };
    vi.mocked(api.setLLMConfig).mockResolvedValue(choix);
    const resultat = documents.generateOutline('doc');
    const bouton = await screen.findByRole('button', { name: 'Continuer avec 5 Flash' });
    expect(core.request).not.toHaveBeenCalled();
    fireEvent.click(bouton);
    await act(async () => { await resultat; });
    expect(core.request).toHaveBeenCalledTimes(1);
    expect(core.request).toHaveBeenCalledWith('/api/documents/doc/outline', expect.anything());
    vi.mocked(api.getLLMConfig).mockResolvedValue(choix);
    await documents.generateOutline('autre');
    expect(core.request).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('le mini-dialogue garde la question initiale même si on ferme', async () => {
    await ouvrirSansChoisir();
    Element.prototype.scrollTo = vi.fn();
    const texte = 'Quel délai pour ces travaux ?';
    render(<RFCChat initialMessage={texte} placeholder="Question" systemPrompt="Préparation" onConversationUpdate={vi.fn()} />);
    await act(async () => {});
    expect(api.streamMessage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Fermer sans choisir' }));
    await waitFor(() => expect(screen.getByRole('textbox')).toHaveValue(texte));
    expect(api.streamMessage).not.toHaveBeenCalled();
  });
});

describe('Préversion choisie dans l’Atelier', () => {
  const flash = 'mistral-5-0-flash';
  const large = 'mistral-large-4-0';
  const texte = 'Relève les dates de mon dossier';
  beforeEach(() => {
    installLocalStorageStub();
    vi.clearAllMocks();
    vi.mocked(api.getStats).mockResolvedValue({ data_dir: '/profils/test' } as Awaited<ReturnType<typeof api.getStats>>);
    isolation.mockReturnValue('unchanged');
    synchro.mockResolvedValue([]);
    statut.mockResolvedValue({ completed: true, completed_at: null });
    vi.spyOn(agents, 'getAgentProfiles').mockResolvedValue([]);
    vi.spyOn(agents, 'getAgentConsent').mockImplementation(async (_id, model) => ({
      model: model.includes('::') ? model : 'mistral::' + model, provider: 'mistral', label: 'Mistral',
      purposes: ['llm'], granted_purposes: ['llm'],
    }));
    vi.spyOn(agents, 'streamAgentSpawn').mockImplementation(async function* () {
      yield { type: 'done', content: 'Terminé' };
    });
  });
  afterEach(() => { vi.restoreAllMocks(); });
  it.each(['openai', 'mistral'] as const)('le modèle de la mission peut différer du fil réglé sur %s', async provider => {
    const principal = { provider, model: provider === 'mistral' ? flash : 'gpt-6', available_models: [] };
    vi.mocked(api.getLLMConfig).mockResolvedValue(principal);
    vi.mocked(api.setLLMConfig).mockResolvedValue({ provider: 'mistral', model: large,
      available_models: [flash, large], choix_mistral_fait: true });
    render(<App />);
    await screen.findByTestId('canevas-double');
    localStorage.setItem('therese-agent-model', flash);
    render(<AgentSession profileId="researcher" model={flash} onBack={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Message à l/), { target: { value: texte } });
    fireEvent.click(screen.getByTitle('Envoyer'));
    fireEvent.click(await screen.findByRole('button', { name: "Confirmer l'appel" }));
    await act(async () => {});
    expect(agents.streamAgentSpawn).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Passer à Mistral Large 4.0' }));
    await waitFor(() => expect(agents.streamAgentSpawn).toHaveBeenCalledTimes(1));
    expect(vi.mocked(agents.streamAgentSpawn).mock.calls[0][1]).toBe(texte);
    expect(vi.mocked(agents.streamAgentSpawn).mock.calls[0][3]).toBe('mistral::' + large);
    expect(localStorage.getItem('therese-agent-model')).toBe(large);
    if (provider === 'openai') {
      expect(api.setLLMConfig).not.toHaveBeenCalled();
      expect(api.setPreference).toHaveBeenCalledWith('choix_preversion_mistral_1', true, 'onboarding');
    } else {
      expect(api.setLLMConfig).toHaveBeenCalledWith('mistral', large, undefined, undefined, undefined, flash);
    }
  });
});

describe('Première délibération avec une préversion de Mistral', () => {
  const flash = 'mistral-5-0-flash';
  const nano = 'mistral-5-nano';
  const large = 'mistral-large-4-0';
  const question = 'Ouvrir un atelier le samedi ?';
  const contexte = 'Deux personnes seraient disponibles.';
  const roles = ORDRE_DES_CONSEILLERS;
  const lancer = vi.fn();
  const offres = vi.mocked(api.getFournisseursDuBoard);
  let synthese: string;
  let lu: boolean;

  function destinations() {
    return {
      disponibles: [
        { fournisseur: 'mistral', modele: flash, modeles: [flash, nano, large, 'mistral-medium-3-5']
          .map(id => ({ id, nom: id, tarif_connu: true })) },
        { fournisseur: 'openai', modele: 'gpt-6' },
      ],
      historiques: {},
      par_defaut: Object.fromEntries(roles.map(role => [role, 'openai'])),
      synthese: synthese === 'gpt-6' ? 'openai' : 'mistral',
      synthese_modele: synthese,
      tarif_large_usd_par_million: lu ? { entree: 0.70, sortie: 2.10 } : null,
    };
  }

  const cartePour = (demande: api.BoardRequest) => ({
    mode: 'cloud' as const, empreinte: 'carte', categories: [...categoriesDebat], appels_max: 25 as const,
    plafond_usd: 3, recherche_web: false,
    participants: ['therese', ...roles].map((id, place) => {
      const fournisseur = id === 'therese' ? destinations().synthese : demande.fournisseurs![id];
      const modele = id === 'therese' ? synthese : demande.modeles?.[id] ?? (fournisseur === 'mistral' ? flash : 'gpt-6');
      return { id, place, personnage: id, modele, fournisseur, tarif_connu: true, present: true, couleur: '' };
    }),
  });
  const preparer = vi.fn(async (demande: api.BoardRequest) => cartePour(demande));

  beforeEach(() => {
    installLocalStorageStub();
    vi.clearAllMocks();
    isolation.mockReturnValue('unchanged');
    synchro.mockResolvedValue([]);
    statut.mockResolvedValue({ completed: true, completed_at: null });
    vi.mocked(api.getStats).mockResolvedValue({ data_dir: '/profils/test' } as Awaited<ReturnType<typeof api.getStats>>);
    vi.mocked(api.getOllamaStatus).mockResolvedValue({ available: true, base_url: '', error: null,
      models: [{ name: 'local:3b', size: 2e9, modified_at: null, digest: null }] });
    synthese = 'gpt-6';
    lu = false;
    offres.mockImplementation(async () => destinations());
    const profil = () => ({
      provider: synthese === 'gpt-6' ? 'openai' as const : 'mistral' as const,
      model: synthese, available_models: [], choix_mistral_fait: lu,
    });
    vi.mocked(api.getLLMConfig).mockImplementation(async () => profil());
    vi.mocked(api.setLLMConfig).mockImplementation(async (_f, cible) => {
      synthese = cible;
      lu = true;
      return profil();
    });
    vi.mocked(api.setPreference).mockImplementation(async () => { lu = true; });
  });

  async function ouvrir(fournisseurs: Record<string, string> = {}, auDemarrage = false) {
    localStorage.setItem(CLE_DU_CHOIX, JSON.stringify(fournisseurs));
    if (auDemarrage) statut.mockResolvedValue({ completed: true, completed_at: null, preversion_mistral: synthese });
    render(<App />);
    await screen.findByTestId('canevas-double');
    if (auDemarrage) {
      fireEvent.click(await screen.findByText('Passer à Mistral Large 4.0'));
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    }
    render(<BoardWorkspaceCanvas resource={{ status: 'ready', data: { advisors: [], decisions: [] }, error: null }}
      decisionResource={null} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      run={{ status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
        advisors: {}, synthesis: null, decisionId: null, error: null }}
      onStart={lancer} preparerDebat={preparer} onCancel={vi.fn()} onReset={vi.fn()} />);
    await screen.findByLabelText('Le Stratège');
    fireEvent.change(screen.getByLabelText('Question stratégique'), { target: { value: question } });
    fireEvent.change(screen.getByLabelText('Contexte du Board'), { target: { value: contexte } });
  }

  async function demander(debat = false) {
    fireEvent.click(screen.getByText(debat ? 'Préparer le débat' : 'Préparer la délibération'));
    await act(async () => {});
  }

  it('un seul conseiller, fermer reporte le choix et garde les deux champs, continuer vaut aussi pour le débat', async () => {
    await ouvrir({ visionary: 'mistral' });
    await demander(true);
    expect(preparer).not.toHaveBeenCalled();
    const boite = screen.getByRole('dialog', { name: 'Avant ta première demande' });
    expect(boite).toHaveAccessibleDescription(/même si tu as refusé l’entraînement.*au lieu d’un demi-centime/);
    fireEvent.keyDown(boite, { key: 'Escape' });
    await waitFor(() => expect(screen.getByLabelText('Question stratégique')).toBeEnabled());
    expect(screen.getByLabelText('Question stratégique')).toHaveValue(question);
    expect(screen.getByLabelText('Contexte du Board')).toHaveValue(contexte);
    expect(api.setPreference).not.toHaveBeenCalled();
    expect(lancer).not.toHaveBeenCalled();
    await demander();
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    fireEvent.click(screen.getByText('Continuer avec 5 Flash'));
    expect(await screen.findByTestId('board-confirmation')).toHaveTextContent(flash);
    expect(api.setLLMConfig).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText('Annuler'));
    await demander(true);
    expect(preparer).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.setPreference).toHaveBeenCalledTimes(1);
    expect(api.setPreference).toHaveBeenCalledWith('choix_preversion_mistral_1', true, 'onboarding');
    expect(lancer).not.toHaveBeenCalled();
  });

  it.each([true, false])('Large remplace toutes les préversions et seulement elles, débat %s', async debat => {
    localStorage.setItem(CLE_DES_MODELES, JSON.stringify({
      devil: { fournisseur: 'mistral', modele: nano },
      visionary: { fournisseur: 'mistral', modele: 'mistral-medium-3-5' },
    }));
    await ouvrir({ analyst: 'mistral', devil: 'mistral', visionary: 'mistral' });
    await demander(debat);
    expect(preparer).not.toHaveBeenCalled();
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    fireEvent.click(screen.getByText('Passer à Mistral Large 4.0'));
    const carte = await screen.findByTestId(debat ? 'debat-confirmation' : 'board-confirmation');
    expect(carte).toHaveTextContent(large);
    expect(carte).not.toHaveTextContent(/mistral-5/);
    expect(carte).toHaveTextContent('mistral-medium-3-5');
    expect(carte).toHaveTextContent(/0,70\s*\$.*2,10\s*\$.*million de jetons/);
    expect(api.setLLMConfig).not.toHaveBeenCalled();
    expect(lancer).not.toHaveBeenCalled();
    const attendu = expect.objectContaining({ question, context: contexte,
      modeles: { analyst: large, devil: large, visionary: 'mistral-medium-3-5' },
      fournisseurs: expect.objectContaining({ strategist: 'openai', pragmatic: 'openai' }) });
    if (debat) expect(preparer).toHaveBeenCalledWith(attendu);
    fireEvent.click(screen.getByText('Confirmer et lancer'));
    expect(lancer).toHaveBeenCalledTimes(1);
    expect(lancer.mock.calls[0][0]).toEqual(attendu);
    expect(JSON.parse(localStorage.getItem(CLE_DES_MODELES)!).devil.modele).toBe(large);
  });

  it('la synthèse seule attend et la nouvelle carte reprend le service réellement enregistré', async () => {
    synthese = flash;
    await ouvrir();
    await demander();
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    fireEvent.click(screen.getByText('Passer à Mistral Large 4.0'));
    const carte = await screen.findByTestId('board-confirmation');
    expect(carte).toHaveTextContent('Synthèse par Mistral · ' + large);
    expect(carte).toHaveTextContent(/0,70\s*\$.*2,10\s*\$/);
    expect(api.setLLMConfig).toHaveBeenCalledWith('mistral', large, undefined, undefined, undefined, flash);
    expect(lancer).not.toHaveBeenCalled();
  });

  it('le clic sur Large au démarrage couvre aussi les conseillers et garde les autres choix du poste', async () => {
    synthese = flash;
    offres.mockImplementation(async () => ({
      ...destinations(), par_defaut: Object.fromEntries(roles.map(role => [role, 'mistral'])),
    }));
    localStorage.setItem(CLE_DES_MODELES, JSON.stringify({
      analyst: { fournisseur: 'mistral', modele: nano },
      devil: { fournisseur: 'mistral', modele: 'mistral-medium-3-5' },
    }));
    await ouvrir({ analyst: 'mistral', devil: 'mistral', pragmatic: 'openai' }, true);
    await demander(true);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(preparer).toHaveBeenCalledWith(expect.objectContaining({
      modeles: { analyst: large, strategist: large, devil: 'mistral-medium-3-5', visionary: large },
      fournisseurs: expect.objectContaining({ pragmatic: 'openai' }),
    }));
    expect(api.setLLMConfig).toHaveBeenCalledTimes(1);
    expect(lancer).not.toHaveBeenCalled();
  });

  it('si la relecture rapporte encore Flash, aucune carte ne prétend avoir basculé sur Large', async () => {
    synthese = flash;
    offres.mockResolvedValue(destinations());
    await ouvrir({ analyst: 'mistral' });
    await demander(true);
    fireEvent.click(screen.getByText('Passer à Mistral Large 4.0'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/vérifi/);
    expect(screen.getByLabelText('Question stratégique')).toHaveValue(question);
    expect(preparer).not.toHaveBeenCalled();
    expect(lancer).not.toHaveBeenCalled();
  });

  it('un changement de modèle après préparation rend la carte caduque avant le clic', async () => {
    await ouvrir();
    await demander();
    expect(screen.getByTestId('board-confirmation')).toBeVisible();
    synthese = flash;
    await act(async () => { window.dispatchEvent(new Event('therese:llm-config-changed')); });
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    await demander();
    expect(screen.getByText('Continuer avec 5 Flash')).toBeVisible();
    expect(lancer).not.toHaveBeenCalled();
  });

  it('un changement de synthèse pendant la préparation ne laisse pas lancer une préversion imprévue', async () => {
    await ouvrir();
    preparer.mockImplementationOnce(async demande => {
      synthese = flash;
      return cartePour(demande);
    });
    await demander(true);
    expect(screen.queryByText('Confirmer et lancer')).toBeNull();
    expect(screen.getByLabelText('Question stratégique')).toHaveValue(question);
    await demander(true);
    expect(screen.getByText('Continuer avec 5 Flash')).toBeVisible();
    expect(lancer).not.toHaveBeenCalled();
  });

  it('un modèle de synthèse Mistral illisible ne donne pas le droit de lancer', async () => {
    await ouvrir();
    offres.mockResolvedValue({ ...destinations(), synthese: 'mistral', synthese_modele: null });
    await demander();
    expect(screen.queryByText('Confirmer et lancer')).toBeNull();
    expect(screen.getByRole('alert')).toHaveTextContent(/vérifier les modèles/);
    expect(lancer).not.toHaveBeenCalled();
  });

  it('si les destinations deviennent illisibles, réessayer garde la question et retrouve le choix', async () => {
    await ouvrir({ strategist: 'mistral' });
    offres.mockRejectedValueOnce(new Error('Lecture interrompue'));
    await demander(true);
    expect(preparer).not.toHaveBeenCalled();
    expect(screen.getByText(/Les clés saisies n’ont pas pu être lues/)).not.toHaveTextContent('le moteur choisira');
    expect(screen.getByLabelText('Question stratégique')).toHaveValue(question);
    await demander(true);
    expect(screen.getByText('Continuer avec 5 Flash')).toBeVisible();
    expect(preparer).not.toHaveBeenCalled();
  });

  it('un clic sur Large et une nouvelle préparation conservent le tarif sans figer les fournisseurs par défaut', async () => {
    synthese = flash;
    offres.mockImplementation(async () => ({
      ...destinations(), par_defaut: Object.fromEntries(roles.map(role => [role, 'mistral'])),
    }));
    await ouvrir();
    await demander();
    const bouton = screen.getByText('Passer à Mistral Large 4.0');
    fireEvent.click(bouton);
    fireEvent.click(bouton);
    fireEvent.click(await screen.findByText('Annuler'));
    await demander(true);
    expect(screen.getByTestId('debat-confirmation')).toHaveTextContent(/0,70\s*\$.*2,10\s*\$/);
    expect(JSON.parse(localStorage.getItem(CLE_DU_CHOIX)!)).toEqual({});
    expect(api.setLLMConfig).toHaveBeenCalledTimes(1);
    expect(lancer).not.toHaveBeenCalled();
  });

  it.each([true, false])('aucune préversion utilisée, mode local %s', async local => {
    if (local) synthese = flash;
    await ouvrir(local ? { analyst: 'mistral' } : {});
    if (local) fireEvent.click(screen.getByRole('radio', { name: /Souverain/ }));
    await demander();
    expect(screen.getByTestId('board-confirmation')).toHaveTextContent(local ? 'Ollama local' : 'gpt-6');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.getLLMConfig).not.toHaveBeenCalledWith({ sansCatalogue: true });
    expect(lancer).not.toHaveBeenCalled();
  });
});
