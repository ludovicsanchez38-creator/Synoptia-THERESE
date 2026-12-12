/**
 * 17 octies (0.91, Ludo 06/12 « comme dans Claude ») : carte des questions de
 * Thérèse. Choix à cliquer (puces au style d'ActionChips), champ libre, et
 * la réponse part dans la conversation comme un message tapé.
 *
 * Une seule question à choix unique : un clic sur un choix envoie aussitôt.
 * Plusieurs questions : on sélectionne, on complète, « Envoyer les réponses »
 * part en un seul message. Après l'envoi la carte se fige.
 */
import { useRef, useState } from 'react';
import { cn } from '../../lib/utils';
import { formaterReponses, type QuestionTherese, type ReponseQuestion } from '../../lib/questionsTherese';
import { useStatusStore } from '../../stores/statusStore';
import { VoiceDictationButton } from './VoiceDictationButton';

interface CarteQuestionsProps {
  questions: QuestionTherese[];
  /** Renvoie `false` si la réponse n'a pas pu partir : la carte reste active. */
  onRepondre: (texte: string) => boolean | void;
  /** Figée d'office : la conversation a déjà continué après cette question. */
  desactivee?: boolean;
  /** Dans le fil, le premier message de la personne après cette carte, ou null en attendant. */
  reponseDuFil?: string | null;
}

const PUCE = 'flex items-center gap-1.5 px-2.5 py-1 rounded-full text-sm border transition-all disabled:opacity-60 disabled:cursor-default';

export function CarteQuestions({ questions, onRepondre, desactivee = false, reponseDuFil }: CarteQuestionsProps) {
  const [reponses, setReponses] = useState<ReponseQuestion[]>(() => questions.map(() => ({ choix: [], libre: '' })));
  const [reponse, setReponse] = useState<string | null>(null);
  // Un clic peut simplement remplir la saisie, par exemple si le modèle est indisponible.
  const envoye = reponse !== null && (reponseDuFil === undefined || reponseDuFil === reponse);
  // Un choix unique fait pendant la dictée remplace cette prise.
  // Le rappel de transcription peut venir d’un rendu antérieur au clic.
  const prisesRemplacees = useRef(new Set<number>());
  const [dictees, setDictees] = useState<boolean[]>([]);
  const [microActif, setMicroActif] = useState<number | null>(null);
  const dicteeEnCours = microActif !== null || dictees.some(Boolean);
  const fige = desactivee || reponseDuFil != null || envoye;
  const envoiDirect = questions.length === 1 && !questions[0].multiple;
  const texte = formaterReponses(questions, reponses);

  const envoyer = (message: string) => {
    if (fige || dicteeEnCours || !message.trim()) return;
    if (onRepondre(message) !== false) setReponse(message);
  };

  const modifier = (index: number, maj: (r: ReponseQuestion) => ReponseQuestion) => {
    setReponses((actuelles) => actuelles.map((r, i) => (i === index ? maj(r) : r)));
  };

  const repondreLibrement = (index: number, saisie: string, dictee = false) => {
    modifier(index, (r) => {
      const libre = dictee && r.libre.trim() ? `${r.libre.trimEnd()} ${saisie}` : saisie;
      // À choix unique, « Ou ta réponse » remplace le bouton sélectionné.
      return { libre, choix: questions[index].multiple || !libre.trim() ? r.choix : [] };
    });
  };

  const choisir = (index: number, choix: string) => {
    if (fige) return;
    if (envoiDirect) {
      envoyer(choix);
      return;
    }
    if (!questions[index].multiple && (dictees[index] || microActif === index)) {
      prisesRemplacees.current.add(index);
    }
    modifier(index, (r) => {
      if (!questions[index].multiple) return { libre: '', choix: r.choix[0] === choix ? [] : [choix] };
      return { ...r, choix: r.choix.includes(choix) ? r.choix.filter((c) => c !== choix) : [...r.choix, choix] };
    });
  };

  return (
    <div
      role="group"
      aria-label="Questions de THÉRÈSE"
      className="mt-3 rounded-md border border-border/60 bg-surface-elevated/60 p-3 text-sm"
    >
      <div className="space-y-3">
        {questions.map((q, index) => {
          const idChamp = `question-${index}-${q.intitule.length}`;
          return (
            <div key={`${index}-${q.intitule}`}>
              <p className="mb-1.5 font-semibold text-text">{q.intitule}</p>
              {q.choix.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {q.choix.map((choix) => {
                    const actif = reponses[index].choix.includes(choix);
                    return (
                      <button
                        key={choix}
                        type="button"
                        disabled={fige || (envoiDirect && dicteeEnCours)}
                        aria-pressed={envoiDirect ? undefined : actif}
                        onClick={() => choisir(index, choix)}
                        className={cn(
                          PUCE,
                          actif
                            ? 'border-accent-cyan/70 bg-surface text-text'
                            : 'border-border bg-surface-2 text-text-muted hover:border-accent-cyan/50 hover:text-text',
                        )}
                      >
                        {choix}
                      </button>
                    );
                  })}
                </div>
              )}
              {q.libre && (
                <div className="mt-1.5 flex items-center gap-1.5">
                <input
                  id={idChamp}
                  type="text"
                  disabled={fige}
                  value={reponses[index].libre}
                  aria-label={q.choix.length > 0 ? `${q.intitule} (autre réponse)` : q.intitule}
                  placeholder={q.choix.length > 0 ? 'Ou ta réponse…' : 'Ta réponse…'}
                  onChange={(e) => repondreLibrement(index, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      envoyer(texte);
                    }
                  }}
                  className="w-full rounded-md border border-border bg-surface px-2 py-1.5 text-text disabled:opacity-60"
                />
                {/* Relance 19h40 : la dictée du chat, qui complète le champ sans l'écraser. */}
                <VoiceDictationButton
                  testId={`question-${index}-dictee`}
                  idleLabel={`Dicter la réponse à « ${q.intitule} »`}
                  disabled={fige || (microActif !== null && microActif !== index)}
                  onCaptureChange={(active) => {
                    if (active && microActif === null) setMicroActif(index);
                    if (!active && microActif === index) setMicroActif(null);
                  }}
                  onBusyChange={(occupe) => {
                    // Chaque micro signale son propre état, y compris au montage.
                    if (occupe === Boolean(dictees[index])) return;
                    if (occupe) prisesRemplacees.current.delete(index);
                    setDictees((actuelles) => {
                      const suivantes = [...actuelles];
                      suivantes[index] = occupe;
                      return suivantes;
                    });
                  }}
                  onTranscript={(dicte) => {
                    if (!prisesRemplacees.current.has(index)) repondreLibrement(index, dicte, true);
                  }}
                  onError={(erreur) => useStatusStore.getState().addNotification({ type: 'error', title: 'Dictée impossible', message: erreur })}
                />
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex items-center justify-end gap-2">
        {envoye && <span className="text-xs text-text-muted">Réponses envoyées</span>}
        {/* 0.91 (lot cartes) : une carte figée dit pourquoi, au lieu d'un bouton grisé. */}
        {!envoye && fige && (
          <span className="text-xs text-text-muted">La conversation a continué : réponds dans la saisie si besoin.</span>
        )}
        {!fige && (!envoiDirect || questions[0].libre) && (
          <button
            type="button"
            disabled={fige || dicteeEnCours || !texte}
            onClick={() => envoyer(texte)}
            className="rounded-md bg-accent-fill px-2.5 py-1 text-sm font-semibold text-accent-ink disabled:opacity-40"
          >
            {envoiDirect ? 'Envoyer' : 'Envoyer les réponses'}
          </button>
        )}
      </div>
    </div>
  );
}
