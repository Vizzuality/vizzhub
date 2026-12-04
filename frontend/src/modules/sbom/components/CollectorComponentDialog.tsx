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
import { NativeSelect } from '@/shared/components/ui/native-select';
import { useSaveCollectorComponent } from '../hooks/useSbom';
import type { CollectorComponent, CollectorSource } from '../types/sbom';

interface Props {
  readonly projectId: string;
  readonly component: CollectorComponent | null;
  readonly onClose: () => void;
}

function saveError(error: unknown): string {
  if (isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not save the component';
}

export function CollectorComponentDialog({ projectId, component, onClose }: Props): JSX.Element {
  const save = useSaveCollectorComponent(projectId);
  const [name, setName] = useState(component?.name ?? '');
  const [context, setContext] = useState(component?.context ?? '.');
  const [dockerfile, setDockerfile] = useState(component?.dockerfile ?? 'Dockerfile');
  const [target, setTarget] = useState(component?.target ?? '');
  const [source, setSource] = useState<CollectorSource>(component?.source ?? 'rebuild');
  const builds = source === 'rebuild';

  const submit = (e: FormEvent): void => {
    e.preventDefault();
    save.mutate(
      {
        id: component?.id ?? null,
        input: {
          name: name.trim(),
          context: context.trim(),
          dockerfile: dockerfile.trim(),
          target: !builds || target.trim() === '' ? null : target.trim(),
          source,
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
            <DialogTitle>{component ? 'Edit component' : 'Add component'}</DialogTitle>
            <DialogDescription>
              An image the collector builds from the repository to generate its SBOM, or a frontend
              deployed without an image (Vercel, Netlify) scanned from its lockfiles.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <Label htmlFor="collector-name">Name</Label>
            <Input
              id="collector-name"
              required
              maxLength={64}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="collector-context">Context</Label>
            <Input
              id="collector-context"
              required
              maxLength={255}
              className="font-mono"
              value={context}
              onChange={(e) => setContext(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="collector-source">Source</Label>
            <NativeSelect
              id="collector-source"
              value={source}
              onChange={(e) => setSource(e.target.value as CollectorSource)}
            >
              <option value="rebuild">Build the Dockerfile</option>
              <option value="lockfiles">Lockfiles only (no build)</option>
            </NativeSelect>
          </div>
          {builds && (
            <>
              <div className="space-y-1">
                <Label htmlFor="collector-dockerfile">Dockerfile</Label>
                <Input
                  id="collector-dockerfile"
                  required
                  maxLength={255}
                  className="font-mono"
                  value={dockerfile}
                  onChange={(e) => setDockerfile(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="collector-target">Build target</Label>
                <Input
                  id="collector-target"
                  maxLength={64}
                  className="font-mono"
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                />
              </div>
            </>
          )}
          {save.isError && (
            <p role="alert" className="text-sm text-destructive">
              {saveError(save.error)}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                save.isPending ||
                name.trim() === '' ||
                context.trim() === '' ||
                (builds && dockerfile.trim() === '')
              }
            >
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
