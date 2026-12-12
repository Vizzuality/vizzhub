import { NavLink, Outlet } from 'react-router-dom';
import { cn } from '@/lib/utils';
import { usePolicyCandidates } from '../../hooks/useSbom';

interface Section {
  to: string;
  label: string;
  end: boolean;
}

// Pipeline order: candidates feed the rules, findings apply them. Findings stays the index route.
const SECTIONS: readonly Section[] = [
  { to: '/sbom/compliance/candidates', label: 'Candidates', end: false },
  { to: '/sbom/compliance/rules', label: 'Rules', end: false },
  { to: '/sbom/compliance', label: 'Findings', end: true },
  { to: '/sbom/compliance/history', label: 'History', end: false },
];

function linkClass({ isActive }: Readonly<{ isActive: boolean }>): string {
  return cn(
    'rounded-md px-3 py-1 text-sm',
    isActive
      ? 'bg-muted font-medium text-foreground'
      : 'text-muted-foreground hover:text-foreground',
  );
}

export default function SbomCompliance(): JSX.Element {
  const pending = usePolicyCandidates('pending');
  const pendingCount = pending.data?.length ?? 0;
  return (
    <div className="space-y-4">
      <nav className="flex gap-2" aria-label="Compliance sections">
        {SECTIONS.map((section) => (
          <NavLink key={section.to} to={section.to} end={section.end} className={linkClass}>
            {section.label === 'Candidates' && pendingCount > 0
              ? `Candidates (${pendingCount})`
              : section.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
