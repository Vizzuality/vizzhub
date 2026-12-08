import { useState } from 'react';
import { Button } from '@/shared/components/ui/button';
import { Action, Can } from '@/core/permissions';
import { useProjectPolicy } from '../hooks/useSbom';
import { PolicyExceptionDialog } from './PolicyExceptionDialog';
import type { PolicyDialogTarget } from './PolicyExceptionDialog';
import { PolicyStatusDot } from './PolicyStatusDot';
import { formatDate } from './sbomFormat';
import type { PolicyException, PolicyFinding } from '../types/sbom';

interface Props {
  readonly projectId: string;
}

const REQUESTABLE = new Set(['upcoming', 'open', 'overdue']);

function exceptionState(exception: PolicyException): string {
  if (exception.status === 'approved') return exception.active ? 'active' : 'expired';
  return exception.status;
}

function FindingsTable({
  findings,
  onRequest,
}: {
  readonly findings: PolicyFinding[];
  readonly onRequest: (finding: PolicyFinding) => void;
}): JSX.Element {
  return (
    <div className="overflow-x-auto rounded-lg border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            <th className="px-3 py-2 font-medium">Subject</th>
            <th className="px-3 py-2 font-medium">Version</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium">Deadline</th>
            <th className="px-3 py-2 font-medium" />
          </tr>
        </thead>
        <tbody>
          {findings.map((f) => (
            <tr key={f.id} className="border-b last:border-0">
              <td className="px-3 py-2 font-mono">{f.subject}</td>
              <td className="px-3 py-2 font-mono tabular-nums">{f.detected_version ?? '-'}</td>
              <td className="px-3 py-2">
                <PolicyStatusDot status={f.status} />
              </td>
              <td className="px-3 py-2 font-mono tabular-nums">{formatDate(f.deadline_at)}</td>
              <td className="px-3 py-2 text-right">
                {REQUESTABLE.has(f.status) && f.exception_id === null && (
                  <Can do={Action.SBOM_MANAGE}>
                    <Button
                      size="sm"
                      variant="outline"
                      aria-label={`Request exception for ${f.subject}`}
                      onClick={() => onRequest(f)}
                    >
                      Request exception
                    </Button>
                  </Can>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ExceptionsTable({
  exceptions,
  onDecide,
}: {
  readonly exceptions: PolicyException[];
  readonly onDecide: (target: PolicyDialogTarget) => void;
}): JSX.Element {
  return (
    <div className="overflow-x-auto rounded-lg border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            <th className="px-3 py-2 font-medium">Subject</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium">Reason</th>
            <th className="px-3 py-2 font-medium">Expires</th>
            <th className="px-3 py-2 font-medium" />
          </tr>
        </thead>
        <tbody>
          {exceptions.map((x) => (
            <tr key={x.id} className="border-b last:border-0">
              <td className="px-3 py-2 font-mono">{x.subject}</td>
              <td className="px-3 py-2 text-foreground">{exceptionState(x)}</td>
              <td className="px-3 py-2">{x.reason}</td>
              <td className="px-3 py-2 font-mono tabular-nums">
                {x.expires_at ? formatDate(x.expires_at) : '-'}
              </td>
              <td className="px-3 py-2 text-right">
                {x.status === 'pending' && (
                  <Can do={Action.ADMIN_USERS}>
                    <div className="flex justify-end gap-2">
                      <Button
                        size="sm"
                        aria-label={`Approve exception for ${x.subject}`}
                        onClick={() => onDecide({ mode: 'approve', exception: x })}
                      >
                        Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        aria-label={`Reject exception for ${x.subject}`}
                        onClick={() => onDecide({ mode: 'reject', exception: x })}
                      >
                        Reject
                      </Button>
                    </div>
                  </Can>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ProjectPolicySection({ projectId }: Props): JSX.Element | null {
  const { data, isError } = useProjectPolicy(projectId);
  const [target, setTarget] = useState<PolicyDialogTarget | null>(null);

  if (isError) {
    return (
      <p role="alert" className="text-sm text-destructive">
        Could not load the crypto policy
      </p>
    );
  }
  if (!data) return null;

  const { findings, exceptions, status } = data;
  const visibleFindings = findings.filter((f) => f.status !== 'resolved');

  return (
    <section className="space-y-3" aria-label="Crypto policy">
      <h2 className="text-base font-semibold">Crypto policy</h2>
      {status?.error && (
        <p role="alert" className="text-sm text-destructive">
          Policy check failed: {status.error}
        </p>
      )}
      {status?.undetermined.map((u) => (
        <p key={u.subject} className="text-sm text-muted-foreground">
          Not determined: {u.subject} (looked at {u.looked_at.join(', ')})
        </p>
      ))}
      {visibleFindings.length === 0 ? (
        <p className="text-sm text-muted-foreground">No open policy findings.</p>
      ) : (
        <FindingsTable
          findings={visibleFindings}
          onRequest={(finding) => setTarget({ mode: 'request', finding })}
        />
      )}
      {exceptions.length > 0 && <ExceptionsTable exceptions={exceptions} onDecide={setTarget} />}
      <PolicyExceptionDialog
        projectId={projectId}
        target={target}
        onClose={() => setTarget(null)}
      />
    </section>
  );
}
