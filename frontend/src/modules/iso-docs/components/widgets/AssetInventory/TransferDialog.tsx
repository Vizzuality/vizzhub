import { useEffect, useState } from 'react';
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
import { PersonPicker } from './PersonPicker';
import { useTransferDevice } from '../../../hooks/useAssetInventory';
import type {
  DeviceResponse,
  TransferDestination,
  TransferRequest,
} from '../../../types/assetInventory';
import { DocumentFileInput } from './DocumentUpload';
import { useAttachDocument } from './useAttachDocument';
import { errorDetail, todayIso } from './utils';

interface DestinationOption {
  readonly value: TransferDestination;
  readonly label: string;
}

const DESTINATIONS: readonly DestinationOption[] = [
  { value: 'person', label: 'Person' },
  { value: 'storage', label: 'Storage' },
  { value: 'retired', label: 'Retired' },
  { value: 'sold', label: 'Sold' },
  { value: 'returned', label: 'Returned to provider' },
];

interface TransferDialogProps {
  readonly device: DeviceResponse | null;
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
}

export function TransferDialog({ device, open, onOpenChange }: TransferDialogProps): JSX.Element {
  const transfer = useTransferDevice();
  const [destination, setDestination] = useState<TransferDestination>('person');
  const [toUser, setToUser] = useState<string | null>(null);
  const [date, setDate] = useState(todayIso);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The transfer is saved but its document did not upload: only closing is left.
  const [savedWithoutDocument, setSavedWithoutDocument] = useState(false);
  const attachDocument = useAttachDocument();

  useEffect(() => {
    if (!open) return;
    setDestination('person');
    setToUser(null);
    setDate(todayIso());
    setFile(null);
    setError(null);
    setSavedWithoutDocument(false);
  }, [open, device?.row_id]);

  const handleSubmit = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    if (!device) return;
    if (destination === 'person' && !toUser) {
      setError('Select a person to hand the device to.');
      return;
    }
    if (!date) {
      setError('Pick the date of the transfer.');
      return;
    }
    const body: TransferRequest = { destination, date };
    if (destination === 'person') body.to_user = toUser;
    setError(null);
    let movementId: string | null | undefined;
    try {
      movementId = (await transfer.mutateAsync({ rowId: device.row_id, body })).movement_id;
    } catch (err) {
      setError(errorDetail(err, 'Transfer failed'));
      return;
    }
    const uploadError = await attachDocument.attach(movementId, file);
    if (uploadError) {
      setSavedWithoutDocument(true);
      setError(
        `Transfer saved, but the document did not upload (${uploadError}). ` +
          'Upload it from the device history.',
      );
      return;
    }
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <form onSubmit={handleSubmit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Transfer device</DialogTitle>
            {device && (
              <DialogDescription>
                {device.equipment_name}
                {' · '}
                <span className="font-mono tabular-nums">{device.serial_number}</span>
              </DialogDescription>
            )}
          </DialogHeader>

          <fieldset className="space-y-2">
            <legend className="text-sm font-medium mb-2">Destination</legend>
            {DESTINATIONS.map((option) => (
              <label key={option.value} className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name="destination"
                  value={option.value}
                  checked={destination === option.value}
                  disabled={option.value === 'storage' && device?.status === 'Stored'}
                  onChange={() => setDestination(option.value)}
                />
                {option.label}
              </label>
            ))}
          </fieldset>

          {destination === 'person' && (
            <div className="space-y-1.5">
              <Label>Hand over to</Label>
              <PersonPicker value={toUser} onSelect={setToUser} />
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="transfer-date">Date</Label>
            <Input
              id="transfer-date"
              type="date"
              className="font-mono tabular-nums"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="transfer-document">Document</Label>
            <DocumentFileInput id="transfer-document" onChange={setFile} />
          </div>

          {error && <p className="text-sm text-destructive">{error}</p>}

          <DialogFooter>
            {savedWithoutDocument ? (
              <Button type="button" onClick={() => onOpenChange(false)}>
                Close
              </Button>
            ) : (
              <>
                <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={transfer.isPending || attachDocument.isPending}>
                  Transfer
                </Button>
              </>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
