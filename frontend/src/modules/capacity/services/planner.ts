import api from '@/core/services/client';
import type { ProjectSummary } from '@/core/types/project';
import type {
  CellUpdate,
  PlannerResponse,
  UpdatedAtResponse,
} from '@/modules/capacity/types/planner';

// Proposals are planned ahead of signature, so the planner offers them too.
const PLANNABLE_STATUSES = ['live', 'proposal'] as const;

export const plannerApi = {
  listPlannableProjects: async (): Promise<ProjectSummary[]> => {
    const lists = await Promise.all(
      PLANNABLE_STATUSES.map(async (status) => {
        const response = await api.get<ProjectSummary[]>('/projects', {
          params: { lightweight: true, status },
        });
        return response.data;
      }),
    );
    return lists.flat().sort((a, b) => a.name.localeCompare(b.name));
  },

  get: async (
    start: string,
    end: string,
    groupBy: string,
  ): Promise<PlannerResponse> => {
    const response = await api.get<PlannerResponse>('/capacity/planner', {
      params: { start, end, group_by: groupBy },
    });
    return response.data;
  },

  updateCells: async (updates: CellUpdate[]): Promise<{ updated: number }> => {
    const response = await api.patch<{ updated: number }>(
      '/capacity/planner/cells',
      { updates },
    );
    return response.data;
  },

  deleteRow: async (
    projectId: string,
    userId: string,
  ): Promise<{ deleted: number }> => {
    const response = await api.delete<{ deleted: number }>(
      `/capacity/planner/rows/${projectId}/${userId}`,
    );
    return response.data;
  },

  getUpdatedAt: async (
    start: string,
    end: string,
  ): Promise<UpdatedAtResponse> => {
    const response = await api.get<UpdatedAtResponse>(
      '/capacity/planner/updated-at',
      { params: { start, end } },
    );
    return response.data;
  },
};
