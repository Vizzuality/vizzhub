import { Button } from '@/shared/components/ui/button';
import type { DeviceResponse, DeviceStatus } from '../../../types/assetInventory';
import { STATUS_DOT, isGone } from './utils';

interface StatusLabelProps {
  readonly status: DeviceStatus;
}

export function StatusLabel({ status }: StatusLabelProps): JSX.Element {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`inline-block w-2 h-2 rounded-full shrink-0 ${STATUS_DOT[status]}`} />
      <span className="text-foreground">{status}</span>
    </span>
  );
}

interface HolderLabelProps {
  readonly device: DeviceResponse;
}

export function HolderLabel({ device }: HolderLabelProps): JSX.Element {
  if (device.holder) return <span>{device.holder}</span>;
  return (
    <span className="text-muted-foreground">{device.status === 'Stored' ? 'Storage' : '—'}</span>
  );
}

function sinceDate(device: DeviceResponse): string | null {
  if (device.status === 'Stored') return null;
  if (isGone(device)) return device.return_date;
  return device.entry_date;
}

interface DeviceTableProps {
  readonly devices: readonly DeviceResponse[];
  readonly isEditor: boolean;
  readonly onOpen: (device: DeviceResponse) => void;
  readonly onTransfer: (device: DeviceResponse) => void;
}

export function DeviceTable({
  devices,
  isEditor,
  onOpen,
  onTransfer,
}: DeviceTableProps): JSX.Element {
  return (
    <div className="flex-1 min-h-64 border rounded-lg overflow-auto overscroll-x-contain bg-card">
      <table className="w-full text-sm border-separate border-spacing-0">
        <thead className="sticky top-0 z-[5]">
          <tr>
            {['Holder', 'Device', 'Serial', 'Since', 'Status'].map((label) => (
              <th
                key={label}
                className="text-left px-3 py-2 font-medium text-muted-foreground bg-muted border-b"
              >
                {label}
              </th>
            ))}
            {isEditor && <th className="bg-muted border-b w-24" aria-label="Actions" />}
          </tr>
        </thead>
        <tbody>
          {devices.map((device) => (
            <tr
              key={device.row_id}
              className="cursor-pointer hover:bg-muted"
              tabIndex={0}
              onClick={() => onOpen(device)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') onOpen(device);
              }}
            >
              <td className="px-3 py-2 border-b">
                <HolderLabel device={device} />
              </td>
              <td className="px-3 py-2 border-b">
                {device.equipment_name}
                {device.model && <span className="text-muted-foreground"> · {device.model}</span>}
              </td>
              <td className="px-3 py-2 border-b font-mono tabular-nums">{device.serial_number}</td>
              <td className="px-3 py-2 border-b font-mono tabular-nums">
                {sinceDate(device) ?? <span className="text-muted-foreground">—</span>}
              </td>
              <td className="px-3 py-2 border-b">
                <StatusLabel status={device.status} />
              </td>
              {isEditor && (
                <td className="px-3 py-1.5 border-b text-right">
                  {!isGone(device) && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={(e) => {
                        e.stopPropagation();
                        onTransfer(device);
                      }}
                      onKeyDown={(e) => e.stopPropagation()}
                    >
                      Transfer
                    </Button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
