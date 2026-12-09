import { useEffect, useState } from 'react';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { Label } from '@/shared/components/ui/label';
import { Switch } from '@/shared/components/ui/switch';
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/components/ui/dialog';
import { PersonPicker } from './PersonPicker';
import { useCreateDevice } from '../../../hooks/useAssetInventory';
import { emptyToNull, errorDetail, todayIso } from './utils';

interface NewDeviceForm {
  equipmentName: string;
  description: string;
  model: string;
  serialNumber: string;
  assetOwner: string;
  holder: string | null;
  toStorage: boolean;
  date: string;
  document: string;
}

function emptyForm(): NewDeviceForm {
  return {
    equipmentName: '',
    description: '',
    model: '',
    serialNumber: '',
    assetOwner: '',
    holder: null,
    toStorage: false,
    date: todayIso(),
    document: '',
  };
}

function validate(form: NewDeviceForm): string | null {
  if (!form.equipmentName.trim()) return 'Equipment name is required.';
  if (!form.serialNumber.trim()) return 'Serial number is required.';
  if (!form.assetOwner.trim()) return 'Asset owner is required.';
  if (!form.toStorage && !form.holder) return 'Select a holder or send the device to Storage.';
  if (!form.date) return 'Pick the delivery date.';
  return null;
}

interface NewDeviceDialogProps {
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly owners: readonly string[];
}

export function NewDeviceDialog({ open, onOpenChange, owners }: NewDeviceDialogProps): JSX.Element {
  const createDevice = useCreateDevice();
  const [form, setForm] = useState<NewDeviceForm>(emptyForm);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setForm(emptyForm());
    setError(null);
  }, [open]);

  const update = (patch: Partial<NewDeviceForm>): void => {
    setForm((prev) => ({ ...prev, ...patch }));
  };

  const handleSubmit = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    const invalid = validate(form);
    if (invalid) {
      setError(invalid);
      return;
    }
    setError(null);
    try {
      await createDevice.mutateAsync({
        equipment_name: form.equipmentName.trim(),
        description: emptyToNull(form.description),
        model: emptyToNull(form.model),
        serial_number: form.serialNumber.trim(),
        asset_owner: form.assetOwner.trim(),
        holder: form.toStorage ? null : form.holder,
        date: form.date,
        document: emptyToNull(form.document),
      });
      onOpenChange(false);
    } catch (err) {
      setError(errorDetail(err, 'Could not register the device'));
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg max-h-[85vh] overflow-y-auto">
        <form onSubmit={handleSubmit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>New device</DialogTitle>
          </DialogHeader>

          <div className="space-y-1.5">
            <Label htmlFor="device-name">Equipment name</Label>
            <Input
              id="device-name"
              value={form.equipmentName}
              onChange={(e) => update({ equipmentName: e.target.value })}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="device-description">Description</Label>
            <Input
              id="device-description"
              value={form.description}
              onChange={(e) => update({ description: e.target.value })}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="device-model">Model</Label>
              <Input
                id="device-model"
                value={form.model}
                onChange={(e) => update({ model: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="device-serial">Serial number</Label>
              <Input
                id="device-serial"
                className="font-mono tabular-nums"
                value={form.serialNumber}
                onChange={(e) => update({ serialNumber: e.target.value })}
              />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="device-owner">Asset owner</Label>
            <Input
              id="device-owner"
              list="device-owner-options"
              value={form.assetOwner}
              onChange={(e) => update({ assetOwner: e.target.value })}
            />
            <datalist id="device-owner-options">
              {owners.map((owner) => (
                <option key={owner} value={owner} />
              ))}
            </datalist>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label>Holder</Label>
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <Switch
                  checked={form.toStorage}
                  onCheckedChange={(checked) => update({ toStorage: checked })}
                  aria-label="Send to Storage"
                />
                Storage
              </label>
            </div>
            {!form.toStorage && (
              <PersonPicker value={form.holder} onSelect={(name) => update({ holder: name })} />
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="device-date">Date</Label>
              <Input
                id="device-date"
                type="date"
                className="font-mono tabular-nums"
                value={form.date}
                onChange={(e) => update({ date: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="device-document">Delivery document</Label>
              <Input
                id="device-document"
                type="url"
                placeholder="https://"
                value={form.document}
                onChange={(e) => update({ document: e.target.value })}
              />
            </div>
          </div>

          {error && <p className="text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createDevice.isPending}>
              {createDevice.isPending ? 'Saving...' : 'Register device'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
