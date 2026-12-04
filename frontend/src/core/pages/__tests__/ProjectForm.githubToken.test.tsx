import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { server } from '@/test/setup';
import ProjectForm from '../ProjectForm';

vi.mock('@/core/permissions', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/core/permissions')>();
  return { ...actual, usePermission: () => true, useAnyPermission: () => true };
});

const PROJECT = {
  id: 'project-123',
  name: 'Test Project',
  code: 'TST.001',
  program_id: 'prog-1',
  program_name: 'Program Alpha',
  project_manager_id: 'user-pm',
  is_billable: true,
  has_scorecard: true,
  has_dependabot_alerts: false,
  has_budget_alerts: true,
  currency: 'euro',
  budget: 90000,
  original_budget: 100000,
  notes: null,
  summary: null,
  jira_project_key: 'TEST',
  github_repo: 'org/test-repo',
  slack_channel_id: null,
  start_date: '2026-01-01',
  end_date: '2026-12-31',
  status: 'live' as const,
  finished_at: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-15T00:00:00Z',
};

describe('ProjectForm GitHub token block', () => {
  it('saving the token does not submit the project form', async () => {
    const tokenPut = vi.fn();
    const projectWrite = vi.fn();
    server.use(
      http.get('/api/projects/:id', () => HttpResponse.json(PROJECT)),
      http.put('/api/projects/project-123/budget', () => HttpResponse.json({})),
      http.put('/api/projects/project-123/links', () => HttpResponse.json([])),
      http.put('/api/projects/project-123/github-token', () => {
        tokenPut();
        return HttpResponse.json({
          configured: true,
          last4: 'abcd',
          expires_at: null,
          updated_at: null,
          updated_by_name: null,
        });
      }),
      http.put('/api/projects/project-123', () => {
        projectWrite();
        return HttpResponse.json({});
      }),
      http.patch('/api/projects/project-123', () => {
        projectWrite();
        return HttpResponse.json({});
      }),
    );
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/projects/project-123/edit']}>
          <Routes>
            <Route path="/projects/:id/edit" element={<ProjectForm />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByLabelText(/name \*/i)).toHaveValue('Test Project'), {
      timeout: 5000,
    });
    await user.click(await screen.findByRole('button', { name: 'Set token' }));
    await user.type(screen.getByLabelText('Token'), 'ghp_testtokenabcdefabcd');
    await user.click(screen.getByRole('button', { name: 'Save token' }));

    await waitFor(() => expect(tokenPut).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 100));
    expect(projectWrite).not.toHaveBeenCalled();
  });
});
