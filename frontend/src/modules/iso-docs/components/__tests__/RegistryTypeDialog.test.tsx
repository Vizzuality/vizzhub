import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RegistryTypeDialog } from '../RegistryTypeDialog';
import type { ColumnDef, RegistryType } from '../../types/registry';

const SCHEMA: ColumnDef[] = [
  { key: 'title', label: 'Title', type: 'string', required: true },
  { key: 'notes', label: 'Notes', type: 'string', required: false },
];

const EXISTING: RegistryType = {
  id: 'rt-1',
  name: 'Risk Register',
  slug: 'risk-register',
  description: null,
  is_yearly: false,
  default_sort_key: null,
  schema: SCHEMA,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  managed: false,
};

function renderDialog(registryType: RegistryType | null = null): { onSave: ReturnType<typeof vi.fn> } {
  const onSave = vi.fn();
  render(
    <RegistryTypeDialog
      open
      onOpenChange={() => {}}
      registryType={registryType}
      onSave={onSave}
      isSaving={false}
    />,
  );
  return { onSave };
}

const jsonBox = (): HTMLTextAreaElement => screen.getByLabelText('Schema JSON');
const typeJson = (value: unknown): void => {
  fireEvent.change(jsonBox(), { target: { value: JSON.stringify(value) } });
};

describe('RegistryTypeDialog JSON schema', () => {
  it('offers a template to fill in when creating a type', async () => {
    const { onSave } = renderDialog();
    await userEvent.type(screen.getByLabelText('Name'), 'Processing');

    await userEvent.click(screen.getByRole('button', { name: 'JSON' }));
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));

    const saved = onSave.mock.calls[0][0];
    expect(saved.name).toBe('Processing');
    expect(saved.schema.map((c: ColumnDef) => c.key)).toEqual(['title', 'status', 'due_date']);
  });

  it('saves a pasted schema', async () => {
    const { onSave } = renderDialog();
    await userEvent.type(screen.getByLabelText('Name'), 'Processing');
    await userEvent.click(screen.getByRole('button', { name: 'JSON' }));

    typeJson([{ key: 'activity_id', label: 'ID', type: 'string', required: true }]);
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));

    expect(onSave.mock.calls[0][0].schema).toEqual([
      { key: 'activity_id', label: 'ID', type: 'string', required: true },
    ]);
  });

  it('blocks saving and switching views while the JSON is invalid', async () => {
    renderDialog(EXISTING);
    await userEvent.click(screen.getByRole('button', { name: 'JSON' }));

    fireEvent.change(jsonBox(), { target: { value: '[{"key": "title"' } });

    expect(screen.getByText(/invalid json/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save Changes' })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: 'Columns' }));
    expect(jsonBox()).toBeInTheDocument();
  });

  it('shows the current schema of an existing type and carries edits back to the column view', async () => {
    renderDialog(EXISTING);
    await userEvent.click(screen.getByRole('button', { name: 'JSON' }));
    expect(JSON.parse(jsonBox().value)).toEqual(SCHEMA);

    typeJson([...SCHEMA, { key: 'owner', label: 'Owner', type: 'user', required: false }]);
    await userEvent.click(screen.getByRole('button', { name: 'Columns' }));

    expect(screen.getAllByPlaceholderText('Column label').map((i) => (i as HTMLInputElement).value))
      .toEqual(['Title', 'Notes', 'Owner']);
  });

  it('leaves unset (null) settings out of the JSON so it reads cleanly', async () => {
    const withNulls = [{ ...SCHEMA[0], options: null, width: null }] as unknown as ColumnDef[];
    renderDialog({ ...EXISTING, schema: withNulls });
    await userEvent.click(screen.getByRole('button', { name: 'JSON' }));

    expect(JSON.parse(jsonBox().value)).toEqual([SCHEMA[0]]);
  });

  it('warns which saved keys will move or disappear before saving', async () => {
    renderDialog(EXISTING);
    await userEvent.click(screen.getByRole('button', { name: 'JSON' }));

    typeJson([{ key: 'name', label: 'Name', type: 'string', required: true }]);

    expect(screen.getByText(/title → name/)).toBeInTheDocument();
    expect(screen.getByText(/notes/, { selector: 'li' })).toBeInTheDocument();
  });

  it('does not warn when saved keys are kept', () => {
    renderDialog(EXISTING);

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
