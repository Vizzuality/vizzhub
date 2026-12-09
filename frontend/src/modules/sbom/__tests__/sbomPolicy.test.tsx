import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '@/test/setup';
import SbomPolicy from '../pages/SbomPolicy';
import SbomCoverage from '../pages/SbomCoverage';
import type { CoverageRow, PolicyFinding, PolicyRunStatus } from '../types/sbom';

function finding(overrides: Partial<PolicyFinding> = {}): PolicyFinding {
  return {
    id: 'f1',
    project_id: 'p1',
    project_name: 'Alpha',
    rule: 'openssl_1',
    subject: 'openssl',
    detected_version: '1.1.1w',
    locations: ['api'],
    source: 'deployed',
    status: 'overdue',
    first_detected_at: '2026-11-01T10:00:00Z',
    deadline_at: '2026-11-08T10:00:00Z',
    days_left: -3,
    exception_id: null,
    ...overrides,
  };
}

const RUN_STATUS: PolicyRunStatus = {
  last_run_at: '2026-12-08T03:00:00Z',
  failed: [],
  not_checked: [],
};

function LocationProbe(): JSX.Element {
  const location = useLocation();
  return <div data-testid="search">{location.search}</div>;
}

function renderWithProviders(ui: JSX.Element, path: string): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        {ui}
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('SbomPolicy', () => {
  it('lists live projects the check did not cover, with the reason', async () => {
    server.use(
      http.get('/api/sbom/policy/findings', () => HttpResponse.json([])),
      http.get('/api/sbom/policy/status', () =>
        HttpResponse.json({
          ...RUN_STATUS,
          not_checked: [
            { project_id: 'p2', project_name: 'Beta', reason: 'no_repository' },
            { project_id: 'p3', project_name: 'Gamma', reason: 'not_run' },
          ],
        }),
      ),
    );
    renderWithProviders(<SbomPolicy />, '/sbom/policy');
    expect(await screen.findByText(/Beta \(no repository linked\)/)).toBeInTheDocument();
    expect(screen.getByText(/Gamma \(not run yet\)/)).toBeInTheDocument();
  });

  it('renders findings with an overdue status dot and text', async () => {
    server.use(
      http.get('/api/sbom/policy/findings', () => HttpResponse.json([finding()])),
      http.get('/api/sbom/policy/status', () => HttpResponse.json(RUN_STATUS)),
    );
    renderWithProviders(<SbomPolicy />, '/sbom/policy');
    expect(await screen.findByRole('link', { name: 'Alpha' })).toHaveAttribute(
      'href',
      '/projects/p1/sbom',
    );
    const row = screen.getByRole('link', { name: 'Alpha' }).closest('tr') as HTMLElement;
    expect(within(row).getByText('overdue')).toBeInTheDocument();
    expect(screen.getByText('3 days overdue')).toBeInTheDocument();
    expect(screen.getByText('1.1.1w')).toBeInTheDocument();
  });

  it('updates the URL and refetches on status change without unmounting the filter', async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get('/api/sbom/policy/findings', async ({ request }) => {
        seen.push(new URL(request.url).searchParams.get('status'));
        await new Promise((r) => setTimeout(r, 30));
        return HttpResponse.json([finding()]);
      }),
      http.get('/api/sbom/policy/status', () => HttpResponse.json(RUN_STATUS)),
    );
    const user = userEvent.setup();
    renderWithProviders(<SbomPolicy />, '/sbom/policy');
    const select = await screen.findByLabelText('Status');
    await user.selectOptions(select, 'open');
    expect(screen.getByLabelText('Status')).toBe(select);
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('status=open'));
    await waitFor(() => expect(seen).toContain('open'));
    expect(screen.getByLabelText('Status')).toBe(select);
  });
});

describe('SbomCoverage open findings', () => {
  it('links a non-zero open findings count to the policy tab', async () => {
    const base = {
      github_repo: 'org/repo',
      repo_renamed_to: null,
      last_deploy_at: null,
      last_sbom_at: null,
      status: 'ok' as const,
      staging_status: null,
      staging_last_deploy_at: null,
      staging_last_sbom_at: null,
      fidelity: null,
    };
    const rows: CoverageRow[] = [
      { ...base, project_id: 'a', project_name: 'Alpha', open_findings: 2, policy_checked: true },
      { ...base, project_id: 'b', project_name: 'Beta', open_findings: 0, policy_checked: true },
      { ...base, project_id: 'c', project_name: 'Gamma', open_findings: 0, policy_checked: false },
    ];
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    renderWithProviders(<SbomCoverage />, '/sbom/coverage');
    expect(await screen.findByRole('columnheader', { name: 'Policy' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'SBOM' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '2 open' })).toHaveAttribute(
      'href',
      '/sbom/policy?project_id=a',
    );
    const beta = screen.getByRole('row', { name: /Beta/ });
    expect(within(beta).getAllByText('ok')).toHaveLength(2);
    const gamma = screen.getByRole('row', { name: /Gamma/ });
    expect(within(gamma).getByText('not checked')).toBeInTheDocument();
  });
});
