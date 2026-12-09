import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, type AxiosResponse } from 'axios';
import type { DeviceResponse } from '../../../../types/assetInventory';

const mutateAsync = vi.fn();

vi.mock('../../../../hooks/useAssetInventory', () => ({
  useTransferDevice: () => ({ mutateAsync, isPending: false }),
}));

vi.mock('../../../UserPicker', () => ({
  UserPicker: ({ value, onSelect }: { value: string | null; onSelect: (n: string) => void }) => (
    <input
      aria-label="Select person"
      value={value ?? ''}
      onChange={(e) => onSelect(e.target.value)}
    />
  ),
}));

import { TransferDialog } from '../TransferDialog';

const DEVICE: DeviceResponse = {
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
  asset_owner: 'Owner A',
};

function conflict(detail: string): AxiosError {
  return new AxiosError('Conflict', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 409,
    data: { detail },
  } as AxiosResponse);
}

function renderDialog(onOpenChange = vi.fn()): { onOpenChange: ReturnType<typeof vi.fn> } {
  render(<TransferDialog device={DEVICE} open onOpenChange={onOpenChange} />);
  return { onOpenChange };
}

describe('TransferDialog', () => {
  beforeEach(() => {
    mutateAsync.mockReset();
  });

  it('TransferDialog requires a person when destination is Person', async () => {
    const user = userEvent.setup();
    renderDialog();

    expect(screen.getByLabelText('Person')).toBeChecked();
    await user.click(screen.getByRole('button', { name: /^transfer$/i }));

    expect(await screen.findByText(/select a person/i)).toBeInTheDocument();
    expect(mutateAsync).not.toHaveBeenCalled();
  });

  it('TransferDialog submits {destination, to_user, date, document} and shows server detail on 409', async () => {
    const user = userEvent.setup();
    mutateAsync.mockRejectedValueOnce(conflict('Date is earlier than the latest movement'));
    const { onOpenChange } = renderDialog();

    fireEvent.change(screen.getByLabelText('Select person'), { target: { value: 'Jane Doe' } });
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-01-15' } });
    await user.type(screen.getByLabelText(/document/i), 'https://docs.example.com/x');
    await user.click(screen.getByRole('button', { name: /^transfer$/i }));

    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1));
    expect(mutateAsync).toHaveBeenCalledWith({
      rowId: 'd-1',
      body: {
        destination: 'person',
        to_user: 'Jane Doe',
        date: '2026-01-15',
        document: 'https://docs.example.com/x',
      },
    });
    expect(
      await screen.findByText('Date is earlier than the latest movement'),
    ).toBeInTheDocument();
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
  });

  it('omits to_user for non-person destinations and closes on success', async () => {
    const user = userEvent.setup();
    mutateAsync.mockResolvedValueOnce({ ...DEVICE, status: 'Stored', holder: null });
    const { onOpenChange } = renderDialog();

    await user.click(screen.getByLabelText('Storage'));
    expect(screen.queryByLabelText('Select person')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-02-01' } });
    await user.click(screen.getByRole('button', { name: /^transfer$/i }));

    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1));
    expect(mutateAsync).toHaveBeenCalledWith({
      rowId: 'd-1',
      body: { destination: 'storage', date: '2026-02-01', document: null },
    });
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });
});
