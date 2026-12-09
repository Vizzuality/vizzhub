import { NavLink, Outlet } from 'react-router-dom';
import { cn } from '@/lib/utils';

const TABS = [
  { to: '/sbom', label: 'Search', end: true },
  { to: '/sbom/coverage', label: 'Coverage', end: false },
  { to: '/sbom/compliance', label: 'Compliance', end: false },
];

export default function SbomPage(): JSX.Element {
  return (
    <div className="space-y-4 p-6">
      <h1 className="text-2xl font-semibold">SBOM</h1>
      <nav className="flex gap-4 border-b" aria-label="SBOM sections">
        {TABS.map((tab) => (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              cn(
                '-mb-px border-b-2 px-1 pb-2 text-sm',
                isActive
                  ? 'border-foreground font-medium text-foreground'
                  : 'border-transparent text-muted-foreground hover:text-foreground',
              )
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
