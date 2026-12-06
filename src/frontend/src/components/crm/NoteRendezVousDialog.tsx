import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { X } from '../../lib/icones';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { localDateKey } from '../../lib/civilDate';
import { grantCloudConsent, hasCloudConsent } from '../../lib/consent';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { importerTranscriptionRendezVous, saisirNoteDatee } from '../../services/api/meetingNotes';
import {
  resolveUseLocalForTranscription, transcribeCloudAudio, transcribeLocalAudio, VOICE_CLOUD_PROVIDER,
} from '../../services/api/voice';
import { Z_LAYER } from '../../styles/z-layers';
import { VoiceDictationButton } from '../chat/VoiceDictationButton';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { Textarea } from '../ui/Textarea';
import { PropositionSyntheseRendezVous } from './PropositionSyntheseRendezVous';

export const TITRE_NOTE_RENDEZ_VOUS = 'Note après rendez-vous ou appel';
const LIMITE_NOTE = 1200;
const LIMITE_IMAGE = 10 * 1024 * 1024;
const CLASSE_ENTREE_FICHIER = 'block w-full text-sm text-text-muted file:mr-2 file:rounded-md file:border file:border-border file:bg-surface-2 file:px-2 file:py-1 file:text-text';

interface NoteRendezVousDialogProps {
  ficheId: string;
  nomFiche: string;
  onClose: () => void;
  onSaved: () => void;
}

export function NoteRendezVousDialog({ ficheId, nomFiche, onClose, onSaved }: NoteRendezVousDialogProps) {
  const dialogue = useRef<HTMLDivElement>(null);
  const entreeImage = useRef<HTMLInputElement>(null);
  const enregistrement = useRef(false);
  const saisieId = useRef<string | null>(null);
  const [jour, setJour] = useState(() => localDateKey(new Date()));
  const [titre, setTitre] = useState('');
  const [resume, setResume] = useState('');
  const [technique, setTechnique] = useState('');
  const [etapes, setEtapes] = useState('');
  const [rappel, setRappel] = useState(false);
  const [titreRappel, setTitreRappel] = useState('');
  const [jourRappel, setJourRappel] = useState('');
  const [transcription, setTranscription] = useState('');
  const [illustration, setIllustration] = useState<File | null>(null);
  const [erreurImage, setErreurImage] = useState('');
  const [sourceOccupee, setSourceOccupee] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState('');
  const prochainesEtapes = etapes.split('\n').map((ligne) => ligne.trim()).filter(Boolean);
  const texte = technique.trim() ? `${resume.trim()}\n\nInformations techniques\n${technique.trim()}` : resume.trim();

  const fermer = useCallback(() => {
    if (!enregistrement.current) onClose();
  }, [onClose]);
  useEffect(() => pushEscapeHandler(fermer), [fermer]);
  useDialogFocusTrap(dialogue, { active: true, isolateBackground: true });

  async function enregistrer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (enregistrement.current || sourceOccupee || gesteBloqueEnDemo()) return;
    if (!jour || !titre.trim() || !resume.trim() || (rappel && (!titreRappel.trim() || !jourRappel))) return;
    if (texte.length > LIMITE_NOTE) {
      setErreur('Le résumé et les informations techniques sont limités à 1 200 caractères au total.');
      return;
    }
    if (prochainesEtapes.length > 10 || prochainesEtapes.some((etape) => etape.length > 300)) {
      setErreur('Prévois jusqu’à 10 étapes de 300 caractères chacune.');
      return;
    }
    setErreur('');
    setEnvoi(true);
    enregistrement.current = true;
    try {
      saisieId.current ??= crypto.randomUUID();
      const note = {
        fiche_id: ficheId, date: jour, titre: titre.trim(), texte, prochaines_etapes: prochainesEtapes,
        ...(rappel ? { rappel: { titre: titreRappel.trim(), date: jourRappel } } : {}),
      };
      if (illustration) await saisirNoteDatee(saisieId.current, note, illustration);
      else await saisirNoteDatee(saisieId.current, note);
      onSaved();
    } catch (error) {
      setErreur(error instanceof Error ? error.message : 'La note n’a pas pu être enregistrée.');
    } finally {
      enregistrement.current = false;
      setEnvoi(false);
    }
  }

  return createPortal(
    <div className={`fixed inset-0 flex items-center justify-center p-4 ${Z_LAYER.MODAL_NESTED}`}>
      <div className="absolute inset-0 bg-black/50" data-dialog-backdrop onClick={fermer} />
      <div
        ref={dialogue}
        role="dialog"
        aria-modal="true"
        aria-label={TITRE_NOTE_RENDEZ_VOUS}
        className="relative max-h-[90dvh] w-full max-w-2xl overflow-y-auto rounded-md border border-border bg-surface p-4 shadow-2xl sm:p-6"
      >
        <header className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-text">{TITRE_NOTE_RENDEZ_VOUS}</h2>
            <p className="text-sm text-text-muted">{nomFiche}</p>
          </div>
          <Button type="button" size="icon" variant="ghost" onClick={fermer} disabled={envoi} aria-label="Fermer la note">
            <X size={18} />
          </Button>
        </header>
        <form onSubmit={enregistrer} aria-busy={envoi}>
          <fieldset disabled={envoi} className="min-w-0 space-y-4">
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]">
              <FormField label="Titre" htmlFor="note-rdv-titre">
                <Input id="note-rdv-titre" value={titre} onChange={(e) => setTitre(e.target.value)} maxLength={160} required />
              </FormField>
              <FormField label="Jour de l’échange" htmlFor="note-rdv-jour">
                <Input id="note-rdv-jour" type="date" value={jour} onChange={(e) => setJour(e.target.value)} required />
              </FormField>
            </div>
            <SourcesNoteRendezVous setTranscription={setTranscription} setOccupee={setSourceOccupee} />
            {transcription && (
              <div className="space-y-2 rounded-md border border-border p-3">
                <h3 className="text-sm font-semibold text-text">Transcription à relire</h3>
                <p className="max-h-36 overflow-auto whitespace-pre-wrap break-words text-sm text-text-muted" tabIndex={0}>
                  {transcription}
                </p>
                {!resume.trim() && transcription.length <= LIMITE_NOTE && (
                  <Button type="button" variant="secondary" size="sm" onClick={() => setResume(transcription)}>
                    Reprendre le texte dans le résumé
                  </Button>
                )}
                <PropositionSyntheseRendezVous
                  key={transcription}
                  transcription={transcription}
                  saisieRemplie={!!(resume.trim() || technique.trim() || etapes.trim())}
                  onApply={(synthese) => {
                    setResume(synthese.resume);
                    setTechnique(synthese.technique);
                    setEtapes(synthese.prochaines_etapes.join('\n'));
                  }}
                />
              </div>
            )}
            <FormField label="Résumé" htmlFor="note-rdv-resume">
              <Textarea id="note-rdv-resume" rows={3} value={resume} onChange={(e) => setResume(e.target.value)} maxLength={LIMITE_NOTE} required />
            </FormField>
            <FormField label="Informations techniques" htmlFor="note-rdv-technique">
              <Textarea id="note-rdv-technique" rows={2} value={technique} onChange={(e) => setTechnique(e.target.value)} maxLength={LIMITE_NOTE} />
            </FormField>
            <FormField label="Prochaines étapes" htmlFor="note-rdv-etapes" description="Une étape par ligne.">
              <Textarea id="note-rdv-etapes" rows={2} value={etapes} onChange={(e) => setEtapes(e.target.value)} />
            </FormField>
            <FormField label="Joindre une photo ou un croquis" htmlFor="note-rdv-image" description="JPEG, PNG ou WebP, jusqu’à 10 Mo.">
              <input
                id="note-rdv-image" type="file" accept="image/jpeg,image/png,image/webp"
                className={CLASSE_ENTREE_FICHIER} ref={entreeImage}
                onChange={(event) => {
                  const fichier = event.target.files?.[0] ?? null;
                  if (fichier && fichier.size > LIMITE_IMAGE) {
                    event.target.value = '';
                    setIllustration(null);
                    setErreurImage('La photo ou le croquis dépasse 10 Mo.');
                    return;
                  }
                  setIllustration(fichier);
                  setErreurImage('');
                }}
              />
              {illustration && (
                <Button type="button" variant="ghost" size="sm" onClick={() => {
                  setIllustration(null);
                  if (entreeImage.current) entreeImage.current.value = '';
                }}>
                  Retirer l’illustration
                </Button>
              )}
              {erreurImage && <Alerte>{erreurImage}</Alerte>}
            </FormField>
            <label className="flex items-center gap-2 text-sm text-text">
              <input
                type="checkbox"
                checked={rappel}
                onChange={(event) => {
                  setRappel(event.target.checked);
                  if (event.target.checked && !titreRappel && prochainesEtapes.length) setTitreRappel(prochainesEtapes[0].slice(0, 160));
                }}
              />
              Créer aussi une tâche de rappel
            </label>
            {rappel && (
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]">
                <FormField label="Titre du rappel" htmlFor="note-rdv-rappel">
                  <Input id="note-rdv-rappel" value={titreRappel} onChange={(e) => setTitreRappel(e.target.value)} maxLength={160} required />
                </FormField>
                <FormField label="Jour du rappel" htmlFor="note-rdv-echeance">
                  <Input id="note-rdv-echeance" type="date" value={jourRappel} onChange={(e) => setJourRappel(e.target.value)} required />
                </FormField>
              </div>
            )}
          </fieldset>
          {erreur && <Alerte className="mt-3">{erreur}</Alerte>}
          <div className="mt-5 flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" onClick={fermer} disabled={envoi}>Annuler</Button>
            <Button type="submit" variant="primary" disabled={envoi || sourceOccupee || !titre.trim() || !resume.trim()}>
              {envoi ? 'Enregistrement en cours…' : rappel ? 'Enregistrer la note et le rappel' : 'Enregistrer la note'}
            </Button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}

interface SourcesNoteRendezVousProps {
  setTranscription: (texte: string) => void;
  setOccupee: (occupee: boolean) => void;
}

function SourcesNoteRendezVous({ setTranscription, setOccupee }: SourcesNoteRendezVousProps) {
  const [locale, setLocale] = useState<boolean | null>(null);
  const [accord, setAccord] = useState(() => hasCloudConsent('voice', VOICE_CLOUD_PROVIDER));
  const [audio, setAudio] = useState<File | null>(null);
  const [lecture, setLecture] = useState(false);
  const [dictee, setDictee] = useState(false);
  const [erreur, setErreur] = useState('');
  const action = useRef<AbortController | null>(null);
  const audioInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let actif = true;
    void resolveUseLocalForTranscription().then((choix) => {
      if (actif) setLocale(choix);
    }).catch((error: unknown) => {
      if (actif) setErreur(error instanceof Error ? error.message : 'La dictée est indisponible.');
    });
    return () => { actif = false; action.current?.abort(); };
  }, []);
  useEffect(() => setOccupee(lecture || dictee), [lecture, dictee, setOccupee]);

  const transcrire = useCallback(async (blob: Blob, nom: string, signal?: AbortSignal) => {
    if (locale) return transcribeLocalAudio(blob, nom, signal);
    if (await resolveUseLocalForTranscription()) {
      setLocale(true);
      throw new Error('La voix locale est active. Relance la transcription sur cet ordinateur.');
    }
    return transcribeCloudAudio(blob, nom, signal);
  }, [locale]);

  async function lire(fichier: File, estAudio: boolean) {
    if (action.current || dictee || gesteBloqueEnDemo()) return;
    const controleur = new AbortController();
    action.current = controleur;
    setLecture(true);
    setErreur('');
    try {
      const texte = estAudio
        ? await transcrire(fichier, fichier.name, controleur.signal)
        : await importerTranscriptionRendezVous(fichier, controleur.signal);
      if (!controleur.signal.aborted) {
        setTranscription(texte);
        if (estAudio) {
          setAudio(null);
          if (audioInput.current) audioInput.current.value = '';
        }
      }
    } catch (error) {
      if (!controleur.signal.aborted) setErreur(error instanceof Error ? error.message : 'La source n’a pas pu être lue.');
    } finally {
      action.current = null;
      if (!controleur.signal.aborted) setLecture(false);
    }
  }

  const voixDisponible = locale === true || (locale === false && accord);
  return (
    <section className="space-y-3 rounded-md border border-border p-3" aria-label="Sources du compte rendu">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-semibold text-text">Dicter mon compte rendu</p>
          <p className="text-sm text-text-muted">Résume l’échange une fois le rendez-vous ou l’appel terminé.</p>
          {locale !== null && (
            <p className="text-sm text-text-muted">
              {locale ? 'Transcription sur cet ordinateur.' : 'L’audio sera envoyé à Groq pour transcription.'}
            </p>
          )}
        </div>
        {voixDisponible && (
          <VoiceDictationButton
            transcribe={transcrire}
            idleLabel="Dicter mon compte rendu"
            disabled={lecture}
            onTranscript={setTranscription}
            onError={setErreur}
            onBusyChange={setDictee}
          />
        )}
      </div>
      <FormField label="Importer mon compte rendu audio" htmlFor="note-rdv-audio">
        <input
          id="note-rdv-audio" type="file" accept="audio/*,.m4a,.webm,.ogg" className={CLASSE_ENTREE_FICHIER} ref={audioInput}
          disabled={lecture || dictee} onChange={(e) => setAudio(e.target.files?.[0] ?? null)}
        />
      </FormField>
      {locale === false && !accord && (
        <Button type="button" variant="secondary" size="sm" onClick={() => {
          grantCloudConsent('voice', VOICE_CLOUD_PROVIDER, ['audio du compte rendu']);
          setAccord(true);
        }}>
          Autoriser l’envoi de l’audio à Groq
        </Button>
      )}
      {audio && voixDisponible && (
        <Button type="button" variant="secondary" size="sm" disabled={lecture || dictee} onClick={() => void lire(audio, true)}>
          {locale ? 'Transcrire sur cet ordinateur' : 'Envoyer à Groq et transcrire'}
        </Button>
      )}
      <FormField label="Importer une transcription Teams (.vtt, .docx)" htmlFor="note-rdv-teams">
        <input
          id="note-rdv-teams" type="file" accept=".vtt,.docx" className={CLASSE_ENTREE_FICHIER}
          disabled={lecture || dictee}
          onChange={(e) => {
            const fichier = e.target.files?.[0];
            if (fichier) void lire(fichier, false);
            e.target.value = '';
          }}
        />
      </FormField>
      {lecture && <p role="status" className="text-sm text-text-muted">Lecture de la source en cours…</p>}
      {erreur && <Alerte>{erreur}</Alerte>}
    </section>
  );
}
