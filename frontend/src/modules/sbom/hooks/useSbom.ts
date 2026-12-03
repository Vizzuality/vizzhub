import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { queryKeys } from '@/core/hooks/queryKeys';
import { sbomApi } from '../services/sbom';
import type {
  ComponentFilters,
  CoverageRow,
  DocumentSummary,
  PlatformService,
  PlatformServiceInput,
  SbomComponent,
  SbomPageResult,
  SearchResult,
} from '../types/sbom';

export const MIN_SEARCH_LENGTH = 2;

export function useSbomSearch(
  q: string,
  includeHistory: boolean,
  includeStaging: boolean,
): UseQueryResult<SearchResult> {
  const trimmed = q.trim();
  return useQuery({
    queryKey: queryKeys.sbom.search(trimmed, includeHistory, includeStaging),
    queryFn: () => sbomApi.search(trimmed, includeHistory, includeStaging),
    enabled: trimmed.length >= MIN_SEARCH_LENGTH,
    placeholderData: keepPreviousData,
    retry: false,
  });
}

export function useProjectSbom(projectId: string): UseQueryResult<DocumentSummary[]> {
  return useQuery({
    queryKey: queryKeys.sbom.project(projectId),
    queryFn: () => sbomApi.getProject(projectId),
    enabled: !!projectId,
  });
}

export function useSbomHistory(projectId: string): UseQueryResult<DocumentSummary[]> {
  return useQuery({
    queryKey: queryKeys.sbom.history(projectId),
    queryFn: () => sbomApi.getHistory(projectId),
    enabled: !!projectId,
  });
}

export function useSbomComponents(
  documentId: string,
  filters: ComponentFilters = {},
): UseQueryResult<SbomPageResult<SbomComponent>> {
  return useQuery({
    queryKey: queryKeys.sbom.components(documentId, filters as Record<string, unknown>),
    queryFn: () => sbomApi.listComponents(documentId, filters),
    enabled: !!documentId,
    placeholderData: keepPreviousData,
  });
}

export function useSbomCoverage(): UseQueryResult<CoverageRow[]> {
  return useQuery({
    queryKey: queryKeys.sbom.coverage(),
    queryFn: () => sbomApi.getCoverage(),
  });
}

export function usePlatformServices(projectId: string): UseQueryResult<PlatformService[]> {
  return useQuery({
    queryKey: queryKeys.sbom.platform(projectId),
    queryFn: () => sbomApi.listPlatform(projectId),
    enabled: !!projectId,
  });
}

interface SaveVariables {
  id: string | null;
  input: PlatformServiceInput;
}

export function useSavePlatformService(
  projectId: string,
): UseMutationResult<PlatformService, Error, SaveVariables> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: SaveVariables) =>
      id ? sbomApi.updatePlatform(id, input) : sbomApi.createPlatform(projectId, input),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: queryKeys.sbom.platform(projectId),
      }),
  });
}

export function useDeletePlatformService(
  projectId: string,
): UseMutationResult<void, Error, string> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => sbomApi.deletePlatform(id),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: queryKeys.sbom.platform(projectId),
      }),
  });
}
