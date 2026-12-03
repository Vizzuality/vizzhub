import api from '@/core/services/client';
import type {
  ComponentFilters,
  CoverageRow,
  DocumentSummary,
  PlatformService,
  PlatformServiceInput,
  SbomComponent,
  SbomFormat,
  SbomPageResult,
  SearchResult,
} from '../types/sbom';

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
};
