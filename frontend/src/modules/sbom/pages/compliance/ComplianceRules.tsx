import { useState } from 'react';
import { Action, Can, usePermission } from '@/core/permissions';
import { Button } from '@/shared/components/ui/button';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { AddLibraryDialog, RemoveLibraryDialog } from '../../components/LibraryDialogs';
import { usePolicyCatalog } from '../../hooks/useSbom';
import type {
  ProhibitedLibrary,
  SupportWindow,
  WindowComponentFreshness,
} from '../../types/sbom';

function formatDate(iso: string): string {
  return iso.slice(0, 10);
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
              {prohibited.map((library) => (
                <LibraryRow key={library.id} library={library} onRemove={setRemoving} />
              ))}
              {prohibited.length === 0 && (
                <tr>
                  <td colSpan={isAdmin ? 7 : 6} className="px-3 py-6 text-center text-muted-foreground">
                    No prohibited libraries
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-medium">Support windows</h2>
        {groupByComponent(windows).map(([component, rows]) => (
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
