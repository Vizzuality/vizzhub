import { Link } from 'react-router-dom';
import { Label } from '@/shared/components/ui/label';
import { NativeSelect } from '@/shared/components/ui/native-select';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { cn } from '@/lib/utils';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { FidelityStatus } from '../components/FidelityStatus';
import { useSbomCoverage } from '../hooks/useSbom';
import type { CoverageRow, CoverageStatus, Fidelity } from '../types/sbom';

const FIDELITY_FILTERS: readonly Fidelity[] = ['exact', 'rebuilt', 'approximated'];
const urlSchema = { fidelity: { defaultValue: 'all' } };

function isFidelity(value: string): value is Fidelity {
  return (FIDELITY_FILTERS as readonly string[]).includes(value);
}

const STATUS_STYLE: Record<CoverageStatus, { dot: string; label: string }> = {
  ok: { dot: 'bg-green-500', label: 'ok' },
  missing: { dot: 'bg-red-500', label: 'missing' },
  never: { dot: 'bg-muted-foreground', label: 'never' },
};

function StatusDot({ status }: Readonly<{ status: CoverageStatus }>): JSX.Element {
  const style = STATUS_STYLE[status];
  return (
    <span className="inline-flex items-center gap-2 text-foreground">
      <span className={cn('inline-block h-2 w-2 shrink-0 rounded-full', style.dot)} />
      {style.label}
    </span>
  );
}

function PolicyCell({ row }: Readonly<{ row: CoverageRow }>): JSX.Element {
  if (row.open_findings > 0) {
    return (
      <span className="inline-flex items-center gap-2 text-foreground">
        <span className="inline-block h-2 w-2 shrink-0 rounded-full bg-red-500" />
        <Link
          to={`/sbom/compliance?project_id=${row.project_id}`}
          className="whitespace-nowrap underline-offset-2 hover:underline"
        >
          {row.open_findings} open
        </Link>
      </span>
    );
  }
  if (!row.policy_checked) {
    return <PolicyLabel dot="bg-muted-foreground" text="not checked" />;
  }
  // Green only when the check read what is deployed; a repository-only pass is weaker.
  if (row.policy_scope === 'repository') {
    return (
      <PolicyLabel
        dot="bg-muted-foreground"
        text="ok · repo only"
        title="Checked against the repository only: no production SBOM to check what is deployed"
      />
    );
  }
  return <PolicyLabel dot="bg-green-500" text="ok" />;
}

interface PolicyLabelProps {
  readonly dot: string;
  readonly text: string;
  readonly title?: string;
}

function PolicyLabel({ dot, text, title }: PolicyLabelProps): JSX.Element {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap text-foreground" title={title}>
      <span className={cn('inline-block h-2 w-2 shrink-0 rounded-full', dot)} />
      {text}
    </span>
  );
}

function formatDate(iso: string | null): string {
  return iso ? iso.slice(0, 10) : '-';
}

export default function SbomCoverage(): JSX.Element {
  const { data, isLoading, isError } = useSbomCoverage();
  const { state, setState } = useUrlState(urlSchema);

  if (isLoading) return <LoadingSpinner />;
  if (isError || !data) {
    return (
      <p role="alert" className="text-sm text-destructive">
        Failed to load coverage
      </p>
    );
  }

  const filter = isFidelity(state.fidelity) ? state.fidelity : null;
  const rows = filter ? data.filter((row) => row.fidelity === filter) : data;

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <Label htmlFor="coverage-fidelity">Fidelity</Label>
        <NativeSelect
          id="coverage-fidelity"
          value={filter ?? 'all'}
          onChange={(e) => setState({ fidelity: e.target.value })}
        >
          <option value="all">All</option>
          <option value="exact">Exact</option>
          <option value="rebuilt">Rebuilt</option>
          <option value="approximated">Approximated</option>
        </NativeSelect>
      </div>
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th rowSpan={2} className="border-b px-3 py-2 align-bottom font-medium">
                Project
              </th>
              <th rowSpan={2} className="border-b px-3 py-2 align-bottom font-medium">
                Repository
              </th>
              <th colSpan={4} className="border-l px-3 pt-2 font-medium text-foreground">
                Production
              </th>
              <th className="border-l px-3 pt-2 font-medium text-foreground">Staging</th>
              <th rowSpan={2} className="border-b border-l px-3 py-2 align-bottom font-medium">
                Policy
              </th>
            </tr>
            <tr className="border-b text-left text-muted-foreground">
              <th className="border-l px-3 pb-2 font-medium">Last deploy</th>
              <th className="px-3 pb-2 font-medium">Last SBOM</th>
              <th className="px-3 pb-2 font-medium">Status</th>
              <th className="px-3 pb-2 font-medium">Fidelity</th>
              <th className="border-l px-3 pb-2 font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              return (
                <tr key={row.project_id} className="border-b last:border-0">
                  <td className="px-3 py-2">
                    <Link
                      to={`/projects/${row.project_id}/sbom`}
                      className="underline-offset-2 hover:underline"
                    >
                      {row.project_name}
                    </Link>
                  </td>
                  <td className="px-3 py-2 font-mono">
                    {row.github_repo}
                    {row.repo_renamed_to && (
                      <span className="ml-2 font-sans text-xs text-muted-foreground">
                        renamed to {row.repo_renamed_to}
                      </span>
                    )}
                  </td>
                  <td className="border-l px-3 py-2 font-mono tabular-nums">
                    {formatDate(row.last_deploy_at)}
                  </td>
                  <td className="px-3 py-2 font-mono tabular-nums">
                    {formatDate(row.last_sbom_at)}
                  </td>
                  <td className="px-3 py-2">
                    <StatusDot status={row.status} />
                  </td>
                  <td className="px-3 py-2">
                    {row.fidelity ? (
                      <FidelityStatus fidelity={row.fidelity} />
                    ) : (
                      <span className="text-muted-foreground">-</span>
                    )}
                  </td>
                  <td className="border-l px-3 py-2">
                    {row.staging_status ? (
                      <StatusDot status={row.staging_status} />
                    ) : (
                      <span aria-label="No staging" className="text-muted-foreground">
                        —
                      </span>
                    )}
                  </td>
                  <td className="border-l px-3 py-2">
                    <PolicyCell row={row} />
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-muted-foreground">
                  No live projects in scope
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
