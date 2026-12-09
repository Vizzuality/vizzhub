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
import { Textarea } from '@/shared/components/ui/textarea';
import { useApproveCandidate, useDismissCandidate } from '../hooks/useSbom';
import type { PolicyCandidate } from '../types/sbom';
import { backendError, suggestedReplacement } from '../utils/decisions';

export interface CandidateDecisionTarget {
  readonly mode: 'approve' | 'dismiss';
  readonly candidate: PolicyCandidate;
}

interface Props {
  readonly target: CandidateDecisionTarget | null;
  readonly onClose: () => void;
}

interface FormProps {
  readonly target: CandidateDecisionTarget;
  readonly onClose: () => void;
}

function CandidateDecisionForm({ target, onClose }: FormProps): JSX.Element {
  const { mode, candidate } = target;
  const approve = useApproveCandidate();
  const dismiss = useDismissCandidate();
  const [replacement, setReplacement] = useState(() => suggestedReplacement(candidate));
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isApprove = mode === 'approve';
  const canSubmit = isApprove ? replacement.trim() !== '' : note.trim() !== '';
  const label = isApprove ? 'Approve' : 'Dismiss';

  const submit = async (e: FormEvent): Promise<void> => {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      if (isApprove) {
        await approve.mutateAsync({
          id: candidate.id,
          body: { replacement: replacement.trim(), note: note.trim() || null },
        });
      } else {
        await dismiss.mutateAsync({ id: candidate.id, body: { note: note.trim() } });
      }
      onClose();
    } catch (err) {
      setError(backendError(err, 'Could not save the decision'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form noValidate onSubmit={(e) => void submit(e)} className="space-y-4">
      <DialogHeader>
        <DialogTitle>{isApprove ? 'Approve candidate' : 'Dismiss candidate'}</DialogTitle>
        <DialogDescription>
          <span className="font-mono">
            {candidate.ecosystem}:{candidate.name}
          </span>
        </DialogDescription>
      </DialogHeader>
      {isApprove && (
        <div className="space-y-1">
          <Label htmlFor="candidate-replacement">Replacement</Label>
          <Input
            id="candidate-replacement"
            value={replacement}
            onChange={(e) => setReplacement(e.target.value)}
          />
        </div>
      )}
      <div className="space-y-1">
        <Label htmlFor="candidate-note">Note</Label>
        <Textarea id="candidate-note" value={note} onChange={(e) => setNote(e.target.value)} />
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
        <Button type="submit" disabled={busy || !canSubmit}>
          {label}
        </Button>
      </DialogFooter>
    </form>
  );
}

export function CandidateDecisionDialog({ target, onClose }: Props): JSX.Element {
  return (
    <Dialog open={target !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        {target && <CandidateDecisionForm target={target} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  );
}
