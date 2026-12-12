import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '@/test/setup';
import { Route, Routes } from 'react-router-dom';
import { AuthContext } from '@/core/contexts/AuthContext';
import ComplianceFindings from '../pages/compliance/ComplianceFindings';
import ComplianceCandidates from '../pages/compliance/ComplianceCandidates';
import ComplianceHistory from '../pages/compliance/ComplianceHistory';
import ComplianceRules from '../pages/compliance/ComplianceRules';
import PolicyRedirect from '../pages/compliance/PolicyRedirect';
import SbomCompliance from '../pages/compliance/SbomCompliance';
import SbomCoverage from '../pages/SbomCoverage';
import type {
  CatalogChange,
  CoverageRow,
  PolicyCandidate,
  PolicyCatalog,
  PolicyFinding,
  PolicyRunStatus,
} from '../types/sbom';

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
  return (
    <>
      <div data-testid="search">{location.search}</div>
      <div data-testid="pathname">{location.pathname}</div>
    </>
  );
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

describe('ComplianceFindings', () => {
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
    renderWithProviders(<ComplianceFindings />, '/sbom/policy');
    expect(await screen.findByText(/Beta \(no repository linked\)/)).toBeInTheDocument();
    expect(screen.getByText(/Gamma \(not run yet\)/)).toBeInTheDocument();
  });

  it('renders findings with an overdue status dot and text', async () => {
    server.use(
      http.get('/api/sbom/policy/findings', () => HttpResponse.json([finding()])),
      http.get('/api/sbom/policy/status', () => HttpResponse.json(RUN_STATUS)),
    );
    renderWithProviders(<ComplianceFindings />, '/sbom/policy');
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
    renderWithProviders(<ComplianceFindings />, '/sbom/policy');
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
      {
        ...base,
        project_id: 'a',
        project_name: 'Alpha',
        open_findings: 2,
        policy_checked: true,
        policy_scope: 'deployed',
      },
      {
        ...base,
        project_id: 'b',
        project_name: 'Beta',
        open_findings: 0,
        policy_checked: true,
        policy_scope: 'deployed',
      },
      {
        ...base,
        project_id: 'c',
        project_name: 'Gamma',
        open_findings: 0,
        policy_checked: false,
        policy_scope: null,
      },
      {
        ...base,
        project_id: 'd',
        project_name: 'Delta',
        status: 'never',
        open_findings: 0,
        policy_checked: true,
        policy_scope: 'repository',
      },
    ];
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    renderWithProviders(<SbomCoverage />, '/sbom/coverage');
    expect(await screen.findByRole('columnheader', { name: 'Policy' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Production' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Staging' })).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader', { name: 'Status' })).toHaveLength(2);
    expect(screen.getByRole('link', { name: '2 open' })).toHaveAttribute(
      'href',
      '/sbom/compliance?project_id=a',
    );
    const beta = screen.getByRole('row', { name: /Beta/ });
    expect(within(beta).getAllByText('ok')).toHaveLength(2);
    const gamma = screen.getByRole('row', { name: /Gamma/ });
    expect(within(gamma).getByText('not checked')).toBeInTheDocument();
    const delta = screen.getByRole('row', { name: /Delta/ });
    expect(within(delta).getByText('ok · repo only')).toBeInTheDocument();
    expect(within(delta).queryByText('ok')).toBeNull();
  });
});

const CATALOG: PolicyCatalog = {
  prohibited: [
    {
      id: 'l1',
      ecosystem: 'npm',
      name: 'left-pad',
      replacement: 'String.prototype.padStart',
      reason: 'Abandoned',
      origin: 'seed',
      added_at: '2026-12-01T10:00:00Z',
      added_by_name: null,
    },
  ],
  windows: [
    {
      component: 'python',
      line: '3.9',
      end_of_support: '2025-10-31',
      source: 'endoflife.date',
      in_use: true,
    },
    {
      component: 'python',
      line: '3.13',
      end_of_support: null,
      source: 'endoflife.date',
      in_use: false,
    },
    {
      component: 'python',
      line: '2.7',
      end_of_support: '2020-01-01',
      source: 'endoflife.date',
      in_use: false,
    },
    {
      component: 'node',
      line: '24',
      end_of_support: '2028-04-30',
      source: 'endoflife.date',
      in_use: false,
    },
  ],
  window_components: [
    { component: 'node', refreshed_at: '2026-12-08T06:00:00Z', stale: false },
    { component: 'python', refreshed_at: '2026-11-20T03:00:00Z', stale: true },
  ],
  windows_refreshed_at: '2026-11-20T03:00:00Z',
  windows_stale: true,
};

function candidate(overrides: Partial<PolicyCandidate> = {}): PolicyCandidate {
  return {
    id: 'c1',
    ecosystem: 'npm',
    name: 'crypto-lib',
    signals: [{ kind: 'deprecated', detail: 'Deprecated: use node:crypto instead', url: null }],
    evidence: ['keyword: crypto'],
    projects: [{ project_id: 'p1', project_name: 'Alpha' }],
    status: 'pending',
    first_seen_at: '2026-12-01T10:00:00Z',
    decided_at: null,
    decided_by_name: null,
    note: null,
    ...overrides,
  };
}

const HISTORY: CatalogChange[] = [
  {
    at: '2026-12-02T09:30:00Z',
    actor_name: null,
    origin: 'refresh',
    action: 'window_added',
    subject: 'python 3.14',
    detail: 'Support ends 2030-10-31',
  },
];

function renderCompliance(path: string, permissions: string[]): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ permissions } as never}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/sbom/compliance" element={<SbomCompliance />}>
              <Route index element={<ComplianceFindings />} />
              <Route path="rules" element={<ComplianceRules />} />
              <Route path="candidates" element={<ComplianceCandidates />} />
              <Route path="history" element={<ComplianceHistory />} />
            </Route>
            <Route path="/sbom/policy" element={<PolicyRedirect />} />
          </Routes>
          <LocationProbe />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

function useCatalogHandlers(candidates: PolicyCandidate[] = [candidate()]): void {
  server.use(
    http.get('/api/sbom/policy/catalog', () => HttpResponse.json(CATALOG)),
    http.get('/api/sbom/policy/candidates', () => HttpResponse.json(candidates)),
    http.get('/api/sbom/policy/catalog/history', () =>
      HttpResponse.json({ items: HISTORY, total: HISTORY.length }),
    ),
    http.get('/api/sbom/policy/findings', () => HttpResponse.json([])),
    http.get('/api/sbom/policy/status', () => HttpResponse.json(RUN_STATUS)),
  );
}

const ADMIN = ['sbom:view', 'admin:users'];

describe('Compliance tab', () => {
  it('redirects /sbom/policy?project_id=a to /sbom/compliance?project_id=a', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/policy?project_id=a', ADMIN);
    await waitFor(() =>
      expect(screen.getByTestId('pathname')).toHaveTextContent('/sbom/compliance'),
    );
    expect(screen.getByTestId('search')).toHaveTextContent('project_id=a');
  });

  it('renders section nav with the pending count and Findings by default', async () => {
    useCatalogHandlers([candidate(), candidate({ id: 'c2', name: 'other' })]);
    renderCompliance('/sbom/compliance', ADMIN);
    expect(await screen.findByLabelText('Project')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Findings' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Rules' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Candidates (2)' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'History' })).toBeInTheDocument();
  });

  it('rules show still supported for null dates and staleness per component', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/compliance/rules', ADMIN);
    expect(await screen.findByText('left-pad')).toBeInTheDocument();
    expect(screen.getByText('still supported')).toBeInTheDocument();
    expect(screen.getByText('2025-10-31')).toBeInTheDocument();

    const python = screen.getByRole('table', { name: /python/ });
    expect(within(python).getByText(/Refreshed/)).toHaveTextContent('2026-11-20');
    expect(within(python).getByText('More than 7 days old')).toBeInTheDocument();

    const node = screen.getByRole('table', { name: /node/ });
    expect(within(node).getByText(/Refreshed/)).toHaveTextContent('2026-12-08');
    expect(within(node).queryByText('More than 7 days old')).toBeNull();
  });

  it('rules fold old unused lines and keep lines a project still runs', async () => {
    useCatalogHandlers();
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/rules', ADMIN);
    const python = await screen.findByRole('table', { name: /python/ });
    const inUse = within(python).getByRole('row', { name: /3\.9/ });
    expect(within(inUse).getByText('yes')).toBeInTheDocument();
    expect(within(python).queryByText('2.7')).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Show 1 older lines' }));
    expect(await screen.findByRole('button', { name: 'Hide older lines' })).toBeInTheDocument();
    await waitFor(() =>
      expect(within(screen.getByRole('table', { name: /python/ })).getByText('2.7')).toBeInTheDocument(),
    );
  });

  it('rules filter prohibited libraries by name and ecosystem', async () => {
    useCatalogHandlers();
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/rules', ADMIN);
    expect(await screen.findByText('left-pad')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Search libraries'), 'nothing-like-it');
    expect(await screen.findByText('No libraries match')).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Search libraries'));
    expect(await screen.findByText('left-pad')).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Filter by ecosystem'), 'npm');
    expect(screen.getByText('left-pad')).toBeInTheDocument();
  });

  it('non-admin sees no Approve/Dismiss/Remove/Add buttons', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/compliance/rules', ['sbom:view']);
    expect(await screen.findByText('left-pad')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Add library' })).toBeNull();
  });

  it('non-admin sees candidates without decision buttons', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/compliance/candidates', ['sbom:view']);
    expect(await screen.findByText('crypto-lib')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Dismiss' })).toBeNull();
  });

  it('shows candidate signals, evidence and project links', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/compliance/candidates', ADMIN);
    expect(await screen.findByText('crypto-lib')).toBeInTheDocument();
    expect(screen.getByText('deprecated')).toBeInTheDocument();
    expect(screen.getByText('keyword: crypto')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Alpha' })).toHaveAttribute(
      'href',
      '/projects/p1/sbom',
    );
  });

  it('approve sends replacement and note', async () => {
    useCatalogHandlers();
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/policy/candidates/c1/approve', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ already_prohibited: false });
      }),
    );
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/candidates', ADMIN);
    await user.click(await screen.findByRole('button', { name: 'Approve' }));
    const replacement = await screen.findByLabelText('Replacement');
    expect(replacement).toHaveValue('node:crypto instead');
    await user.clear(replacement);
    await user.type(replacement, 'node:crypto');
    await user.type(screen.getByLabelText('Note'), 'agreed');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(body).toEqual({ replacement: 'node:crypto', note: 'agreed' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('dismiss requires a note', async () => {
    useCatalogHandlers();
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/policy/candidates/c1/dismiss', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ status: 'dismissed' });
      }),
    );
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/candidates', ADMIN);
    await user.click(await screen.findByRole('button', { name: 'Dismiss' }));
    const dialog = await screen.findByRole('dialog');
    const submit = within(dialog).getByRole('button', { name: 'Dismiss' });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText('Note'), 'false positive');
    expect(submit).toBeEnabled();
    await user.click(submit);
    await waitFor(() => expect(body).toEqual({ note: 'false positive' }));
  });

  it('removes a library with a reason sent as a DELETE body', async () => {
    useCatalogHandlers();
    let body: unknown = null;
    server.use(
      http.delete('/api/sbom/policy/catalog/prohibited/l1', async ({ request }) => {
        body = await request.json();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/rules', ADMIN);
    await user.click(await screen.findByRole('button', { name: 'Remove' }));
    await user.type(await screen.findByLabelText('Reason'), 'no longer needed');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(body).toEqual({ reason: 'no longer needed' }));
  });

  it('adds a library', async () => {
    useCatalogHandlers();
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/policy/catalog/prohibited', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ id: 'new' }, { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/rules', ADMIN);
    await user.click(await screen.findByRole('button', { name: 'Add library' }));
    await user.selectOptions(await screen.findByLabelText('Ecosystem'), 'pypi');
    await user.type(screen.getByLabelText('Name'), 'badlib');
    await user.type(screen.getByLabelText('Replacement'), 'goodlib');
    await user.type(screen.getByLabelText('Reason'), 'insecure');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add library' }));
    await waitFor(() =>
      expect(body).toEqual({
        ecosystem: 'pypi',
        name: 'badlib',
        replacement: 'goodlib',
        reason: 'insecure',
      }),
    );
  });

  it('history shows system for a null actor', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/compliance/history', ADMIN);
    expect(await screen.findByText('python 3.14')).toBeInTheDocument();
    expect(screen.getByText('system')).toBeInTheDocument();
    expect(screen.getByText('Support window added')).toBeInTheDocument();
  });

  it('history sends its filters and pages to the API', async () => {
    useCatalogHandlers();
    const seen: URLSearchParams[] = [];
    server.use(
      http.get('/api/sbom/policy/catalog/history', ({ request }) => {
        seen.push(new URL(request.url).searchParams);
        return HttpResponse.json({ items: HISTORY, total: 120 });
      }),
    );
    const user = userEvent.setup();
    renderCompliance('/sbom/compliance/history', ADMIN);
    expect(await screen.findByText('Page 1 of 3')).toBeInTheDocument();
    expect(seen[0].get('offset')).toBe('0');
    expect(seen[0].get('limit')).toBe('50');

    await user.click(screen.getAllByRole('button').at(-1)!);
    expect(await screen.findByText('Page 2 of 3')).toBeInTheDocument();
    expect(seen.at(-1)?.get('offset')).toBe('50');

    await user.selectOptions(screen.getByLabelText('Origin'), 'people');
    await waitFor(() => expect(seen.at(-1)?.get('origin')).toBe('people'));
    expect(seen.at(-1)?.get('offset')).toBe('0');
    await user.selectOptions(screen.getByLabelText('Change type'), 'windows');
    await waitFor(() => expect(seen.at(-1)?.get('kind')).toBe('windows'));
  });

  it('orders the compliance tabs as the pipeline: candidates, rules, findings, history', async () => {
    useCatalogHandlers();
    renderCompliance('/sbom/compliance/history', ADMIN);
    const nav = await screen.findByRole('navigation', { name: 'Compliance sections' });
    const labels = within(nav)
      .getAllByRole('link')
      .map((link) => link.textContent?.replace(/ \(\d+\)$/, ''));
    expect(labels).toEqual(['Candidates', 'Rules', 'Findings', 'History']);
  });

  it('lists pending candidates first with status=all and requests status=all', async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get('/api/sbom/policy/candidates', ({ request }) => {
        seen.push(new URL(request.url).searchParams.get('status'));
        return HttpResponse.json([
          candidate({ id: 'd', name: 'decided-lib', status: 'dismissed' }),
          candidate({ id: 'p', name: 'pending-lib' }),
        ]);
      }),
    );
    renderCompliance('/sbom/compliance/candidates?status=all', ADMIN);
    const first = await screen.findByText('pending-lib');
    const second = screen.getByText('decided-lib');
    expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(seen).toContain('all');
    expect(screen.getByLabelText('Status')).toHaveValue('all');
  });

  it('defaults the candidates status filter to pending', async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get('/api/sbom/policy/candidates', ({ request }) => {
        seen.push(new URL(request.url).searchParams.get('status'));
        return HttpResponse.json([]);
      }),
    );
    renderCompliance('/sbom/compliance/candidates', ADMIN);
    expect(await screen.findByText('No candidates')).toBeInTheDocument();
    expect(screen.getByLabelText('Status')).toHaveValue('pending');
    expect(new Set(seen)).toEqual(new Set(['pending']));
  });
});
