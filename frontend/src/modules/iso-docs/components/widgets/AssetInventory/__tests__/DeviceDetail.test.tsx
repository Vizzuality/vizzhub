import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import type { DeviceResponse, MovementResponse } from '../../../../types/assetInventory';

const uploadMutate = vi.fn();

const MOVEMENTS: MovementResponse[] = [
  {
    row_id: 'm-1',
    date: '2025-01-01',
    from_user: null,
    to_user: 'Alice Smith',
    status: 'Assigned',
    document: 'https://docs.example.com/delivery',
    file: null,
  },
  {
    row_id: 'm-2',
    date: '2025-06-01',
    from_user: 'Alice Smith',
    to_user: 'Bob Jones',
    status: 'Transferred',
    document: 'javascript:alert(1)',
    file: null,
  },
  {
    row_id: 'm-3',
    date: '2025-09-01',
    from_user: 'Bob Jones',
    to_user: null,
    status: 'Stored',
    document: null,
    file: null,
  },
  {
    row_id: 'm-4',
    date: '2025-10-01',
    from_user: null,
    to_user: 'Carol White',
    status: 'Assigned',
    document: null,
    file: { id: 'a-1', filename: 'handover.pdf', url: 'https://files.example.com/handover.pdf' },
  },
];

vi.mock('../../../../hooks/useAssetInventory', () => ({
  useDeviceHistory: () => ({ data: MOVEMENTS, isLoading: false }),
  useUpdateDevice: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useUploadMovementDocument: () => ({ mutate: uploadMutate, isPending: false, isError: false }),
}));

import { DeviceDetail } from '../DeviceDetail';

const DEVICE: DeviceResponse = {
  row_id: 'd-1',
  equipment_name: 'MacBook Air',
  description: null,
  model: 'M4 2025',
  serial_number: 'DY96ABC',
  holder: 'Bob Jones',
  status: 'Active',
  entry_date: '2025-06-01',
  return_date: null,
  delivery_doc: 'javascript:alert(1)',
  return_doc: null,
  delivery_file: null,
  return_file: null,
  asset_owner: 'Owner A',
};

describe('DeviceDetail', () => {
  it('links only http(s) documents and shows other values as plain text', () => {
    render(<DeviceDetail device={DEVICE} isEditor={false} onOpenChange={vi.fn()} />);

    const links = screen.getAllByRole('link');
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAttribute('href', 'https://docs.example.com/delivery');
    expect(links[1]).toHaveAttribute('href', 'https://files.example.com/handover.pdf');
    expect(links[1]).toHaveTextContent('handover.pdf');
    expect(screen.getByText('javascript:alert(1)').closest('a')).toBeNull();
  });

  it('offers no upload to readers', () => {
    render(<DeviceDetail device={DEVICE} isEditor={false} onOpenChange={vi.fn()} />);

    expect(screen.queryByTitle(/upload document|replace document/i)).not.toBeInTheDocument();
  });

  it('lets editors upload or replace the document of any movement', () => {
    render(<DeviceDetail device={DEVICE} isEditor onOpenChange={vi.fn()} />);

    expect(screen.getAllByTitle('Replace document')).toHaveLength(3);
    expect(screen.getAllByTitle('Upload document')).toHaveLength(1);
    const file = new File(['%PDF'], 'stored.pdf', { type: 'application/pdf' });
    fireEvent.change(screen.getByLabelText('Upload document for movement on 2025-09-01'), {
      target: { files: [file] },
    });
    expect(uploadMutate).toHaveBeenCalledWith({ movementId: 'm-3', file });
  });

  it('labels the sender of an unsent Assigned movement New first, Storage afterwards', () => {
    render(<DeviceDetail device={DEVICE} isEditor={false} onOpenChange={vi.fn()} />);

    const items = screen.getAllByRole('listitem');
    expect(items[0]).toHaveTextContent('New → Alice Smith · Assigned');
    expect(items[2]).toHaveTextContent('Bob Jones → Storage · Stored');
    expect(items[3]).toHaveTextContent('Storage → Carol White · Assigned');
  });
});
