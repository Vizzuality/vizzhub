import { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/shared/components/ui/dialog';
import { InlineCell } from '../../InlineCell';
import { useDeviceHistory, useUpdateDevice } from '../../../hooks/useAssetInventory';
import type {
  DeviceResponse,
  DeviceUpdate,
  MovementResponse,
} from '../../../types/assetInventory';
import type { ColumnDef } from '../../../types/registry';
import { HolderLabel, StatusLabel } from './DeviceTable';
import { errorDetail, safeHref } from './utils';

type EditableKey = keyof DeviceUpdate;

const EDITABLE_FIELDS: readonly (ColumnDef & { key: EditableKey })[] = [
  { key: 'equipment_name', label: 'Equipment name', type: 'string', required: true },
  { key: 'description', label: 'Description', type: 'string', required: false },
  { key: 'model', label: 'Model', type: 'string', required: false },
  { key: 'serial_number', label: 'Serial number', type: 'string', required: true },
  { key: 'asset_owner', label: 'Asset owner', type: 'string', required: true },
];

interface DocumentLinkProps {
  readonly value: string | null;
}

function DocumentLink({ value }: DocumentLinkProps): JSX.Element | null {
  if (!value) return null;
  const href = safeHref(value);
  if (!href) return <span className="text-muted-foreground break-all">{value}</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-primary hover:underline"
    >
      Document
      <ExternalLink className="h-3 w-3" />
    </a>
  );
}

function movementTarget(movement: MovementResponse): string {
  if (movement.to_user) return movement.to_user;
  return movement.status === 'Stored' ? 'Storage' : movement.status;
}

// The first movement without a sender is the device entering the inventory; any later one
// without a sender comes out of storage (Storage → person is also recorded as Assigned).
function movementSource(movement: MovementResponse, index: number): string {
  if (movement.from_user) return movement.from_user;
  return index === 0 ? 'New' : 'Storage';
}

interface HistoryListProps {
  readonly rowId: string;
}

function HistoryList({ rowId }: HistoryListProps): JSX.Element {
  const { data: movements = [], isLoading } = useDeviceHistory(rowId);

  if (isLoading) return <p className="text-sm text-muted-foreground">Loading history...</p>;
  if (movements.length === 0) {
    return <p className="text-sm text-muted-foreground">No movements recorded.</p>;
  }
  return (
    <ol className="space-y-2">
      {movements.map((movement, index) => (
        <li key={movement.row_id} className="flex items-baseline gap-3 text-sm">
          <span className="font-mono tabular-nums text-muted-foreground shrink-0">
            {movement.date}
          </span>
          <span className="flex-1">
            <span className="text-muted-foreground">{movementSource(movement, index)}</span>
            {' → '}
            {movementTarget(movement)}
            <span className="text-muted-foreground"> · {movement.status}</span>
          </span>
          <DocumentLink value={movement.document} />
        </li>
      ))}
    </ol>
  );
}

interface DeviceDetailProps {
  readonly device: DeviceResponse | null;
  readonly isEditor: boolean;
  readonly onOpenChange: (open: boolean) => void;
}

export function DeviceDetail({ device, isEditor, onOpenChange }: DeviceDetailProps): JSX.Element {
  const updateDevice = useUpdateDevice();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
  }, [device?.row_id]);

  const handleSave = async (key: string, value: unknown): Promise<void> => {
    if (!device) return;
    const field = EDITABLE_FIELDS.find((f) => f.key === key);
    if (!field) return;
    const normalized = typeof value === 'string' ? value.trim() || null : value;
    if (field.required && normalized === null) {
      setError(`${field.label} cannot be empty.`);
      return;
    }
    setError(null);
    try {
      await updateDevice.mutateAsync({
        rowId: device.row_id,
        body: { [field.key]: normalized } as DeviceUpdate,
      });
    } catch (err) {
      setError(errorDetail(err, 'Could not save the change'));
    }
  };

  return (
    <Dialog open={device !== null} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
        {device && (
          <>
            <DialogHeader>
              <DialogTitle>{device.equipment_name}</DialogTitle>
            </DialogHeader>

            <div className="flex items-center gap-4 text-sm">
              <HolderLabel device={device} />
              <StatusLabel status={device.status} />
            </div>

            <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
              {EDITABLE_FIELDS.map((field) => (
                <div key={field.key}>
                  <dt className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-1">
                    {field.label}
                  </dt>
                  <dd
                    className={`text-sm ${field.key === 'serial_number' ? 'font-mono tabular-nums' : ''}`}
                  >
                    <InlineCell
                      value={device[field.key]}
                      col={field}
                      isEditor={isEditor}
                      onSave={(key, value) => {
                        void handleSave(key, value);
                      }}
                      wrap
                    />
                  </dd>
                </div>
              ))}
            </dl>
            {error && <p className="text-sm text-destructive">{error}</p>}

            <section className="space-y-2">
              <h4 className="text-sm font-medium">History</h4>
              <HistoryList rowId={device.row_id} />
            </section>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
