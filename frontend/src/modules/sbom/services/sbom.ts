import api from '@/core/services/client';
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
  ExceptionDecisionInput,
  ExceptionRequestInput,
  EnvironmentName,
  PlatformService,
  PolicyCandidate,
  PolicyCatalog,
  PolicyException,
  PolicyFinding,
  PolicyFindingFilters,
  PolicyRunStatus,
  PlatformServiceInput,
  ProhibitedLibraryInput,
  ProjectPolicy,
  SbomComponent,
  SbomFormat,
  SbomPageResult,
  SearchResult,
} from '../types/sbom';

export const HISTORY_PAGE_SIZE = 50;

export const sbomApi = {
  search: async (
    q: string,
    includeHistory: boolean,
    includeStaging = false,
    limit?: number,
  ): Promise<SearchResult> => {
    const response = await api.get<SearchResult>('/sbom/search', {
      params: {
        q,
        include_history: includeHistory,
        include_staging: includeStaging,
        ...(limit && { limit }),
      },
    });
    return response.data;
  },

  getProject: async (projectId: string): Promise<DocumentSummary[]> => {
    const response = await api.get<DocumentSummary[]>(`/sbom/projects/${projectId}`);
    return response.data;
  },

  getHistory: async (projectId: string): Promise<DocumentSummary[]> => {
    const response = await api.get<DocumentSummary[]>(`/sbom/projects/${projectId}/history`);
    return response.data;
  },

  listComponents: async (
    documentId: string,
    filters: ComponentFilters = {},
  ): Promise<SbomPageResult<SbomComponent>> => {
    const response = await api.get<SbomPageResult<SbomComponent>>(
      `/sbom/documents/${documentId}/components`,
      { params: filters },
    );
    return response.data;
  },

  getCoverage: async (): Promise<CoverageRow[]> => {
    const response = await api.get<CoverageRow[]>('/sbom/coverage');
    return response.data;
  },

  downloadDocument: async (documentId: string, format: SbomFormat): Promise<Blob> => {
    const response = await api.get(`/sbom/documents/${documentId}/download`, {
      params: { format },
      responseType: 'blob',
    });
    return response.data;
  },

  downloadProject: async (projectId: string, format: SbomFormat): Promise<Blob> => {
    const response = await api.get(`/sbom/projects/${projectId}/download`, {
      params: { format },
      responseType: 'blob',
    });
    return response.data;
  },

  listPlatform: async (projectId: string): Promise<PlatformService[]> => {
    const response = await api.get<PlatformService[]>(`/sbom/projects/${projectId}/platform`);
    return response.data;
  },

  createPlatform: async (
    projectId: string,
    input: PlatformServiceInput,
  ): Promise<PlatformService> => {
    const response = await api.post<PlatformService>(`/sbom/projects/${projectId}/platform`, input);
    return response.data;
  },

  updatePlatform: async (id: string, input: PlatformServiceInput): Promise<PlatformService> => {
    const response = await api.patch<PlatformService>(`/sbom/platform/${id}`, input);
    return response.data;
  },

  deletePlatform: async (id: string): Promise<void> => {
    await api.delete(`/sbom/platform/${id}`);
  },

  listEnvironments: async (projectId: string): Promise<EnvironmentName[]> => {
    const response = await api.get<EnvironmentName[]>(
      `/sbom/projects/${projectId}/environments`,
    );
    return response.data;
  },

  updateEnvironment: async (
    id: string,
    input: EnvironmentMappingInput,
  ): Promise<EnvironmentName> => {
    const response = await api.patch<EnvironmentName>(`/sbom/environments/${id}`, input);
    return response.data;
  },

  listCollectorComponents: async (projectId: string): Promise<CollectorComponent[]> => {
    const response = await api.get<CollectorComponent[]>(
      `/sbom/projects/${projectId}/collector-components`,
    );
    return response.data;
  },

  createCollectorComponent: async (
    projectId: string,
    input: CollectorComponentInput,
  ): Promise<CollectorComponent> => {
    const response = await api.post<CollectorComponent>(
      `/sbom/projects/${projectId}/collector-components`,
      input,
    );
    return response.data;
  },

  updateCollectorComponent: async (
    id: string,
    input: CollectorComponentInput,
  ): Promise<CollectorComponent> => {
    const response = await api.patch<CollectorComponent>(
      `/sbom/collector-components/${id}`,
      input,
    );
    return response.data;
  },

  deleteCollectorComponent: async (id: string): Promise<void> => {
    await api.delete(`/sbom/collector-components/${id}`);
  },

  getPolicyFindings: async (filters: PolicyFindingFilters = {}): Promise<PolicyFinding[]> => {
    const response = await api.get<PolicyFinding[]>('/sbom/policy/findings', {
      params: filters,
    });
    return response.data;
  },

  getPolicyStatus: async (): Promise<PolicyRunStatus> => {
    const response = await api.get<PolicyRunStatus>('/sbom/policy/status');
    return response.data;
  },

  getProjectPolicy: async (projectId: string): Promise<ProjectPolicy> => {
    const response = await api.get<ProjectPolicy>(`/sbom/projects/${projectId}/policy`);
    return response.data;
  },

  getPolicyExceptions: async (active?: boolean): Promise<PolicyException[]> => {
    const response = await api.get<PolicyException[]>('/sbom/policy/exceptions', {
      params: active === undefined ? {} : { active },
    });
    return response.data;
  },

  requestPolicyException: async (
    projectId: string,
    body: ExceptionRequestInput,
  ): Promise<PolicyException> => {
    const response = await api.post<PolicyException>(
      `/sbom/projects/${projectId}/policy/exceptions`,
      body,
    );
    return response.data;
  },

  approvePolicyException: async (
    id: string,
    body: ExceptionDecisionInput,
  ): Promise<PolicyException> => {
    const response = await api.post<PolicyException>(
      `/sbom/policy/exceptions/${id}/approve`,
      body,
    );
    return response.data;
  },

  rejectPolicyException: async (
    id: string,
    body: ExceptionDecisionInput,
  ): Promise<PolicyException> => {
    const response = await api.post<PolicyException>(
      `/sbom/policy/exceptions/${id}/reject`,
      body,
    );
    return response.data;
  },

  getPolicyCatalog: async (): Promise<PolicyCatalog> => {
    const response = await api.get<PolicyCatalog>('/sbom/policy/catalog');
    return response.data;
  },

  getPolicyCandidates: async (status: CandidateStatus): Promise<PolicyCandidate[]> => {
    const response = await api.get<PolicyCandidate[]>('/sbom/policy/candidates', {
      params: { status },
    });
    return response.data;
  },

  getPolicyCatalogHistory: async (query: CatalogHistoryQuery): Promise<CatalogHistoryPage> => {
    const response = await api.get<CatalogHistoryPage>('/sbom/policy/catalog/history', {
      params: {
        limit: HISTORY_PAGE_SIZE,
        offset: (query.page - 1) * HISTORY_PAGE_SIZE,
        ...(query.kind && { kind: query.kind }),
        ...(query.origin && { origin: query.origin }),
        ...(query.q && { q: query.q }),
      },
    });
    return response.data;
  },

  approveCandidate: async (
    id: string,
    body: CandidateApprovalInput,
  ): Promise<{ already_prohibited: boolean }> => {
    const response = await api.post<{ already_prohibited: boolean }>(
      `/sbom/policy/candidates/${id}/approve`,
      body,
    );
    return response.data;
  },

  dismissCandidate: async (id: string, body: CandidateDismissalInput): Promise<void> => {
    await api.post(`/sbom/policy/candidates/${id}/dismiss`, body);
  },

  addProhibitedLibrary: async (body: ProhibitedLibraryInput): Promise<{ id: string }> => {
    const response = await api.post<{ id: string }>('/sbom/policy/catalog/prohibited', body);
    return response.data;
  },

  removeProhibitedLibrary: async (id: string, reason: string): Promise<void> => {
    await api.delete(`/sbom/policy/catalog/prohibited/${id}`, { data: { reason } });
  },
};
