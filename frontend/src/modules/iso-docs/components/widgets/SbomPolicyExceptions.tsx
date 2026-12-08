import { usePolicyExceptions, usePolicyFindings } from '@/modules/sbom/hooks/useSbom';
import type { PolicyException } from '@/modules/sbom/types/sbom';
import type { WidgetProps } from './index';

function rank(exception: PolicyException): number {
  if (exception.active) return 0;
  if (exception.status === 'pending') return 1;
  return 2;
}

function stateLabel(exception: PolicyException): string {
  if (exception.status === 'approved') return exception.active ? 'active' : 'expired';
  return exception.status;
}

export default function SbomPolicyExceptions(_props: WidgetProps): React.ReactElement {
  const findings = usePolicyFindings({});
  const exceptions = usePolicyExceptions();

  if (findings.isError || exceptions.isError) {
    return (
      <p role="alert" className="text-sm text-destructive">
        Could not load crypto policy data
      </p>
    );
  }

  const list = findings.data ?? [];
  const count = (status: string): number => list.filter((f) => f.status === status).length;
  const sorted = [...(exceptions.data ?? [])].sort(
    (a, b) => rank(a) - rank(b) || (b.expires_at ?? '').localeCompare(a.expires_at ?? ''),
  );

  return (
    <div className="space-y-3 not-prose">
      <p className="text-sm font-mono tabular-nums">
        {count('open')} open, {count('overdue')} overdue, {count('excepted')} excepted
      </p>
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th className="px-3 py-2 font-medium">Project</th>
              <th className="px-3 py-2 font-medium">Subject</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Reason</th>
              <th className="px-3 py-2 font-medium">Compensating measures</th>
              <th className="px-3 py-2 font-medium">Approver</th>
              <th className="px-3 py-2 font-medium">Expires</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((x) => (
              <tr key={x.id} className="border-b last:border-0 align-top">
                <td className="px-3 py-2">{x.project_name}</td>
                <td className="px-3 py-2 font-mono">{x.subject}</td>
                <td className="px-3 py-2 text-foreground">{stateLabel(x)}</td>
                <td className="px-3 py-2">{x.reason}</td>
                <td className="px-3 py-2">{x.compensating_measures}</td>
                <td className="px-3 py-2">{x.decided_by_name ?? '-'}</td>
                <td className="px-3 py-2 font-mono tabular-nums">
                  {x.expires_at ? x.expires_at.slice(0, 10) : '-'}
                </td>
              </tr>
            ))}
            {sorted.length === 0 && (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-muted-foreground">
                  No exceptions
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
