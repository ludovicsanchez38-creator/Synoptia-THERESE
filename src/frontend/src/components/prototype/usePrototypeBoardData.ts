import { useCallback, useEffect, useRef, useState } from 'react';
import { annulerDeliberation } from '../board/annulerDeliberation';
import {
  arreterDebat,
  fluxDebat,
  intervenirDebat,
  lancerDebat,
  type PreparationDebat,
  getBoardDecision,
  listAdvisors,
  listBoardDecisions,
  streamDeliberation,
  type AdvisorInfo,
  type AdvisorRole,
  type BoardDecisionDetail,
  type BoardDecisionResponse,
  type BoardMode,
  type BoardRequest,
  type BoardSynthesis,
  type CoutAvis,
  type EvenementDebat,
} from '../../services/api/board';
import { retirerAccordDebat, signalerAccordDebat } from './accordTemporaire';
import { suivreFilDebat } from './suivreFilDebat';
import { etapesDebat, finsDebat } from './filDebat';
import type { CommandesDebat } from './VueDebat';
import type { ReadResource } from './usePrototypeReadData';
import { hasCloudConsent } from '../../lib/consent';

export interface PrototypeAdvisorState extends CoutAvis {
  role: AdvisorRole;
  name: string;
  provider?: string;
  /** 0.91 (17 quindecies) : le modèle interrogé, quand le moteur le dit. */
  model?: string | null;
  content: string;
  isRunning: boolean;
  isComplete: boolean;
}

export interface BoardWorkspaceData {
  decisions: BoardDecisionResponse[];
  advisors: AdvisorInfo[];
}

export type BoardRunStatus = 'idle' | 'running' | 'complete' | 'error' | 'persistence_error' | 'cancelled';

export interface BoardRunState {
  debat?: CommandesDebat & { fil: EvenementDebat[] };
  status: BoardRunStatus;
  question: string;
  context: string;
  mode: BoardMode;
  phase: string;
  isSearchingWeb: boolean;
  webSearchMessage?: string | null;
  advisors: Record<string, PrototypeAdvisorState>;
  synthesis: BoardSynthesis | null;
  synthesisUsage?: BoardDecisionDetail['synthesis_usage'];
  decisionId: string | null;
  error: string | null;
}

type SourceDebat =
  | { demande: BoardRequest; carte: PreparationDebat }
  | { reprise: BoardDecisionResponse; mode: BoardMode };

const idleRun: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '',
  isSearchingWeb: false, webSearchMessage: null, advisors: {}, synthesis: null, decisionId: null, error: null,
};

export function usePrototypeBoardData(enabled = true) {
  const [resource, setResource] = useState<ReadResource<BoardWorkspaceData>>({
    status: 'loading', data: null, error: null,
  });
  const [decisionResource, setDecisionResource] = useState<ReadResource<BoardDecisionDetail> | null>(null);
  const [run, setRun] = useState<BoardRunState>(idleRun);
  const historyRequestId = useRef(0);
  const detailRequestId = useRef(0);
  const selectedDecisionId = useRef<string | null>(null);
  const abortController = useRef<AbortController | null>(null);
  // 0.47 : identifiant du ProcessingTask, reçu en premier événement SSE -
  // c'est lui que vise le bouton Annuler (chemin canonique).
  const processingTaskId = useRef<string | null>(null);
  const running = useRef(false);

  const chargerHistorique = useCallback(async () => {
    const activeRequest = ++historyRequestId.current;
    setResource({ status: 'loading', data: null, error: null });
    try {
      const [decisions, advisors] = await Promise.all([
        listBoardDecisions(30),
        listAdvisors(),
      ]);
      if (activeRequest !== historyRequestId.current) return;
      setResource({ status: 'ready', data: { decisions, advisors }, error: null });
      return decisions.find(d => d.debat && d.raison === null);
    } catch {
      if (activeRequest !== historyRequestId.current) return;
      setResource({
        status: 'error', data: null,
        error: 'Impossible de charger l’historique du Board pour le moment.',
      });
    }
  }, []);

  const openDecision = useCallback(async (decisionId: string) => {
    selectedDecisionId.current = decisionId;
    const activeRequest = ++detailRequestId.current;
    setDecisionResource({ status: 'loading', data: null, error: null });
    try {
      const decision = await getBoardDecision(decisionId);
      if (activeRequest !== detailRequestId.current) return;
      setDecisionResource({ status: 'ready', data: decision, error: null });
    } catch {
      if (activeRequest !== detailRequestId.current) return;
      setDecisionResource({
        status: 'error', data: null,
        error: 'Impossible de charger cette décision du Board.',
      });
    }
  }, []);

  const retryDecision = useCallback(async () => {
    if (selectedDecisionId.current) await openDecision(selectedDecisionId.current);
  }, [openDecision]);

  const suivreDebat = useCallback(async (source: SourceDebat) => {
    running.current = true;
    const controller = new AbortController();
    abortController.current = controller;
    processingTaskId.current = null;
    const { signal } = controller;
    function liberer() {
      if (abortController.current === controller) {
        running.current = false;
        abortController.current = null;
      }
    }

    const reprise = 'reprise' in source;
    let id: string;
    try {
      id = reprise
        ? source.reprise.id
        : (await lancerDebat(source.demande, source.carte)).debat_id;
    } catch (e) {
      liberer();
      throw e; // Le formulaire reste monté avec la question et les choix.
    }
    if (signal.aborted) return;

    const { question, context } = reprise ? source.reprise : source.demande;
    const mode = reprise ? source.mode : source.carte.mode;
    if (mode === 'cloud') {
      signalerAccordDebat(id, reprise ? source.reprise.created_at : undefined);
      signal.addEventListener('abort', () => retirerAccordDebat(id), { once: true });
    }
    let recevoir: (e: EvenementDebat) => void;
    const commandes: CommandesDebat = {
      intervenir: async texte => recevoir(await intervenirDebat(id, texte)),
      arreter: async () => { await arreterDebat(id); },
    };
    setRun({
      ...idleRun, question, context: context ?? '', mode,
      status: 'running', phase: reprise ? 'Reprise du débat' : 'Ouverture du débat',
      decisionId: id, debat: { ...commandes, fil: [] },
    });

    // Masquer le volet ne démonte pas ce lecteur. Seule la fin envoyée
    // par le moteur confirme l’arrêt, même après un clic sur Arrêter.
    void suivreFilDebat({
      signal,
      flux: apres => fluxDebat(id, apres, signal),
      auRaccord: accepter => { recevoir = accepter; },
      publier: fil => {
        const dernier = fil[fil.length - 1];
        const fin = dernier.type === 'fin';
        setRun(avant => ({
          ...avant, debat: { ...commandes, fil }, error: null, status: fin ? 'complete' : 'running',
          phase: fin ? finsDebat[dernier.raison] : 'tour' in dernier ? etapesDebat[dernier.tour] : avant.phase,
          synthesis: dernier.type === 'parole' && dernier.synthese ? dernier.synthese : avant.synthesis,
        }));
        if (fin) {
          retirerAccordDebat(id);
          liberer();
          void chargerHistorique();
        }
      },
      coupure: () => setRun(avant => ({ ...avant, error: 'Connexion interrompue. Reprise du débat en cours…' })),
    }).catch(e => {
      if (signal.aborted) return;
      retirerAccordDebat(id);
      liberer();
      setRun(avant => ({
        ...avant, status: 'error', phase: 'Lecture interrompue',
        error: e instanceof Error ? e.message : 'Impossible de relire ce débat.',
      }));
    });
  }, [chargerHistorique]);

  const refresh = useCallback(async () => {
    const reprise = await chargerHistorique();
    // Une fenêtre rechargée a perdu son lecteur. Le moteur garde le débat
    // et ses accords. Une simple réouverture du volet garde aussi le lecteur.
    if (!reprise || running.current) return;
    const { mode } = reprise;
    if (mode === 'cloud' || mode === 'sovereign') await suivreDebat({ reprise, mode });
  }, [chargerHistorique, suivreDebat]);

  const startDeliberation = useCallback(async (request: BoardRequest, carte?: PreparationDebat) => {
    if (running.current) return;
    if (request.question.trim().length < 10) {
      setRun((current) => ({
        ...current,
        status: 'error',
        phase: 'Question incomplète',
        error: 'La question doit contenir au moins 10 caractères.',
      }));
      return;
    }
    if (carte) return suivreDebat({ demande: request, carte });
    if ((request.mode || 'cloud') === 'cloud' && !hasCloudConsent('llm', 'board')) {
      setRun((current) => ({
        ...current,
        status: 'error',
        phase: 'Consentement requis',
        error: 'Le transfert cloud doit être confirmé avant de lancer le Board.',
      }));
      return;
    }
    running.current = true;
    const controller = new AbortController();
    abortController.current = controller;
    processingTaskId.current = null;
    let receivedDone = false;
    let receivedCancelled = false;
    setRun({
      ...idleRun,
      status: 'running',
      question: request.question.trim(),
      context: request.context?.trim() || '',
      mode: request.mode || 'cloud',
      phase: request.mode === 'sovereign' ? 'Démarrage du Board souverain' : 'Préparation de la recherche web',
    });

    try {
      for await (const chunk of streamDeliberation(request, controller.signal)) {
        if (controller.signal.aborted) break;
        const releves = chunk.releves;
        if (releves && (chunk.type === 'cancelled' || chunk.type === 'error')) {
          setRun((current) => {
            const advisors = { ...current.advisors };
            for (const [role, mesure] of Object.entries(releves)) {
              if (advisors[role]) advisors[role] = { ...advisors[role], ...mesure, isRunning: false };
            }
            return { ...current, advisors, synthesisUsage: releves.synthesis ?? current.synthesisUsage };
          });
        }
        if (chunk.type === 'task') {
          processingTaskId.current = chunk.content || null;
        } else if (chunk.type === 'cancelled') {
          // Second panel de revue : sans ce drapeau, le post-loop écrasait
          // « annulée » en « erreur » pour toute annulation externe.
          receivedCancelled = true;
          setRun((current) => ({ ...current, status: 'cancelled', phase: 'Délibération annulée', error: null }));
          break;
        } else if (chunk.type === 'web_search_start') {
          setRun((current) => ({ ...current, isSearchingWeb: true, webSearchMessage: null, phase: 'Recherche web en cours' }));
        } else if (chunk.type === 'web_search_done') {
          setRun((current) => ({ ...current, isSearchingWeb: false, webSearchMessage: chunk.content || null, phase: 'Consultation des conseillers' }));
        } else if (chunk.type === 'advisor_start' && chunk.role) {
          setRun((current) => ({
            ...current,
            phase: 'Consultation des conseillers',
            advisors: {
              ...current.advisors,
              [chunk.role!]: {
                role: chunk.role!, name: chunk.name || chunk.role!, provider: chunk.provider,
                model: chunk.model ?? null,
                content: '', isRunning: true, isComplete: false,
              },
            },
          }));
        } else if (chunk.type === 'advisor_chunk' && chunk.role) {
          setRun((current) => {
            const advisor = current.advisors[chunk.role!];
            if (!advisor) return current;
            return {
              ...current,
              advisors: {
                ...current.advisors,
                [chunk.role!]: { ...advisor, content: advisor.content + chunk.content },
              },
            };
          });
        } else if (chunk.type === 'advisor_done' && chunk.role) {
          setRun((current) => {
            const advisor = current.advisors[chunk.role!];
            if (!advisor) return current;
            return {
              ...current,
              advisors: {
                ...current.advisors,
                [chunk.role!]: {
                  ...advisor, isRunning: false, isComplete: true,
                  cost_eur: chunk.cost_eur, tarif_connu: chunk.tarif_connu,
                },
              },
            };
          });
        } else if (chunk.type === 'synthesis_start') {
          setRun((current) => ({ ...current, phase: 'Synthèse en cours' }));
        } else if (chunk.type === 'synthesis_chunk') {
          try {
            const synthesis = JSON.parse(chunk.content) as BoardSynthesis;
            setRun((current) => ({
              ...current,
              synthesis,
              synthesisUsage: {
                provider: chunk.provider, model: chunk.model ?? undefined, local: chunk.local,
                cost_eur: chunk.cost_eur, tarif_connu: chunk.tarif_connu,
              },
            }));
          } catch {
            setRun((current) => ({ ...current, status: 'error', error: 'La synthèse reçue est illisible.' }));
            controller.abort();
            return;
          }
        } else if (chunk.type === 'done') {
          receivedDone = true;
          const decisionId = chunk.content || null;
          if (!decisionId) {
            setRun((current) => ({
              ...current,
              status: 'persistence_error',
              phase: 'Sauvegarde non vérifiable',
              error: 'Le Board n’a pas retourné d’identifiant de décision.',
            }));
            return;
          }
          try {
            selectedDecisionId.current = decisionId;
            const activeRequest = ++detailRequestId.current;
            const decision = await getBoardDecision(decisionId);
            if (activeRequest !== detailRequestId.current) return;
            setDecisionResource({ status: 'ready', data: decision, error: null });
            await refresh();
            setRun((current) => ({
              ...current,
              status: 'complete',
              phase: 'Délibération terminée et sauvegarde vérifiée',
              decisionId,
            }));
          } catch {
            setDecisionResource({
              status: 'error', data: null,
              error: 'La décision annoncée est introuvable dans l’historique local.',
            });
            setRun((current) => ({
              ...current,
              status: 'persistence_error',
              phase: 'Sauvegarde non vérifiable',
              decisionId,
              error: 'Le résultat a été reçu, mais sa sauvegarde locale n’a pas pu être vérifiée.',
            }));
          }
          return;
        } else if (chunk.type === 'error') {
          setRun((current) => ({ ...current, status: 'error', phase: 'Délibération interrompue', error: chunk.content || 'Le Board a rencontré une erreur.' }));
          return;
        }
      }

      if (controller.signal.aborted) {
        setRun((current) => ({ ...current, status: 'cancelled', phase: 'Délibération annulée', error: null }));
      } else if (!receivedDone && !receivedCancelled) {
        setRun((current) => ({ ...current, status: 'error', phase: 'Flux interrompu', error: 'La délibération s’est interrompue avant sa sauvegarde.' }));
      }
    } catch (error) {
      if (controller.signal.aborted || (error instanceof DOMException && error.name === 'AbortError')) {
        setRun((current) => ({ ...current, status: 'cancelled', phase: 'Délibération annulée', error: null }));
      } else {
        setRun((current) => ({ ...current, status: 'error', phase: 'Délibération interrompue', error: 'Impossible de terminer la délibération.' }));
      }
    } finally {
      if (abortController.current === controller) abortController.current = null;
      running.current = false;
    }
  }, [suivreDebat, refresh]);

  const cancelDeliberation = useCallback(() => {
    // Une réponse tardive ne doit pas couper la délibération suivante.
    const controller = abortController.current;
    void annulerDeliberation(processingTaskId.current, () => controller?.abort(), true);
  }, []);

  const resetRun = useCallback(() => {
    if (running.current) return;
    setRun({ ...idleRun });
  }, []);

  useEffect(() => {
    if (enabled) void refresh();
  }, [enabled, refresh]);

  useEffect(() => () => {
      historyRequestId.current += 1;
      detailRequestId.current += 1;
      abortController.current?.abort();
      abortController.current = null;
      running.current = false;
  }, []);

  return {
    resource,
    decisionResource,
    run,
    refresh,
    openDecision,
    retryDecision,
    startDeliberation,
    cancelDeliberation,
    resetRun,
  };
}
