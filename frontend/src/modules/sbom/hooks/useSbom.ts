import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { queryKeys } from '@/core/hooks/queryKeys';
import { sbomApi } from '../services/sbom';
import type {
  CandidateApprovalInput,
  CandidateDismissalInput,
  CandidateStatus,
  CatalogHistoryPage,
  CatalogHistoryQuery,
  CollectorComponent,
  CollectorComponentInput,
  ComponentFilters,
  CoverageRow,
  DocumentSummary,
  EnvironmentMappingInput,
  EnvironmentName,
  ExceptionDecisionInput,
  ExceptionRequestInput,
  PlatformService,
  PlatformServiceInput,
  PolicyCandidate,
  PolicyCatalog,
  PolicyException,
  PolicyFinding,
  PolicyFindingFilters,
  PolicyRunStatus,
  ProhibitedLibraryInput,
  ProjectPolicy,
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

export function useEnvironments(projectId: string): UseQueryResult<EnvironmentName[]> {
  return useQuery({
    queryKey: queryKeys.sbom.environments(projectId),
    queryFn: () => sbomApi.listEnvironments(projectId),
    enabled: !!projectId,
    placeholderData: keepPreviousData,
  });
}

interface EnvironmentVariables {
  id: string;
  input: EnvironmentMappingInput;
}

export function useUpdateEnvironment(
  projectId: string,
): UseMutationResult<EnvironmentName, Error, EnvironmentVariables> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: EnvironmentVariables) => sbomApi.updateEnvironment(id, input),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.sbom.environments(projectId) }),
  });
}

export function useCollectorComponents(
  projectId: string,
  enabled = true,
): UseQueryResult<CollectorComponent[]> {
  return useQuery({
    queryKey: queryKeys.sbom.collectorComponents(projectId),
    queryFn: () => sbomApi.listCollectorComponents(projectId),
    enabled: !!projectId && enabled,
    placeholderData: keepPreviousData,
  });
}

interface CollectorSaveVariables {
  id: string | null;
  input: CollectorComponentInput;
}

export function useSaveCollectorComponent(
  projectId: string,
): UseMutationResult<CollectorComponent, Error, CollectorSaveVariables> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: CollectorSaveVariables) =>
      id
        ? sbomApi.updateCollectorComponent(id, input)
        : sbomApi.createCollectorComponent(projectId, input),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.sbom.collectorComponents(projectId) }),
  });
}

export function useDeleteCollectorComponent(
  projectId: string,
): UseMutationResult<void, Error, string> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => sbomApi.deleteCollectorComponent(id),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.sbom.collectorComponents(projectId) }),
  });
}

export function usePolicyFindings(
  filters: PolicyFindingFilters,
): UseQueryResult<PolicyFinding[]> {
  return useQuery({
    queryKey: queryKeys.sbom.policyFindings(filters as Record<string, unknown>),
    queryFn: () => sbomApi.getPolicyFindings(filters),
    placeholderData: keepPreviousData,
  });
}

export function usePolicyStatus(): UseQueryResult<PolicyRunStatus> {
  return useQuery({
    queryKey: queryKeys.sbom.policyStatus(),
    queryFn: () => sbomApi.getPolicyStatus(),
  });
}

export function useProjectPolicy(projectId: string): UseQueryResult<ProjectPolicy> {
  return useQuery({
    queryKey: queryKeys.sbom.projectPolicy(projectId),
    queryFn: () => sbomApi.getProjectPolicy(projectId),
    enabled: !!projectId,
    placeholderData: keepPreviousData,
  });
}

export function usePolicyExceptions(active?: boolean): UseQueryResult<PolicyException[]> {
  return useQuery({
    queryKey: queryKeys.sbom.policyExceptions(active),
    queryFn: () => sbomApi.getPolicyExceptions(active),
    placeholderData: keepPreviousData,
  });
}

function useInvalidatePolicy(): () => Promise<void> {
  const queryClient = useQueryClient();
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.sbom.policyAll() }),
      queryClient.invalidateQueries({ queryKey: queryKeys.sbom.coverage() }),
    ]);
  };
}

interface RequestExceptionVariables {
  projectId: string;
  body: ExceptionRequestInput;
}

export function useRequestPolicyException(): UseMutationResult<
  PolicyException,
  Error,
  RequestExceptionVariables
> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: ({ projectId, body }: RequestExceptionVariables) =>
      sbomApi.requestPolicyException(projectId, body),
    onSuccess: invalidate,
  });
}

interface DecideExceptionVariables {
  id: string;
  body: ExceptionDecisionInput;
}

export function useApprovePolicyException(): UseMutationResult<
  PolicyException,
  Error,
  DecideExceptionVariables
> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: ({ id, body }: DecideExceptionVariables) =>
      sbomApi.approvePolicyException(id, body),
    onSuccess: invalidate,
  });
}

export function useRejectPolicyException(): UseMutationResult<
  PolicyException,
  Error,
  DecideExceptionVariables
> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: ({ id, body }: DecideExceptionVariables) =>
      sbomApi.rejectPolicyException(id, body),
    onSuccess: invalidate,
  });
}

export function usePolicyCatalog(): UseQueryResult<PolicyCatalog> {
  return useQuery({
    queryKey: queryKeys.sbom.policyCatalog(),
    queryFn: () => sbomApi.getPolicyCatalog(),
    placeholderData: keepPreviousData,
  });
}

export function usePolicyCandidates(status: CandidateStatus): UseQueryResult<PolicyCandidate[]> {
  return useQuery({
    queryKey: queryKeys.sbom.policyCandidates(status),
    queryFn: () => sbomApi.getPolicyCandidates(status),
    placeholderData: keepPreviousData,
  });
}

export function usePolicyCatalogHistory(
  query: CatalogHistoryQuery,
): UseQueryResult<CatalogHistoryPage> {
  return useQuery({
    queryKey: queryKeys.sbom.policyCatalogHistory({ ...query }),
    queryFn: () => sbomApi.getPolicyCatalogHistory(query),
    placeholderData: keepPreviousData,
  });
}

interface ApproveCandidateVariables {
  id: string;
  body: CandidateApprovalInput;
}

export function useApproveCandidate(): UseMutationResult<
  { already_prohibited: boolean },
  Error,
  ApproveCandidateVariables
> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: ({ id, body }: ApproveCandidateVariables) => sbomApi.approveCandidate(id, body),
    onSuccess: invalidate,
  });
}

interface DismissCandidateVariables {
  id: string;
  body: CandidateDismissalInput;
}

export function useDismissCandidate(): UseMutationResult<void, Error, DismissCandidateVariables> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: ({ id, body }: DismissCandidateVariables) => sbomApi.dismissCandidate(id, body),
    onSuccess: invalidate,
  });
}

export function useAddProhibitedLibrary(): UseMutationResult<
  { id: string },
  Error,
  ProhibitedLibraryInput
> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: (body: ProhibitedLibraryInput) => sbomApi.addProhibitedLibrary(body),
    onSuccess: invalidate,
  });
}

interface RemoveLibraryVariables {
  id: string;
  reason: string;
}

export function useRemoveProhibitedLibrary(): UseMutationResult<
  void,
  Error,
  RemoveLibraryVariables
> {
  const invalidate = useInvalidatePolicy();
  return useMutation({
    mutationFn: ({ id, reason }: RemoveLibraryVariables) =>
      sbomApi.removeProhibitedLibrary(id, reason),
    onSuccess: invalidate,
  });
}
