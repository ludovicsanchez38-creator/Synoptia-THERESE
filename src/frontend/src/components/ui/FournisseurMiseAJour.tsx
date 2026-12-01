import type { ReactNode } from 'react';
import { ContexteMiseAJourNative, useControleMiseAJourNative } from '../../hooks/useMiseAJourNative';

export function FournisseurMiseAJour({ children }: { children: ReactNode }) {
  const controle = useControleMiseAJourNative();
  return <ContexteMiseAJourNative.Provider value={controle}>{children}</ContexteMiseAJourNative.Provider>;
}
