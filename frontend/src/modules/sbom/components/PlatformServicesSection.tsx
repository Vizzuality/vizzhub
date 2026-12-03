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
import { useDeletePlatformService, usePlatformServices } from '../hooks/useSbom';
import { PlatformServiceDialog } from './PlatformServiceDialog';
import type { PlatformService } from '../types/sbom';

interface Props {
  readonly projectId: string;
}

type DialogState = { kind: 'closed' } | { kind: 'form'; service: PlatformService | null };

export function PlatformServicesSection({ projectId }: Props): JSX.Element {
  const canManage = usePermission(Action.SBOM_MANAGE);
  const { data, isError } = usePlatformServices(projectId);
  const remove = useDeletePlatformService(projectId);
  const [dialog, setDialog] = useState<DialogState>({ kind: 'closed' });
  const [deleteTarget, setDeleteTarget] = useState<PlatformService | null>(null);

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
    <section className="space-y-3" aria-label="Platform services">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold">Platform and managed services</h2>
        {canManage && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => setDialog({ kind: 'form', service: null })}
          >
            <Plus className="w-4 h-4" /> Add service
          </Button>
        )}
      </div>
      {isError && (
        <p role="alert" className="text-sm text-destructive">
          Could not load platform services
        </p>
      )}
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th className="px-3 py-2 font-medium">Name</th>
              <th className="px-3 py-2 font-medium">Version</th>
              <th className="px-3 py-2 font-medium">Provider</th>
              <th className="px-3 py-2 font-medium">Notes</th>
              {canManage && <th className="px-3 py-2 font-medium" />}
            </tr>
          </thead>
          <tbody>
            {data?.map((s) => (
              <tr key={s.id} className="border-b last:border-0">
                <td className="px-3 py-2">{s.name}</td>
                <td className="px-3 py-2 font-mono tabular-nums">{s.version ?? 'unknown'}</td>
                <td className="px-3 py-2">{s.provider ?? '-'}</td>
                <td className="px-3 py-2 text-muted-foreground">{s.notes ?? '-'}</td>
                {canManage && (
                  <td className="px-3 py-2">
                    <div className="flex justify-end gap-1">
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        aria-label={`Edit ${s.name}`}
                        onClick={() => setDialog({ kind: 'form', service: s })}
                      >
                        <Pencil className="w-4 h-4" />
                      </Button>
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        aria-label={`Delete ${s.name}`}
                        onClick={() => setDeleteTarget(s)}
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
                  colSpan={canManage ? 5 : 4}
                  className="px-3 py-6 text-center text-muted-foreground"
                >
                  No platform services declared
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {canManage && dialog.kind === 'form' && (
        <PlatformServiceDialog
          key={dialog.service?.id ?? 'new'}
          projectId={projectId}
          service={dialog.service}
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
              The service is removed from search and from the PDF. This cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {remove.isError && (
            <p role="alert" className="text-sm text-destructive">
              Could not delete the service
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
