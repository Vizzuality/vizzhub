import { useState } from 'react';
import type { FormEvent } from 'react';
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
import { Textarea } from '@/shared/components/ui/textarea';
import { useAddProhibitedLibrary, useRemoveProhibitedLibrary } from '../hooks/useSbom';
import type { ProhibitedLibrary, ProhibitedLibraryInput } from '../types/sbom';
import { backendError } from '../utils/decisions';

interface DialogProps {
  readonly open: boolean;
  readonly onClose: () => void;
}

function AddLibraryForm({ onClose }: Readonly<{ onClose: () => void }>): JSX.Element {
  const add = useAddProhibitedLibrary();
  const [ecosystem, setEcosystem] = useState<ProhibitedLibraryInput['ecosystem']>('npm');
  const [name, setName] = useState('');
  const [replacement, setReplacement] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);

  const canSubmit = [name, replacement, reason].every((v) => v.trim() !== '');

  const submit = async (e: FormEvent): Promise<void> => {
    e.preventDefault();
    if (!canSubmit) return;
    setError(null);
    try {
      await add.mutateAsync({
        ecosystem,
        name: name.trim(),
        replacement: replacement.trim(),
        reason: reason.trim(),
      });
      onClose();
    } catch (err) {
      setError(backendError(err, 'Could not add the library'));
    }
  };

  return (
    <form noValidate onSubmit={(e) => void submit(e)} className="space-y-4">
      <DialogHeader>
        <DialogTitle>Add prohibited library</DialogTitle>
        <DialogDescription>Projects using it will get a finding.</DialogDescription>
      </DialogHeader>
      <div className="space-y-1">
        <Label htmlFor="library-ecosystem">Ecosystem</Label>
        <NativeSelect
          id="library-ecosystem"
          value={ecosystem}
          onChange={(e) => setEcosystem(e.target.value === 'pypi' ? 'pypi' : 'npm')}
        >
          <option value="npm">npm</option>
          <option value="pypi">pypi</option>
        </NativeSelect>
      </div>
      <div className="space-y-1">
        <Label htmlFor="library-name">Name</Label>
        <Input id="library-name" value={name} onChange={(e) => setName(e.target.value)} />
      </div>
      <div className="space-y-1">
        <Label htmlFor="library-replacement">Replacement</Label>
        <Input
          id="library-replacement"
          value={replacement}
          onChange={(e) => setReplacement(e.target.value)}
        />
      </div>
      <div className="space-y-1">
        <Label htmlFor="library-reason">Reason</Label>
        <Textarea id="library-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" disabled={add.isPending || !canSubmit}>
          Add library
        </Button>
      </DialogFooter>
    </form>
  );
}

export function AddLibraryDialog({ open, onClose }: DialogProps): JSX.Element {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>{open && <AddLibraryForm onClose={onClose} />}</DialogContent>
    </Dialog>
  );
}

interface RemoveFormProps {
  readonly library: ProhibitedLibrary;
  readonly onClose: () => void;
}

function RemoveLibraryForm({ library, onClose }: RemoveFormProps): JSX.Element {
  const remove = useRemoveProhibitedLibrary();
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const canSubmit = reason.trim() !== '';

  const submit = async (e: FormEvent): Promise<void> => {
    e.preventDefault();
    if (!canSubmit) return;
    setError(null);
    try {
      await remove.mutateAsync({ id: library.id, reason: reason.trim() });
      onClose();
    } catch (err) {
      setError(backendError(err, 'Could not remove the library'));
    }
  };

  return (
    <form noValidate onSubmit={(e) => void submit(e)} className="space-y-4">
      <DialogHeader>
        <DialogTitle>Remove prohibited library</DialogTitle>
        <DialogDescription>
          <span className="font-mono">
            {library.ecosystem}:{library.name}
          </span>
        </DialogDescription>
      </DialogHeader>
      <div className="space-y-1">
        <Label htmlFor="library-remove-reason">Reason</Label>
        <Textarea
          id="library-remove-reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" disabled={remove.isPending || !canSubmit}>
          Remove
        </Button>
      </DialogFooter>
    </form>
  );
}

interface RemoveDialogProps {
  readonly library: ProhibitedLibrary | null;
  readonly onClose: () => void;
}

export function RemoveLibraryDialog({ library, onClose }: RemoveDialogProps): JSX.Element {
  return (
    <Dialog open={library !== null} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>
        {library && <RemoveLibraryForm library={library} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  );
}
