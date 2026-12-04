import { useState } from 'react';
import type { MouseEvent } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/shared/components/ui/alert-dialog';
import { Action, usePermission } from '@/core/permissions';
import {
  useCollectorComponents,
  useDeleteCollectorComponent,
  useEnvironments,
} from '../hooks/useSbom';
import { CollectorComponentDialog } from './CollectorComponentDialog';
import type { CollectorComponent } from '../types/sbom';

interface Props {
  readonly projectId: string;
}

type DialogState = { kind: 'closed' } | { kind: 'form'; component: CollectorComponent | null };

export function CollectorComponentsSection({ projectId }: Props): JSX.Element | null {
  const canManage = usePermission(Action.SBOM_MANAGE);
  const { data: environments } = useEnvironments(projectId);
  const usesCollector = environments?.some((e) => e.mode === 'collector') ?? false;
  const { data, isError } = useCollectorComponents(projectId, usesCollector);
  const remove = useDeleteCollectorComponent(projectId);
  const [dialog, setDialog] = useState<DialogState>({ kind: 'closed' });
  const [deleteTarget, setDeleteTarget] = useState<CollectorComponent | null>(null);

  if (!usesCollector) return null;

  const confirmDelete = async (e: MouseEvent): Promise<void> => {
    e.preventDefault();
    if (!deleteTarget) return;
    try {
      await remove.mutateAsync(deleteTarget.id);
      setDeleteTarget(null);
    } catch {
      // surfaced through remove.isError below
    }
  };

  return (
    <section className="space-y-3" aria-label="Collector components">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold">Collector components</h2>
        {canManage && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => setDialog({ kind: 'form', component: null })}
          >
            <Plus className="w-4 h-4" /> Add component
          </Button>
        )}
      </div>
      {isError && (
        <p role="alert" className="text-sm text-destructive">
          Could not load collector components
        </p>
      )}
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th className="px-3 py-2 font-medium">Name</th>
              <th className="px-3 py-2 font-medium">Context</th>
              <th className="px-3 py-2 font-medium">Dockerfile</th>
              <th className="px-3 py-2 font-medium">Target</th>
              <th className="px-3 py-2 font-medium">Source</th>
              {canManage && <th className="px-3 py-2 font-medium" />}
            </tr>
          </thead>
          <tbody>
            {data?.map((c) => (
              <tr key={c.id} className="border-b last:border-0">
                <td className="px-3 py-2">{c.name}</td>
                <td className="px-3 py-2 font-mono">{c.context}</td>
                <td className="px-3 py-2 font-mono">
                  {c.source === 'lockfiles' ? '-' : c.dockerfile}
                </td>
                <td className="px-3 py-2 font-mono">{c.target ?? '-'}</td>
                <td className="px-3 py-2 text-muted-foreground">{c.source}</td>
                {canManage && (
                  <td className="px-3 py-2">
                    <div className="flex justify-end gap-1">
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        aria-label={`Edit ${c.name}`}
                        onClick={() => setDialog({ kind: 'form', component: c })}
                      >
                        <Pencil className="w-4 h-4" />
                      </Button>
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        aria-label={`Delete ${c.name}`}
                        onClick={() => {
                          remove.reset();
                          setDeleteTarget(c);
                        }}
                      >
                        <Trash2 className="w-4 h-4" />
                      </Button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
            {data?.length === 0 && (
              <tr>
                <td
                  colSpan={canManage ? 6 : 5}
                  className="px-3 py-6 text-center text-muted-foreground"
                >
                  No collector components declared
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {canManage && dialog.kind === 'form' && (
        <CollectorComponentDialog
          key={dialog.component?.id ?? 'new'}
          projectId={projectId}
          component={dialog.component}
          onClose={() => setDialog({ kind: 'closed' })}
        />
      )}

      <AlertDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {deleteTarget?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              The collector stops building this component. This cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {remove.isError && (
            <p role="alert" className="text-sm text-destructive">
              Could not delete the component
            </p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={(e) => void confirmDelete(e)}>
              {remove.isPending ? 'Deleting...' : 'Delete'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
