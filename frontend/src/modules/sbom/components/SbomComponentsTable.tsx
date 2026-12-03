import { useEffect, useRef, useState } from 'react';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { useSbomComponents } from '../hooks/useSbom';
import { componentsUrlSchema } from './componentsUrlSchema';

const DEBOUNCE_MS = 300;
const PAGE_SIZE = 50;

interface Props {
  readonly documentId: string;
}

function useDebouncedField(
  value: string,
  commit: (next: string) => void,
): [string, (next: string) => void] {
  const [local, setLocal] = useState(value);
  const commitRef = useRef(commit);
  commitRef.current = commit;
  const pendingEdit = useRef(false);

  // Follow back/forward URL changes unless the change came from this field.
  useEffect(() => {
    if (!pendingEdit.current) setLocal(value);
    pendingEdit.current = false;
  }, [value]);

  useEffect(() => {
    if (local === value) return undefined;
    const timer = setTimeout(() => {
      pendingEdit.current = true;
      commitRef.current(local);
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [local, value]);
  return [local, setLocal];
}

export function SbomComponentsTable({ documentId }: Props): JSX.Element {
  const { state, setState } = useUrlState(componentsUrlSchema);
  const [search, setSearch] = useDebouncedField(state.q, (q) => setState({ q, page: 1 }));
  const [type, setType] = useDebouncedField(state.type, (t) => setState({ type: t, page: 1 }));
  const [license, setLicense] = useDebouncedField(state.license, (l) =>
    setState({ license: l, page: 1 }),
  );
  const { data, isError } = useSbomComponents(documentId, {
    search: state.q || undefined,
    type: state.type || undefined,
    license: state.license || undefined,
    page: state.page,
    page_size: PAGE_SIZE,
  });
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-3">
        <Input
          type="search"
          aria-label="Search components"
          placeholder="Search components"
          className="max-w-xs"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Input
          aria-label="Filter by type"
          placeholder="Type, e.g. npm"
          className="max-w-[10rem]"
          value={type}
          onChange={(e) => setType(e.target.value)}
        />
        <Input
          aria-label="Filter by license"
          placeholder="License, e.g. MIT"
          className="max-w-[10rem]"
          value={license}
          onChange={(e) => setLicense(e.target.value)}
        />
      </div>
      {isError && (
        <p role="alert" className="text-sm text-destructive">
          Could not load components
        </p>
      )}
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th className="px-3 py-2 font-medium">Name</th>
              <th className="px-3 py-2 font-medium">Version</th>
              <th className="px-3 py-2 font-medium">Type</th>
              <th className="px-3 py-2 font-medium">Licenses</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((c, i) => (
              <tr key={`${c.name}-${c.version}-${c.purl ?? c.type}-${i}`} className="border-b last:border-0">
                <td className="px-3 py-2 font-mono">{c.name}</td>
                <td className="px-3 py-2 font-mono tabular-nums">{c.version ?? '-'}</td>
                <td className="px-3 py-2">{c.type}</td>
                <td className="px-3 py-2">{c.licenses.join(', ') || '-'}</td>
              </tr>
            ))}
            {data?.items.length === 0 && (
              <tr>
                <td colSpan={4} className="px-3 py-6 text-center text-muted-foreground">
                  No matching components
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {data && data.total > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-3 text-sm">
          <span className="font-mono tabular-nums">
            {state.page} / {totalPages}
          </span>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={state.page <= 1}
            onClick={() => setState({ page: state.page - 1 })}
          >
            Previous
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={state.page >= totalPages}
            onClick={() => setState({ page: state.page + 1 })}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  );
}
