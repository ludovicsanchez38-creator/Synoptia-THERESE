import { useEffect, useId, useRef, useState } from 'react';
import { montrerPiecesDuMail } from '../../lib/mailOuvert';
import { useDemoMask } from '../../hooks/useDemoMask';
import { enregistrerPieceRecue, listerPiecesRecues, type PieceRecue } from '../../services/api/email';
import { Button } from '../ui/Button';
import { InvitationCalendrier } from './InvitationCalendrier';
import { poidsLisible } from './piecesJointes';

export function PiecesRecues({ accountId, messageId }: { accountId: string; messageId: string }) {
  const titre = useId();
  const { maskText } = useDemoMask();
  const [pieces, setPieces] = useState<PieceRecue[] | null>(null);
  const [erreurListe, setErreurListe] = useState(false);
  const [tentative, setTentative] = useState(0);
  const [enCours, setEnCours] = useState<string | null>(null);
  const [erreurFichier, setErreurFichier] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<string | null>(null);
  const requêtes = useRef<AbortController | null>(null);

  useEffect(() => montrerPiecesDuMail(accountId, messageId), [accountId, messageId]);

  useEffect(() => {
    const contrôleur = new AbortController();
    requêtes.current = contrôleur;
    listerPiecesRecues(accountId, messageId, contrôleur.signal)
      .then(liste => {
        if (!contrôleur.signal.aborted) setPieces(liste);
      })
      .catch(() => {
        if (!contrôleur.signal.aborted) setErreurListe(true);
      });
    return () => contrôleur.abort();
  }, [accountId, messageId, tentative]);

  async function enregistrer(piece: PieceRecue) {
    const signal = requêtes.current?.signal;
    if (!signal || enCours !== null) return;
    setEnCours(piece.id);
    setErreurFichier(null);
    setConfirmation(null);
    try {
      const enregistré = await enregistrerPieceRecue(accountId, messageId, piece, signal);
      if (enregistré && !signal.aborted) setConfirmation(piece.filename);
    } catch {
      if (!signal.aborted) setErreurFichier(piece.filename);
    } finally {
      if (!signal.aborted) setEnCours(null);
    }
  }

  return (
    <section className="mt-4 border-t border-border pt-4" aria-labelledby={titre}>
      <h4 id={titre} className="text-sm font-semibold text-text">Pièces jointes</h4>
      {erreurListe ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          <p role="alert">Impossible de lister les pièces jointes.</p>
          <Button size="sm" variant="secondary" onClick={() => {
            setErreurListe(false);
            setTentative(nombre => nombre + 1);
          }}>Réessayer</Button>
        </div>
      ) : pieces === null ? (
        <p role="status" className="mt-2 text-sm text-text-muted">Chargement des pièces jointes…</p>
      ) : pieces.length === 0 ? (
        <p className="mt-2 text-sm text-text-muted">Aucune pièce jointe disponible.</p>
      ) : (
        <ul className="mt-2 space-y-2">
          {pieces.map(piece => (
            <li key={piece.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border px-3 py-2">
              <div className="min-w-0 break-words">
                <p className="text-sm text-text">{maskText(piece.filename)}</p>
                <p className="text-xs text-text-muted">{piece.content_type} · {poidsLisible(piece.size)}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {(/\.ics$/i.test(piece.filename) || /^text\/calendar(?:\s*;|$)/i.test(piece.content_type)) && (
                  <InvitationCalendrier accountId={accountId} messageId={messageId} piece={piece} />
                )}
                <Button size="sm" variant="secondary" disabled={enCours !== null}
                  aria-label={`Enregistrer ${maskText(piece.filename)}`} onClick={() => void enregistrer(piece)}>
                  {enCours === piece.id ? 'Enregistrement…' : 'Enregistrer'}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {erreurFichier && <p role="alert" className="mt-2 text-sm text-warning">Impossible d’enregistrer « {maskText(erreurFichier)} ». Réessaie.</p>}
      {confirmation && <p role="status" className="mt-2 text-sm text-text-muted">Enregistrement de « {maskText(confirmation)} » lancé.</p>}
    </section>
  );
}
