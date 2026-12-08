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
import {
  useApprovePolicyException,
  useRejectPolicyException,
  useRequestPolicyException,
} from '../hooks/useSbom';
import type { PolicyException, PolicyFinding } from '../types/sbom';

const MIN_TEXT_LENGTH = 10;
const MAX_EXPIRY_DAYS = 183;
const DEFAULT_EXPIRY_MONTHS = 6;

export type PolicyDialogTarget =
  | { readonly mode: 'request'; readonly finding: PolicyFinding }
  | { readonly mode: 'approve'; readonly exception: PolicyException }
  | { readonly mode: 'reject'; readonly exception: PolicyException };

interface Props {
  readonly projectId: string;
  readonly target: PolicyDialogTarget | null;
  readonly onClose: () => void;
}

function toIsoDate(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function maxExpiryDate(): string {
  const date = new Date();
  date.setDate(date.getDate() + MAX_EXPIRY_DAYS);
  return toIsoDate(date);
}

function defaultExpiryDate(): string {
  const date = new Date();
  date.setMonth(date.getMonth() + DEFAULT_EXPIRY_MONTHS);
  const max = maxExpiryDate();
  const value = toIsoDate(date);
  return value > max ? max : value;
}

function backendError(error: unknown): string {
  if (isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not save the exception';
}

const TITLES = {
  request: 'Request exception',
  approve: 'Approve exception',
  reject: 'Reject exception',
} as const;

interface FormProps {
  readonly projectId: string;
  readonly target: PolicyDialogTarget;
  readonly onClose: () => void;
}

function PolicyExceptionForm({ projectId, target, onClose }: FormProps): JSX.Element {
  const request = useRequestPolicyException();
  const approve = useApprovePolicyException();
  const reject = useRejectPolicyException();
  const [reason, setReason] = useState('');
  const [measures, setMeasures] = useState('');
  const [note, setNote] = useState('');
  const [expiresAt, setExpiresAt] = useState(defaultExpiryDate);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const subject = target.mode === 'request' ? target.finding.subject : target.exception.subject;

  const validate = (): string | null => {
    if (target.mode === 'request') {
      if (reason.trim().length < MIN_TEXT_LENGTH || measures.trim().length < MIN_TEXT_LENGTH) {
        return `Reason and compensating measures need at least ${MIN_TEXT_LENGTH} characters`;
      }
    }
    if (target.mode === 'approve') {
      const today = toIsoDate(new Date());
      if (!expiresAt || expiresAt <= today) return 'Expiry must be in the future';
      if (expiresAt > maxExpiryDate()) {
        return `Expiry cannot be more than ${MAX_EXPIRY_DAYS} days ahead`;
      }
    }
    return null;
  };

  const submit = async (e: FormEvent): Promise<void> => {
    e.preventDefault();
    const problem = validate();
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      if (target.mode === 'request') {
        await request.mutateAsync({
          projectId,
          body: {
            rule: target.finding.rule,
            subject: target.finding.subject,
            reason: reason.trim(),
            compensating_measures: measures.trim(),
          },
        });
      } else if (target.mode === 'approve') {
        await approve.mutateAsync({
          id: target.exception.id,
          body: { note: note.trim() || null, expires_at: expiresAt },
        });
      } else {
        await reject.mutateAsync({
          id: target.exception.id,
          body: { note: note.trim() || null, expires_at: null },
        });
      }
      onClose();
    } catch (err) {
      setError(backendError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form noValidate onSubmit={(e) => void submit(e)} className="space-y-4">
      <DialogHeader>
        <DialogTitle>{TITLES[target.mode]}</DialogTitle>
        <DialogDescription>
          <span className="font-mono">{subject}</span>
        </DialogDescription>
      </DialogHeader>
      {target.mode === 'request' && (
        <>
          <div className="space-y-1">
            <Label htmlFor="policy-reason">Reason</Label>
            <Textarea
              id="policy-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="policy-measures">Compensating measures</Label>
            <Textarea
              id="policy-measures"
              value={measures}
              onChange={(e) => setMeasures(e.target.value)}
            />
          </div>
        </>
      )}
      {target.mode === 'approve' && (
        <div className="space-y-1">
          <Label htmlFor="policy-expiry">Expires</Label>
          <Input
            id="policy-expiry"
            type="date"
            value={expiresAt}
            max={maxExpiryDate()}
            onChange={(e) => setExpiresAt(e.target.value)}
          />
        </div>
      )}
      {target.mode !== 'request' && (
        <div className="space-y-1">
          <Label htmlFor="policy-note">Note</Label>
          <Textarea id="policy-note" value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          {TITLES[target.mode]}
        </Button>
      </DialogFooter>
    </form>
  );
}

export function PolicyExceptionDialog({ projectId, target, onClose }: Props): JSX.Element {
  return (
    <Dialog open={target !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        {target && <PolicyExceptionForm projectId={projectId} target={target} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  );
}
