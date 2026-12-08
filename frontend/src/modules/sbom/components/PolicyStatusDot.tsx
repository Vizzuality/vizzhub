import { cn } from '@/lib/utils';
import type { PolicyStatus } from '../types/sbom';

const POLICY_STATUS_STYLE: Record<PolicyStatus, { dot: string; label: string }> = {
  upcoming: { dot: 'bg-amber-500', label: 'upcoming' },
  open: { dot: 'bg-orange-500', label: 'open' },
  overdue: { dot: 'bg-red-500', label: 'overdue' },
  excepted: { dot: 'bg-muted-foreground', label: 'excepted' },
  resolved: { dot: 'bg-green-500', label: 'resolved' },
};

interface Props {
  readonly status: PolicyStatus;
}

export function PolicyStatusDot({ status }: Props): JSX.Element {
  const style = POLICY_STATUS_STYLE[status];
  return (
    <span className="inline-flex items-center gap-2 text-foreground">
      <span className={cn('inline-block h-2 w-2 shrink-0 rounded-full', style.dot)} />
      {style.label}
    </span>
  );
}
