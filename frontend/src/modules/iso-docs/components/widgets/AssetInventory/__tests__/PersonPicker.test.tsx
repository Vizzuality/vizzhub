import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const { useUsers } = vi.hoisted(() => ({ useUsers: vi.fn() }));

vi.mock('../../../../hooks/useAssetInventory', () => ({
  useAssetPeople: () => ({ data: ['Ana Test', 'Legacy Name'] }),
}));

vi.mock('@/core/hooks/useUsers', () => ({ useUsers }));

import { PersonPicker } from '../PersonPicker';

describe('PersonPicker', () => {
  it('offers the asset inventory people, not the admin user list', async () => {
    const onSelect = vi.fn();
    render(<PersonPicker value={null} onSelect={onSelect} />);
    await userEvent.click(screen.getByRole('button', { name: /select user/i }));
    expect(screen.getByText('Ana Test')).toBeInTheDocument();
    await userEvent.click(screen.getByText('Legacy Name'));
    expect(onSelect).toHaveBeenCalledWith('Legacy Name');
    expect(useUsers).not.toHaveBeenCalled();
  });
});
