import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from '@tanstack/react-query';
import { queryKeys } from '@/core/hooks/queryKeys';
import { projectGithubTokenApi } from '@/core/services/projectGithubToken';
import type { GithubTokenInput, GithubTokenStatus } from '@/core/types/project';

export function useProjectGithubToken(
  projectId: string,
  enabled: boolean = true,
): UseQueryResult<GithubTokenStatus> {
  return useQuery({
    queryKey: queryKeys.projects.githubToken(projectId),
    queryFn: () => projectGithubTokenApi.get(projectId),
    enabled,
  });
}

export function useSetProjectGithubToken(
  projectId: string,
): UseMutationResult<GithubTokenStatus, Error, GithubTokenInput> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: GithubTokenInput) => projectGithubTokenApi.set(projectId, input),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.projects.githubToken(projectId) }),
  });
}

export function useDeleteProjectGithubToken(
  projectId: string,
): UseMutationResult<void, Error, void> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => projectGithubTokenApi.remove(projectId),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.projects.githubToken(projectId) }),
  });
}
