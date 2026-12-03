import { useState } from 'react';
import type { FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { Button } from '@/shared/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/components/ui/dialog';
import { Input } from '@/shared/components/ui/input';
import { Label } from '@/shared/components/ui/label';
import { Textarea } from '@/shared/components/ui/textarea';
import { useSavePlatformService } from '../hooks/useSbom';
import type { PlatformService } from '../types/sbom';

interface Props {
  readonly projectId: string;
  readonly service: PlatformService | null;
  readonly onClose: () => void;
}

function saveError(error: unknown): string {
  if (isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not save the service';
}

function blankToNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === '' ? null : trimmed;
}

export function PlatformServiceDialog({ projectId, service, onClose }: Props): JSX.Element {
  const save = useSavePlatformService(projectId);
  const [name, setName] = useState(service?.name ?? '');
  const [version, setVersion] = useState(service?.version ?? '');
  const [provider, setProvider] = useState(service?.provider ?? '');
  const [notes, setNotes] = useState(service?.notes ?? '');

  const submit = (e: FormEvent): void => {
    e.preventDefault();
    save.mutate(
      {
        id: service?.id ?? null,
        input: {
          name: name.trim(),
          version: blankToNull(version),
          provider: blankToNull(provider),
          notes: blankToNull(notes),
        },
      },
      { onSuccess: onClose },
    );
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>{service ? 'Edit service' : 'Add service'}</DialogTitle>
            <DialogDescription>
              Databases, queues and other managed services that have no image SBOM.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <Label htmlFor="platform-name">Name</Label>
            <Input
              id="platform-name"
              required
              maxLength={255}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="platform-version">Version</Label>
            <Input
              id="platform-version"
              maxLength={100}
              value={version}
              onChange={(e) => setVersion(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="platform-provider">Provider</Label>
            <Input
              id="platform-provider"
              maxLength={100}
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="platform-notes">Notes</Label>
            <Textarea
              id="platform-notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
          {save.isError && (
            <p role="alert" className="text-sm text-destructive">
              {saveError(save.error)}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending || name.trim() === ''}>
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
