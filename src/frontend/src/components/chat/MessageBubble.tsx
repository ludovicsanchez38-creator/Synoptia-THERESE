import { ouvrirDossierCree } from '../../services/api/chat';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { MemoryReceipt } from '../memory/MemoryReceipt';
import { BoutonEcouterReponse } from './LectureDesReponses';
import { useAgentMemoryStore } from '../../stores/agentMemoryStore';
import { CharacterPortrait } from '../prototype/DecisionMissionPrototype';
import { Children, isValidElement, memo, useRef, useState, useCallback, useMemo, useEffect, type ReactNode } from 'react';
import { texteContexteTransmis } from '../../lib/contexteTransmis';
import { formaterCout } from '../../lib/coutAffiche';
import { motion } from 'framer-motion';
import ReactMarkdown from 'react-markdown';
// US-010 : sans remark-gfm, react-markdown ne parse pas les tableaux GFM
// (| a | b |), le barré (~~) ni les listes de tâches -> texte brut à l'écran
import remarkGfm from 'remark-gfm';
// hljs Light build : ~10x plus leger que Prism full (UltraJury perf)
import { Light as SyntaxHighlighter } from 'react-syntax-highlighter';
import { atomOneDark } from 'react-syntax-highlighter/dist/esm/styles/hljs';
import python from 'react-syntax-highlighter/dist/esm/languages/hljs/python';
import javascript from 'react-syntax-highlighter/dist/esm/languages/hljs/javascript';
import typescript from 'react-syntax-highlighter/dist/esm/languages/hljs/typescript';
import bash from 'react-syntax-highlighter/dist/esm/languages/hljs/bash';
import json from 'react-syntax-highlighter/dist/esm/languages/hljs/json';
import css from 'react-syntax-highlighter/dist/esm/languages/hljs/css';
import xml from 'react-syntax-highlighter/dist/esm/languages/hljs/xml';
import yaml from 'react-syntax-highlighter/dist/esm/languages/hljs/yaml';
import sql from 'react-syntax-highlighter/dist/esm/languages/hljs/sql';
import { User, Copy, Check, AlertCircle, Coins, Bookmark, Download, FileDown, Image as ImageIcon, Cpu, Cloud, ExternalLink } from '../../lib/icones';

SyntaxHighlighter.registerLanguage('python', python);
SyntaxHighlighter.registerLanguage('javascript', javascript);
SyntaxHighlighter.registerLanguage('js', javascript);
SyntaxHighlighter.registerLanguage('typescript', typescript);
SyntaxHighlighter.registerLanguage('ts', typescript);
SyntaxHighlighter.registerLanguage('bash', bash);
SyntaxHighlighter.registerLanguage('shell', bash);
SyntaxHighlighter.registerLanguage('sh', bash);
SyntaxHighlighter.registerLanguage('json', json);
SyntaxHighlighter.registerLanguage('css', css);
SyntaxHighlighter.registerLanguage('xml', xml);
SyntaxHighlighter.registerLanguage('html', xml);
SyntaxHighlighter.registerLanguage('markup', xml);
SyntaxHighlighter.registerLanguage('yaml', yaml);
SyntaxHighlighter.registerLanguage('yml', yaml);
SyntaxHighlighter.registerLanguage('sql', sql);
import { downloadGeneratedImage, getImageDownloadUrl, downloadSkillFile, apiFetch, fetchImageObjectUrl } from '../../services/api';

/** N1 contre-vérif 0.41.2 : les images locales (générées) exigent le header
 * X-Therese-Token - un <img src> direct répond 401. Fetch authentifié ->
 * objectURL, révoquée au démontage. */
function LocalMarkdownImage({ src, alt }: { src: string; alt: string }) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let revoked: string | null = null;
    let cancelled = false;
    fetchImageObjectUrl(src)
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        revoked = url;
        setObjectUrl(url);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (revoked) URL.revokeObjectURL(revoked);
    };
  }, [src]);

  if (failed) {
    return (
      <span className="my-1 inline-block rounded-md border border-border bg-surface-2 px-2 py-1 text-xs text-text-muted">
        Image locale indisponible
      </span>
    );
  }
  if (!objectUrl) {
    return <span className="my-1 inline-block h-24 w-full max-w-sm animate-pulse rounded-md bg-surface-2" />;
  }
  return (
    <span className="my-3 block overflow-hidden rounded-md border border-border bg-black/20">
      <img src={objectUrl} alt={alt} className="w-full h-auto max-h-96 object-contain" loading="lazy" />
    </span>
  );
}
import { cn } from '../../lib/utils';
import { messageVariants } from '../../lib/animations';
import { estModeleOllamaCloud } from '../../lib/ollamaCloud';
import type { Message } from '../../stores/chatStore';
import { libelleDuCompte, useChatStore } from '../../stores/chatStore';
import { extraireQuestions, masquerBlocQuestionsEnCours, questionsEnTexte, repondreAuxQuestions } from '../../lib/questionsTherese';
import { CarteQuestions } from './CarteQuestions';
import { CarteLocaleDuMessage } from '../programmation/CarteLocaleDuMessage';
import { useStatusStore } from '../../stores/statusStore';

interface MessageBubbleProps {
  message: Message;
  onSaveAsCommand?: () => void;
}

// Code block with copy button
/** Taille lisible en français : 4917 -> « 4,8 Ko ». */
function formatFileSize(bytes: number): string {
  if (!bytes || bytes < 0) return '';
  if (bytes < 1024) return `${bytes} o`;
  const units = ['Ko', 'Mo', 'Go'];
  let value = bytes;
  let unit = '';
  for (const u of units) {
    value /= 1024;
    unit = u;
    if (value < 1024) break;
  }
  return `${value.toLocaleString('fr-FR', { maximumFractionDigits: 1 })} ${unit}`;
}

/**
 * B-224 : rend analysable une destination de lien qui porte des espaces.
 *
 * `[Télécharger x y.docx](sandbox:/x y.docx)` n'est pas un lien CommonMark :
 * une destination non encadrée ne peut pas contenir d'espace. remark émet
 * alors le texte littéral, et l'utilisateur lit la syntaxe brute. Encadrée de
 * chevrons, la destination est reconnue : ReactMarkdown écarte le schéma
 * inconnu, le href est vidé, et le repli « texte seul » du rendu de lien
 * affiche le libellé nu.
 *
 * On ne touche qu'aux destinations réellement inanalysables : celles sans
 * espace sont déjà valides, et `](url "titre")` EST une syntaxe correcte
 * qu'encadrer casserait.
 */
function encadrerDestinationsAEspaces(texte: string): string {
  return texte.replace(/\]\(([^()<>\n]+)\)/g, (brut, destination: string) => {
    if (!/\s/.test(destination)) return brut;
    if (/^\S+\s+(?:"[^"]*"|'[^']*')$/.test(destination.trim())) return brut;
    return `](<${destination.trim()}>)`;
  });
}

function texteDuLibelle(contenu: ReactNode): string {
  return Children.toArray(contenu).map(enfant => (
    isValidElement<{ children?: ReactNode }>(enfant) ? texteDuLibelle(enfant.props.children) : String(enfant)
  )).join('');
}

/**
 * 0.94 : « Voir ta facture » ne dit pas où il mène. Un modèle qui obéit à un mail reçu peut y glisser une adresse ; le site s'écrit
 * donc à côté d'un libellé qui ne le montre pas. Rien de plus quand le libellé le dit déjà, ou pour un lien de l'application.
 */
function siteDuLien(href: string, libelle: ReactNode): string | null {
  try {
    const { protocol, hostname, pathname } = new URL(href);
    const mene = protocol === 'mailto:' ? decodeURIComponent(pathname) : /^https?:$/.test(protocol) ? hostname.replace(/^www\./, '') : '';
    return mene && !texteDuLibelle(libelle).toLowerCase().includes(mene.toLowerCase()) ? mene : null;
  } catch {
    return null; // Un chemin de l'application, ou une adresse que le navigateur ne lit pas non plus.
  }
}

function useCopie(ecrire: () => Promise<void>) {
  const [copied, setCopied] = useState(false);
  const delai = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const erreur = useRef<string | null>(null);
  const dernierEssai = useRef(0);
  useEffect(() => () => clearTimeout(delai.current), []);

  function retirerErreur() {
    if (erreur.current) {
      useStatusStore.getState().dismissNotification(erreur.current);
      erreur.current = null;
    }
  }

  async function copier() {
    const essai = ++dernierEssai.current;
    clearTimeout(delai.current);
    setCopied(false);
    try {
      await ecrire();
    } catch {
      if (essai !== dernierEssai.current) return;
      retirerErreur();
      erreur.current = useStatusStore.getState().addNotification({
        type: 'error',
        title: 'Copie impossible',
        message: 'Le presse-papiers est indisponible. Réessaie ou sélectionne le texte pour le copier manuellement.',
      });
      return;
    }
    if (essai !== dernierEssai.current) return;
    retirerErreur();
    setCopied(true);
    delai.current = setTimeout(() => setCopied(false), 2000);
  }

  return [copied, copier] as const;
}

function CodeBlock({
  language,
  children,
}: {
  language: string;
  children: string;
}) {
  const [copied, copyCode] = useCopie(() => navigator.clipboard.writeText(children));
  // Les extraits de documents sans langage gardent leurs sauts de ligne
  // et se lisent sans défiler à droite. La copie reprend le texte d’origine.
  const texteBrut = language === 'text' || language === 'plaintext';

  return (
    <div className="relative clear-right group/code my-3" data-bloc-code>
      {/* Language badge + Copy button */}
      <div className="absolute top-0 right-0 left-0 flex items-center justify-between px-3 py-1 bg-[#1e1e1e] rounded-t-md border-b border-gray-700">
        <span className="text-xs text-[#B6C7DA] font-mono">{texteBrut ? 'Texte' : language}</span>
        <button
          onClick={copyCode}
          // Le bandeau vit sur #1e1e1e dans les deux thèmes : l'encre muette
          // du thème clair y donnait 2,65:1.
          className="flex items-center gap-1 text-sm text-[#B6C7DA] hover:brightness-125 transition-[filter]"
        >
          {copied ? (
            <>
              <Check className="w-3 h-3" />
              <span>Copié</span>
            </>
          ) : (
            <>
              <Copy className="w-3 h-3" />
              <span>Copier</span>
            </>
          )}
        </button>
      </div>
      <SyntaxHighlighter
        style={atomOneDark}
        language={language}
        wrapLongLines={texteBrut}
        PreTag="div"
        customStyle={{
          margin: 0,
          borderRadius: '0.5rem',
          fontSize: '0.875rem',
          paddingTop: '2.5rem', // Space for header
        }}
      >
        {children}
      </SyntaxHighlighter>
    </div>
  );
}

/**
 * US-010 : comparateur de memo explicite.
 *
 * MessageList recrée la closure onSaveAsCommand à chaque rendu, ce qui
 * cassait React.memo (comparaison shallow) : TOUTES les bulles assistant se
 * re-rendaient à chaque chunk streamé. On compare le message par identité
 * (le store est immutable : un message non touché garde sa référence) et
 * onSaveAsCommand par présence seulement.
 */
export function arePropsEqual(
  prev: MessageBubbleProps,
  next: MessageBubbleProps
): boolean {
  return (
    prev.message === next.message &&
    !prev.onSaveAsCommand === !next.onSaveAsCommand
  );
}

export const MessageBubble = memo(function MessageBubble({
  message,
  onSaveAsCommand,
}: MessageBubbleProps) {
  const isUser = message.role === 'user';
  const avisAttente = message.isStreaming && !message.content.trim() ? message.avisAttente : undefined;
  const avisSurCarte = useToolConfirmationStore(s => Boolean(message.avis?.length)
    && s.pending.some(c => !c.retiree && c.idMessageAvis === message.id));
  const avis = avisSurCarte ? undefined : message.avis;
  const isImage = !!message.imageId;
  const forfaitChatGPT = (message.provider ?? message.usage?.provider) === 'chatgpt';
  const coutReponse = forfaitChatGPT ? undefined : message.usage?.cost_eur;
  const [downloading, setDownloading] = useState(false);
  const [skillDownloading, setSkillDownloading] = useState(false);

  const [copied, copyToClipboard] = useCopie(async () => {
    if (isImage && message.imageId) {
      // Copier l'image dans le presse-papier
      try {
        // US-001 : fetch authentifié par en-tête (plus de ?token= dans l'URL).
        const url = getImageDownloadUrl(message.imageId);
        const response = await apiFetch(url);
        const blob = await response.blob();
        await navigator.clipboard.write([
          new ClipboardItem({ [blob.type]: blob }),
        ]);
      } catch {
        // Fallback : copier le texte
        await navigator.clipboard.writeText(message.content);
      }
    } else {
      // 17 octies : les questions de Thérèse se copient en texte lisible.
      await navigator.clipboard.writeText(message.role === 'assistant' ? questionsEnTexte(message.content) : message.content);
    }
  });

  const handleImageDownload = useCallback(async () => {
    if (!message.imageId) return;
    setDownloading(true);
    try {
      await downloadGeneratedImage(message.imageId);
    } catch (err) {
      // B-056 : le clic restait sans effet visible, alors que le MÊME composant
      // notifie déjà l'utilisateur quand un fichier de skill est introuvable.
      console.error('Download failed:', err);
      useStatusStore.getState().addNotification({
        type: 'error',
        title: 'Enregistrement impossible',
        message: "L'image n'a pas pu être enregistrée. Réessaie dans un instant.",
      });
    } finally {
      setDownloading(false);
    }
  }, [message.imageId]);

  // BUG-131 : téléchargement réel du fichier généré par un skill (URL absolue
  // + save natif via downloadSkillFile), au lieu d'un lien markdown relatif.
  // BUG-136 : liste des fichiers du tour (skillFiles), repli sur le champ
  // legacy skillFile (messages persistés avant le fix).
  const skillFilesList = useMemo(
    () => message.skillFiles ?? (message.skillFile ? [message.skillFile] : []),
    [message.skillFiles, message.skillFile]
  );

  const handleSkillFileDownload = useCallback(async (file: NonNullable<typeof message.skillFile>) => {
    setSkillDownloading(true);
    try {
      await downloadSkillFile(file.file_id, file.file_name);
    } catch (err) {
      // Cas typique : conversation rechargée dont le fichier n'est plus sur
      // disque (introuvable/expiré) -> 404. On le dit à l'utilisateur au lieu
      // d'un clic sans effet.
      console.error('Skill file download failed:', err);
      useStatusStore.getState().addNotification({
        type: 'error',
        title: 'Téléchargement impossible',
        message: `Le fichier « ${file.file_name} » est introuvable. Régénère-le depuis le chat.`,
      });
    } finally {
      setSkillDownloading(false);
    }
  }, []);

  const handleRevealInFolder = useCallback(async () => {
    try {
      const { invoke } = await import('@tauri-apps/api/core');
      await invoke('ouvrir_dossier_livrables');
    } catch (err) {
      console.error('Reveal in folder failed:', err);
      useStatusStore.getState().addNotification({
        type: 'error',
        title: 'Dossier inaccessible',
        message: 'Utilise « Télécharger » pour enregistrer une copie du fichier.',
      });
    }
  }, []);

  // BUG-130 : quand un fichier a été généré, le contenu du message est le code
  // brut du générateur (```python ... ``` openpyxl/python-docx/pptx) streamé par
  // le modèle. Le fichier est déjà produit côté backend (auto-exécution du skill)
  // et porté par le bouton de téléchargement -> on masque ce mur de code, on ne
  // garde que la prose éventuelle du modèle (« Voici le tableau demandé »).
  const displayContent = useMemo(() => {
    if (skillFilesList.length === 0 || message.isStreaming) return message.content;
    const stripped = message.content
      // blocs de code fermés (```lang ... ```)
      .replace(/```[\w-]*\n?[\s\S]*?```/g, '')
      // bloc de code ouvert non fermé (réponse tronquée par max_tokens)
      .replace(/```[\w-]*\n?[\s\S]*$/g, '')
      .trim();
    return stripped || 'Voici ton fichier.';
  }, [message.content, skillFilesList, message.isStreaming]);

  // B-224 : le modèle fabrique parfois un lien dont la destination porte des
  // espaces (« sandbox:/Tâches en cours - Léa Moreau.docx »). Hors chevrons,
  // ce n'est pas une destination CommonMark : remark n'analyse aucun lien et
  // émet le texte littéral - crochets, parenthèses et « sandbox: » à l'écran.
  // Le repli « texte seul » du rendu de lien ne s'applique pas, puisqu'il
  // suppose un lien reconnu dont ReactMarkdown a vidé le href.
  // On rend donc la destination analysable ; le schéma inconnu est alors
  // écarté par ReactMarkdown et le repli existant rend le libellé seul.
  // Uniquement sur le chemin markdown : pendant le streaming la bulle affiche
  // du texte brut, où des chevrons ajoutés se verraient.
  const markdownAffiche = useMemo(
    () => encadrerDestinationsAEspaces(displayContent),
    [displayContent]
  );

  // 17 octies (0.91) : un bloc ```questions valide devient une carte à
  // boutons ; sans bloc (ou bloc invalide) le message s'affiche comme avant.
  const questionsCarte = useMemo(
    () => (message.role === 'assistant' && !message.isStreaming ? extraireQuestions(markdownAffiche) : null),
    [message.role, message.isStreaming, markdownAffiche]
  );
  // La personne a déjà écrit après ces questions : la carte se fige.
  // 0.91 (lot cartes, persona Camille) : une réponse de THÉRÈSE arrivée
  // ensuite (reprise après une carte confirmée) figeait aussi la carte, et
  // « Envoyer les réponses » restait grisé sans explication alors que les
  // questions attendaient toujours leur réponse.
  const reponseDuFil = useChatStore((s) => {
    if (!questionsCarte) return null;
    const messages = s.conversations.find((c) => c.id === s.currentConversationId)?.messages ?? [];
    const position = messages.findIndex((m) => m.id === message.id);
    if (position < 0) return null;
    return messages.slice(position + 1).find((m) => m.role === 'user')?.content ?? null;
  });

  const sourceId = useAgentMemoryStore(s => s.sourceMessageId);
  const sourceRef = useRef<HTMLDivElement>(null);
  const contenuReponse = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (sourceId === message.id) {
      sourceRef.current?.scrollIntoView?.({ block: 'center' });
      sourceRef.current?.focus();
      useAgentMemoryStore.setState({ sourceMessageId: null, sourceConversationId: null });
    }
  }, [sourceId, message.id]);

  return (
    <motion.div
      ref={sourceRef} tabIndex={-1} data-message-id={message.id}
      variants={messageVariants}
      initial="initial"
      animate="animate"
      exit="exit"
      layout={!message.isStreaming}
      className={cn(
        'flex gap-3 group',
        isUser ? 'flex-row-reverse' : 'flex-row'
      )}
    >
      {/* Avatar with glow effect */}
      <div
        className={cn(
          'w-8 h-8 flex items-center justify-center flex-shrink-0 transition-all',
          isUser
            ? 'rounded-md bg-accent-magenta/20 text-accent-magenta-ink shadow-[0_0_12px_rgba(225,29,141,0.2)]'
            : 'rounded-full bg-accent-tint text-accent-cyan-ink shadow-[0_0_12px_rgba(34,211,238,0.2)]'
        )}
      >
        {isUser ? <User className="w-4 h-4" /> : <CharacterPortrait index={0} avatar className="h-8 w-8" />}
      </div>

      {/* Content with premium styling */}
      <div
        className={cn(
          'relative flex-1 max-w-[85%] rounded-md px-4 py-3 transition-all',
          isUser
            ? 'bg-accent-magenta/10 border-[1.5px] border-accent-magenta/25 hover:border-[var(--btn-ink)] hover:shadow-[var(--shadow-card)]'
            : 'bg-surface-elevated border border-border hover:border-accent-cyan/20 hover:shadow-[0_0_20px_rgba(34,211,238,0.05)]'
        )}
        style={{
          contain: 'layout style paint',
          willChange: message.isStreaming ? 'contents' : 'auto',
          // 56px = py-3 (24px) + 1 ligne leading-relaxed (~32px) : évite un saut initial
          minHeight: message.isStreaming ? '56px' : 'auto',
        }}
      >
        {/* Le texte contourne les boutons, même avant le survol ou le focus. */}
        <div className={cn(
          'relative float-right -mt-1 -mr-2 ml-2 flex items-center gap-1 z-10',
          'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-all'
        )}>
          {/* B-1479 : enregistrer la réponse comme commande (assistant uniquement,
              pas en streaming, pas pour les images). « Raccourci » désignait
              ailleurs les touches du clavier ; le menu « / » parle de commandes. */}
          {!isUser && !message.isStreaming && !isImage && onSaveAsCommand && (
            <button
              type="button"
              onClick={onSaveAsCommand}
              className={cn(
                'p-1.5 rounded-md transition-all',
                'hover:bg-surface text-text-muted hover:text-accent-cyan-ink'
              )}
              aria-label="Enregistrer comme commande"
              title="Enregistrer comme commande"
            >
              <Bookmark className="w-4 h-4" />
            </button>
          )}
          {/* Télécharger l'image (images uniquement) */}
          {isImage && !message.isStreaming && (
            <button
              type="button"
              onClick={handleImageDownload}
              disabled={downloading}
              className={cn(
                'p-1.5 rounded-md transition-all',
                'hover:bg-surface text-text-muted hover:text-accent-cyan-ink',
                downloading && 'opacity-50'
              )}
              aria-label="Enregistrer l'image"
              title="Enregistrer l'image"
            >
              <Download className={cn('w-4 h-4', downloading && 'animate-pulse')} />
            </button>
          )}
          {/* Copier le message / l'image */}
          <button
            type="button"
            onClick={copyToClipboard}
            className={cn(
              'p-1.5 rounded-md transition-all',
              'hover:bg-surface text-text-muted hover:text-text'
            )}
            aria-label={isImage ? "Copier l'image" : "Copier le message"}
            title={isImage ? "Copier l'image" : "Copier le message"}
          >
            {copied ? (
              <Check className="w-4 h-4 text-agent-green" />
            ) : isImage ? (
              <ImageIcon className="w-4 h-4" />
            ) : (
              <Copy className="w-4 h-4" />
            )}
          </button>
        </div>

        {/* Tour 11 : avis système du tour, hors du contenu (jamais copiés ni exportés). */}
        {!isUser && (avisAttente || (avis && avis.length > 0)) && (
          <div role="note" aria-label="Avis de THÉRÈSE" className="mb-2 space-y-1 rounded-sm border border-border/50 px-2 py-1 text-xs text-text-muted">
            {avis?.map((texte) => <p key={texte}>{texte}</p>)}
            {avisAttente && <p>{avisAttente}</p>}
          </div>
        )}
        {/* 0.92 : étapes exécutées pendant la réponse, 25 au plus (décision de Ludo du 16/12). */}
        {!isUser && message.isStreaming && message.compteEtapes && (
          <p role="status" className="mb-2 text-xs text-text-muted" data-testid="compte-etapes">
            {libelleDuCompte(message.compteEtapes)}
          </p>
        )}
        {/* Markdown content - texte brut pendant le streaming pour éviter les sauts */}
        <div
          ref={contenuReponse}
          className="prose prose-sm max-w-none text-text empty:clear-right [overflow-wrap:anywhere]"
        >
          {message.isStreaming ? (
            <div className="whitespace-pre-wrap break-words leading-relaxed text-text">
              {masquerBlocQuestionsEnCours(message.content)}
            </div>
          ) : isUser ? (
            <div className="whitespace-pre-wrap break-words leading-relaxed text-text">
              {message.content}
            </div>
          ) : (
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              code({ className, children, ...props }) {
                const match = /language-(\w+)/.exec(className || '');
                const codeString = String(children).replace(/\n$/, '');
                const isInline = !match && !codeString.includes('\n');

                if (isInline) {
                  return (
                    <code
                      className="px-1.5 py-0.5 rounded-sm bg-bg text-accent-cyan-ink text-sm font-mono"
                      {...props}
                    >
                      {children}
                    </code>
                  );
                }

                return (
                  <CodeBlock language={match?.[1] || 'text'}>
                    {codeString}
                  </CodeBlock>
                );
              },
              p({ children }) {
                return <p className="mb-3 last:mb-0 whitespace-pre-line leading-relaxed text-text">{children}</p>;
              },
              ul({ children }) {
                return <ul className="list-disc list-inside mb-3 space-y-1">{children}</ul>;
              },
              ol({ children }) {
                return <ol className="list-decimal list-inside mb-3 space-y-1">{children}</ol>;
              },
              li({ children }) {
                return <li className="text-text">{children}</li>;
              },
              a({ href, children }) {
                // BUG-173 : un lien de téléchargement de document généré
                // (messages historiques, ou LLM qui invente un lien) mourait
                // en navigateur externe sur tauri.localhost. Le rediriger
                // vers le save natif de la carte.
                // Ancrée (P5-4) : seulement les liens INTERNES - un lien
                // web externe contenant le motif doit partir en externe.
                // D2 (Dr_logic, 25/08) : l'origine INTERNE de la fenêtre Tauri
                // est `tauri.localhost` sur Windows/Linux, pas `localhost`. Un
                // lien absolu sur cette origine échappait à la garde et partait
                // en navigateur externe, où il ne résout rien.
                const skillDl = href?.match(
                  /^(?:https?:\/\/(?:127\.0\.0\.1|localhost|tauri\.localhost)(?::\d+)?)?\/api\/skills\/download\/([\w-]+)$/,
                );
                if (skillDl) {
                  const fileId = skillDl[1];
                  return (
                    <a
                      href={href}
                      className="text-accent-cyan-ink hover:underline"
                      onClick={(e) => {
                        e.preventDefault();
                        void downloadSkillFile(fileId, `document-${fileId}`);
                      }}
                    >
                      {children}
                    </a>
                  );
                }
                // D2, second trou : ReactMarkdown VIDE l'href des schémas non
                // autorisés (tauri://, javascript:, data:). Le lien gardait
                // `target="_blank"` et ouvrait un onglet sur rien. Sans
                // destination, ce n'est pas un lien : on rend le texte seul.
                if (!href) {
                  return <span className="text-text-muted">{children}</span>;
                }
                const site = siteDuLien(href, children);
                return (
                  <>
                    <a
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-accent-cyan-ink hover:underline"
                    >
                      {children}
                    </a>
                    {site && <span className="text-text-muted [overflow-wrap:anywhere]"> ({site})</span>}
                  </>
                );
              },
              img({ src, alt }) {
                // F4 revue 0.41.2 : la CSP img-src autorise https: (opt-in
                // des images d'emails) - le rendu Markdown ne doit PAS en
                // profiter : une réponse LLM contenant ![](https://tracker/x)
                // déclencherait une requête sans consentement (pixel, ou URL
                // exfiltrant des données de contexte). Matrice :
                // - vide (data:/blob: vidés par defaultUrlTransform, N2) ->
                //   placeholder, jamais un <img src=""> ;
                // - backend local (127.0.0.1/localhost) -> fetch AUTHENTIFIÉ
                //   (N1 : un <img> direct répond 401 sans X-Therese-Token) ;
                // - tout le reste, y compris protocol-relative // (F4) ->
                //   placeholder inerte, aucune requête.
                if (typeof src !== 'string' || !src) {
                  return (
                    <span className="my-1 inline-block rounded-md border border-border bg-surface-2 px-2 py-1 text-xs text-text-muted">
                      Image non affichable
                    </span>
                  );
                }
                // 0.94 : une image créée ici, et rien d'autre de l'ordinateur. La requête porte le jeton de
                // l'application : elle ne part qu'au moteur, jamais au port ou au chemin écrit par le modèle.
                const creee = /^https?:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?\/api\/images\/download\/([\w-]+)$/i.exec(src);
                if (creee) {
                  return <LocalMarkdownImage src={getImageDownloadUrl(creee[1])} alt={alt || 'Image'} />;
                }
                return (
                  <span className="my-1 inline-block rounded-md border border-border bg-surface-2 px-2 py-1 text-xs text-text-muted">
                    Image externe non chargée : <span className="break-all">{src}</span>
                  </span>
                );
              },
              h1({ children }) {
                return <h1 className="text-xl font-bold mb-3 mt-4 first:mt-0 text-text">{children}</h1>;
              },
              h2({ children }) {
                return <h2 className="text-lg font-bold mb-2 mt-4 first:mt-0 text-text">{children}</h2>;
              },
              h3({ children }) {
                return <h3 className="text-base font-bold mb-2 mt-3 first:mt-0 text-text">{children}</h3>;
              },
              blockquote({ children }) {
                return (
                  <blockquote className="border-l-4 border-accent-cyan/50 pl-4 my-3 text-text-muted italic">
                    {children}
                  </blockquote>
                );
              },
              hr() {
                return <hr className="my-4 border-border" />;
              },
              strong({ children }) {
                return <strong className="font-semibold text-text">{children}</strong>;
              },
              em({ children }) {
                return <em className="italic">{children}</em>;
              },
              table({ children }) {
                return (
                  <div className="overflow-x-auto my-3">
                    <table className="min-w-full border border-border rounded-md overflow-hidden">
                      {children}
                    </table>
                  </div>
                );
              },
              th({ children }) {
                return (
                  <th className="px-3 py-2 bg-surface text-left text-sm font-medium border-b border-border text-text">
                    {children}
                  </th>
                );
              },
              td({ children }) {
                return (
                  <td className="px-3 py-2 text-sm border-b border-border text-text">
                    {children}
                  </td>
                );
              },
            }}
          >
            {questionsCarte ? questionsCarte.texte : markdownAffiche}
          </ReactMarkdown>
          )}
        </div>
        {questionsCarte && questionsCarte.questions.length > 0 && (
          <CarteQuestions
            questions={questionsCarte.questions}
            onRepondre={repondreAuxQuestions}
            reponseDuFil={reponseDuFil}
          />
        )}
        {message.carteLocale && !message.isStreaming && <CarteLocaleDuMessage carte={message.carteLocale} />}
        {message.role === 'assistant' && !message.isStreaming && displayContent.trim() && (
          <BoutonEcouterReponse messageId={message.id} contenu={contenuReponse} />
        )}

        {message.memoryReceipts?.map(r => <div key={`${r.id}:${r.version}`} className="mt-2"><MemoryReceipt id={r.id} /></div>)}
        {message.memoryUsed?.filter(id => !message.memoryReceipts?.some(r => r.id === id)).map(id => <div key={id} className="mt-2"><MemoryReceipt id={id} used /></div>)}
        {!!message.referencesDossier?.length && !message.isStreaming && (
          <div className="mt-3 rounded-md border border-border bg-surface/60 px-3 py-2 text-sm">
            <p className="mb-1 text-xs font-semibold text-text-muted">Fichiers sources du dossier</p>
            <ul className="space-y-1">
              {message.referencesDossier.map((chemin) => (
                <li key={chemin} className="break-all text-text">{chemin}</li>
              ))}
            </ul>
          </div>
        )}
        {message.webSources && message.webSources.length > 0 && !message.isStreaming && (
          <div className="mt-3 rounded-md w-full max-w-sm bg-surface/60 border border-border overflow-hidden">
            <p className="px-3 pt-2.5 text-xs font-semibold uppercase tracking-wide text-accent-cyan-ink">
              Sources
            </p>
            <ul className="px-3 py-2 space-y-2">
              {message.webSources.map((source) => (
                <li key={source.url}>
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-start gap-2 text-sm text-text hover:text-accent"
                  >
                    <ExternalLink className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>
                      <strong className="block">{source.title || source.url}</strong>
                      {source.snippet && (
                        <span className="mt-0.5 block text-xs text-text-muted">{source.snippet}</span>
                      )}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Fichiers générés visibles (10/07, ex-BUG-131) : bloc « Fichier
            généré » explicite - nom, taille, téléchargement, dossier local. */}
        {skillFilesList.length > 0 && !message.isStreaming && skillFilesList.map((file) => (
          <div key={file.file_id} className="mt-3 rounded-md w-full max-w-sm bg-surface/60 border border-border overflow-hidden">
            <div className="flex items-center gap-2 px-3 pt-2.5">
              <FileDown className="w-3.5 h-3.5 text-accent-cyan-ink shrink-0" />
              <span className="text-xs font-semibold uppercase tracking-wide text-accent-cyan-ink">
                Fichier généré
              </span>
              <span className="text-xs text-text-muted ml-auto shrink-0">
                {formatFileSize(file.file_size)}
              </span>
            </div>
            <p className="px-3 pt-1 text-sm text-text truncate">{file.file_name}</p>
            {/* 0.93 : seulement si quelque chose manque, et si la réserve ne le dit pas déjà mieux. */}
            {file.gabarit_standard && !file.rien_ne_manque && !file.avertissement?.includes('mise en page standard') && (
              <p className="px-3 pt-1 text-sm text-text-muted">
                Créé avec une mise en page standard. Certaines options avancées peuvent manquer.
              </p>
            )}
            {/* 0.92 : l'avertissement du contrôle, sauf si le message le dit déjà (reçu). */}
            {file.avertissement && !message.content.includes(file.avertissement) && (
              <p className="px-3 pt-1 text-sm text-text" data-testid="avertissement-fichier">
                À savoir : {file.avertissement}
              </p>
            )}
            <div className="flex items-center gap-1.5 px-2 py-2">
              <button
                type="button"
                onClick={() => handleSkillFileDownload(file)}
                disabled={skillDownloading}
                className={cn(
                  'flex-1 px-2.5 py-1.5 rounded-md text-sm font-medium text-text',
                  'bg-surface-2 border border-border hover:border-accent-cyan/50 transition-all',
                  skillDownloading && 'opacity-60 cursor-wait'
                )}
                title={`Télécharger ${file.file_name}`}
              >
                {skillDownloading ? 'Téléchargement…' : 'Télécharger'}
              </button>
              {file.local_dir && (
                <button
                  type="button"
                  onClick={handleRevealInFolder}
                  className="flex-1 px-2.5 py-1.5 rounded-md text-sm font-medium text-text bg-surface-2 border border-border hover:border-accent-cyan/50 transition-all"
                >
                  Afficher dans le dossier
                </button>
              )}
            </div>
          </div>
        ))}

        {message.detailTechnique && (
          // Lot odoo4 : texte d'un serveur externe, rendu comme texte brut (jamais en Markdown).
          <details className="mt-2 text-xs text-text-muted">
            <summary className="cursor-pointer">Détail technique</summary>
            <p className="mt-1 whitespace-pre-wrap [overflow-wrap:anywhere]" data-testid="detail-technique">{message.detailTechnique}</p>
          </details>
        )}

        {message.dossierCree && (
          <div className="mt-2 space-y-2">
            <p className="text-sm text-text-muted [overflow-wrap:anywhere]">{message.dossierCree}</p>
            <button
              type="button"
              onClick={() => void ouvrirDossierCree(message.id).catch(() =>
                useStatusStore.getState().addNotification({
                  type: 'error',
                  title: 'Impossible d’ouvrir le dossier',
                  message: 'Vérifie que le chemin indiqué dans le fil est toujours accessible.',
                }))}
              className="rounded-md border border-border px-3 py-1.5 text-sm font-medium text-text hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Ouvrir le dossier
            </button>
          </div>
        )}

        {/* Streaming cursor indicator */}
        {message.isStreaming && (
          <span className="inline-block w-0.5 h-5 bg-accent-cyan animate-pulse ml-1 rounded-full shadow-[0_0_8px_rgba(34,211,238,0.5)]" />
        )}

        {/* Message metadata (US-ESC-01, US-ESC-02) */}
        {!isUser && !message.isStreaming && (message.uncertainty || message.usage || message.contexte) && (
          <div className="mt-3 pt-2 border-t border-border/50 flex flex-wrap items-center gap-3 text-xs text-text-muted">
            {/* Uncertainty indicator */}
            {message.uncertainty?.is_uncertain && (
              <div
                className={cn(
                  'flex items-center gap-1.5 px-2 py-1 rounded-sm',
                  message.uncertainty.confidence_level === 'low'
                    ? 'bg-error/10 text-error'
                    : message.uncertainty.confidence_level === 'medium'
                    ? 'bg-agent-amber/10 text-agent-amber'
                    : 'bg-agent-green/10 text-agent-green'
                )}
                title={message.uncertainty.uncertainty_phrases.join(', ')}
              >
                <AlertCircle className="w-3 h-3" />
                <span>
                  {message.uncertainty.confidence_level === 'low'
                    ? 'Confiance faible'
                    : message.uncertainty.confidence_level === 'medium'
                    ? 'Confiance moyenne'
                    : 'Confiance haute'}
                </span>
              </div>
            )}

            {/* P0-IA-3 : badge local/cloud par message (constat C1/C2) */}
            {(() => {
              const prov = message.provider ?? message.usage?.provider;
              if (!prov) return null;
              // B-1156 : un modèle Ollama Cloud part chez ollama.com.
              const isLocal = prov === 'ollama' && !estModeleOllamaCloud(message.usage?.model ?? '');
              return (
                <div
                  className={`flex items-center gap-1.5 px-2 py-1 rounded-sm ${
                    isLocal ? 'bg-agent-green/10 text-agent-green' : 'bg-agent-amber/10 text-agent-amber'
                  }`}
                  title={
                    isLocal
                      ? 'Réponse locale (Ollama) : le traitement est resté sur ta machine. D\'autres échanges peuvent sortir (recherche web, mise à jour, comptes raccordés).'
                      : `Réponse cloud (${prov}) : le traitement est sorti vers le fournisseur du modèle`
                  }
                >
                  {isLocal ? <Cpu className="w-3 h-3" /> : <Cloud className="w-3 h-3" />}
                  <span>{isLocal ? 'Local' : 'Cloud'}</span>
                  {forfaitChatGPT && <span>Forfait ChatGPT</span>}
                </div>
              );
            })()}

            {message.contexte && (
              <p
                tabIndex={0}
                className="text-text-muted rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-bg"
              >
                {texteContexteTransmis(message.contexte)}
              </p>
            )}

            {/* Usage/cost display */}
            {message.usage && (
              <div
                className="flex items-center gap-1.5 px-2 py-1 rounded-sm bg-surface"
                title={coutReponse === undefined
                  ? 'Jetons utilisés pour cette réponse.'
                  : "Coût estimé de cette requête API (consommation de tokens). Ce n'est pas une facture."}
              >
                <Coins className="w-3 h-3" />
                <span>
                  {message.usage.input_tokens + message.usage.output_tokens} tokens
                  {coutReponse !== undefined && coutReponse > 0 && (
                    <> - {formaterCout(coutReponse, 4)}</>
                  )}
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    </motion.div>
  );
}, arePropsEqual);
