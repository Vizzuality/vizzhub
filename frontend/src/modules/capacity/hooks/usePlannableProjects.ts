import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { queryKeys } from '@/core/hooks/queryKeys';
import { plannerApi } from '@/modules/capacity/services/planner';
import type { ProjectSummary } from '@/core/types/project';

export function usePlannableProjects(): UseQueryResult<ProjectSummary[]> {
  return useQuery({
    queryKey: queryKeys.capacity.plannableProjects,
    queryFn: plannerApi.listPlannableProjects,
  });
}
