import { keepPreviousData, useQuery } from '@tanstack/react-query';
import type { UseQueryResult } from '@tanstack/react-query';
import { queryKeys } from '@/core/hooks/queryKeys';
import { sbomApi } from '../services/sbom';
import type {
  ComponentFilters,
  CoverageRow,
  DocumentSummary,
  SbomComponent,
  SbomPageResult,
  SearchResult,
} from '../types/sbom';

export const MIN_SEARCH_LENGTH = 2;

export function useSbomSearch(q: string, includeHistory: boolean): UseQueryResult<SearchResult> {
  const trimmed = q.trim();
  return useQuery({
    queryKey: queryKeys.sbom.search(trimmed, includeHistory),
    queryFn: () => sbomApi.search(trimmed, includeHistory),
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
