import { Link } from 'react-router-dom';
import { Label } from '@/shared/components/ui/label';
import { NativeSelect } from '@/shared/components/ui/native-select';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { PolicyStatusDot } from '../../components/PolicyStatusDot';
import { usePolicyFindings, usePolicyStatus, useSbomCoverage } from '../../hooks/useSbom';
import type {
  PolicyFinding,
  PolicyFindingFilters,
  PolicyRule,
  PolicySource,
  PolicyStatus,
  PolicyUncheckedProject,
} from '../../types/sbom';

const UNCHECKED_REASON: Record<PolicyUncheckedProject['reason'], string> = {
  no_repository: 'no repository linked',
  not_run: 'not run yet',
};

const urlSchema = {
  status: { defaultValue: 'all' },
  rule: { defaultValue: 'all' },
  source: { defaultValue: 'all' },
  project_id: { defaultValue: 'all' },
};

const STATUSES: readonly PolicyStatus[] = [
  'upcoming',
  'open',
  'overdue',
  'excepted',
  'resolved',
];
const RULES: readonly { value: PolicyRule; label: string }[] = [
  { value: 'prohibited_library', label: 'Prohibited library' },
  { value: 'openssl_1', label: 'OpenSSL 1.x' },
  { value: 'unsupported_runtime', label: 'Unsupported runtime' },
  { value: 'unsupported_base_system', label: 'Unsupported base system' },
];
const SOURCES: readonly PolicySource[] = ['deployed', 'repository'];

function oneOf<T extends string>(values: readonly T[], value: string): T | undefined {
  return values.find((candidate) => candidate === value);
}

function ruleLabel(rule: PolicyRule): string {
  return RULES.find((r) => r.value === rule)?.label ?? rule;
}

function formatDate(iso: string): string {
  return iso.slice(0, 10);
}

function formatDeadline(finding: PolicyFinding): string | null {
  const days = finding.days_left;
  if (days === null) return null;
  if (days < 0) return `${-days} days overdue`;
  return `${days} days left`;
}

function formatLocations(locations: unknown[]): string {
  return locations.map((location) => String(location)).join(', ') || '-';
}

function FindingRow({ finding }: Readonly<{ finding: PolicyFinding }>): JSX.Element {
  const remaining = formatDeadline(finding);
  return (
    <tr className="border-b last:border-0">
      <td className="px-3 py-2">
        <Link
          to={`/projects/${finding.project_id}/sbom`}
          className="underline-offset-2 hover:underline"
        >
          {finding.project_name}
        </Link>
      </td>
      <td className="px-3 py-2">{ruleLabel(finding.rule)}</td>
      <td className="px-3 py-2 font-mono tabular-nums">
        {finding.subject}
        {finding.detected_version && (
          <span className="ml-2 text-muted-foreground">{finding.detected_version}</span>
        )}
      </td>
      <td className="px-3 py-2 font-mono">{formatLocations(finding.locations)}</td>
      <td className="px-3 py-2">{finding.source}</td>
      <td className="px-3 py-2">
        <PolicyStatusDot status={finding.status} />
      </td>
      <td className="px-3 py-2 font-mono tabular-nums">
        {formatDate(finding.deadline_at)}
        {remaining && <span className="ml-2 text-muted-foreground">{remaining}</span>}
      </td>
    </tr>
  );
}

export default function ComplianceFindings(): JSX.Element {
  const { state, setState } = useUrlState(urlSchema);
  const filters: PolicyFindingFilters = {
    status: oneOf(STATUSES, state.status),
    rule: oneOf(
      RULES.map((r) => r.value),
      state.rule,
    ),
    source: oneOf(SOURCES, state.source),
    project_id: state.project_id === 'all' ? undefined : state.project_id,
  };
  const findings = usePolicyFindings(filters);
  const runStatus = usePolicyStatus();
  const coverage = useSbomCoverage();

  const projects = coverage.data ?? [];
  const failed = runStatus.data?.failed ?? [];
  const notChecked = runStatus.data?.not_checked ?? [];
  const lastRun = runStatus.data?.last_run_at;

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        Last run:{' '}
        <span className="font-mono tabular-nums text-foreground">
          {lastRun ? lastRun.slice(0, 16).replace('T', ' ') : 'never'}
        </span>
        {' · '}
        Failed projects:{' '}
        <span className="font-mono tabular-nums text-foreground">{failed.length}</span>
        {failed.length > 0 && (
          <span className="ml-1">({failed.map((p) => p.project_name).join(', ')})</span>
        )}
        {' · '}
        Not checked:{' '}
        <span className="font-mono tabular-nums text-foreground">{notChecked.length}</span>
        {notChecked.length > 0 && (
          <span className="ml-1">
            (
            {notChecked
              .map((p) => `${p.project_name} (${UNCHECKED_REASON[p.reason]})`)
              .join(', ')}
            )
          </span>
        )}
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <Label htmlFor="policy-status">Status</Label>
        <NativeSelect
          id="policy-status"
          value={state.status}
          onChange={(e) => setState({ status: e.target.value })}
        >
          <option value="all">All</option>
          {STATUSES.map((status) => (
            <option key={status} value={status}>
              {status}
            </option>
          ))}
        </NativeSelect>
        <Label htmlFor="policy-rule">Rule</Label>
        <NativeSelect
          id="policy-rule"
          value={state.rule}
          onChange={(e) => setState({ rule: e.target.value })}
        >
          <option value="all">All</option>
          {RULES.map((rule) => (
            <option key={rule.value} value={rule.value}>
              {rule.label}
            </option>
          ))}
        </NativeSelect>
        <Label htmlFor="policy-source">Source</Label>
        <NativeSelect
          id="policy-source"
          value={state.source}
          onChange={(e) => setState({ source: e.target.value })}
        >
          <option value="all">All</option>
          {SOURCES.map((source) => (
            <option key={source} value={source}>
              {source}
            </option>
          ))}
        </NativeSelect>
        <Label htmlFor="policy-project">Project</Label>
        <NativeSelect
          id="policy-project"
          value={state.project_id}
          onChange={(e) => setState({ project_id: e.target.value })}
        >
          <option value="all">All</option>
          {projects.map((project) => (
            <option key={project.project_id} value={project.project_id}>
              {project.project_name}
            </option>
          ))}
        </NativeSelect>
      </div>
      {findings.isError && (
        <p role="alert" className="text-sm text-destructive">
          Failed to load findings
        </p>
      )}
      {findings.isLoading && <LoadingSpinner />}
      {findings.data && (
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-muted-foreground">
                <th className="px-3 py-2 font-medium">Project</th>
                <th className="px-3 py-2 font-medium">Rule</th>
                <th className="px-3 py-2 font-medium">Package / runtime</th>
                <th className="px-3 py-2 font-medium">Locations</th>
                <th className="px-3 py-2 font-medium">Source</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Deadline</th>
              </tr>
            </thead>
            <tbody>
              {findings.data.map((finding) => (
                <FindingRow key={finding.id} finding={finding} />
              ))}
              {findings.data.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-3 py-6 text-center text-muted-foreground">
                    No findings
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
