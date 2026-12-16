import type { CaseStatus, InterfaceMode, TraceStage } from '../types';

/**
 * The interface's two voices.
 *
 * Mode changes the LABELS around the content, never the content: findings,
 * numbers, summaries, recommendations and trace messages come from the
 * backend and read the same in both modes. A "Theory" is still a hypothesis
 * with exactly the same evidence behind it, and a mode must never make a
 * result sound more certain than it is.
 *
 * Both voices are typed against the same `Terms` shape, so adding a label
 * without writing it for both modes is a compile error.
 *
 * Stage labels share one narrow column in the trace, so they stay short.
 */
export interface Terms {
  /** Shown under the main slogan. Only the Sherlock voice has one. */
  secondaryTagline: string | null;

  formPrompt: string;
  startButton: string;
  startButtonBusy: string;

  resultsHeading: string;
  caseId: string;
  status: string;
  started: string;
  complaint: string;
  statusLabels: Record<CaseStatus, string>;

  traceHeading: string;
  traceSummary: (rounds: number, addedByEvidence: number) => string;
  stageLabels: Record<TraceStage, string>;
  followUpHeading: string;

  evidenceHeading: string;
  noEvidence: string;

  reportHeading: string;
  summary: string;
  evidenceCheck: string;
  confidence: string;
  reasoningMethod: string;
  generated: string;
  hypotheses: string;
  supportingEvidence: string;
  contradictingEvidence: string;
  recommendations: string;
  whatToDo: string;
  expectedResult: string;
  troubleshootButton: string;
  researchSources: string;

  recentHeading: string;
  recentEmptyTitle: string;
  recentEmptyDescription: string;

  walkthroughHeading: string;
  walkthroughStarting: string;
  walkthroughCompleted: string;
  /** Finishing the steps is not proof the problem is gone, and Sherlock does not check. */
  walkthroughCompletedNote: string;
  walkthroughCouldNotComplete: string;
}

/** The brand's main slogan, shown in both modes. */
export const MAIN_TAGLINE = 'Find the Cause. Fix the Future.';

const plural = (count: number, one: string, many: string) => (count === 1 ? one : many);

const PROFESSIONAL: Terms = {
  secondaryTagline: null,

  formPrompt: 'What seems to be the problem today?',
  startButton: 'Start Investigation',
  startButtonBusy: 'Investigating…',

  resultsHeading: 'Investigation Results',
  caseId: 'Case ID',
  status: 'Status',
  started: 'Started',
  complaint: 'Problem Description',
  statusLabels: {
    received: 'Received',
    planning: 'Planning',
    investigating: 'Investigating',
    reasoning: 'Reasoning',
    reporting: 'Reporting',
    // Set when a report exists. It does NOT mean the problem was fixed.
    resolved: 'Report ready',
    failed: 'Failed',
  },

  traceHeading: 'Investigation timeline',
  traceSummary: (rounds, added) =>
    `${rounds} ${plural(rounds, 'round', 'rounds')} of checks${added > 0 ? `, ${added} added by evidence` : ''}`,
  stageLabels: { plan: 'Plan', collect: 'Collect', assess: 'Assess', research: 'Research', reason: 'Reason' },
  followUpHeading: 'The evidence called for more checks:',

  evidenceHeading: 'Evidence',
  noEvidence: 'No evidence was collected for this case.',

  reportHeading: 'Investigation Report',
  summary: 'Summary',
  evidenceCheck: 'Evidence check',
  confidence: 'Confidence',
  reasoningMethod: 'Reasoning Method',
  generated: 'Generated',
  hypotheses: 'Hypotheses',
  supportingEvidence: 'Supporting Evidence',
  contradictingEvidence: 'Contradicting Evidence',
  recommendations: 'Recommendations',
  whatToDo: 'What to do',
  expectedResult: 'Expected Result',
  troubleshootButton: 'Troubleshoot This Recommendation',
  researchSources: 'Research Sources',

  recentHeading: 'Recent Cases',
  recentEmptyTitle: 'No investigations yet.',
  recentEmptyDescription: 'Open a case above and it will show up here.',

  walkthroughHeading: 'Guided Troubleshooting',
  walkthroughStarting: 'Starting guided troubleshooting...',
  walkthroughCompleted: 'All steps completed.',
  walkthroughCompletedNote:
    'Sherlock does not check whether this solved the problem. Run a new investigation to compare.',
  walkthroughCouldNotComplete: 'This troubleshooting path could not be completed.',
};

const SHERLOCK: Terms = {
  secondaryTagline: 'Every bug leaves a clue.',

  formPrompt: 'What seems to be the trouble?',
  startButton: 'Open the Case',
  startButtonBusy: 'Investigating…',

  resultsHeading: 'The Case File',
  caseId: 'Case No.',
  status: 'Status',
  started: 'Opened',
  complaint: 'The Complaint',
  statusLabels: {
    received: 'Case received',
    planning: 'Planning the approach',
    investigating: 'Gathering clues',
    reasoning: 'Deducing',
    reporting: 'Writing up',
    // Set when a report exists. It does NOT mean the problem was fixed.
    resolved: 'Case file ready',
    failed: 'Investigation failed',
  },

  traceHeading: 'How Sherlock investigated',
  traceSummary: (rounds, added) =>
    `${rounds} ${plural(rounds, 'round', 'rounds')} of inquiry${added > 0 ? `, ${added} prompted by the clues` : ''}`,
  stageLabels: { plan: 'Plan', collect: 'Clues', assess: 'Weigh', research: 'Consult', reason: 'Deduce' },
  followUpHeading: 'The clues called for further inquiry:',

  evidenceHeading: 'Clues',
  noEvidence: 'No clues were gathered for this case.',

  reportHeading: 'The Findings',
  summary: 'In brief',
  evidenceCheck: 'Evidence check',
  confidence: 'Confidence',
  reasoningMethod: 'Method of Deduction',
  generated: 'Written',
  hypotheses: 'Theories',
  supportingEvidence: 'Supporting Clues',
  contradictingEvidence: 'Clues Against',
  recommendations: 'Next Moves',
  whatToDo: 'Course of action',
  expectedResult: 'What to expect',
  troubleshootButton: 'Follow This Lead',
  researchSources: 'Sources Consulted',

  recentHeading: 'Case Files',
  recentEmptyTitle: 'No cases on file yet.',
  recentEmptyDescription: 'Open a case above and it will be filed here.',

  walkthroughHeading: 'Guided Walkthrough',
  walkthroughStarting: 'Preparing the walkthrough...',
  walkthroughCompleted: 'All steps followed.',
  walkthroughCompletedNote:
    'Sherlock does not check whether this solved the problem. Open a new case to compare.',
  walkthroughCouldNotComplete: 'This lead could not be followed through.',
};

export const TERMS: Record<InterfaceMode, Terms> = {
  professional: PROFESSIONAL,
  sherlock: SHERLOCK,
};
