import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RegistryColumnEditor } from '../RegistryColumnEditor';
import type { ColumnDef } from '../../types/registry';

const EXISTING: ColumnDef[] = Array.from({ length: 10 }, (_, i) => ({
  key: `col_${i}`,
  label: `Column ${i}`,
  type: 'string',
  required: false,
}));

const SAVED_KEYS = new Set(EXISTING.map((c) => c.key));

function Harness({ onColumns }: { readonly onColumns?: (c: ColumnDef[]) => void }): JSX.Element {
  const [columns, setColumns] = useState<ColumnDef[]>(EXISTING);
  const change = (next: ColumnDef[]): void => {
    setColumns(next);
    onColumns?.(next);
  };
  return <RegistryColumnEditor columns={columns} onChange={change} savedKeys={SAVED_KEYS} />;
}

describe('RegistryColumnEditor', () => {
  it('focuses the new column so it is visible in a long schema', async () => {
    render(<Harness />);

    await userEvent.click(screen.getByRole('button', { name: /add column/i }));

    const labels = screen.getAllByPlaceholderText('Column label');
    expect(labels).toHaveLength(11);
    expect(labels[10]).toHaveFocus();
  });

  it('does not steal focus from existing columns on first render', () => {
    render(<Harness />);

    for (const input of screen.getAllByPlaceholderText('Column label')) {
      expect(input).not.toHaveFocus();
    }
  });

  it('derives a new column key from its whole label', async () => {
    let latest: ColumnDef[] = [];
    render(<Harness onColumns={(c) => { latest = c; }} />);

    await userEvent.click(screen.getByRole('button', { name: /add column/i }));
    await userEvent.type(screen.getAllByPlaceholderText('Column label')[10], 'Evidences');

    expect(latest[10].key).toBe('evidences');
  });

  it('keeps the key of a saved column when its label is renamed', async () => {
    let latest: ColumnDef[] = [];
    render(<Harness onColumns={(c) => { latest = c; }} />);

    await userEvent.type(screen.getAllByPlaceholderText('Column label')[0], ' renamed');

    expect(latest[0]).toMatchObject({ key: 'col_0', label: 'Column 0 renamed' });
  });
});
