import { describe, it, expect, vi, beforeEach } from 'vitest';
import api from '@/core/services/client';
import { plannerApi } from '../planner';

vi.mock('@/core/services/client');

describe('plannerApi.listPlannableProjects', () => {
  beforeEach(() => vi.clearAllMocks());

  it('offers live and proposal projects, sorted by name', async () => {
    (api.get as ReturnType<typeof vi.fn>).mockImplementation(
      (_url: string, { params }: { params: { status: string } }) =>
        Promise.resolve({
          data:
            params.status === 'live'
              ? [{ id: 'l1', name: 'Mangrove Atlas' }]
              : [{ id: 'p1', name: 'Forest Watch bid' }],
        }),
    );

    const projects = await plannerApi.listPlannableProjects();

    expect(api.get).toHaveBeenCalledWith('/projects', {
      params: { lightweight: true, status: 'live' },
    });
    expect(api.get).toHaveBeenCalledWith('/projects', {
      params: { lightweight: true, status: 'proposal' },
    });
    expect(projects.map((p) => p.id)).toEqual(['p1', 'l1']);
  });
});
