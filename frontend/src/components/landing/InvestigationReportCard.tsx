import { useState } from 'react';
import { useTerms } from '../../lib/useTerms';
import type { InvestigationReport } from '../../types';
import { LabeledValue } from '../ui/LabeledValue';
import { TroubleshootingSession } from '../investigation/TroubleshootingSession';


interface InvestigationReportCardProps {
  report: InvestigationReport;
}

export function InvestigationReportCard({
  report,
}: InvestigationReportCardProps) {
  const terms = useTerms();
  const [selectedRecommendation, setSelectedRecommendation] =
    useState<number | null>(null);
  return (
    <section className="mt-8">
      <h3 className="mb-3 font-mono text-xs uppercase tracking-widest2 text-case-faint">
        {terms.reportHeading}
      </h3>

      <div className="flex flex-col gap-6 rounded-lg border border-case-border bg-case-surface px-5 py-5">

        {/* Summary */}
        <div>
          <h4 className="mb-2 text-sm font-medium text-case-text">
            {terms.summary}
          </h4>

          <p className="text-sm leading-6 text-case-muted">
            {report.summary}
          </p>

          {report.review_notes && report.review_notes.length > 0 ? (
            <div className="mt-3 border-l-2 border-case-border-strong pl-3">
              <p className="text-xs text-case-faint">{terms.evidenceCheck}</p>
              <ul className="mt-1 flex flex-col gap-1">
                {report.review_notes.map((note) => (
                  <li key={note} className="text-xs leading-5 text-case-muted">
                    {note}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        {/* Overall confidence */}
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <LabeledValue
            label={terms.confidence}
            value={capitalize(report.confidence)}
          />

          <LabeledValue
            label={terms.reasoningMethod}
            value={report.reasoning_method}
          />

          <LabeledValue
            label={terms.generated}
            value={formatDate(report.created_at)}
          />
        </div>

        {/* Hypotheses */}
        {report.hypotheses.length > 0 ? (
          <div>
            <h4 className="mb-3 text-sm font-medium text-case-text">
              {terms.hypotheses}
            </h4>

            <div className="flex flex-col gap-3">
              {report.hypotheses.map((hypothesis, index) => (
                <div
                  key={`${hypothesis.title}-${index}`}
                  className="rounded-md border border-case-border px-4 py-4"
                >
                  <div className="mb-2 flex items-center justify-between gap-4">
                    <h5 className="text-sm font-medium text-case-text">
                      {hypothesis.title}
                    </h5>

                    <span className="font-mono text-xs uppercase text-case-faint">
                      {hypothesis.confidence}
                    </span>
                  </div>

                  <p className="mb-4 text-sm leading-6 text-case-muted">
                    {hypothesis.explanation}
                  </p>

                  {hypothesis.supporting_evidence.length > 0 ? (
                    <div className="mb-3">
                      <p className="mb-1 text-xs uppercase tracking-wide text-case-faint">
                        {terms.supportingEvidence}
                      </p>

                      <ul className="list-disc space-y-1 pl-5 text-sm text-case-muted">
                        {hypothesis.supporting_evidence.map((item, i) => (
                          <li key={i}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {hypothesis.contradicting_evidence.length > 0 ? (
                    <div>
                      <p className="mb-1 text-xs uppercase tracking-wide text-case-faint">
                        {terms.contradictingEvidence}
                      </p>

                      <ul className="list-disc space-y-1 pl-5 text-sm text-case-muted">
                        {hypothesis.contradicting_evidence.map((item, i) => (
                          <li key={i}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {/* Recommendations */}
        {report.recommendations.length > 0 ? (
          <div>
            <h4 className="mb-3 text-sm font-medium text-case-text">
              {terms.recommendations}
            </h4>

            <div className="flex flex-col gap-3">
              {report.recommendations.map((recommendation, index) => (
                <div
                  key={`${recommendation.title}-${index}`}
                  className="rounded-md border border-case-border px-4 py-4"
                >
                  <div className="mb-2 flex items-center justify-between gap-4">
                    <h5 className="text-sm font-medium text-case-text">
                      {recommendation.title}
                    </h5>

                    <span className="font-mono text-xs uppercase text-case-faint">
                      {recommendation.priority}
                    </span>
                  </div>

                  <p className="mb-4 text-sm leading-6 text-case-muted">
                    {recommendation.reason}
                  </p>

                  <div className="mb-4">
                    <p className="mb-2 text-xs uppercase tracking-wide text-case-faint">
                      {terms.whatToDo}
                    </p>

                    <ol className="list-decimal space-y-2 pl-5 text-sm leading-6 text-case-muted">
                      {recommendation.steps.map((step, stepIndex) => (
                        <li key={stepIndex}>{step}</li>
                      ))}
                    </ol>
                  </div>

                  <div>
                    <p className="mb-1 text-xs uppercase tracking-wide text-case-faint">
                      {terms.expectedResult}
                    </p>

                    <p className="text-sm text-case-muted">
                      {recommendation.expected_result}
                    </p>
                  </div>

                  {/* Troubleshooting button */}
                  <button
                    type="button"
                    onClick={() => {
                      console.log('Troubleshoot clicked:', index);
                      setSelectedRecommendation(index);
                    }}
                    className="relative z-[9999] mt-5 cursor-pointer rounded-md border border-case-brass px-4 py-2 text-sm font-medium text-case-brass transition hover:bg-case-brass hover:text-case-surface"
                  >
                    {terms.troubleshootButton}
                  </button>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {/* One guided troubleshooting session */}
        {selectedRecommendation !== null ? (
          <TroubleshootingSession
            caseId={report.case_id}
            recommendations={report.recommendations}
            recommendationIndex={selectedRecommendation}
          />
        ) : null}
        {/* Research */}
        {report.research_sources.length > 0 ? (
          <div>
            <h4 className="mb-3 text-sm font-medium text-case-text">
              {terms.researchSources}
            </h4>

            <div className="flex flex-col gap-2">
              {report.research_sources.map((source, index) => (
                <a
                  key={`${source.url}-${index}`}
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sm text-case-brass hover:underline"
                >
                  {source.title}
                </a>
              ))}
            </div>
          </div>
        ) : report.research_notice ? (
          <p className="text-xs text-case-faint">
            {report.research_notice}
          </p>
        ) : null}

      </div>
    </section>
  );
}

function capitalize(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function formatDate(value: string): string {
  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString();
}
