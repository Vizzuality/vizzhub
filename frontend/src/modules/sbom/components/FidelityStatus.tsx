import { cn } from '@/lib/utils';
import type { Fidelity } from '../types/sbom';

const FIDELITY_STYLE: Record<Fidelity, { dot: string; label: string }> = {
  exact: { dot: 'bg-green-500', label: 'Exact' },
  rebuilt: { dot: 'bg-amber-500', label: 'Rebuilt' },
  approximated: { dot: 'bg-red-500', label: 'Approximated' },
};

interface Props {
  readonly fidelity: Fidelity;
}

export function FidelityStatus({ fidelity }: Props): JSX.Element {
  const style = FIDELITY_STYLE[fidelity];
  return (
    <span className="inline-flex items-center gap-2 text-foreground">
      <span className={cn('inline-block h-2 w-2 shrink-0 rounded-full', style.dot)} />
      {style.label}
    </span>
  );
}
