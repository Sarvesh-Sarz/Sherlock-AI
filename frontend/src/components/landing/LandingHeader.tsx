import { useTerms } from '../../lib/useTerms';
import { MAIN_TAGLINE } from '../../lib/terms';

/**
 * Page title and slogans. The main slogan is the brand and shows in both
 * modes; the secondary one only appears in the Sherlock voice.
 */
export function LandingHeader() {
  const terms = useTerms();

  return (
    <div className="flex flex-col items-center gap-4 text-center">
      <h1 className="font-display text-5xl font-medium tracking-tight text-case-text sm:text-6xl">
        Sherlock AI
      </h1>
      <p className="font-display text-lg italic text-case-muted">
        {MAIN_TAGLINE}
      </p>
      {terms.secondaryTagline ? (
        <p className="-mt-2 font-display text-sm italic text-case-faint">{terms.secondaryTagline}</p>
      ) : null}
    </div>
  );
}
