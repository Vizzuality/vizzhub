import { useState } from 'react';
import { Action, Can, usePermission } from '@/core/permissions';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { NativeSelect } from '@/shared/components/ui/native-select';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { AddLibraryDialog, RemoveLibraryDialog } from '../../components/LibraryDialogs';
import { useDebouncedField } from '../../hooks/useDebouncedField';
import { usePolicyCatalog } from '../../hooks/useSbom';
import type {
  ProhibitedLibrary,
  SupportWindow,
  WindowComponentFreshness,
} from '../../types/sbom';

const DAY_MS = 24 * 60 * 60 * 1000;
// Lines that ended within this window stay visible: they are the next ones projects migrate off.
const RECENT_END_DAYS = 365;

const urlSchema = {
  q: { defaultValue: '' },
  ecosystem: { defaultValue: 'all' },
  older: { defaultValue: false },
};

function formatDate(iso: string): string {
  return iso.slice(0, 10);
}

function isCurrentLine(window: SupportWindow, now: Date): boolean {
  if (window.in_use || window.end_of_support === null) return true;
  return new Date(window.end_of_support).getTime() >= now.getTime() - RECENT_END_DAYS * DAY_MS;
}

function matchesLibrary(library: ProhibitedLibrary, query: string, ecosystem: string): boolean {
  if (ecosystem !== 'all' && library.ecosystem !== ecosystem) return false;
  const needle = query.trim().toLowerCase();
  return needle === '' || library.name.toLowerCase().includes(needle);
}

function groupByComponent(windows: SupportWindow[]): [string, SupportWindow[]][] {
  const groups = new Map<string, SupportWindow[]>();
  for (const window of windows) {
    groups.set(window.component, [...(groups.get(window.component) ?? []), window]);
  }
  return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
}

function HeaderCell({ children }: Readonly<{ children: string }>): JSX.Element {
  return <th className="px-3 py-2 font-medium">{children}</th>;
}

interface WindowCaptionProps {
  readonly component: string;
  readonly freshness: WindowComponentFreshness | undefined;
}

function WindowCaption({ component, freshness }: WindowCaptionProps): JSX.Element {
  const refreshedAt = freshness?.refreshed_at ?? null;
  return (
    <caption className="px-3 py-2 text-left">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="font-mono font-medium">{component}</span>
        <span className="text-sm font-normal text-muted-foreground">
          Refreshed{' '}
          <span className="font-mono tabular-nums text-foreground">
            {refreshedAt ? formatDate(refreshedAt) : 'never'}
          </span>
        </span>
        {freshness?.stale && (
          <span className="inline-flex items-center gap-2 text-sm font-normal text-foreground">
            <span className="inline-block h-2 w-2 shrink-0 rounded-full bg-amber-500" />
            More than 7 days old
          </span>
        )}
      </div>
    </caption>
  );
}

interface LibraryRowProps {
  readonly library: ProhibitedLibrary;
  readonly onRemove: (library: ProhibitedLibrary) => void;
}

function LibraryRow({ library, onRemove }: LibraryRowProps): JSX.Element {
  return (
    <tr className="border-b last:border-0">
      <td className="px-3 py-2 font-mono">{library.name}</td>
      <td className="px-3 py-2">{library.ecosystem}</td>
      <td className="px-3 py-2 font-mono">{library.replacement}</td>
      <td className="px-3 py-2">{library.reason}</td>
      <td className="px-3 py-2 font-mono tabular-nums">{formatDate(library.added_at)}</td>
      <td className="px-3 py-2">{library.origin}</td>
      <Can do={Action.ADMIN_USERS}>
        <td className="px-3 py-2 text-right">
          <Button variant="outline" size="sm" onClick={() => onRemove(library)}>
            Remove
          </Button>
        </td>
      </Can>
    </tr>
  );
}

export default function ComplianceRules(): JSX.Element {
  const catalog = usePolicyCatalog();
  const isAdmin = usePermission(Action.ADMIN_USERS);
  const { state, setState } = useUrlState(urlSchema);
  const [query, setQuery] = useDebouncedField(state.q, (q) => setState({ q }, { replace: true }));
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<ProhibitedLibrary | null>(null);

  if (catalog.isError) {
    return (
      <p role="alert" className="text-sm text-destructive">
        Failed to load rules
      </p>
    );
  }
  if (!catalog.data) return <LoadingSpinner />;

  const { prohibited, windows, window_components: freshness } = catalog.data;
  const freshnessByComponent = new Map(freshness.map((f) => [f.component, f]));
  const ecosystems = [...new Set(prohibited.map((l) => l.ecosystem))].sort((a, b) =>
    a.localeCompare(b),
  );
  const libraries = prohibited.filter((l) => matchesLibrary(l, state.q, state.ecosystem));
  const now = new Date();
  const visibleWindows = state.older ? windows : windows.filter((w) => isCurrentLine(w, now));
  const hiddenCount = windows.length - visibleWindows.length;

  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Prohibited libraries</h2>
          <Can do={Action.ADMIN_USERS}>
            <Button size="sm" onClick={() => setAdding(true)}>
              Add library
            </Button>
          </Can>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            aria-label="Search libraries"
            placeholder="Search libraries"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="max-w-xs"
          />
          <NativeSelect
            aria-label="Filter by ecosystem"
            value={state.ecosystem}
            onChange={(e) => setState({ ecosystem: e.target.value })}
          >
            <option value="all">All ecosystems</option>
            {ecosystems.map((ecosystem) => (
              <option key={ecosystem} value={ecosystem}>
                {ecosystem}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-muted-foreground">
                <HeaderCell>Library</HeaderCell>
                <HeaderCell>Ecosystem</HeaderCell>
                <HeaderCell>Replacement</HeaderCell>
                <HeaderCell>Reason</HeaderCell>
                <HeaderCell>Added</HeaderCell>
                <HeaderCell>Origin</HeaderCell>
                <Can do={Action.ADMIN_USERS}>
                  <th className="px-3 py-2" />
                </Can>
              </tr>
            </thead>
            <tbody>
              {libraries.map((library) => (
                <LibraryRow key={library.id} library={library} onRemove={setRemoving} />
              ))}
              {libraries.length === 0 && (
                <tr>
                  <td colSpan={isAdmin ? 7 : 6} className="px-3 py-6 text-center text-muted-foreground">
                    {prohibited.length === 0 ? 'No prohibited libraries' : 'No libraries match'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Support windows</h2>
          {(hiddenCount > 0 || state.older) && (
            <Button variant="outline" size="sm" onClick={() => setState({ older: !state.older })}>
              {state.older ? 'Hide older lines' : `Show ${hiddenCount} older lines`}
            </Button>
          )}
        </div>
        <p className="text-sm text-muted-foreground">
          Supported lines, lines that ended in the last year and lines a project still runs.
        </p>
        {groupByComponent(visibleWindows).map(([component, rows]) => (
          <div key={component} className="overflow-x-auto rounded-lg border bg-card">
            <table className="w-full text-sm">
              <WindowCaption
                component={component}
                freshness={freshnessByComponent.get(component)}
              />
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  <HeaderCell>Line</HeaderCell>
                  <HeaderCell>End of support</HeaderCell>
                  <HeaderCell>Source</HeaderCell>
                  <HeaderCell>In use</HeaderCell>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.line} className="border-b last:border-0">
                    <td className="px-3 py-2 font-mono tabular-nums">{row.line}</td>
                    <td className="px-3 py-2 font-mono tabular-nums">
                      {row.end_of_support ? formatDate(row.end_of_support) : 'still supported'}
                    </td>
                    <td className="px-3 py-2">{row.source}</td>
                    <td className="px-3 py-2">{row.in_use ? 'yes' : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </section>

      <AddLibraryDialog open={adding} onClose={() => setAdding(false)} />
      <RemoveLibraryDialog library={removing} onClose={() => setRemoving(null)} />
    </div>
  );
}
