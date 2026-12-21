/** 0.93 : dit de quel document une fiche a été tirée. */
import { useEffect, useState } from 'react';

import { nommerLesDocuments } from '../../lib/nommerLesDocuments';
import { origineDeLaFiche, type GenreDeFiche } from '../../services/api/origines';

export const SUITE_DE_L_ORIGINE = 'Elles ne partent vers une IA en ligne qu’avec ton accord « documents ».';

export function MentionDOrigine({ documents }: { documents: string[] | undefined }) {
  if (!documents?.length) return null;
  return (
    <p className="text-sm text-text-muted [overflow-wrap:anywhere]">
      Informations tirées de {nommerLesDocuments(documents)}. {SUITE_DE_L_ORIGINE}
    </p>
  );
}

export function OrigineDocument({ genre, id }: { genre: GenreDeFiche; id: string | null | undefined }) {
  const [lue, setLue] = useState<{ id: string; documents: string[] } | null>(null);
  useEffect(() => {
    if (!id) return;
    let vivant = true;
    // Une lecture impossible n'affiche rien : la fiche reste utilisable.
    void Promise.resolve().then(() => origineDeLaFiche(genre, id))
      .then((origine) => {
        if (vivant && Array.isArray(origine?.documents) && origine.documents.length > 0) setLue({ id, documents: origine.documents });
      })
      .catch(() => undefined);
    return () => { vivant = false; };
  }, [genre, id]);
  return <MentionDOrigine documents={id && lue?.id === id ? lue.documents : undefined} />;
}
