/**
 * THERESE v2 - Agent Session
 *
 * Chat streaming avec un agent spawne.
 * Header : bouton retour + icone agent + nom + badge modele LLM.
 * Messages en streaming SSE depuis POST /api/agents/spawn.
 * Input textarea + bouton envoyer pour les follow-up.
 * Tool calls visibles inline (icone outil + nom + resultat collapsible).
 */

import React, { useState, useRef, useEffect, useCallback } from "react";
import { preversionMistral } from "../../lib/catalogueModeles";
import { avantDemandeInteractive, DemandeReportee } from "../../lib/demandeInteractive";
import { pushEscapeHandler } from "../../lib/escapeStack";
import {
  ArrowLeft,
  Send,
  Square,
  Wrench,
  ChevronDown,
  ChevronRight,
  Bot,
  BarChart3,
  CalendarDays,
  Code2,
  Palette,
  PenLine,
  Search,
  User,
  type LucideIcon,
} from "../../lib/icones";
import { motion, AnimatePresence } from "framer-motion";
import { getAgentConsent, getAgentProfiles, streamAgentSpawn } from "../../services/api/agents";
import type { SpawnAgentStreamChunk, AgentProfile, AgentConsent } from "../../services/api/agents";
import { Button } from "../ui/Button";
import { Textarea } from "../ui/Textarea";
import { Alerte } from "../ui/Alerte";
import { Etiquette } from "../ui/Etiquette";
import { CloudConsentDialog } from "../shared/CloudConsentDialog";
import { grantCloudConsent, responseDataCategories } from "../../lib/consent";
import { AccordNonEnregistre, ApiError, viderLesAccords } from "../../services/api/core";
import { libelleDuFournisseur } from "../../lib/libellesFournisseurs";

const DONNEES_AGENT = [...responseDataCategories(),
  'consignes de l’agent', 'contenu des fichiers lus par ses outils, renvoyé aux étapes suivantes'];

// ============================================================
// Types
// ============================================================

interface AgentSessionMessage {
  id: string;
  role: "user" | "assistant" | "tool_call" | "tool_result" | "error";
  content: string;
  toolName?: string;
  toolArgs?: Record<string, unknown>;
  toolResult?: string;
  isStreaming?: boolean;
}

/**
 * Couleurs par profil.
 *
 * B-296 : `accent` et `bordure` sont ECRITS EN TOUTES LETTRES, jamais composes
 * a l'execution. Tailwind 4 ne genere que les classes qu'il lit litteralement
 * dans les sources : `${colors.accent}/80`, assemble au rendu, n'apparaissait
 * nulle part et cinq profils sur six affichaient la mention « <nom> reflechit »
 * dans la couleur de texte par defaut au lieu de leur accent.
 *
 * L'attenuation a 80 % n'a PAS ete retablie en classe litterale : composee sur
 * le fond clair de référence elle donne 4,42:1 pour le cyan comme pour le vert,
 * sous les 4,5:1 qu'exige RULES-DESIGN section 1.2 pour du texte de 12 px ; et
 * pour le profil inconnu, une opacite sur le jeton de texte secondaire tombe
 * sous une regle deja testee par opaciteSurLeTexte.test.ts. La mention porte
 * donc l'accent plein, comme le nom du profil juste au-dessus : de 6,9:1 a
 * 11,1:1 selon le profil et le theme.
 */
const COLOR_MAP: Record<string, { accent: string; bordure: string; bg: string }> = {
  cyan: {
    accent: "text-agent-cyan",
    bordure: "border-l-agent-cyan",
    bg: "bg-agent-cyan/10",
  },
  magenta: {
    accent: "text-agent-magenta",
    bordure: "border-l-agent-magenta",
    bg: "bg-agent-magenta/10",
  },
  blue: {
    accent: "text-agent-blue",
    bordure: "border-l-agent-blue",
    bg: "bg-agent-blue/10",
  },
  green: {
    accent: "text-agent-green",
    bordure: "border-l-agent-green",
    bg: "bg-agent-green/10",
  },
  purple: {
    accent: "text-agent-purple",
    bordure: "border-l-agent-purple",
    bg: "bg-agent-purple/10",
  },
  amber: {
    accent: "text-agent-amber",
    bordure: "border-l-agent-amber",
    bg: "bg-agent-amber/10",
  },
};

const DEFAULT_COLOR = {
  accent: "text-text-muted",
  bordure: "border-l-border",
  bg: "bg-surface-2",
};

/** Profils par defaut (identiques a AgentCatalog) */
/** B-827 : avatars en icônes SVG (charte), plus d'emoji ; repli sur Bot. */
const ICONES_PROFILS: Record<string, LucideIcon> = {
  researcher: Search,
  writer: PenLine,
  analyst: BarChart3,
  planner: CalendarDays,
  coder: Code2,
  creative: Palette,
};

const PROFILE_MAP: Record<string, AgentProfile> = {
  researcher: {
    id: "researcher",
    name: "Chercheur Web",
    description: "Recherche, synthese et veille sur le web",
    icon: "\uD83D\uDD0D",
    color: "cyan",
    tools: ["web_search", "read_file", "write_file"],
    default_model: "claude-sonnet-4-6",
  },
  writer: {
    id: "writer",
    name: "Redacteur",
    description: "Redaction, reformulation et correction de textes",
    icon: "\u270D\uFE0F",
    color: "magenta",
    tools: ["read_file", "write_file"],
    default_model: "claude-sonnet-4-6",
  },
  analyst: {
    id: "analyst",
    name: "Analyste",
    description: "Analyse de données, code et documents",
    icon: "\uD83D\uDCCA",
    color: "blue",
    tools: ["read_file", "search_codebase", "run_command"],
    default_model: "claude-sonnet-4-6",
  },
  planner: {
    id: "planner",
    name: "Planificateur",
    description: "Organisation, planning et suivi de projets",
    icon: "\uD83D\uDCC5",
    color: "green",
    tools: ["read_file", "write_file"],
    default_model: "claude-sonnet-4-6",
  },
  coder: {
    id: "coder",
    name: "Codeur",
    description: "Developpement, debug et refactoring",
    icon: "\uD83D\uDCBB",
    color: "purple",
    tools: ["read_file", "write_file", "search_codebase", "run_command", "git_status"],
    default_model: "claude-sonnet-4-6",
  },
  creative: {
    id: "creative",
    name: "Creatif",
    description: "Brainstorming, ideation et contenus visuels",
    icon: "\uD83C\uDFA8",
    color: "amber",
    tools: ["web_search", "write_file"],
    default_model: "claude-sonnet-4-6",
  },
};

// ============================================================
// Sub-components
// ============================================================

/** Tool call collapsible */
function ToolCallBlock({
  toolName,
  toolResult,
}: {
  toolName: string;
  toolResult?: string;
}) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="mx-3 my-1.5 rounded-md border border-border bg-surface-2">
      <Button
        type="button"
        variant="ghost"
        onClick={() => setExpanded(!expanded)}
        className="h-auto w-full justify-start gap-2 rounded-sm px-3 py-1.5 text-left text-text-muted"
      >
        <Wrench size={12} className="flex-shrink-0 text-agent-amber/70" />
        <span className="flex-1 truncate font-medium">{toolName}</span>
        {toolResult && (
          expanded ? (
            <ChevronDown size={12} className="flex-shrink-0 text-text-muted" />
          ) : (
            <ChevronRight size={12} className="flex-shrink-0 text-text-muted" />
          )
        )}
      </Button>
      <AnimatePresence>
        {expanded && toolResult && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="overflow-hidden"
          >
            <pre className="border-t border-border px-3 py-2 text-xs leading-relaxed text-text-muted overflow-x-auto max-h-40 overflow-y-auto">
              {toolResult}
            </pre>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

// ============================================================
// Main component
// ============================================================

interface Props {
  profileId: string;
  model?: string;
  onBack: () => void;
}

let _sessionMsgCounter = 0;
function genMsgId(): string {
  return `amsg-${Date.now()}-${++_sessionMsgCounter}`;
}

export function AgentSession({ profileId, model, onBack }: Props) {
  // B-393 : les outils annoncés dans la carte de consentement viennent du
  // serveur (déjà filtrés), la table locale ne sert que de repli d'affichage.
  const [serverProfile, setServerProfile] = useState<AgentProfile | null>(null);
  const [profilCharge, setProfilCharge] = useState(false);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const profils = await getAgentProfiles();
        if (cancelled) return;
        const trouve = profils.find((p) => p.id === profileId);
        if (trouve) setServerProfile(trouve);
      } catch {
        /* repli sur la table locale */
      } finally {
        if (!cancelled) setProfilCharge(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [profileId]);
  const profile = serverProfile ?? PROFILE_MAP[profileId];
  // B-522 : un profil inconnu du client ET du serveur rendait un écran muet.
  const profilIntrouvable = profilCharge && !profile;
  const colors = COLOR_MAP[profile?.color || ""] || DEFAULT_COLOR;

  const [messages, setMessages] = useState<AgentSessionMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [inputValue, setInputValue] = useState("");
  const [activeModel, setActiveModel] = useState<string>(model || "");
  // B-777 : le modèle initial venait de la table locale, avant l'arrivée du profil
  // serveur ; il suit le serveur tant que ni l'appelant ni le flux ne l'ont fixé.
  const modeleFixeParLeFlux = useRef(false);
  useEffect(() => {
    if (model || modeleFixeParLeFlux.current) return;
    if (serverProfile?.default_model) setActiveModel(serverProfile.default_model);
  }, [serverProfile, model]);
  const [needsInitialPrompt, setNeedsInitialPrompt] = useState(true);
  const [pendingInstruction, setPendingInstruction] = useState<string | null>(null);
  // B-874 : la carte de confirmation contient les boutons de décision ; c'est un
  // alertdialog (comme au Board), et le focus y entre à son apparition.
  const [accordEnAttente, setAccordEnAttente] = useState<{ destination: AgentConsent; instruction: string; profil: string | null } | null>(null);
  const [accordOccupe, setAccordOccupe] = useState(false);
  const [erreurAccord, setErreurAccord] = useState<string | null>(null);
  const generationAccord = useRef(0);
  const enregistrementAccord = useRef(false);
  useEffect(() => () => { generationAccord.current++; }, []);
  const confirmationRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (pendingInstruction) confirmationRef.current?.focus();
  }, [pendingInstruction]);
  // B-896 : Échap vaut « Retour », fail-closed.
  useEffect(() => {
    if (!pendingInstruction) return;
    return pushEscapeHandler(() => {
      generationAccord.current++;
      setPendingInstruction(null);
      setAccordOccupe(false);
      setErreurAccord("La mission n’a pas démarré. Tu peux reprendre quand tu le souhaites.");
    });
  }, [pendingInstruction]);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Auto-scroll
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  // Focus input au montage
  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const handleStream = useCallback(
    async (instruction: string, modele: string) => {
      setIsStreaming(true);
      abortRef.current = new AbortController();

      // Ajouter le message utilisateur
      setMessages((prev) => [
        ...prev,
        {
          id: genMsgId(),
          role: "user",
          content: instruction,
        },
      ]);

      // ID du message assistant en cours de streaming
      const assistantId = genMsgId();
      setMessages((prev) => [
        ...prev,
        {
          id: assistantId,
          role: "assistant",
          content: "",
          isStreaming: true,
        },
      ]);

      try {
        for await (const chunk of streamAgentSpawn(
          profileId,
          instruction,
          abortRef.current.signal,
          modele,
        )) {
          handleChunk(chunk, assistantId);
        }
      } catch (e: unknown) {
        const err = e as { name?: string; message?: string };
        if (err.name !== "AbortError") {
          setMessages((prev) => [
            ...prev,
            {
              id: genMsgId(),
              role: "error",
              content: err.message || "Erreur de connexion au serveur",
            },
          ]);
        }
      } finally {
        // Terminer le streaming
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId ? { ...m, isStreaming: false } : m,
          ),
        );
        setIsStreaming(false);
      }
    },
    [profileId],
  );

  const handleChunk = (chunk: SpawnAgentStreamChunk, assistantId: string) => {
    switch (chunk.type) {
      case "agent_start":
        if (chunk.model) {
          modeleFixeParLeFlux.current = true;
          setActiveModel(chunk.model);
        }
        break;

      case "chunk":
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, content: m.content + chunk.content }
              : m,
          ),
        );
        break;

      case "tool_call":
        setMessages((prev) => [
          ...prev,
          {
            id: genMsgId(),
            role: "tool_call",
            content: "",
            toolName: chunk.tool_name || "outil",
            toolArgs: chunk.tool_args,
          },
        ]);
        break;

      case "tool_result":
        // Mettre a jour le dernier tool_call avec le resultat
        setMessages((prev) => {
          // B-832 : le résultat va au PREMIER appel du même outil encore sans
          // résultat (deux appels identiques dans un tour recevaient tous deux
          // le dernier résultat) ; repli sur le dernier appel du nom.
          let lastToolIdx = prev.findIndex(
            (m) => m.role === "tool_call" && m.toolName === chunk.tool_name && m.toolResult === undefined,
          );
          if (lastToolIdx < 0) {
            for (let i = prev.length - 1; i >= 0; i--) {
              if (prev[i].role === "tool_call" && prev[i].toolName === chunk.tool_name) {
                lastToolIdx = i;
                break;
              }
            }
          }
          if (lastToolIdx >= 0) {
            const updated = [...prev];
            updated[lastToolIdx] = {
              ...updated[lastToolIdx],
              toolResult: chunk.tool_result || chunk.content,
            };
            return updated;
          }
          return prev;
        });
        break;

      case "done":
        // Terminer le streaming du message assistant
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId ? { ...m, isStreaming: false } : m,
          ),
        );
        break;

      case "error":
        setMessages((prev) => [
          ...prev,
          {
            id: genMsgId(),
            role: "error",
            content: chunk.content || "Erreur inattendue",
          },
        ]);
        break;
    }
  };

  const handleSend = useCallback(() => {
    const trimmed = inputValue.trim();
    if (!trimmed || isStreaming) return;
    setPendingInstruction(trimmed);
  }, [inputValue, isStreaming]);

  const demarrer = useCallback((instruction: string, modele: string) => {
    setPendingInstruction(null);
    setAccordEnAttente(null);
    setInputValue("");
    setNeedsInitialPrompt(false);
    void handleStream(instruction, modele);
  }, [handleStream]);

  const annulerAccord = useCallback(() => {
    generationAccord.current++;
    setAccordEnAttente(null);
    setPendingInstruction(null);
    setAccordOccupe(false);
    setErreurAccord("La mission n’a pas démarré. Donne ton accord pour lancer cet agent.");
  }, []);
  useEffect(() => {
    if (accordEnAttente) return pushEscapeHandler(annulerAccord);
  }, [accordEnAttente, annulerAccord]);

  const confirmSend = useCallback(async () => {
    if (!pendingInstruction || !activeModel || accordOccupe) return;
    const generation = ++generationAccord.current;
    const profil = localStorage.getItem('therese:data-profile');
    setAccordOccupe(true);
    setErreurAccord(null);
    try {
      await viderLesAccords();
      const missionToujoursActive = () => {
        if (generation !== generationAccord.current) return false;
        if (profil !== localStorage.getItem('therese:data-profile')) throw new Error('Profil changé');
        return true;
      };
      let destination = await getAgentConsent(profileId, activeModel);
      if (!missionToujoursActive()) return;
      const modele = destination.model.replace(/^mistral::/, '');
      const preversion = preversionMistral(destination.provider, modele);
      if (preversion && avantDemandeInteractive) {
        const choisi = await avantDemandeInteractive(undefined, preversion);
        if (!missionToujoursActive()) return;
        if (choisi && choisi !== modele) {
          // Refaire la vérification des accords avec la destination réellement choisie.
          destination = await getAgentConsent(profileId, 'mistral::' + choisi);
          if (!missionToujoursActive()) return;
          if (destination.model !== 'mistral::' + choisi) throw new DemandeReportee();
          setActiveModel(destination.model);
          localStorage.setItem('therese-agent-model', choisi);
        }
      }
      if (destination.purposes.some(p => !destination.granted_purposes.includes(p))) {
        setAccordEnAttente({ destination, instruction: pendingInstruction, profil });
        setPendingInstruction(null);
      } else {
        demarrer(pendingInstruction, destination.model);
      }
    } catch (erreur) {
      if (generation === generationAccord.current) setErreurAccord(
        erreur instanceof DemandeReportee ? erreur.message :
        erreur instanceof Error && erreur.message === 'Profil changé'
          ? 'La mission n’a pas démarré. Le profil a changé. Reviens au profil concerné avant de réessayer.'
          : erreur instanceof AccordNonEnregistre
          ? `La mission n’a pas démarré : ton accord n’a pas été enregistré par le moteur. ${erreur.message}`
          : erreur instanceof ApiError && erreur.status >= 400 && erreur.status < 500
          ? `La mission n’a pas démarré : ${erreur.message}`
          : "La mission n’a pas démarré : tes accords ou la destination ne peuvent pas être vérifiés. Vérifie la connexion au moteur, puis réessaie.",
      );
    } finally {
      if (generation === generationAccord.current) setAccordOccupe(false);
    }
  }, [activeModel, accordOccupe, demarrer, pendingInstruction, profileId]);

  const autoriserAgent = useCallback(async () => {
    if (!accordEnAttente || accordOccupe || enregistrementAccord.current) return;
    enregistrementAccord.current = true;
    const { destination, instruction, profil } = accordEnAttente;
    const generation = ++generationAccord.current;
    setAccordOccupe(true);
    setErreurAccord(null);
    try {
      if (profil !== localStorage.getItem('therese:data-profile')) throw new Error('Profil changé');
      for (const purpose of destination.purposes) {
        if (!destination.granted_purposes.includes(purpose) && destination.provider) {
          grantCloudConsent(purpose, destination.provider, DONNEES_AGENT);
        }
      }
      await viderLesAccords();
      const actuelle = await getAgentConsent(profileId, destination.model);
      if (generation !== generationAccord.current) return;
      if (profil !== localStorage.getItem('therese:data-profile')) throw new Error('Profil changé');
      if (actuelle.model !== destination.model || actuelle.provider !== destination.provider
          || actuelle.label !== destination.label
          || actuelle.purposes.some(p => !actuelle.granted_purposes.includes(p))) {
        throw new Error('Accord ou destination changé');
      }
      demarrer(instruction, actuelle.model);
    } catch (erreur) {
      if (generation === generationAccord.current) setErreurAccord(
        erreur instanceof Error && erreur.message === 'Profil changé'
          ? 'La mission n’a pas démarré. Le profil a changé. Reviens au profil concerné avant de réessayer.'
          : erreur instanceof AccordNonEnregistre
          ? `La mission n’a pas démarré : ton accord n’a pas été enregistré par le moteur. ${erreur.message}`
          : erreur instanceof ApiError && erreur.status >= 400 && erreur.status < 500
          ? `La mission n’a pas démarré : ${erreur.message}`
          : "La mission n’a pas démarré : ton accord n’a pas pu être enregistré ou la destination a changé. Vérifie la connexion au moteur, puis réessaie.",
      );
    } finally {
      enregistrementAccord.current = false;
      if (generation === generationAccord.current) setAccordOccupe(false);
    }
  }, [accordEnAttente, accordOccupe, demarrer, profileId]);

  const handleCancel = useCallback(() => {
    abortRef.current?.abort();
    // Failsafe : forcer le reset de l'UI même si le stream ne se termine pas proprement
    setIsStreaming(false);
    setMessages((prev) =>
      prev.map((m) =>
        m.isStreaming ? { ...m, isStreaming: false } : m,
      ),
    );
  }, []);

  useEffect(() => () => abortRef.current?.abort(), []);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      {/* Header */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2.5">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onBack}
          className="h-8 w-8"
          title="Retour au catalogue"
          aria-label="Retour au catalogue"
        >
          <ArrowLeft size={16} />
        </Button>

        {/* Icone agent */}
        <div
          className={`flex h-7 w-7 items-center justify-center rounded-md ${colors.bg} text-sm`}
        >
          {(() => { const Icone = ICONES_PROFILS[profileId] ?? Bot; return <Icone size={14} aria-hidden="true" />; })()}
        </div>

        {/* Nom agent */}
        <span className={`text-sm font-semibold ${colors.accent}`}>
          {profile?.name || profileId}
        </span>

        {/* Badge modele */}
        {activeModel && (
          <Etiquette className="ml-auto" ton="neutre">
            {activeModel}
          </Etiquette>
        )}
      </div>

      {profilIntrouvable && (
        <Alerte className="mx-3 mt-2" titre="Profil introuvable">
          Profil d’agent « {profileId} » introuvable, ni sur le serveur ni dans la liste locale. Reviens à la liste et choisis un autre agent.
        </Alerte>
      )}

      {/* Messages */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto py-2">
        {messages.length === 0 && !isStreaming ? (
          <InitialPrompt outils={serverProfile ? serverProfile.tools : profilCharge ? null : []}
            profile={profile}
            colors={colors}
            show={needsInitialPrompt}
          />
        ) : (
          <AnimatePresence initial={false}>
            {messages.map((msg) => {
              if (msg.role === "tool_call") {
                return (
                  <motion.div
                    key={msg.id}
                    initial={{ opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.15 }}
                  >
                    <ToolCallBlock
                      toolName={msg.toolName || "outil"}
                      toolResult={msg.toolResult}
                    />
                  </motion.div>
                );
              }

              if (msg.role === "error") {
                return (
                  <motion.div
                    key={msg.id}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    className="mx-3 my-1.5"
                  >
                    <Alerte>{msg.content}</Alerte>
                  </motion.div>
                );
              }

              const isUser = msg.role === "user";

              return (
                <motion.div
                  key={msg.id}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.2 }}
                  className={`flex gap-2.5 px-3 py-2 ${isUser ? "flex-row-reverse" : ""}`}
                >
                  {/* Avatar */}
                  <div
                    className={`mt-0.5 flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full ${
                      isUser
                        ? "bg-agent-cyan/10 text-agent-cyan"
                        : `${colors.bg}`
                    } text-sm`}
                  >
                    {isUser
                      ? <User className="h-3.5 w-3.5" aria-hidden="true" />
                      : (() => { const Icone = ICONES_PROFILS[profileId] ?? Bot; return <Icone className="h-3.5 w-3.5" aria-hidden="true" />; })()}
                  </div>

                  {/* Contenu */}
                  <div className={`max-w-[85%] ${isUser ? "text-right" : ""}`}>
                    {!isUser && (
                      <div
                        className={`mb-0.5 text-xs font-medium ${colors.accent}`}
                      >
                        {profile?.name || profileId}
                      </div>
                    )}
                    {/* B-294 : surfaces prises dans les jetons du theme (le
                        rgba litteral rendait la bulle d'agent invisible en
                        theme clair). B-290 : le lisere porte une couleur
                        DECLAREE - « 2px solid » sans borderLeftColor retombait
                        sur currentColor, donc sur l'encre du texte - et tient
                        en 1 px (RULES-DESIGN section 12). */}
                    <div
                      className={`rounded-md px-3 py-2 text-sm leading-relaxed text-text ${
                        isUser
                          ? "bg-agent-cyan/10"
                          : `bg-surface-2 border-l ${colors.bordure}`
                      }`}
                    >
                      <span style={{ whiteSpace: "pre-wrap" }}>
                        {msg.content}
                      </span>
                      {msg.isStreaming && (
                        <span className="ml-1 inline-block h-3 w-1.5 animate-pulse rounded-sm bg-current opacity-60" />
                      )}
                    </div>
                  </div>
                </motion.div>
              );
            })}
          </AnimatePresence>
        )}

        {/* B-305 : la mention « <nom> réfléchit » n'était jamais rendue (le
            message utilisateur et le placeholder assistant arrivent dans le
            même tick, le dernier message n'est jamais « user » en streaming) ;
            le placeholder assistant fait office d'indicateur. Branche retirée. */}
      </div>

      {/* Input */}
      {erreurAccord && <p role="alert" className="px-3 py-2 text-sm text-text">{erreurAccord}</p>}
      {accordEnAttente && <CloudConsentDialog
        testId="agent-cloud-consent"
        title={`Autoriser l’envoi pour cet agent à ${accordEnAttente.destination.label || libelleDuFournisseur(accordEnAttente.destination.provider || '')} (${accordEnAttente.destination.purposes.join(', ')}) ?`}
        dataCategories={DONNEES_AGENT}
        onCancel={annulerAccord}
        onConfirm={() => { void autoriserAgent(); }}
        busy={accordOccupe}
      />}
      {pendingInstruction && (
        <div ref={confirmationRef} tabIndex={-1} role="alertdialog" aria-label="Confirmer l’appel de l’agent" className="border-t border-border bg-bg px-3 pt-3" data-testid="agent-profile-confirmation">
          <div className="rounded-md border border-warning/30 bg-[var(--color-warning-tint)] p-3 text-sm text-text">
            <div className="font-semibold">Confirmer l&apos;appel de cet agent expérimental</div>
            <p className="mt-1 leading-relaxed text-text-muted">
              Modèle : {activeModel || "non identifié"}. Outils déclarés : {serverProfile ? (serverProfile.tools.join(", ") || "aucun") : "non confirmés par le serveur"}.
              Les extraits utiles et ta demande peuvent être transmis au fournisseur du modèle.
              Cet échange n&apos;est pas conservé après fermeture.
            </p>
            <div className="mt-3 flex flex-wrap justify-end gap-2">
              <Button type="button" variant="secondary" onClick={annulerAccord}>Retour</Button>
              <Button type="button" variant="primary" onClick={() => { void confirmSend(); }} disabled={!activeModel || accordOccupe}>Confirmer l&apos;appel</Button>
            </div>
          </div>
        </div>
      )}
      {profilCharge && !profilIntrouvable && !activeModel && (
        <p role="alert" className="px-3 py-2 text-sm text-text">
          Le modèle de cet agent n’a pas pu être identifié. Vérifie ton choix dans l’Atelier avant de réessayer.
        </p>
      )}
      <div className="flex items-end gap-2 border-t border-border bg-bg px-3 py-2.5">
        <Textarea aria-label="Message à l’agent"
          ref={inputRef}
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            needsInitialPrompt
              ? `Décris ta tâche pour ${profile?.name || "l'agent"}...`
              : "Message de suivi..."
          }
          disabled={isStreaming || profilIntrouvable || accordOccupe || !!accordEnAttente}
          rows={1}
          className="max-h-[120px] flex-1 resize-none"
          onInput={(e) => {
            const target = e.target as HTMLTextAreaElement;
            target.style.height = "auto";
            target.style.height = `${Math.min(target.scrollHeight, 120)}px`;
          }}
        />

        {isStreaming ? (
          <Button
            type="button"
            variant="danger"
            size="icon"
            onClick={handleCancel}
            title="Annuler"
            aria-label="Annuler"
          >
            <Square size={16} />
          </Button>
        ) : (
          <Button
            type="button"
            variant="primary"
            size="icon"
            onClick={handleSend}
            disabled={!inputValue.trim() || profilIntrouvable || accordOccupe || !!accordEnAttente}
            title="Envoyer"
            aria-label="Envoyer"
          >
            <Send size={16} />
          </Button>
        )}
      </div>
    </div>
  );
}

// ============================================================
// Prompt initial (avant le premier message)
// ============================================================

function InitialPrompt({
  profile,
  colors,
  show,
  outils,
}: {
  profile: AgentProfile | undefined;
  colors: { accent: string; bg: string };
  show: boolean;
  /** Outils accordés par le serveur ; null tant qu'ils ne sont pas confirmés. */
  outils: string[] | null;
}) {
  if (!show || !profile) return null;

  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 px-8 text-center">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.3 }}
        className={`flex h-14 w-14 items-center justify-center rounded-md ${colors.bg} text-2xl`}
      >
        {(() => { const Icone = ICONES_PROFILS[profile.id] ?? Bot; return <Icone className="h-6 w-6" aria-hidden="true" />; })()}
      </motion.div>
      <div>
        <h3 className={`mb-1 text-sm font-semibold ${colors.accent}`}>
          {profile.name}
        </h3>
        <p className="text-xs leading-relaxed text-text-muted">
          {profile.description}
        </p>
      </div>
      <div className="flex flex-wrap justify-center gap-1.5">
        {/* B-778 (suite, relecture S5) : les outils annoncés sont ceux du serveur. */}
        {outils === null && (
          <span className="text-xs text-text-muted">Outils non confirmés par le serveur</span>
        )}
        {(outils ?? []).map((tool) => (
          <span
            key={tool}
            className="rounded-sm bg-surface-2 px-2 py-0.5 text-xs text-text-muted"
          >
            {tool}
          </span>
        ))}
      </div>
    </div>
  );
}
