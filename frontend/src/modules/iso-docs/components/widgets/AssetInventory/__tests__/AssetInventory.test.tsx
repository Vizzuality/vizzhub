import { describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import type { DeviceResponse } from '../../../../types/assetInventory';

const DEVICES: DeviceResponse[] = [
  {
    row_id: 'd-1',
    equipment_name: 'MacBook Air',
    description: null,
    model: 'M4 2025',
    serial_number: 'DY96ABC',
    holder: 'Alice Smith',
    status: 'Active',
    entry_date: '2025-12-01',
    return_date: null,
    delivery_doc: null,
    return_doc: null,
    delivery_file: null,
    return_file: null,
    asset_owner: 'Owner A',
  },
  {
    row_id: 'd-2',
    equipment_name: 'MacBook Pro',
    description: null,
    model: 'M1 2021',
    serial_number: 'C02GXYZ',
    holder: null,
    status: 'Stored',
    entry_date: null,
    return_date: null,
    delivery_doc: null,
    return_doc: null,
    delivery_file: null,
    return_file: null,
    asset_owner: 'Owner A',
  },
  {
    row_id: 'd-3',
    equipment_name: 'ThinkPad',
    description: null,
    model: 'X1 Carbon',
    serial_number: 'PF0OLD',
    holder: null,
    status: 'Retired',
    entry_date: '2020-01-10',
    return_date: '2024-05-01',
    delivery_doc: null,
    return_doc: null,
    delivery_file: null,
    return_file: null,
    asset_owner: 'Owner B',
  },
];

vi.mock('../../../../hooks/useAssetInventory', () => ({
  useDevices: () => ({ data: DEVICES, isLoading: false }),
  useDeviceHistory: () => ({ data: [], isLoading: false }),
  useCreateDevice: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useTransferDevice: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useUpdateDevice: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useUploadMovementDocument: () => ({ mutateAsync: vi.fn(), mutate: vi.fn(), isPending: false }),
}));

vi.mock('../PersonPicker', () => ({
  PersonPicker: ({ value }: { value: string | null }) => <span>{value ?? 'Select user...'}</span>,
}));

import AssetInventory from '../AssetInventory';

function renderWidget(isEditor = true, initialUrl = '/iso/docs'): void {
  render(
    <MemoryRouter initialEntries={[initialUrl]}>
      <AssetInventory nodeId="widget-node" isEditor={isEditor} />
    </MemoryRouter>,
  );
}

function tableBody(): HTMLElement {
  return screen.getAllByRole('rowgroup')[1];
}

describe('AssetInventory', () => {
  it('lists active and stored devices by default and hides gone ones', () => {
    renderWidget();

    const body = tableBody();
    expect(within(body).getByText('Alice Smith')).toBeInTheDocument();
    expect(within(body).getByText('Storage')).toBeInTheDocument();
    expect(within(body).getByText('C02GXYZ')).toBeInTheDocument();
    expect(within(body).queryByText('PF0OLD')).not.toBeInTheDocument();
  });

  it('shows gone devices in the Gone view', () => {
    renderWidget(true, '/iso/docs?view=gone');

    const body = tableBody();
    expect(within(body).getByText('PF0OLD')).toBeInTheDocument();
    expect(within(body).queryByText('DY96ABC')).not.toBeInTheDocument();
  });

  it('filters by search across holder, model and serial', async () => {
    const user = userEvent.setup();
    renderWidget();
    const search = screen.getByPlaceholderText(/search person or device/i);

    await user.type(search, 'alice');
    expect(within(tableBody()).getByText('DY96ABC')).toBeInTheDocument();
    expect(within(tableBody()).queryByText('C02GXYZ')).not.toBeInTheDocument();
    expect(search).toHaveFocus();

    await user.clear(search);
    await user.type(search, 'm1 2021');
    expect(within(tableBody()).getByText('C02GXYZ')).toBeInTheDocument();
    expect(within(tableBody()).queryByText('DY96ABC')).not.toBeInTheDocument();

    await user.clear(search);
    await user.type(search, 'dy96');
    expect(within(tableBody()).getByText('DY96ABC')).toBeInTheDocument();
    expect(within(tableBody()).queryByText('C02GXYZ')).not.toBeInTheDocument();
  });

  it('shows New device and Transfer buttons for editors', () => {
    renderWidget(true);

    expect(screen.getByRole('button', { name: /new device/i })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^transfer$/i })).toHaveLength(2);
  });

  it('hides New device and Transfer buttons when isEditor is false', () => {
    renderWidget(false);

    expect(screen.queryByRole('button', { name: /new device/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^transfer$/i })).not.toBeInTheDocument();
  });
});
