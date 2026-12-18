import { useState } from 'react';
import { InvestigationApiError, recheckInvestigation } from '../../lib/investigationApi';
import { useTerms } from '../../lib/useTerms';
import type { Recheck } from '../../types';
import { Button } from '../ui/Button';

interface RecheckPanelProps {
  caseId: string;
  /** Re-checks already saved with this case (newest last, as the backend stores them). */
  initial: Recheck[];
}

/**
 * Measure again and compare with the first check.
 *
 * The wording is about the measurement ("no longer detected"), never about the
 * problem ("fixed"): a clear reading does not prove every symptom is gone, and
 * a tool that could not be measured again is shown as such, never as clear.
 */
export function RecheckPanel({ caseId, initial }: RecheckPanelProps) {
  const terms = useTerms();
  const [history, setHistory] = useState<Recheck[]>(initial);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setIsRunning(true);
    setError(null);
    try {
      const recheck = await recheckInvestigation(caseId);
      setHistory((previous) => [...previous, recheck]);
    } catch (err) {
      setError(err instanceof InvestigationApiError ? err.message : 'Something went wrong measuring again.');
    } finally {
      setIsRunning(false);
    }
  }

  return (
    <section className="mt-8" aria-labelledby="recheck-heading">
      <h3 id="recheck-heading" className="mb-3 font-mono text-xs uppercase tracking-widest2 text-case-faint">
        {terms.recheckHeading}
      </h3>

      <div className="rounded-lg border border-case-border bg-case-surface px-5 py-5">
        <p className="text-sm leading-6 text-case-muted">{terms.recheckIntro}</p>
        <Button variant="secondary" className="mt-4" onClick={() => void run()} disabled={isRunning}>
          {isRunning ? terms.recheckButtonBusy : terms.recheckButton}
        </Button>
        {error ? (
          <p role="alert" className="mt-3 text-sm text-case-danger">
            {error}
          </p>
        ) : null}
      </div>

      <div aria-live="polite" className="mt-3 flex flex-col gap-3">
        {[...history].reverse().map((recheck, index) => (
          <RecheckCard key={`${recheck.checked_at}-${index}`} recheck={recheck} />
        ))}
      </div>
    </section>
  );
}

function RecheckCard({ recheck }: { recheck: Recheck }) {
  const terms = useTerms();

  return (
    <div className="rounded-lg border border-case-border bg-case-surface px-5 py-4">
      <div className="flex items-baseline justify-between gap-4">
        <p className="text-sm font-medium text-case-text">{terms.recheckOutcomeLabels[recheck.outcome] ?? recheck.outcome}</p>
        <p className="text-xs text-case-faint">
          {terms.recheckChecked} {formatTime(recheck.checked_at)}
        </p>
      </div>

      <p className="mt-2 text-sm leading-6 text-case-muted">{recheck.summary}</p>

      {recheck.items.length > 0 ? (
        <ul className="mt-3 divide-y divide-case-border border-t border-case-border">
          {recheck.items.map((item) => (
            <li key={`${item.status}-${item.title}`} className="py-3">
              <div className="flex items-baseline justify-between gap-4">
                <p className="text-sm text-case-text">{item.title}</p>
                <p className={`shrink-0 text-xs ${item.status === 'still_present' || item.status === 'new' ? 'text-case-brass' : 'text-case-muted'}`}>
                  {terms.recheckStatusLabels[item.status] ?? item.status}
                </p>
              </div>
              {item.before || item.after ? (
                <dl className="mt-1 grid grid-cols-[6rem_1fr] gap-x-3 gap-y-0.5 text-xs text-case-muted">
                  {item.before ? (
                    <>
                      <dt className="text-case-faint">{terms.recheckFirst}</dt>
                      <dd>{item.before}</dd>
                    </>
                  ) : null}
                  {item.after ? (
                    <>
                      <dt className="text-case-faint">{terms.recheckNow}</dt>
                      <dd>{item.after}</dd>
                    </>
                  ) : null}
                </dl>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function formatTime(isoTimestamp: string): string {
  const date = new Date(isoTimestamp);
  return Number.isNaN(date.getTime()) ? isoTimestamp : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}
