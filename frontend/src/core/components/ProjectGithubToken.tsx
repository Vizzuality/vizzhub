import { useState } from 'react';
import { usePermission, Action } from '@/core/permissions';
import {
  useDeleteProjectGithubToken,
  useProjectGithubToken,
  useSetProjectGithubToken,
} from '@/core/hooks/useProjectGithubToken';
import type { GithubTokenStatus } from '@/core/types/project';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { Label } from '@/shared/components/ui/label';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/components/ui/dialog';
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

const EXPIRY_WARNING_DAYS = 14;
const MS_PER_DAY = 86_400_000;

interface StatusView {
  dotClass: string;
  text: string;
}

function formText(data: FormData, field: string): string {
  const value = data.get(field);
  return typeof value === 'string' ? value : '';
}

function daysUntil(isoDate: string): number {
  const today = new Date().toISOString().slice(0, 10);
  return Math.round((Date.parse(isoDate) - Date.parse(today)) / MS_PER_DAY);
}

function describeStatus(status: GithubTokenStatus | undefined): StatusView {
  if (!status?.configured) return { dotClass: 'bg-muted-foreground', text: 'Not configured' };
  const base = `Configured ····${status.last4 ?? ''}`;
  if (!status.expires_at) return { dotClass: 'bg-green-500', text: base };
  const days = daysUntil(status.expires_at);
  if (days < 0) return { dotClass: 'bg-red-500', text: `Expired ${status.expires_at}` };
  const dotClass = days < EXPIRY_WARNING_DAYS ? 'bg-amber-500' : 'bg-green-500';
  return { dotClass, text: `${base} · expires ${status.expires_at}` };
}

interface Props {
  projectId: string;
}

export function ProjectGithubToken({ projectId }: Readonly<Props>): JSX.Element | null {
  const canManage = usePermission(Action.PROJECTS_MANAGE_SECRETS);
  const { data: status } = useProjectGithubToken(projectId, canManage);
  const setToken = useSetProjectGithubToken(projectId);
  const removeToken = useDeleteProjectGithubToken(projectId);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);

  if (!canManage) return null;

  const view = describeStatus(status);
  const configured = !!status?.configured;

  const closeDialog = (): void => {
    setDialogOpen(false);
    setError(null);
  };

  const handleSubmit = (e: React.SyntheticEvent<HTMLFormElement>): void => {
    e.preventDefault();
    // The block renders inside the project form; React events bubble through portals.
    e.stopPropagation();
    const form = e.currentTarget;
    const data = new FormData(form);
    const token = formText(data, 'token').trim();
    const expiresAt = formText(data, 'expires_at');
    setError(null);
    setToken.mutate(
      { token, expires_at: expiresAt || null },
      {
        onSuccess: closeDialog,
        onError: () => setError('Could not save the token. Check its format and try again.'),
      },
    );
  };

  const openConfirm = (): void => {
    setRemoveError(null);
    setConfirmOpen(true);
  };

  const handleRemove = (e: React.MouseEvent): void => {
    e.preventDefault();
    setRemoveError(null);
    removeToken.mutate(undefined, {
      onSuccess: () => setConfirmOpen(false),
      onError: () => setRemoveError('Could not remove the token. Try again.'),
    });
  };

  return (
    <div className="mt-4 rounded-md border bg-card p-4 space-y-3">
      <div className="flex items-center justify-between gap-4">
        <div className="space-y-1">
          <p className="text-sm font-medium">GitHub token</p>
          <p className="flex items-center gap-2 text-sm text-foreground">
            <span className={`inline-block w-2 h-2 rounded-full shrink-0 ${view.dotClass}`} />
            <span>{view.text}</span>
          </p>
          {configured && status?.updated_by_name && (
            <p className="text-xs text-muted-foreground">Updated by {status.updated_by_name}</p>
          )}
        </div>
        <div className="flex gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setDialogOpen(true)}>
            {configured ? 'Replace' : 'Set token'}
          </Button>
          {configured && (
            <Button type="button" variant="outline" size="sm" onClick={openConfirm}>
              Remove
            </Button>
          )}
        </div>
      </div>

      <Dialog open={dialogOpen} onOpenChange={(open) => (open ? setDialogOpen(true) : closeDialog())}>
        <DialogContent>
          {dialogOpen && (
            <form onSubmit={handleSubmit} className="space-y-4">
              <DialogHeader>
                <DialogTitle>{configured ? 'Replace GitHub token' : 'Set GitHub token'}</DialogTitle>
                <DialogDescription>
                  Grant only contents, pull requests and actions write; do not grant workflow-file
                  editing (Workflows) permission.
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-2">
                <Label htmlFor="github-token-value">Token</Label>
                <Input
                  id="github-token-value"
                  name="token"
                  type="password"
                  autoComplete="off"
                  minLength={20}
                  maxLength={255}
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="github-token-expiry">Expires on (optional)</Label>
                <Input id="github-token-expiry" name="expires_at" type="date" />
              </div>
              {error && <p className="text-sm text-destructive">{error}</p>}
              <DialogFooter>
                <Button type="button" variant="outline" onClick={closeDialog}>
                  Cancel
                </Button>
                <Button type="submit" disabled={setToken.isPending}>
                  Save token
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Remove GitHub token?</AlertDialogTitle>
            <AlertDialogDescription>
              Cerebro will no longer be able to push to this project&apos;s repository.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {removeError && <p className="text-sm text-destructive">{removeError}</p>}
          <AlertDialogFooter>
            <AlertDialogCancel type="button">Cancel</AlertDialogCancel>
            <AlertDialogAction type="button" onClick={handleRemove} disabled={removeToken.isPending}>
              Remove token
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
