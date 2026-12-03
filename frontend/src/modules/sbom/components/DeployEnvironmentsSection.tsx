import { NativeSelect } from '@/shared/components/ui/native-select';
import { Action, usePermission } from '@/core/permissions';
import { useEnvironments, useUpdateEnvironment } from '../hooks/useSbom';
import { formatDate } from './sbomFormat';
import type { EnvironmentMode, EnvironmentName, EnvironmentTarget } from '../types/sbom';

interface Props {
  readonly projectId: string;
}

const PREVIEW_PATTERN = /preview|pr-\d+/i;
const TARGETS: EnvironmentTarget[] = ['production', 'staging', 'ignored'];
const MODES: EnvironmentMode[] = ['action', 'collector'];

function sortRows(rows: EnvironmentName[]): EnvironmentName[] {
  return [...rows].sort((a, b) => {
    if ((a.target === null) !== (b.target === null)) return a.target === null ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
}

interface RowProps {
  readonly env: EnvironmentName;
  readonly canManage: boolean;
  readonly pending: boolean;
  readonly onChange: (env: EnvironmentName, patch: Partial<EnvironmentName>) => void;
}

function EnvironmentRow({ env, canManage, pending, onChange }: RowProps): JSX.Element {
  return (
    <tr className="border-b last:border-0">
      <td className="px-3 py-2 font-mono">{env.name}</td>
      <td className="px-3 py-2 font-mono tabular-nums">{env.deploy_count}</td>
      <td className="px-3 py-2 font-mono tabular-nums">{formatDate(env.last_seen_at)}</td>
      <td className="px-3 py-2">
        {canManage ? (
          <NativeSelect
            aria-label={`Target for ${env.name}`}
            className="h-8"
            disabled={pending}
            value={env.target ?? ''}
            onChange={(e) =>
              onChange(env, {
                target: (e.target.value || null) as EnvironmentTarget | null,
              })
            }
          >
            <option value="">Unmapped</option>
            {TARGETS.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </NativeSelect>
        ) : (
          <span className="text-foreground">{env.target ?? 'Unmapped'}</span>
        )}
      </td>
      <td className="px-3 py-2">
        {canManage ? (
          <NativeSelect
            aria-label={`Mode for ${env.name}`}
            className="h-8"
            disabled={pending}
            value={env.mode}
            onChange={(e) => onChange(env, { mode: e.target.value as EnvironmentMode })}
          >
            {MODES.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </NativeSelect>
        ) : (
          <span className="text-foreground">{env.mode}</span>
        )}
      </td>
    </tr>
  );
}

export function DeployEnvironmentsSection({ projectId }: Props): JSX.Element {
  const canManage = usePermission(Action.SBOM_MANAGE);
  const { data, isError } = useEnvironments(projectId);
  const update = useUpdateEnvironment(projectId);

  const rows = sortRows(data ?? []);
  const regular = rows.filter((r) => !PREVIEW_PATTERN.test(r.name));
  const previews = rows.filter((r) => PREVIEW_PATTERN.test(r.name));

  const change = (env: EnvironmentName, patch: Partial<EnvironmentName>): void => {
    update.mutate({
      id: env.id,
      input: {
        target: patch.target === undefined ? env.target : patch.target,
        mode: patch.mode ?? env.mode,
      },
    });
  };

  const renderRow = (env: EnvironmentName): JSX.Element => (
    <EnvironmentRow
      key={env.id}
      env={env}
      canManage={canManage}
      pending={update.isPending}
      onChange={change}
    />
  );

  return (
    <section className="space-y-3" aria-label="Deploy environments">
      <h2 className="text-base font-semibold">Deploy environments</h2>
      {isError && (
        <p role="alert" className="text-sm text-destructive">
          Could not load deploy environments
        </p>
      )}
      {update.isError && (
        <p role="alert" className="text-sm text-destructive">
          Could not save the mapping
        </p>
      )}
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th className="px-3 py-2 font-medium">Name</th>
              <th className="px-3 py-2 font-medium">Deploys</th>
              <th className="px-3 py-2 font-medium">Last seen</th>
              <th className="px-3 py-2 font-medium">Target</th>
              <th className="px-3 py-2 font-medium">Mode</th>
            </tr>
          </thead>
          <tbody>
            {regular.map(renderRow)}
            {data?.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                  No deploy environments seen yet
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {previews.length > 0 && (
        <details className="rounded-lg border bg-card">
          <summary className="cursor-pointer px-3 py-2 text-sm">
            Previews ({previews.length})
          </summary>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <tbody>{previews.map(renderRow)}</tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}
