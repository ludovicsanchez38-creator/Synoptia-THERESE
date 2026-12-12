/**
 * THÉRÈSE v2 - PanelContainer (US-016)
 *
 * Gère l'affichage conditionnel de tous les panneaux lazy-loaded.
 * Extrait de ChatLayout.tsx pour réduire sa complexité.
 */

import { lazy, Suspense, useCallback, useRef } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { X } from '../../lib/icones';
import { extraireQuestions } from '../../lib/questionsTherese';
import { texteSansMarkdown } from '../../lib/texteSansMarkdown';
import { usePanelStore } from '../../stores/panelStore';
import { CreateCommandForm } from '../guided/CreateCommandForm';
import { listUserCommands, createUserCommand, type UserCommand } from '../../services/api/commands';
import type { SlashCommand } from './SlashCommandsMenu';

// Lazy-loaded panels (UltraJury perf: réduire le bundle initial)
// L6 : MemoryPanel n'est plus un tiroir ici, c'est une vue rendue par ChatLayout.
const ContactModal = lazy(() =>
  import('../memory/ContactModal').then((m) => ({ default: m.ContactModal }))
);
const ProjectModal = lazy(() =>
  import('../memory/ProjectModal').then((m) => ({ default: m.ProjectModal }))
);
const SettingsModal = lazy(() =>
  import('../settings/SettingsModal').then((m) => ({ default: m.SettingsModal }))
);
const AtelierPanel = lazy(() =>
  import('../atelier/AtelierPanel').then((m) => ({ default: m.AtelierPanel }))
);
// Correctif KO Syn 2.2 : la bibliothèque de prompts vivait dans HomeCommands
// (chat home only) -> morte depuis ⌘K ailleurs. On la monte globalement.
const PromptLibrary = lazy(() =>
  import('../prompts/PromptLibrary').then((m) => ({ default: m.PromptLibrary }))
);

import { Z_LAYER } from '../../styles/z-layers';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';

function PromptLibraryDialog({
  onClose,
  onSelectPrompt,
}: {
  onClose: () => void;
  onSelectPrompt: (text: string) => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(dialogRef, {
    active: true,
    onEscape: onClose,
    isolateBackground: true,
  });

  return (
    <div
      className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center bg-black/60 backdrop-blur-sm p-4`}
      onClick={onClose}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Bibliothèque de prompts"
        tabIndex={-1}
        className="w-full max-w-3xl h-[85vh] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <Suspense fallback={<div role="status">Chargement de la bibliothèque...</div>}>
          <PromptLibrary onSelectPrompt={onSelectPrompt} onClose={onClose} />
        </Suspense>
      </div>
    </div>
  );
}

interface PanelContainerProps {
  onUserCommandsRefresh: (commands: SlashCommand[]) => void;
}

// La carte de validation s'adresse à l'auteur de la commande. Garder les
// exemples de cartes dans les étapes et les questions sur les données.
function sansValidationFinale(reponse: string): string {
  const debut = reponse.lastIndexOf('\n```questions');
  if (debut < 0) return reponse;
  const carte = extraireQuestions(reponse.slice(debut));
  if (!carte || carte.texte || !carte.questions.some(question =>
    /^(?:validez-vous|valides-tu) (?:ce skill|cette méthode|cette commande)(?:\s|\?|$)/i.test(question.intitule)
    || /^(?:sous|dans) quel format enregistrer (?:le skill|la méthode|la commande)\s*\?$/i.test(question.intitule),
  )) return reponse;
  return reponse.slice(0, debut).replace(/\nTitre supposé\s*:\s*«[^»\n]+»\.?\s*$/i, '');
}

function methodeDeLaReponse(reponse: string): string {
  const lignes = sansValidationFinale(reponse).split(/\r?\n/);
  const texteDeRubrique = (ligne: string) => texteSansMarkdown(ligne)
    .replace(/^\d+[.)]\s+/, '').replace(/’/g, "'");
  const debut = lignes.findIndex(ligne =>
    /^(?:partie\s+1\s*[-\u2013\u2014:]\s*)?(?:la\s+)?méthode(?:\s+réutilisable)?\s*:?(?:\s*\([^)]*\))?$/i
      .test(texteDeRubrique(ligne)),
  );
  const titreDesDonnees = (ligne: string) => {
    const titre = texteDeRubrique(ligne)
      .replace(/^démonstration(?: de la séparation)?\s*\((.+),\s*hors (?:skill|méthode|commande)\)\s*:?$/i, '$1')
      .replace(/^ce qui n'est pas réutilisable\s*\((.+)\)\s*:?$/i, '$1');
    if (/^(?:exemple\s+appliqué|ce qui est propre à l'exemple)(?:\s*\([^)]*\))?\s*:?$/i.test(titre)) return true;
    return /^(?:partie\s+2\s*[-\u2013\u2014:]\s*)?(?:les\s+)?données\s+(?:de\s+(?:(?:cet|l')\s*)?|d'\s*)exemple\b/i
      .test(titre);
  };
  // Un bloc Markdown qui contient la méthode se termine avant les
  // commentaires du modèle. Un exemple de code dans la méthode en fait partie.
  const clotureDuBloc = (debut: number) => {
    let index = debut - 1;
    while (index >= 0 && !lignes[index].trim()) index--;
    const ouverture = lignes[index]?.trim().match(/^(`{3,}|~{3,})\s*(?:markdown|md)?$/i)?.[1];
    if (!ouverture) return -1;
    return lignes.findIndex((ligne, i) => i > debut && ligne.trim().startsWith(ouverture)
      && /^(?:`+|~+)$/.test(ligne.trim()));
  };
  if (debut >= 0) {
    const cloture = clotureDuBloc(debut);
    const fin = lignes.findIndex((ligne, index) => index > debut && (index === cloture || titreDesDonnees(ligne)));
    if (fin >= 0) {
      return lignes.slice(debut, fin).join('\n').replace(/\n(?:\s*[-*_]{3,})\s*$/, '').trim();
    }
  }

  const intitules = lignes.map(ligne => texteDeRubrique(ligne).replace(/\s*:\s*$/, '').toLowerCase());
  const titreSkill = intitules.findIndex(ligne => /^(?:skill|compétence)(?:\s*:\s*|\s+[-\u2013\u2014]\s+)\S/.test(ligne));
  const debutSkill = titreSkill >= 0 ? titreSkill : intitules.findIndex(ligne => /^quand l'utiliser\b/.test(ligne));
  if (debutSkill < 0) return '';
  const exemple = /^exemple(?:\s*[:(]|\s+de\b|$)/;
  const cloture = clotureDuBloc(debutSkill);
  const finSkill = lignes.findIndex((ligne, index) => index > debutSkill && (
    /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(ligne) || titreDesDonnees(ligne)
    || index === cloture || exemple.test(intitules[index])
  ));
  const fin = finSkill < 0 ? lignes.length : finSkill;
  const rubriques = intitules.slice(debutSkill, fin);
  const attendues = [/^étapes\b/, /^(?:contrôles|vérifications)\b/];
  if (titreSkill < 0) {
    attendues.push(/^questions à poser\b/, /^sources nécessaires\b/, /^format du résultat\b/);
  }
  return attendues.every(attendue => rubriques.some(ligne => attendue.test(ligne)))
    ? lignes.slice(debutSkill, fin).join('\n').trim()
    : '';
}

export function PanelContainer({ onUserCommandsRefresh }: PanelContainerProps) {
  const commandeRef = useRef<HTMLDivElement>(null);
  const {
    showSettings,
    requestedSettingsTab,
    requestedSettingsSection,
    showContactModal,
    showProjectModal,
    showSaveCommand,
    showPromptLibrary,
    editingContact,
    contactPrerempli,
    editingProject,
    saveCommandData,
    closeSettings,
    closeContactModal,
    closeProjectModal,
    closeSaveCommand,
    closePromptLibrary,
  } = usePanelStore();
  const methode = saveCommandData ? methodeDeLaReponse(saveCommandData.assistantContent) : '';

  useDialogFocusTrap(commandeRef, { active: showSaveCommand && Boolean(saveCommandData), onEscape: closeSaveCommand, isolateBackground: true });

  const handleMemorySaved = useCallback(() => {
    // Les vues persistantes (Projets en content-swap) détiennent leur propre cache et
    // ne re-montent pas au save : on les notifie pour qu'elles se resynchronisent.
    window.dispatchEvent(new CustomEvent('therese:memory-changed'));
  }, []);

  const handleSaveCommandSubmit = useCallback(
    async (data: {
      name: string;
      description: string;
      category: string;
      icon: string;
      show_on_home: boolean;
      content: string;
    }) => {
      await createUserCommand(data);
      closeSaveCommand();
      // Rafraîchir les commandes slash
      const commands = await listUserCommands();
      const slashCmds: SlashCommand[] = commands.map((cmd: UserCommand) => ({
        id: `user-${cmd.name}`,
        name: cmd.name,
        description: cmd.description || cmd.name,
        icon: null,
        prefix: cmd.content,
      }));
      onUserCommandsRefresh(slashCmds);
    },
    [closeSaveCommand, onUserCommandsRefresh]
  );

  return (
    <>
      {/* Lazy-loaded panels (chargés à la demande) */}
      <Suspense
        fallback={
          <div className="flex items-center justify-center h-full">
            <div role="status" className="text-text-muted">Chargement...</div>
          </div>
        }
      >
        {/* Settings Modal */}
        <SettingsModal
          isOpen={showSettings}
          onClose={closeSettings}
          requestedTab={requestedSettingsTab}
          requestedSection={requestedSettingsSection}
        />

        {/* Contact Modal */}
        <ContactModal
          isOpen={showContactModal}
          onClose={closeContactModal}
          onSaved={handleMemorySaved}
          contact={editingContact}
          prerempli={contactPrerempli}
        />

        {/* Project Modal */}
        <ProjectModal
          isOpen={showProjectModal}
          onClose={closeProjectModal}
          onSaved={handleMemorySaved}
          project={editingProject}
        />

        {/* Board de Décision */}
        {/* 0.90 (lot 3) : le Board vit dans le volet Décision de la coque,
            monté une fois et gardé (la question et la délibération durent). */}

        {/* Atelier - Agents IA Embarqués */}
        <AtelierPanel />

      </Suspense>

      {/* Bibliothèque globale : la structure modale est montée même pendant le chargement lazy. */}
      {showPromptLibrary && (
        <PromptLibraryDialog
          onClose={closePromptLibrary}
          onSelectPrompt={(text) => {
            closePromptLibrary();
            window.dispatchEvent(new CustomEvent('therese:insert-prompt', { detail: text }));
          }}
        />
      )}

      {/* Modale « Enregistrer comme commande » (B-1479) */}
      <AnimatePresence>
        {showSaveCommand && saveCommandData && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center bg-black/60 backdrop-blur-sm`}
            onClick={closeSaveCommand}
          >
            <motion.div
              ref={commandeRef}
              tabIndex={-1}
              role="dialog"
              aria-modal="true"
              aria-label="Enregistrer comme commande"
              initial={{ opacity: 0, scale: 0.95, y: 20 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: 20 }}
              transition={{ duration: 0.2 }}
              className="relative mx-4 flex max-h-[80vh] w-full max-w-lg flex-col overflow-hidden rounded-md border border-border bg-surface-elevated p-6 shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              {/* Bouton fermer */}
              <button
                type="button"
                aria-label="Fermer la commande"
                onClick={closeSaveCommand}
                className="absolute top-3 right-3 p-1.5 rounded-md hover:bg-surface text-text-muted hover:text-text transition-colors"
              >
                <X className="w-4 h-4" />
              </button>

              <CreateCommandForm
                onSubmit={handleSaveCommandSubmit}
                onBack={closeSaveCommand}
                initialContent={methode || saveCommandData.userPrompt}
                initialDescription={methode ? 'Réutilise la méthode de cette conversation.' : saveCommandData.assistantContent}
                capturedPreview={saveCommandData.assistantContent}
              />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
