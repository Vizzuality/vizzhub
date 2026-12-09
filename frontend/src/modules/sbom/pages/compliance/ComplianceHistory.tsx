import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { usePolicyCatalogHistory } from '../../hooks/useSbom';
import type { CatalogChange } from '../../types/sbom';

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
      <td className="px-3 py-2">{change.actor_name ?? 'system'}</td>
      <td className="px-3 py-2">{actionLabel(change.action)}</td>
      <td className="px-3 py-2 font-mono">{change.subject}</td>
      <td className="px-3 py-2">{change.detail}</td>
    </tr>
  );
}

export default function ComplianceHistory(): JSX.Element {
  const history = usePolicyCatalogHistory();
  if (history.isError) {
    return (
      <p role="alert" className="text-sm text-destructive">
        Failed to load history
      </p>
    );
  }
  if (!history.data) return <LoadingSpinner />;
  return (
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
          {history.data.map((change, index) => (
            <ChangeRow
              key={`${change.at}-${change.action}-${change.subject}-${index}`}
              change={change}
            />
          ))}
          {history.data.length === 0 && (
            <tr>
              <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                No changes yet
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
