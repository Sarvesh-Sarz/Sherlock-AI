import type { InterfaceMode } from '../types';

const STORAGE_KEY = 'sherlock.interfaceMode';
export const DEFAULT_MODE: InterfaceMode = 'sherlock';

function isMode(value: unknown): value is InterfaceMode {
  return value === 'professional' || value === 'sherlock';
}

/**
 * The remembered interface mode, or the default.
 * Storage can be unavailable (private browsing, blocked storage) or hold
 * something unexpected, so every read is guarded and validated.
 */
export function loadMode(): InterfaceMode {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return isMode(stored) ? stored : DEFAULT_MODE;
  } catch {
    return DEFAULT_MODE;
  }
}

export function saveMode(mode: InterfaceMode): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // A preference that cannot be saved is not worth interrupting the person for.
  }
}
