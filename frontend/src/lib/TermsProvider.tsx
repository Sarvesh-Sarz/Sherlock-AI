import type { ReactNode } from 'react';
import type { InterfaceMode } from '../types';
import { TERMS } from './terms';
import { TermsContext } from './useTerms';

interface TermsProviderProps {
  mode: InterfaceMode;
  children: ReactNode;
}

/** Makes the active mode's vocabulary available to every component below it. */
export function TermsProvider({ mode, children }: TermsProviderProps) {
  return <TermsContext.Provider value={TERMS[mode]}>{children}</TermsContext.Provider>;
}
