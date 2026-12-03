import { useState } from 'react';
import { useSbomHistory } from '../hooks/useSbom';
import type { DocumentSummary } from '../types/sbom';
import { documentLabel, formatDate, shortSha } from './sbomFormat';
import { SbomSummaryCard } from './SbomSummaryCard';

export function StagingDocuments({ docs }: Readonly<{ docs: DocumentSummary[] }>): JSX.Element | null {
  const [open, setOpen] = useState(false);
  if (docs.length === 0) return null;
  return (
    <details
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="rounded-lg border bg-card"
    >
      <summary className="cursor-pointer px-4 py-2 text-sm font-medium">
        Staging ({docs.length})
      </summary>
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        {docs.map((d) => (
          <SbomSummaryCard key={d.id} doc={d} />
        ))}
      </div>
    </details>
  );
}

export function HistoryList({ projectId }: Readonly<{ projectId: string }>): JSX.Element {
  const { data, isError } = useSbomHistory(projectId);
  const [open, setOpen] = useState(false);
  return (
    <details
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="rounded-lg border bg-card"
    >
      <summary className="cursor-pointer px-4 py-2 text-sm font-medium">
        History{data ? ` (${data.length})` : ''}
      </summary>
      {isError && (
        <p role="alert" className="px-4 py-2 text-sm text-destructive">
          Could not load history
        </p>
      )}
      <ul className="divide-y text-sm">
        {data?.map((d) => (
          <li key={d.id} className="flex flex-wrap gap-x-4 px-4 py-2">
            <span>{documentLabel(d)}</span>
            <span className="font-mono tabular-nums">{shortSha(d.commit_sha)}</span>
            <span className="font-mono tabular-nums">{formatDate(d.received_at)}</span>
            <span className="text-muted-foreground">{d.is_current ? 'current' : 'superseded'}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
