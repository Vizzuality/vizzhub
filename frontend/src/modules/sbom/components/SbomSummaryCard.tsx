import { FidelityStatus } from './FidelityStatus';
import { shortSha, formatDate, licenseLabel } from './sbomFormat';
import type { DocumentSummary } from '../types/sbom';

const TOP_LICENSES = 5;

interface Props {
  readonly doc: DocumentSummary;
}

export function SbomSummaryCard({ doc }: Props): JSX.Element {
  const types = Object.entries(doc.counts_by_type);
  return (
    <section className="rounded-lg border bg-card p-4 space-y-3" aria-label={`SBOM ${doc.component}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-base font-semibold">{doc.component}</h3>
        <span className="text-sm text-foreground">{doc.environment}</span>
      </div>
      <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Image</dt>
          <dd className="font-mono tabular-nums break-all">{doc.image}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Digest</dt>
          <dd className="font-mono tabular-nums break-all">{doc.digest}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Commit</dt>
          <dd className="font-mono tabular-nums">
            <a
              href={doc.workflow_run_url}
              target="_blank"
              rel="noreferrer"
              className="underline-offset-2 hover:underline"
            >
              {shortSha(doc.commit_sha)}
            </a>
          </dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Deployed</dt>
          <dd className="font-mono tabular-nums">{formatDate(doc.received_at)}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Generator</dt>
          <dd>{doc.generator ?? '-'}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Fidelity</dt>
          <dd>
            <FidelityStatus fidelity={doc.fidelity} />
          </dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Components</dt>
          <dd className="font-mono tabular-nums">{doc.component_count}</dd>
        </div>
      </dl>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {types.map(([type, count]) => (
          <span key={type}>
            {type} <span className="font-mono tabular-nums">{count}</span>
          </span>
        ))}
      </div>
      {doc.licenses.length > 0 && (
        <p className="text-sm text-muted-foreground">
          Top licenses:{' '}
          <span className="text-foreground">
            {doc.licenses.slice(0, TOP_LICENSES).map(licenseLabel).join(', ')}
          </span>
        </p>
      )}
    </section>
  );
}
