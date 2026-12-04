import { useId, type ReactNode } from 'react';

interface FicheConnecteurProps {
  nom: string;
  children: ReactNode;
}

export function FicheConnecteur({ nom, children }: FicheConnecteurProps) {
  const titre = useId();
  return (
    <section aria-labelledby={titre} className="space-y-2 rounded-md border border-border/40 bg-background/40 p-3">
      <h3 id={titre} className="font-semibold text-text">{nom}</h3>
      {children}
    </section>
  );
}
