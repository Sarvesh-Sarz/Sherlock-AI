import { describe, expect, it } from 'vitest';
import type { CaseStatus, InterfaceMode, RecheckOutcome, RecheckStatus, TraceStage } from '../types';
import { MAIN_TAGLINE, TERMS } from './terms';
import type { Terms } from './terms';

const MODES: InterfaceMode[] = ['professional', 'sherlock'];
const STATUSES: CaseStatus[] = ['received', 'planning', 'investigating', 'reasoning', 'reporting', 'resolved', 'failed'];
const STAGES: TraceStage[] = ['plan', 'collect', 'assess', 'research', 'reason'];
const OUTCOMES: RecheckOutcome[] = ['cleared', 'partly_cleared', 'still_present', 'new_findings', 'nothing_flagged', 'could_not_verify'];
const RECHECK_STATUSES: RecheckStatus[] = ['cleared', 'still_present', 'unknown', 'new'];

/** Every plain-text label in a vocabulary, flattened, with where it came from. */
function labels(terms: Terms): Array<[string, string]> {
  const found: Array<[string, string]> = [];
  for (const [key, value] of Object.entries(terms)) {
    if (typeof value === 'string') found.push([key, value]);
    else if (value && typeof value === 'object') {
      for (const [inner, text] of Object.entries(value)) found.push([`${key}.${inner}`, text as string]);
    }
  }
  return found;
}

describe('both modes are complete', () => {
  it('define exactly the same set of labels', () => {
    expect(Object.keys(TERMS.sherlock).sort()).toEqual(Object.keys(TERMS.professional).sort());
  });

  it.each(MODES)('%s has no empty, untrimmed or double-spaced label', (mode) => {
    for (const [key, text] of labels(TERMS[mode])) {
      expect(text.trim(), `${mode}.${key} is empty`).not.toBe('');
      expect(text, `${mode}.${key} has stray whitespace`).toBe(text.trim());
      expect(text, `${mode}.${key} has a double space`).not.toMatch(/ {2}/);
    }
  });

  it.each(MODES)('%s labels every backend case status', (mode) => {
    for (const status of STATUSES) expect(TERMS[mode].statusLabels[status]).toBeTruthy();
    expect(Object.keys(TERMS[mode].statusLabels).sort()).toEqual([...STATUSES].sort());
  });

  it.each(MODES)('%s labels every trace stage, short enough for the trace column', (mode) => {
    for (const stage of STAGES) {
      const label = TERMS[mode].stageLabels[stage];
      expect(label, `${mode} ${stage}`).toBeTruthy();
      expect(label.length, `${mode} ${stage} "${label}" would wrap in the 4.5rem column`).toBeLessThanOrEqual(8);
    }
  });
});

describe('the modes are genuinely different voices', () => {
  it.each([
    'startButton', 'resultsHeading', 'evidenceHeading', 'hypotheses', 'recommendations',
    'recentHeading', 'reportHeading', 'troubleshootButton', 'supportingEvidence',
  ] as const)('%s differs between modes', (key) => {
    expect(TERMS.sherlock[key]).not.toBe(TERMS.professional[key]);
  });

  it('only the Sherlock voice adds the secondary slogan', () => {
    expect(TERMS.sherlock.secondaryTagline).toBe('Every bug leaves a clue.');
    expect(TERMS.professional.secondaryTagline).toBeNull();
  });

  it('the brand slogan is shared and unchanged', () => {
    expect(MAIN_TAGLINE).toBe('Find the Cause. Fix the Future.');
  });
});

describe('a voice never makes a result sound more certain than it is', () => {
  // A hypothesis is not a diagnosis, and "Report ready" is not "fixed".
  const OVERCLAIM = /\b(verdicts?|conclusions?|diagnos[ie]s|proofs?|proven|answers?|solutions?|culprits?|solved|fixed|cured)\b/i;

  it.each(MODES)('%s labels for theories and the report make no overclaim', (mode) => {
    const t = TERMS[mode];
    for (const text of [t.hypotheses, t.reportHeading, t.summary, t.supportingEvidence, t.recommendations, t.confidence]) {
      expect(text, `${mode}: "${text}"`).not.toMatch(OVERCLAIM);
    }
  });

  it.each(MODES)('%s never says the problem is resolved when a report is merely ready', (mode) => {
    expect(TERMS[mode].statusLabels.resolved).not.toMatch(/resolv|solv|fix|success|done|complete/i);
  });

  it.each(MODES)('%s does not claim finishing the steps solved anything', (mode) => {
    const t = TERMS[mode];
    expect(t.walkthroughCompleted).not.toMatch(/success|solved|fixed|resolved|worked/i);
    expect(t.walkthroughCompletedNote).toMatch(/has not (yet )?checked/i);   // and points at the re-check instead of a dead end
  });
});

describe('the trace summary line', () => {
  it('professional: pluralises and mentions evidence-driven additions only when there are some', () => {
    const f = TERMS.professional.traceSummary;
    expect(f(1, 0)).toBe('1 round of checks');
    expect(f(2, 0)).toBe('2 rounds of checks');
    expect(f(2, 3)).toBe('2 rounds of checks, 3 added by evidence');
  });

  it('sherlock: same facts in its own words', () => {
    const f = TERMS.sherlock.traceSummary;
    expect(f(1, 0)).toBe('1 round of inquiry');
    expect(f(3, 1)).toBe('3 rounds of inquiry, 1 prompted by the clues');
  });

  it.each(MODES)('%s reports the same numbers, whatever the voice', (mode) => {
    const text = TERMS[mode].traceSummary(4, 2);
    expect(text).toContain('4');
    expect(text).toContain('2');
  });
});

describe('the re-check wording', () => {
  it.each(MODES)('%s labels every outcome and every finding status', (mode) => {
    const t = TERMS[mode];
    expect(Object.keys(t.recheckOutcomeLabels).sort()).toEqual([...OUTCOMES].sort());
    expect(Object.keys(t.recheckStatusLabels).sort()).toEqual([...RECHECK_STATUSES].sort());
    for (const label of [...Object.values(t.recheckOutcomeLabels), ...Object.values(t.recheckStatusLabels)]) {
      expect(label.trim()).not.toBe('');
    }
  });

  it.each(MODES)('%s never claims the problem is fixed: a clear reading is not a cure', (mode) => {
    const t = TERMS[mode];
    const claims = /\b(fixed|solved|resolved|success(ful)?|cured|worked|repaired)\b/i;
    for (const label of [...Object.values(t.recheckOutcomeLabels), ...Object.values(t.recheckStatusLabels), t.recheckHeading, t.recheckButton]) {
      expect(label, `${mode}: "${label}"`).not.toMatch(claims);
    }
  });

  it.each(MODES)('%s never makes an unmeasured result sound clear', (mode) => {
    // A tool that could not be measured again is unknown, not healthy.
    const t = TERMS[mode];
    const soundsClear = /\b(gone|cleared|no longer|healthy|fine|normal|ok)\b/i;
    expect(t.recheckStatusLabels.unknown).not.toMatch(soundsClear);
    expect(t.recheckOutcomeLabels.could_not_verify).not.toMatch(soundsClear);
  });

  it.each(MODES)('%s tells a new finding apart from a remaining one', (mode) => {
    const t = TERMS[mode];
    expect(t.recheckStatusLabels.new).not.toBe(t.recheckStatusLabels.still_present);
    expect(t.recheckOutcomeLabels.new_findings).not.toBe(t.recheckOutcomeLabels.still_present);
  });

  it('the two voices differ for the heading and the button', () => {
    expect(TERMS.sherlock.recheckHeading).not.toBe(TERMS.professional.recheckHeading);
    expect(TERMS.sherlock.recheckButton).not.toBe(TERMS.professional.recheckButton);
  });

  it.each(MODES)('%s: finishing the guided steps points at the re-check', (mode) => {
    expect(TERMS[mode].walkthroughCompletedNote.toLowerCase()).toMatch(/check again|second look/);
  });
});
