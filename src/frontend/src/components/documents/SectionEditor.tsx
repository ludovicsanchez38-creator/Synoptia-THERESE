/**
 * THÉRÈSE v2 - SectionEditor (Atelier documentaire, D3)
 *
 * Édite la section active de la trame : titre + consigne (PATCH au blur),
 * contenu markdown rendu, rédaction en streaming SSE (D1). Composant
 * purement présentationnel + interaction (props uniquement, aucun accès
 * direct au store) - la mécanique du flux chunk par chunk (concaténation,
 * rechargement canonique au chunk `done`, conservation du partiel au chunk
 * `error`) est celle de `documentStore.draftSection` et déjà couverte par
 * `documentStore.test.ts` ; ce composant se contente d'être réactif au
 * `section.content` qu'on lui passe, re-rendu à chaque chunk par le parent
 * (`DocumentWorkspace`, abonné au store).
 *
 * Rendu markdown : react-markdown + remark-gfm, config sémantique alignée
 * sur `MessageBubble.tsx` (chat) - dupliquée ici plutôt que factorisée pour
 * ne pas toucher au chat (hors périmètre D3) ; réduite (pas de coloration
 * syntaxique de code, les sections de document sont surtout de la prose).
 * Pendant le stream, texte brut préformaté (mêmes raisons que MessageBubble :
 * éviter les sauts de mise en page d'un parsing markdown partiel).
 *
 * Préremplissage de l'instruction (D4, « Explorer » d'une piste) :
 * `instructionPrefill` est un prop consommé UNE FOIS par un effet dédié,
 * indépendant de l'effet de reset section?.id ci-dessous - il doit s'appliquer
 * que la section d'origine de la piste devienne active à cet instant OU
 * qu'elle le soit déjà (pas de dépendance à un changement de section). Le
 * parent (`DocumentWorkspace`) efface son état après consommation via
 * `onInstructionPrefillApplied` (évite un réemploi si l'utilisateur navigue
 * plus tard vers une autre section puis revient sur celle-ci).
 *
 * Revue adversariale lot D (finding H) : si le champ instruction contient
 * déjà une saisie de l'utilisateur au moment où le préremplissage arrive, on
 * ne l'ÉCRASE PAS - on l'AJOUTE (séparateur « ; », le champ est un `<input>`
 * mono-ligne). `setInstruction` utilise une mise à jour fonctionnelle pour
 * lire l'état courant sans dépendre de `instruction` dans les deps de l'effet
 * (qui ne doit se déclencher qu'au changement de `instructionPrefill`).
 */
import { Spinner } from '../ui/Spinner';
import { useEffect, useRef, useState } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { AlertCircle, CheckCircle2, FileEdit, RotateCcw, Sparkles } from '../../lib/icones';
import { Button } from '../ui/Button';
import { Alerte } from '../ui/Alerte';
import { EtatVide } from '../ui/EtatVide';
import { Etiquette } from '../ui/Etiquette';
import { Input } from '../ui/Input';
import { Textarea } from '../ui/Textarea';
import { ImageNonAffichee } from '../ui/ImageNonAffichee';
import type { DocumentSection, SectionUpdateRequest } from '../../services/api/documents';

// =============================================================================
// STATUTS (mêmes tags carrés theme-aware que OutlineTree)
// =============================================================================

const STATUS_META: Record<DocumentSection['status'], { label: string; ton: 'neutre' | 'attention' | 'succes' }> = {
  vide: { label: 'Vide', ton: 'neutre' },
  brouillon: { label: 'Brouillon', ton: 'attention' },
  validee: { label: 'Validée', ton: 'succes' },
};

// =============================================================================
// RENDU MARKDOWN (config alignée sur MessageBubble.tsx)
// =============================================================================

const markdownComponents: Components = {
  p({ children }) {
    return <p className="mb-3 last:mb-0 leading-relaxed">{children}</p>;
  },
  // B-1050 : une image écrite par le modèle n'est jamais chargée.
  img({ alt }) {
    return <ImageNonAffichee alt={alt} />;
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
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">
        {children}
      </a>
    );
  },
  h1({ children }) {
    return <h1 className="text-xl font-bold mb-3 mt-4 first:mt-0">{children}</h1>;
  },
  h2({ children }) {
    return <h2 className="text-lg font-bold mb-2 mt-4 first:mt-0">{children}</h2>;
  },
  h3({ children }) {
    return <h3 className="text-base font-bold mb-2 mt-3 first:mt-0">{children}</h3>;
  },
  blockquote({ children }) {
    return <blockquote className="border-l-4 border-accent pl-4 my-3 text-text-muted italic">{children}</blockquote>;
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
  code({ className, children }) {
    const isBlock = /language-/.test(className || '');
    if (isBlock) {
      return (
        <pre className="my-3 p-3 rounded-md bg-bg border border-border overflow-x-auto text-sm">
          <code>{children}</code>
        </pre>
      );
    }
    return <code className="px-1.5 py-0.5 rounded-sm bg-bg text-accent text-sm font-mono">{children}</code>;
  },
  table({ children }) {
    return (
      <div className="overflow-x-auto my-3">
        <table className="min-w-full border border-border rounded-md overflow-hidden">{children}</table>
      </div>
    );
  },
  th({ children }) {
    return <th className="px-3 py-2 bg-surface text-left text-sm font-medium border-b border-border">{children}</th>;
  },
  td({ children }) {
    return <td className="px-3 py-2 text-sm border-b border-border">{children}</td>;
  },
};

// =============================================================================
// PROPS
// =============================================================================

export interface SectionEditorProps {
  section: DocumentSection | null;
  isStreaming: boolean;
  error: string | null;
  onUpdateSection: (sectionId: string, payload: SectionUpdateRequest) => void;
  onDraft: (sectionId: string, instruction?: string) => void;
  onValidate: (sectionId: string) => void | Promise<void>;
  /** Texte à poser dans le champ instruction (D4, « Explorer » d'une piste). */
  instructionPrefill?: string | null;
  /** Appelé juste après consommation de `instructionPrefill` (le parent efface son état). */
  onInstructionPrefillApplied?: () => void;
  /** B-627 : la trame est en cours de génération et n'a encore aucune section. */
  trameEnCours?: boolean;
  /** P-056 : demander l'arrêt de la génération de trame. */
  onAnnulerTrame?: () => void;
  /** P-056 : l'arrêt a été demandé, on attend que le moteur s'arrête. */
  arretDemande?: boolean;
}

// =============================================================================
// COMPOSANT
// =============================================================================

export function SectionEditor({
  section,
  isStreaming,
  error,
  onUpdateSection,
  onDraft,
  onValidate,
  instructionPrefill,
  onInstructionPrefillApplied,
  trameEnCours = false,
  onAnnulerTrame,
  arretDemande = false,
}: SectionEditorProps) {
  const [titleDraft, setTitleDraft] = useState('');
  // B-1446 : la validation peut durer près d'une minute (résumé par un
  // modèle local) ; le bouton le dit et ne se relance pas.
  const [validationEnCours, setValidationEnCours] = useState(false);
  const [briefDraft, setBriefDraft] = useState('');
  const [instruction, setInstruction] = useState('');
  const [lastInstruction, setLastInstruction] = useState<string | undefined>(undefined);
  const zoneContenuRef = useRef<HTMLDivElement>(null);
  const commandeFocalisee = useRef<HTMLElement | null>(null);
  const instructionRef = useRef<HTMLInputElement>(null);

  // B-288 : au démarrage de la rédaction, toutes les commandes de la barre
  // passent en `disabled` - y compris celle qui vient d'être actionnée. Les
  // navigateurs rendent alors le focus au corps du document (jsdom, lui, le
  // laisse sur l'élément désactivé) et la tabulation suivante repart du haut
  // de la page (RULES-DESIGN §9.2, WCAG 2.4.3). Les deux formes sont traitées
  // ici, et le focus n'est déplacé que si la commande qui le portait est
  // devenue injoignable.
  useEffect(() => {
    if (!isStreaming) return;
    const precedent = commandeFocalisee.current;
    if (!precedent) return;
    const injoignable =
      !precedent.isConnected || (precedent as HTMLButtonElement).disabled === true;
    if (!injoignable) return;
    const actif = document.activeElement;
    if (actif !== precedent && actif !== null && actif !== document.body) return;
    commandeFocalisee.current = null;
    zoneContenuRef.current?.focus();
  }, [isStreaming]);

  // Reset des buffers locaux uniquement quand la SECTION ACTIVE change (pas
  // à chaque re-render pendant le stream, sinon un titre en cours de frappe
  // serait écrasé par le contenu qui arrive chunk par chunk).
  useEffect(() => {
    setTitleDraft(section?.title ?? '');
    setBriefDraft(section?.brief ?? '');
    setInstruction('');
    setLastInstruction(undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- volontaire : uniquement au changement de section.id
  }, [section?.id]);

  // Préremplissage (D4, « Explorer » d'une piste) : effet SÉPARÉ du reset
  // ci-dessus - doit s'appliquer même si la section d'origine était DÉJÀ la
  // section active (donc section?.id n'a pas changé). Dans le même commit où
  // le parent change aussi la section active, les deux effets s'exécutent
  // dans l'ordre déclaré (reset puis préremplissage) : le résultat net est
  // le texte de la piste, jamais un champ vide.
  useEffect(() => {
    if (instructionPrefill) {
      // Finding H : préserve une saisie en cours plutôt que de l'écraser.
      setInstruction((prev) => (prev.trim() ? `${prev}; ${instructionPrefill}` : instructionPrefill));
      onInstructionPrefillApplied?.();
      // B-628 : le champ était prérempli à 1 247 px de haut dans une fenêtre
      // de 800 px, sans rien qui le signale. On l'amène à l'écran et on lui
      // donne le focus : l'effet d'« Explorer » devient visible.
      const champ = instructionRef.current;
      if (champ) {
        champ.scrollIntoView?.({ block: 'nearest' });
        champ.focus();
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- volontaire : uniquement au changement du préremplissage (mise à jour fonctionnelle, pas besoin de `instruction` en dep)
  }, [instructionPrefill]);

  if (!section) {
    if (trameEnCours) {
      // B-627 : sans section, inviter à « sélectionner une section » mentait
      // pendant la génération de la trame.
      return (
        <div className="flex-1 min-h-0 min-w-0 flex items-center justify-center text-center px-6 max-[720px]:min-h-40" data-testid="section-editor-empty">
          <div>
            <p role="status" className="text-sm text-text-muted">
              La trame est en cours de génération. Les sections à rédiger apparaîtront ici dès qu'elle sera prête.
            </p>
            {/* P-056 : un levier d'arrêt, visible tant que ça tourne. */}
            {onAnnulerTrame && (
              <Button
                variant="secondary"
                size="md"
                onClick={onAnnulerTrame}
                disabled={arretDemande}
                className="mt-3"
              >
                {arretDemande ? 'Arrêt demandé…' : 'Annuler la génération'}
              </Button>
            )}
          </div>
        </div>
      );
    }
    return (
      <EtatVide
        titre="Aucune section sélectionnée"
        className="flex-1 min-h-0 min-w-0 flex flex-col items-center justify-center max-[720px]:min-h-40"
        data-testid="section-editor-empty"
      >
        Sélectionne une section dans la trame pour la rédiger.
      </EtatVide>
    );
  }

  const isValidee = section.status === 'validee';
  const meta = STATUS_META[section.status];
  const canValidate = !isValidee && !isStreaming && section.content.trim().length > 0;

  function handleTitleBlur() {
    const value = titleDraft.trim();
    if (section && value !== section.title) {
      onUpdateSection(section.id, { title: value });
    }
  }

  function handleBriefBlur() {
    if (section && briefDraft !== section.brief) {
      onUpdateSection(section.id, { brief: briefDraft });
    }
  }

  function handleRedact() {
    if (!section) return;
    setLastInstruction(undefined);
    onDraft(section.id);
  }

  function handleRetouch() {
    if (!section) return;
    const value = instruction.trim();
    if (!value) return;
    setLastInstruction(value);
    onDraft(section.id, value);
    setInstruction('');
  }

  function handleResume() {
    if (!section) return;
    if (lastInstruction) {
      onDraft(section.id, lastInstruction);
    } else {
      onDraft(section.id);
    }
  }

  async function handleValidate() {
    if (!section || validationEnCours) return;
    setValidationEnCours(true);
    try {
      await onValidate(section.id);
    } finally {
      setValidationEnCours(false);
    }
  }

  return (
    <div
      className="flex-1 min-h-0 min-w-0 flex flex-col overflow-y-auto max-[720px]:basis-auto max-[720px]:shrink-0 max-[720px]:overflow-visible"
      data-testid="section-editor"
      onFocus={(e) => {
        commandeFocalisee.current = e.target as HTMLElement;
      }}
    >
      {/* Titre + consigne (PATCH au blur) */}
      <div className="px-5 py-4 border-b border-border/40 space-y-3 shrink-0">
        <div className="flex items-center gap-2">
          <div className="flex-1 min-w-0">
            <Input
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={handleTitleBlur}
              placeholder="Titre de la section"
              aria-label="Titre de la section"
              disabled={isStreaming}
              className="text-lg font-semibold"
            />
          </div>
          <Etiquette ton={meta.ton}>
            {meta.label}
          </Etiquette>
        </div>
        <Textarea
          value={briefDraft}
          onChange={(e) => setBriefDraft(e.target.value)}
          onBlur={handleBriefBlur}
          placeholder="Consigne de rédaction"
          aria-label="Consigne de la section"
          rows={2}
          disabled={isStreaming}
        />
      </div>

      {/* Erreur causale + Reprendre */}
      {error && (
        <Alerte
          className="mx-5 mt-4 shrink-0"
          icone={<AlertCircle className="w-4 h-4" />}
          action={(
            <Button variant="secondary" size="md" onClick={handleResume}>
              <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
              Reprendre
            </Button>
          )}
        >
          {error}
        </Alerte>
      )}

      {/* Contenu : texte brut pendant le stream, markdown rendu sinon */}
      <div className="flex-1 px-5 py-4">
        <div
          className="prose prose-invert prose-sm max-w-none break-words"
          data-testid="section-content"
          ref={zoneContenuRef}
          tabIndex={-1}
        >
          {isStreaming ? (
            <div className="whitespace-pre-wrap break-words leading-relaxed">
              {/* B-633 : un modèle local peut raisonner plusieurs minutes avant
                  d'écrire. Le statut dit ce qui se passe, et une synthèse
                  vocale a enfin quelque chose à lire. */}
              <p role="status" className="mb-2 text-sm text-text-muted not-prose">
                {section.content
                  ? 'Rédaction en cours…'
                  : 'Rédaction lancée : le modèle prépare le texte, aucun mot reçu pour l’instant. Avec un modèle local, cela peut prendre plusieurs minutes.'}
              </p>
              {section.content}
              <span className="inline-block w-0.5 h-5 bg-accent animate-pulse ml-1 rounded-full align-text-bottom" />
            </div>
          ) : section.content ? (
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
              {section.content}
            </ReactMarkdown>
          ) : (
            <p className="text-sm text-text-muted italic">Pas encore de contenu - clique sur « Rédiger » pour démarrer.</p>
          )}
        </div>

        {isValidee && section.summary && (
          <div className="mt-6 pt-4 border-t border-border/30">
            <p className="text-xs font-semibold uppercase tracking-wide text-text-muted mb-1.5">Résumé</p>
            <p className="text-sm text-text-muted italic" data-testid="section-summary">
              {section.summary}
            </p>
          </div>
        )}
      </div>

      {/* Actions : instruction de retouche sur sa propre ligne (B-629 : 139 px
          de large quand elle partageait la ligne avec trois boutons), puis
          Rédiger / Retoucher / Valider */}
      <div className="px-5 py-3.5 border-t border-border/40 shrink-0 space-y-2">
        <div>
          <Input
            ref={instructionRef}
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder="Instruction de retouche (ex. plus concis, ajouter un exemple...)"
            aria-label="Instruction de retouche"
            disabled={isStreaming}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!isValidee && (
            <Button variant="ghost" size="sm" onClick={handleRedact} disabled={isStreaming}>
              <Sparkles className="w-4 h-4 mr-1.5" />
              Rédiger
            </Button>
          )}
          <Button variant="secondary" size="sm" onClick={handleRetouch} disabled={isStreaming || !instruction.trim()}>
            <FileEdit className="w-4 h-4 mr-1.5" />
            Retoucher
          </Button>
          {!isValidee && (
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleValidate()}
              disabled={!canValidate || validationEnCours}
              aria-busy={validationEnCours}
            >
              {validationEnCours ? <Spinner taille="ligne" className="mr-1.5" /> : <CheckCircle2 className="w-4 h-4 mr-1.5" />}
              {validationEnCours ? 'Validation…' : 'Valider'}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
