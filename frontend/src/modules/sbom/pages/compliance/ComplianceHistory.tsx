import { Input } from '@/shared/components/ui/input';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { NativeSelect } from '@/shared/components/ui/native-select';
import { PaginationControls } from '@/shared/components/ui/pagination-controls';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { useDebouncedField } from '../../hooks/useDebouncedField';
import { usePolicyCatalogHistory } from '../../hooks/useSbom';
import { HISTORY_PAGE_SIZE } from '../../services/sbom';
import type { CatalogChange, HistoryKind, HistoryOrigin } from '../../types/sbom';

const KINDS: Record<HistoryKind, string> = {
  libraries: 'Libraries',
  candidates: 'Candidates',
  windows: 'Support windows',
};
const ORIGINS: Record<HistoryOrigin, string> = {
  people: 'People',
  refresh: 'Automatic refresh',
};
const urlSchema = {
  kind: { defaultValue: 'all' },
  origin: { defaultValue: 'all' },
  q: { defaultValue: '' },
  page: { defaultValue: 1 },
};

function isKind(value: string): value is HistoryKind {
  return value in KINDS;
}

function isOrigin(value: string): value is HistoryOrigin {
  return value in ORIGINS;
}

const ACTION_LABELS: Record<string, string> = {
  library_added: 'Library prohibited',
  library_removed: 'Library allowed again',
  candidate_dismissed: 'Candidate dismissed',
  window_added: 'Support window added',
  window_changed: 'Support window changed',
  window_manual: 'Support window set manually',
};

function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action.replaceAll('_', ' ');
}

function formatAt(iso: string): string {
  return iso.slice(0, 16).replace('T', ' ');
}

function ChangeRow({ change }: Readonly<{ change: CatalogChange }>): JSX.Element {
  return (
    <tr className="border-b last:border-0">
      <td className="px-3 py-2 font-mono tabular-nums">{formatAt(change.at)}</td>
      <td className="px-3 py-2">
        {change.origin === 'refresh' ? 'system' : (change.actor_name ?? 'unknown user')}
      </td>
      <td className="px-3 py-2">{actionLabel(change.action)}</td>
      <td className="px-3 py-2 font-mono">{change.subject}</td>
      <td className="px-3 py-2">{change.detail}</td>
    </tr>
  );
}

export default function ComplianceHistory(): JSX.Element {
  const { state, setState } = useUrlState(urlSchema);
  const kind = isKind(state.kind) ? state.kind : undefined;
  const origin = isOrigin(state.origin) ? state.origin : undefined;
  const page = Math.max(1, Math.trunc(state.page) || 1);
  // Any filter change goes back to the first page.
  const [query, setQuery] = useDebouncedField(state.q, (q) =>
    setState({ q, page: 1 }, { replace: true }),
  );
  const history = usePolicyCatalogHistory({ page, kind, origin, q: state.q || undefined });

  const filters = (
    <div className="flex flex-wrap items-center gap-2">
      <NativeSelect
        aria-label="Change type"
        value={kind ?? 'all'}
        onChange={(e) => setState({ kind: e.target.value, page: 1 })}
      >
        <option value="all">All changes</option>
        {Object.entries(KINDS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </NativeSelect>
      <NativeSelect
        aria-label="Origin"
        value={origin ?? 'all'}
        onChange={(e) => setState({ origin: e.target.value, page: 1 })}
      >
        <option value="all">Any origin</option>
        {Object.entries(ORIGINS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </NativeSelect>
      <Input
        aria-label="Search subject"
        placeholder="Library or component"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        className="max-w-xs"
      />
    </div>
  );

  if (history.isError) {
    return (
      <div className="space-y-3">
        {filters}
        <p role="alert" className="text-sm text-destructive">
          Failed to load history
        </p>
      </div>
    );
  }
  if (!history.data) return <LoadingSpinner />;
  const { items, total } = history.data;
  return (
    <div className="space-y-3">
      {filters}
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th className="px-3 py-2 font-medium">At</th>
              <th className="px-3 py-2 font-medium">Actor</th>
              <th className="px-3 py-2 font-medium">Action</th>
              <th className="px-3 py-2 font-medium">Subject</th>
              <th className="px-3 py-2 font-medium">Detail</th>
            </tr>
          </thead>
          <tbody>
            {items.map((change, index) => (
              <ChangeRow
                key={`${change.at}-${change.action}-${change.subject}-${index}`}
                change={change}
              />
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                  {total === 0 && !kind && !origin && !state.q ? 'No changes yet' : 'No changes match'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <PaginationControls
        page={page}
        totalPages={Math.ceil(total / HISTORY_PAGE_SIZE)}
        totalItems={total}
        shownItems={items.length}
        label="changes"
        onPageChange={(next) => setState({ page: next })}
      />
    </div>
  );
}
