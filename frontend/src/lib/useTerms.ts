import { createContext, useContext } from 'react';
import { TERMS } from './terms';
import type { Terms } from './terms';

export const TermsContext = createContext<Terms>(TERMS.professional);

/** The vocabulary for the current interface mode. */
export function useTerms(): Terms {
  return useContext(TermsContext);
}
