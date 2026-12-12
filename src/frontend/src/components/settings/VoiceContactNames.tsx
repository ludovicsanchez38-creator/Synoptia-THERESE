import { useEffect, useState } from 'react';
import { useDemoStore } from '../../stores/demoStore';
import { getVoiceContactNames } from '../../services/api/voice';

export function VoiceContactNames() {
  const demo = useDemoStore((s) => s.enabled);
  // Démonter la liste annule la lecture et oublie les noms déjà reçus.
  return demo
    ? <p className="mt-3 text-xs text-text-muted">Les noms utilisés par Turbo sont masqués en mode démo.</p>
    : <ListeNomsTurbo />;
}

function ListeNomsTurbo() {
  const [noms, setNoms] = useState<string[] | null>(null);
  const [ouvert, setOuvert] = useState(false);
  const [erreur, setErreur] = useState(false);

  useEffect(() => {
    if (!ouvert) return;
    const controle = new AbortController();
    getVoiceContactNames(controle.signal)
      .then((resultat) => {
        if (!controle.signal.aborted) setNoms(resultat);
      })
      .catch(() => {
        if (!controle.signal.aborted) setErreur(true);
      });
    return () => controle.abort();
  }, [ouvert]);

  return (
    <details
      className="mt-3 text-xs text-text-muted"
      onToggle={(event) => {
        const ouvertActuel = event.currentTarget.open;
        setOuvert(ouvertActuel);
        if (ouvertActuel) {
          setErreur(false);
          setNoms(null);
        }
      }}
    >
      <summary className="cursor-pointer text-text">Noms de contacts utilisés par Turbo</summary>
      <p className="mt-2">Les noms de tes contacts récents aident Turbo à les écrire. Ils restent sur cette machine.</p>
      {erreur ? (
        <p role="alert" className="mt-1 text-error">Liste indisponible. Rouvre-la pour réessayer.</p>
      ) : noms === null ? (
        <p role="status" className="mt-1">Chargement des noms…</p>
      ) : noms.length ? (
        <ul className="mt-1 list-disc pl-5">{noms.map((nom) => <li key={nom}>{nom}</li>)}</ul>
      ) : (
        <p className="mt-1">Aucun nom de contact utilisé.</p>
      )}
    </details>
  );
}
