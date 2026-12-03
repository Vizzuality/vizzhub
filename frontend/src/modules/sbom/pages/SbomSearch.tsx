import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { isAxiosError } from 'axios';
import { Input } from '@/shared/components/ui/input';
import { Label } from '@/shared/components/ui/label';
import { Checkbox } from '@/shared/components/ui/checkbox';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { MIN_SEARCH_LENGTH, useSbomSearch } from '../hooks/useSbom';
import type { SearchHit } from '../types/sbom';

const DEBOUNCE_MS = 300;
const SHORT_SHA_LENGTH = 7;

const urlSchema = {
  q: { defaultValue: '' },
  history: { defaultValue: false },
  staging: { defaultValue: false },
};

function errorDetail(error: unknown): string {
  if (isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Search failed';
}

function formatDate(iso: string): string {
  return iso.slice(0, 10);
}

function hitKey(hit: SearchHit): string {
  return [
    hit.project_id,
    hit.component,
    hit.environment,
    hit.source,
    hit.image,
    hit.commit_sha,
    hit.purl ?? hit.package,
    hit.version,
  ].join('-');
}

function HitRow({ hit }: Readonly<{ hit: SearchHit }>): JSX.Element {
  const isPlatform = hit.source === 'platform';
  return (
    <tr className="border-b last:border-0">
      <td className="px-3 py-2">
        <Link
          to={`/projects/${hit.project_id}/sbom`}
          className="underline-offset-2 hover:underline"
        >
          {hit.project_name}
        </Link>
      </td>
      <td className="px-3 py-2">{isPlatform ? 'platform' : hit.component}</td>
      <td className="px-3 py-2">{hit.environment}</td>
      <td className="px-3 py-2 font-mono">
        {hit.package}
        {isPlatform && hit.image && (
          <span className="ml-2 font-sans text-xs text-muted-foreground">{hit.image}</span>
        )}
      </td>
      <td className="px-3 py-2 font-mono tabular-nums">
        {hit.version_known ? (
          (hit.version ?? '-')
        ) : (
          <span className="font-sans text-muted-foreground">version unknown</span>
        )}
      </td>
      <td className="px-3 py-2 font-mono tabular-nums">
        {isPlatform ? '-' : hit.commit_sha.slice(0, SHORT_SHA_LENGTH)}
      </td>
      <td className="px-3 py-2 font-mono tabular-nums">{formatDate(hit.received_at)}</td>
    </tr>
  );
}

export default function SbomSearch(): JSX.Element {
  const { state, setState } = useUrlState(urlSchema);
  const [input, setInput] = useState(state.q);

  const pendingEdit = useRef(false);

  // Back/forward changes the URL; follow it unless the user is mid-edit.
  useEffect(() => {
    if (!pendingEdit.current) setInput(state.q);
    pendingEdit.current = false;
  }, [state.q]);

  useEffect(() => {
    if (input === state.q) return undefined;
    const timer = setTimeout(() => {
      pendingEdit.current = true;
      setState({ q: input });
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [input, state.q, setState]);

  const { data, error, isError } = useSbomSearch(state.q, state.history, state.staging);
  const tooShort = state.q.trim().length < MIN_SEARCH_LENGTH;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4">
        <Input
          type="search"
          aria-label="Search packages"
          placeholder="e.g. openssl < 3.0.15, lodash@4.17.21, pkg:npm/lodash@4.17.21"
          className="max-w-md"
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <div className="flex items-center gap-2">
          <Checkbox
            id="sbom-history"
            checked={state.history}
            onCheckedChange={(checked) => setState({ history: checked === true })}
          />
          <Label htmlFor="sbom-history">Include history</Label>
        </div>
        <div className="flex items-center gap-2">
          <Checkbox
            id="sbom-staging"
            checked={state.staging}
            onCheckedChange={(checked) => setState({ staging: checked === true })}
          />
          <Label htmlFor="sbom-staging">Include staging</Label>
        </div>
      </div>

      {isError && (
        <p role="alert" className="text-sm text-destructive">
          {errorDetail(error)}
        </p>
      )}

      {tooShort && !isError && (
        <p className="text-sm text-muted-foreground">
          Type at least {MIN_SEARCH_LENGTH} characters to search.
        </p>
      )}

      {!tooShort && !isError && data && (
        <div className="space-y-2">
          {data.truncated && (
            <p role="status" className="text-sm text-muted-foreground">
              Showing {data.items.length} of {data.total} - refine the query
            </p>
          )}
          <div className="overflow-x-auto rounded-lg border bg-card">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  <th className="px-3 py-2 font-medium">Project</th>
                  <th className="px-3 py-2 font-medium">Component</th>
                  <th className="px-3 py-2 font-medium">Environment</th>
                  <th className="px-3 py-2 font-medium">Package</th>
                  <th className="px-3 py-2 font-medium">Version</th>
                  <th className="px-3 py-2 font-medium">Commit</th>
                  <th className="px-3 py-2 font-medium">Deployed</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((hit) => (
                  <HitRow key={hitKey(hit)} hit={hit} />
                ))}
                {data.items.length === 0 && (
                  <tr>
                    <td colSpan={7} className="px-3 py-6 text-center text-muted-foreground">
                      No matching packages
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
