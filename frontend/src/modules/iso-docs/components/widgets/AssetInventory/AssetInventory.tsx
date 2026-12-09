import { useEffect, useMemo, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { SegmentedControl, type SegmentedOption } from '@/shared/components/ui/segmented-control';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { useDevices } from '../../../hooks/useAssetInventory';
import type { DeviceResponse } from '../../../types/assetInventory';
import type { WidgetProps } from '../index';
import { DeviceDetail } from './DeviceDetail';
import { DeviceTable } from './DeviceTable';
import { NewDeviceDialog } from './NewDeviceDialog';
import { TransferDialog } from './TransferDialog';
import { filterDevices, parseView, type DeviceView } from './utils';

const VIEW_OPTIONS: readonly SegmentedOption<DeviceView>[] = [
  { value: 'active', label: 'Active' },
  { value: 'stored', label: 'Stored' },
  { value: 'gone', label: 'Gone' },
  { value: 'all', label: 'All' },
];

const SEARCH_DEBOUNCE_MS = 300;

const URL_SCHEMA = {
  view: { defaultValue: 'active' },
  q: { defaultValue: '' },
};

export default function AssetInventory({ isEditor }: WidgetProps): JSX.Element {
  const { state, setState } = useUrlState(URL_SCHEMA);
  const view = parseView(state.view);
  // Local mirror keeps typing responsive; the URL catches up after a short pause.
  const [search, setSearch] = useState(state.q);
  const { data: devices = [], isLoading } = useDevices();
  const [detailId, setDetailId] = useState<string | null>(null);
  const [transferId, setTransferId] = useState<string | null>(null);
  const [newOpen, setNewOpen] = useState(false);

  useEffect(() => {
    setSearch(state.q);
  }, [state.q]);

  useEffect(() => {
    const timer = setTimeout(() => {
      if (search !== state.q) setState({ q: search });
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [search, state.q, setState]);

  const visible = useMemo(
    () => filterDevices(devices, view, search),
    [devices, view, search],
  );
  const owners = useMemo(
    () =>
      [...new Set(devices.map((d) => d.asset_owner).filter((o): o is string => !!o))].sort(),
    [devices],
  );
  // Resolve from the live list so dialogs reflect the latest server state after writes.
  const detailDevice = devices.find((d) => d.row_id === detailId) ?? null;
  const transferDevice = devices.find((d) => d.row_id === transferId) ?? null;

  const openTransfer = (device: DeviceResponse): void => setTransferId(device.row_id);

  return (
    <div className="flex flex-col flex-1 min-h-0 gap-4">
      <div className="flex items-center justify-between gap-3 flex-wrap shrink-0">
        <div className="flex items-center gap-3 flex-wrap">
          <div className="relative">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <Input
              type="search"
              placeholder="Search person or device…"
              aria-label="Search person or device"
              className="pl-8 w-72"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <SegmentedControl
            ariaLabel="Device status"
            options={VIEW_OPTIONS}
            value={view}
            onChange={(next) => setState({ view: next })}
          />
        </div>
        {isEditor && (
          <Button size="sm" onClick={() => setNewOpen(true)}>
            <Plus className="h-4 w-4 mr-1" />
            New device
          </Button>
        )}
      </div>

      {isLoading && <p className="text-sm text-muted-foreground">Loading devices...</p>}
      {!isLoading && visible.length === 0 && (
        <p className="text-sm text-muted-foreground py-8 text-center">No devices match.</p>
      )}
      {!isLoading && visible.length > 0 && (
        <DeviceTable
          devices={visible}
          isEditor={isEditor}
          onOpen={(device) => setDetailId(device.row_id)}
          onTransfer={openTransfer}
        />
      )}

      <DeviceDetail
        device={detailDevice}
        isEditor={isEditor}
        onOpenChange={(open) => {
          if (!open) setDetailId(null);
        }}
      />
      {isEditor && (
        <>
          <TransferDialog
            device={transferDevice}
            open={transferDevice !== null}
            onOpenChange={(open) => {
              if (!open) setTransferId(null);
            }}
          />
          <NewDeviceDialog open={newOpen} onOpenChange={setNewOpen} owners={owners} />
        </>
      )}
    </div>
  );
}
