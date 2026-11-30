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

function Harness(): JSX.Element {
  const [columns, setColumns] = useState<ColumnDef[]>(EXISTING);
  return <RegistryColumnEditor columns={columns} onChange={setColumns} />;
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
});
