import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '@/test/setup';
import { AuthContext } from '@/core/contexts/AuthContext';
import { ProjectPolicySection } from '../components/ProjectPolicySection';
import type { PolicyException, PolicyFinding, ProjectPolicy } from '../types/sbom';

const FINDING: PolicyFinding = {
  id: 'f1',
  project_id: 'p1',
  project_name: 'Alpha',
  rule: 'openssl_1',
  subject: 'openssl',
  detected_version: '1.1.1w',
  locations: [],
  source: 'deployed',
  status: 'open',
  first_detected_at: '2026-11-01T10:00:00Z',
  deadline_at: '2027-01-01T10:00:00Z',
  days_left: 20,
  exception_id: null,
};

const PENDING: PolicyException = {
  id: 'e1',
  project_id: 'p1',
  project_name: 'Alpha',
  rule: 'openssl_1',
  subject: 'libfoo',
  reason: 'Waiting for vendor',
  compensating_measures: 'Isolated network',
  requested_by_id: 'u1',
  requested_by_name: 'Req',
  requested_at: '2026-12-01T10:00:00Z',
  status: 'pending',
  decided_by_id: null,
  decided_by_name: null,
  decided_at: null,
  decision_note: null,
  expires_at: null,
  active: false,
};

function policy(overrides: Partial<ProjectPolicy> = {}): ProjectPolicy {
  return {
    findings: [FINDING],
    exceptions: [PENDING],
    status: {
      project_id: 'p1',
      project_name: 'Alpha',
      last_run_at: '2026-12-08T03:00:00Z',
      ok: true,
      error: null,
      undetermined: [{ subject: 'node', looked_at: ['web/Dockerfile', 'web/package.json'] }],
    },
    ...overrides,
  };
}

function renderSection(permissions: string[]): void {
  server.use(http.get('/api/sbom/projects/p1/policy', () => HttpResponse.json(policy())));
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ permissions } as never}>
        <MemoryRouter>
          <ProjectPolicySection projectId="p1" />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe('ProjectPolicySection', () => {
  it('shows undetermined subjects and hides actions from viewers', async () => {
    renderSection(['sbom:view']);
    expect(
      await screen.findByText('Not determined: node (looked at web/Dockerfile, web/package.json)'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /request exception/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /approve/i })).toBeNull();
  });

  it('lets a manager request an exception and closes the dialog', async () => {
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/projects/p1/policy/exceptions', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(PENDING);
      }),
    );
    renderSection(['sbom:manage']);
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole('button', {
        name: /request exception for openssl/i,
      }),
    );
    await user.type(screen.getByLabelText('Reason'), 'Vendor patch is pending');
    await user.type(screen.getByLabelText('Compensating measures'), 'Network isolation in place');
    await user.click(screen.getByRole('button', { name: 'Request exception' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(body).toEqual({
      rule: 'openssl_1',
      subject: 'openssl',
      reason: 'Vendor patch is pending',
      compensating_measures: 'Network isolation in place',
    });
    expect(screen.queryByRole('button', { name: /approve/i })).toBeNull();
  });

  it('keeps the dialog open and shows the backend error on 409', async () => {
    server.use(
      http.post('/api/sbom/projects/p1/policy/exceptions', () =>
        HttpResponse.json({ detail: 'An exception already exists' }, { status: 409 }),
      ),
    );
    renderSection(['sbom:manage']);
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole('button', {
        name: /request exception for openssl/i,
      }),
    );
    await user.type(screen.getByLabelText('Reason'), 'Vendor patch is pending');
    await user.type(screen.getByLabelText('Compensating measures'), 'Network isolation in place');
    await user.click(screen.getByRole('button', { name: 'Request exception' }));
    expect(await screen.findByText('An exception already exists')).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('shows approve and reject to admins and blocks an expiry beyond 183 days', async () => {
    let called = false;
    server.use(
      http.post('/api/sbom/policy/exceptions/e1/approve', () => {
        called = true;
        return HttpResponse.json(PENDING);
      }),
    );
    renderSection(['*']);
    const user = userEvent.setup();
    expect(
      await screen.findByRole('button', {
        name: /reject exception for libfoo/i,
      }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /approve exception for libfoo/i }));
    const input = screen.getByLabelText('Expires');
    const far = new Date();
    far.setDate(far.getDate() + 200);
    await user.clear(input);
    await user.type(input, far.toISOString().slice(0, 10));
    await user.click(screen.getByRole('button', { name: 'Approve exception' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('183 days');
    expect(called).toBe(false);
  });
});
