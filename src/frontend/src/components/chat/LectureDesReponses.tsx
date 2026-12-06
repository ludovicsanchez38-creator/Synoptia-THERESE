import { createContext, useCallback, useContext, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react';
import { Square, Volume2 } from '../../lib/icones';

import { getVoiceLocalStatus, synthesizeSpeech } from '../../services/api/voice';
import { Button } from '../ui/Button';

interface Lecture {
  messageId: string;
  contexte: AudioContext;
  controleur: AbortController;
  source?: AudioBufferSourceNode;
}

interface EtatLecture {
  messageId: string | null;
  annonce: string;
  erreur?: boolean;
}

interface CommandesLecture {
  messageId: string | null;
  basculer: (id: string, contenu: HTMLElement) => void;
}

const ContexteLecture = createContext<CommandesLecture | null>(null);
const AU_REPOS: EtatLecture = { messageId: null, annonce: '' };
const ARRETEE: EtatLecture = { messageId: null, annonce: 'Lecture arrêtée.' };

// Le rendu Markdown donne déjà l’ordre des paragraphes, des liens et des
// cellules. On utilise uniquement le contenu de la réponse, sans ses actions.
function texteDuFragment(noeud: Node): string {
  if (noeud.nodeType === Node.TEXT_NODE) return noeud.textContent ?? '';
  if (!(noeud instanceof Element) || noeud.matches('[aria-hidden="true"], button, input')) return '';
  if (noeud.matches('pre, [data-bloc-code]')) return '\nBloc de code.\n';
  if (noeud instanceof HTMLImageElement) return noeud.alt;
  const texte = Array.from(noeud.childNodes, texteDuFragment).join('');
  if (noeud.matches('a') && /^(?:https?:\/\/|www\.)\S+$/i.test(texte.trim())) return 'lien';
  if (noeud.matches('td, th')) return `${texte.trim()}, `;
  if (noeud.matches('tr')) return `\n${texte.trim().replace(/,$/, '')}.\n`;
  if (noeud.matches('h1, h2, h3, h4, h5, h6, p, li, br, hr, blockquote')) return `\n${texte}\n`;
  return texte;
}

function texteALire(contenu: HTMLElement): string {
  return texteDuFragment(contenu).split('\n')
    .map((ligne) => ligne.replace(/\s+/g, ' ').trim())
    .filter(Boolean)
    .map((ligne) => /[.!?…:]$/.test(ligne) ? ligne : `${ligne}.`)
    .join(' ');
}

export function LectureDesReponses({ conversationId, children }: { conversationId: string | null; children: ReactNode }) {
  const session = useRef<Lecture | null>(null);
  const [etat, setEtat] = useState<EtatLecture>(AU_REPOS);

  const liberer = useCallback(() => {
    const lecture = session.current;
    if (!lecture) return;
    session.current = null;
    lecture.controleur.abort();
    if (lecture.source) {
      lecture.source.onended = null;
      lecture.source.disconnect();
    }
    // Fermeture également pendant la synthèse ou le décodage. Le WAV reste
    // en mémoire côté interface et ne demande pas de permission CSP média.
    void lecture.contexte.close().catch(() => undefined);
  }, []);

  useLayoutEffect(() => {
    setEtat((avant) => avant.messageId ? ARRETEE : AU_REPOS);
    return liberer;
  }, [conversationId, liberer]);

  const lire = useCallback(async (messageId: string, texte: string) => {
    let lecture: Lecture | undefined;
    try {
      const contexte = new AudioContext();
      const controleur = new AbortController();
      lecture = { messageId, contexte, controleur };
      const { signal } = controleur;
      session.current = lecture;
      setEtat({ messageId, annonce: 'Préparation de la lecture.' });

      // resume() est appelé dans le geste clavier ou le clic, avant le réseau.
      await contexte.resume();
      if (signal.aborted) return;
      const statut = await getVoiceLocalStatus(signal);
      if (signal.aborted) return;
      if (!statut.tts_available || !statut.tts_voice_downloaded) {
        liberer();
        setEtat({
          messageId: null, erreur: true,
          annonce: 'Pour écouter une réponse, active la Voix locale dans Paramètres > Confidentialité.',
        });
        return;
      }

      const wav = await synthesizeSpeech(texte, undefined, signal);
      if (signal.aborted) return;
      const tampon = await contexte.decodeAudioData(await wav.arrayBuffer());
      if (signal.aborted) return;
      const source = contexte.createBufferSource();
      lecture.source = source;
      source.buffer = tampon;
      source.connect(contexte.destination);
      source.onended = () => {
        if (signal.aborted) return;
        liberer();
        setEtat({ messageId: null, annonce: 'Lecture terminée.' });
      };
      source.start();
      setEtat({ messageId, annonce: 'Lecture en cours.' });
    } catch {
      if (lecture?.controleur.signal.aborted) return;
      liberer();
      setEtat({
        messageId: null, erreur: true,
        annonce: 'La lecture locale a échoué. Vérifie la Voix locale dans Paramètres > Confidentialité, puis réessaie.',
      });
    }
  }, [liberer]);

  const basculer = useCallback((messageId: string, contenu: HTMLElement) => {
    const estEnCours = session.current?.messageId === messageId;
    liberer();
    if (estEnCours) {
      setEtat(ARRETEE);
      return;
    }
    const texte = texteALire(contenu);
    if (!texte) {
      setEtat({ messageId: null, annonce: 'Cette réponse ne contient pas de texte à lire.', erreur: true });
      return;
    }
    void lire(messageId, texte);
  }, [liberer, lire]);

  const commandes = useMemo(() => ({ messageId: etat.messageId, basculer }), [etat.messageId, basculer]);

  return (
    <ContexteLecture value={commandes}>
      {children}
      <p role="status" aria-atomic="true" className={etat.erreur
        ? 'shrink-0 border-t border-error/20 bg-error/10 px-4 py-2 text-sm text-error'
        : 'sr-only'}
      >
        {etat.annonce}
      </p>
    </ContexteLecture>
  );
}

export function BoutonEcouterReponse({ messageId, contenu }: { messageId: string; contenu: RefObject<HTMLDivElement | null> }) {
  const lecteur = useContext(ContexteLecture);
  if (!lecteur) return null;
  const active = lecteur.messageId === messageId;
  return (
    <Button
      type="button"
      size="sm"
      variant="ghost"
      className="mt-2 gap-1.5"
      aria-label={active ? 'Arrêter la lecture' : 'Écouter la réponse'}
      onClick={() => contenu.current && lecteur.basculer(messageId, contenu.current)}
    >
      {active ? <Square aria-hidden="true" className="h-4 w-4" /> : <Volume2 aria-hidden="true" className="h-4 w-4" />}
      {active ? 'Arrêter' : 'Écouter'}
    </Button>
  );
}
