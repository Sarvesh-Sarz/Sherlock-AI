import { afterEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_MODE, loadMode, saveMode } from './modeStorage';

/** A stand-in for window.localStorage that we can make misbehave. */
function fakeStorage(initial: Record<string, string> = {}) {
  const data = { ...initial };
  return {
    data,
    getItem: vi.fn((key: string) => (key in data ? data[key] : null)),
    setItem: vi.fn((key: string, value: string) => {
      data[key] = value;
    }),
  };
}

function useStorage(storage: unknown) {
  vi.stubGlobal('window', { localStorage: storage });
}

afterEach(() => vi.unstubAllGlobals());

describe('remembering the interface mode', () => {
  it('defaults to the Sherlock voice when nothing is stored', () => {
    useStorage(fakeStorage());
    expect(DEFAULT_MODE).toBe('sherlock');
    expect(loadMode()).toBe('sherlock');
  });

  it('remembers a choice across loads', () => {
    const storage = fakeStorage();
    useStorage(storage);
    saveMode('professional');
    expect(loadMode()).toBe('professional');
    saveMode('sherlock');
    expect(loadMode()).toBe('sherlock');
  });

  it.each(['', 'admin', 'Professional', 'null', '{"mode":"sherlock"}'])('ignores an unexpected stored value %j', (junk) => {
    useStorage(fakeStorage({ 'sherlock.interfaceMode': junk }));
    expect(loadMode()).toBe(DEFAULT_MODE);
  });

  it('falls back to the default when storage throws on read (private browsing, blocked storage)', () => {
    useStorage({ getItem: () => { throw new Error('denied'); }, setItem: () => {} });
    expect(loadMode()).toBe(DEFAULT_MODE);
  });

  it('never throws when storage refuses a write', () => {
    useStorage({ getItem: () => null, setItem: () => { throw new Error('quota'); } });
    expect(() => saveMode('professional')).not.toThrow();
  });

  it('does not throw when storage does not exist at all', () => {
    vi.stubGlobal('window', {});
    expect(loadMode()).toBe(DEFAULT_MODE);
    expect(() => saveMode('professional')).not.toThrow();
  });
});
