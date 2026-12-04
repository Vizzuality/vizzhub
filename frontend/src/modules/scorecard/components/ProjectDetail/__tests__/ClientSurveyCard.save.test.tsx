import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import ClientSurveyCard from '../ClientSurveyCard';

function renderCard(onSave: () => Promise<unknown>): void {
  render(
    <ClientSurveyCard
      data={null}
      indicatorValue={null}
      target={85}
      projectStatus="finished"
      onSave={onSave}
      isPending={false}
      getWeight={() => null}
    />,
  );
}

async function fillAndSave(): Promise<void> {
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Add Survey Results' }));
  await user.click(screen.getAllByRole('button', { name: '4' })[0]);
  await user.click(screen.getByRole('button', { name: 'Save' }));
}

describe('ClientSurveyCard save', () => {
  it('shows the backend message and keeps the form open when saving fails', async () => {
    const onSave = vi.fn().mockRejectedValue({
      response: { status: 400, data: { detail: 'Project is finished.' } },
    });
    renderCard(onSave);

    await fillAndSave();

    expect(await screen.findByRole('alert')).toHaveTextContent('Project is finished.');
    expect(screen.getByRole('button', { name: 'Save' })).toBeInTheDocument();
  });

  it('closes the form when saving succeeds', async () => {
    const onSave = vi.fn().mockResolvedValue({});
    renderCard(onSave);

    await fillAndSave();

    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ understanding: 4 }));
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
