import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import type { RegistryRow, RegistryType } from '../../types/registry';
import type { IsoDocTreeNode } from '../../types/isoDocs';

const BASE_TYPE: RegistryType = {
  id: 'rt-1',
  name: 'Asset Inventory - Equipments',
  slug: 'asset-inventory-equipments',
  description: null,
  is_yearly: false,
  default_sort_key: null,
  schema: [{ key: 'equipment_name', label: 'Equipment', type: 'string', required: true }],
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  managed: true,
};

const ROW: RegistryRow = {
  id: 'row-1',
  node_id: 'node-1',
  year: null,
  row_index: 0,
  data: { equipment_name: 'MacBook Air' },
  created_by_id: null,
  updated_by_id: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  attachments: [],
};

let currentType: RegistryType | undefined = BASE_TYPE;
let currentTree: IsoDocTreeNode[] = [];

function treeNode(overrides: Partial<IsoDocTreeNode>): IsoDocTreeNode {
  return {
    id: 'n',
    title: 'Node',
    slug: 'node',
    type: 'group',
    parent_id: null,
    position: 0,
    created_by_id: null,
    updated_by_id: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    children: [],
    ...overrides,
  };
}
const mutationStub = { mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false };

vi.mock('../../hooks/useRegistryTypes', () => ({
  useRegistryType: () => ({ data: currentType }),
  useUpdateRegistryType: () => mutationStub,
  useUpdateColumnVisibility: () => vi.fn(),
}));

vi.mock('../../hooks/useRegistryRows', () => ({
  useRegistryYears: () => ({ data: [] }),
  useRegistryRows: () => ({ data: [ROW], isLoading: false }),
  useCreateRegistryRow: () => mutationStub,
  useUpdateRegistryRow: () => mutationStub,
  useDeleteRegistryRow: () => mutationStub,
  useExportRegistry: () => mutationStub,
  useExportToDrive: () => mutationStub,
  useImportCsv: () => mutationStub,
  useCopyYear: () => mutationStub,
}));

vi.mock('../../hooks/useIsoDocTree', () => ({
  useIsoDocTree: () => ({ data: currentTree }),
}));

vi.mock('../../hooks/useDriveExport', () => ({
  useDriveExportStatus: () => ({ data: { connected: false } }),
}));

vi.mock('../../hooks/useIsoDocMetadata', () => ({
  useIsoDocMetadata: () => ({ data: null }),
}));

vi.mock('../../hooks/useRegistryAttachments', () => ({
  useUploadAttachment: () => mutationStub,
  useDeleteAttachment: () => mutationStub,
}));

import { RegistryView } from '../RegistryView';

function renderView(): void {
  render(
    <MemoryRouter>
      <RegistryView nodeId="node-1" registryTypeId="rt-1" isEditor />
    </MemoryRouter>,
  );
}

describe('RegistryView managed registries', () => {
  beforeEach(() => {
    currentType = BASE_TYPE;
    currentTree = [
      treeNode({
        slug: 'asset-inventory',
        children: [
          treeNode({
            id: 'w',
            title: 'Devices (renamed)',
            slug: 'devices-renamed',
            type: 'widget',
            widget_key: 'asset_inventory',
          }),
        ],
      }),
    ];
  });

  it('RegistryView hides edit affordances and shows the notice for a managed registry', () => {
    renderView();

    const link = screen.getByRole('link', { name: 'Devices (renamed)' });
    expect(link).toHaveAttribute('href', '/iso/docs?page=devices-renamed');
    expect(screen.getByText(/managed from/i)).toBeInTheDocument();
    expect(screen.getByText('MacBook Air')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /add row/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /import csv/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /schema/i })).not.toBeInTheDocument();
  });

  it('keeps edit affordances for an unmanaged registry', () => {
    currentType = { ...BASE_TYPE, managed: false };
    renderView();

    expect(screen.queryByText(/managed from/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /add row/i })).toBeInTheDocument();
  });

  it('shows the notice without a link when the widget is not in the visible tree', () => {
    currentTree = [];
    renderView();

    expect(screen.getByText(/managed from/i)).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('exposes no edit affordance while the registry type is loading', () => {
    currentType = undefined;
    renderView();

    expect(screen.getByText(/loading registry/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /add row/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /import csv/i })).not.toBeInTheDocument();
  });
});
