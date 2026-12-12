import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Action, Can, usePermission } from '@/core/permissions';
import { Button } from '@/shared/components/ui/button';
import { Label } from '@/shared/components/ui/label';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { NativeSelect } from '@/shared/components/ui/native-select';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { CandidateCriteria } from '../../components/CandidateCriteria';
import { CandidateDecisionDialog } from '../../components/CandidateDecisionDialog';
import type { CandidateDecisionTarget } from '../../components/CandidateDecisionDialog';
import { usePolicyCandidates } from '../../hooks/useSbom';
import type { CandidateSignal, CandidateStatus, PolicyCandidate } from '../../types/sbom';

const STATUS_OPTIONS: readonly CandidateStatus[] = ['pending', 'approved', 'dismissed', 'all'];
const urlSchema = { status: { defaultValue: 'pending' } };

const SIGNAL_DOT: Record<string, string> = {
  deprecated: 'bg-red-500',
  unmaintained: 'bg-amber-500',
};

function parseStatus(value: string): CandidateStatus {
  return STATUS_OPTIONS.find((option) => option === value) ?? 'pending';
}

function pendingFirst(candidates: PolicyCandidate[]): PolicyCandidate[] {
  const rank = (c: PolicyCandidate): number => (c.status === 'pending' ? 0 : 1);
  return [...candidates].sort((a, b) => rank(a) - rank(b));
}

function SignalLine({ signal }: Readonly<{ signal: CandidateSignal }>): JSX.Element {
  return (
    <li className="flex items-start gap-2">
      <span
        className={`mt-1.5 inline-block h-2 w-2 shrink-0 rounded-full ${SIGNAL_DOT[signal.kind] ?? 'bg-muted-foreground'}`}
      />
      <span className="text-foreground">
        {signal.kind}
        {signal.detail && <span className="ml-2 text-muted-foreground">{signal.detail}</span>}
      </span>
    </li>
  );
}

interface RowProps {
  readonly candidate: PolicyCandidate;
  readonly onDecide: (target: CandidateDecisionTarget) => void;
}

function CandidateRow({ candidate, onDecide }: RowProps): JSX.Element {
  const pending = candidate.status === 'pending';
  return (
    <tr className="border-b align-top last:border-0">
      <td className="px-3 py-2">
        <div className="font-mono">{candidate.name}</div>
        <div className="text-muted-foreground">{candidate.ecosystem}</div>
      </td>
      <td className="px-3 py-2">
        <ul className="space-y-1">
          {candidate.signals.map((signal, index) => (
            <SignalLine key={`${signal.kind}-${signal.detail ?? ''}-${index}`} signal={signal} />
          ))}
        </ul>
      </td>
      <td className="px-3 py-2">{candidate.evidence.join(', ')}</td>
      <td className="px-3 py-2">
        <ul className="space-y-1">
          {candidate.projects.map((project) => (
            <li key={project.project_id}>
              <Link
                to={`/projects/${project.project_id}/sbom`}
                className="underline-offset-2 hover:underline"
              >
                {project.project_name}
              </Link>
            </li>
          ))}
        </ul>
      </td>
      <td className="px-3 py-2 text-foreground">{candidate.status}</td>
      <Can do={Action.ADMIN_USERS}>
        <td className="px-3 py-2">
          {pending && (
            <div className="flex justify-end gap-2">
              <Button size="sm" onClick={() => onDecide({ mode: 'approve', candidate })}>
                Approve
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => onDecide({ mode: 'dismiss', candidate })}
              >
                Dismiss
              </Button>
            </div>
          )}
        </td>
      </Can>
    </tr>
  );
}

export default function ComplianceCandidates(): JSX.Element {
  const { state, setState } = useUrlState(urlSchema);
  const status = parseStatus(state.status);
  const candidates = usePolicyCandidates(status);
  const [target, setTarget] = useState<CandidateDecisionTarget | null>(null);
  const isAdmin = usePermission(Action.ADMIN_USERS);

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <Label htmlFor="candidate-status">Status</Label>
        <NativeSelect
          id="candidate-status"
          value={status}
          onChange={(e) => setState({ status: e.target.value })}
        >
          {STATUS_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </NativeSelect>
      </div>
      <CandidateCriteria />
      {candidates.isError && (
        <p role="alert" className="text-sm text-destructive">
          Failed to load candidates
        </p>
      )}
      {candidates.isLoading && <LoadingSpinner />}
      {candidates.data && (
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-muted-foreground">
                <th className="px-3 py-2 font-medium">Package</th>
                <th className="px-3 py-2 font-medium">Signals</th>
                <th className="px-3 py-2 font-medium">Evidence</th>
                <th className="px-3 py-2 font-medium">Projects</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <Can do={Action.ADMIN_USERS}>
                  <th className="px-3 py-2" />
                </Can>
              </tr>
            </thead>
            <tbody>
              {pendingFirst(candidates.data).map((candidate) => (
                <CandidateRow key={candidate.id} candidate={candidate} onDecide={setTarget} />
              ))}
              {candidates.data.length === 0 && (
                <tr>
                  <td colSpan={isAdmin ? 6 : 5} className="px-3 py-6 text-center text-muted-foreground">
                    No candidates
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      <CandidateDecisionDialog target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
