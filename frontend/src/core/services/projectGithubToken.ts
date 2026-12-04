import type { GithubTokenInput, GithubTokenStatus } from '@/core/types/project';
import api from './client';

export const projectGithubTokenApi = {
  get: async (projectId: string): Promise<GithubTokenStatus> => {
    const response = await api.get<GithubTokenStatus>(`/projects/${projectId}/github-token`);
    return response.data;
  },

  set: async (projectId: string, input: GithubTokenInput): Promise<GithubTokenStatus> => {
    const response = await api.put<GithubTokenStatus>(
      `/projects/${projectId}/github-token`,
      input,
    );
    return response.data;
  },

  remove: async (projectId: string): Promise<void> => {
    await api.delete(`/projects/${projectId}/github-token`);
  },
};
