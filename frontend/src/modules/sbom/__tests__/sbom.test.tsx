import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import { beforeAll, describe, expect, it } from 'vitest';
import { server } from '@/test/setup';
import { AuthContext } from '@/core/contexts/AuthContext';
import { AppSidebar } from '@/core/components/layout/AppSidebar';
import { SidebarProvider } from '@/shared/components/ui/sidebar';
import SbomSearch from '../pages/SbomSearch';
import SbomCoverage from '../pages/SbomCoverage';
import type { CoverageRow, SearchHit, SearchResult } from '../types/sbom';

function hit(overrides: Partial<SearchHit> = {}): SearchHit {
  return {
    project_id: 'p1',
    project_name: 'Alpha',
    component: 'api',
    environment: 'production',
    package: 'lodash',
    version: '4.17.21',
    type: 'library',
    purl: 'pkg:npm/lodash@4.17.21',
    commit_sha: 'abcdef1234567',
    image: 'img',
    digest: 'sha256:x',
    received_at: '2026-12-01T10:00:00Z',
    is_current: true,
    environment_kind: 'production',
    source: 'image',
    version_known: true,
    fidelity: 'exact',
    ...overrides,
  };
}

function renderWithProviders(ui: JSX.Element, path = '/sbom'): void {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('SbomSearch', () => {
  it('renders hits and keeps the input focused while typing', async () => {
    const result: SearchResult = { items: [hit()], total: 1, truncated: false };
    server.use(
      http.get('/api/sbom/search', async () => {
        await new Promise((r) => setTimeout(r, 30));
        return HttpResponse.json(result);
      }),
    );
    const user = userEvent.setup();
    renderWithProviders(<SbomSearch />);

    const input = screen.getByLabelText('Search packages');
    await user.click(input);
    await user.type(input, 'lodash');
    expect(await screen.findByText('Alpha')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Alpha' })).toHaveAttribute(
      'href',
      '/projects/p1/sbom',
    );
    expect(screen.getByText('abcdef1')).toBeInTheDocument();
    await user.type(input, 'x');
    expect(input).toHaveFocus();
    expect(screen.getByText('Alpha')).toBeInTheDocument();
  });

  it('shows the fidelity of image hits', async () => {
    server.use(
      http.get('/api/sbom/search', () =>
        HttpResponse.json({
          items: [hit({ fidelity: 'rebuilt' })],
          total: 1,
          truncated: false,
        }),
      ),
    );
    renderWithProviders(<SbomSearch />, '/sbom?q=lodash');
    expect(await screen.findByRole('columnheader', { name: 'Fidelity' })).toBeInTheDocument();
    expect(await screen.findByText('Rebuilt')).toBeInTheDocument();
  });

  it('shows a notice when results are truncated', async () => {
    server.use(
      http.get('/api/sbom/search', () =>
        HttpResponse.json({ items: [hit()], total: 500, truncated: true }),
      ),
    );
    renderWithProviders(<SbomSearch />, '/sbom?q=lodash');
    expect(await screen.findByText(/Showing 1 of 500/)).toBeInTheDocument();
  });

  it('shows the backend detail on a bad query', async () => {
    server.use(
      http.get('/api/sbom/search', () =>
        HttpResponse.json({ detail: 'Invalid package query' }, { status: 400 }),
      ),
    );
    renderWithProviders(<SbomSearch />, '/sbom?q=@@');
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid package query');
  });
});

describe('SbomSearch staging and platform', () => {
  it('writes include staging to the URL and sends include_staging', async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get('/api/sbom/search', ({ request }) => {
        seen.push(new URL(request.url).searchParams.get('include_staging'));
        return HttpResponse.json({ items: [], total: 0, truncated: false });
      }),
    );
    function Probe(): JSX.Element {
      return <output data-testid="search">{useLocation().search}</output>;
    }
    const user = userEvent.setup();
    renderWithProviders(
      <>
        <SbomSearch />
        <Probe />
      </>,
      '/sbom?q=lodash',
    );
    await waitFor(() => expect(seen).toContain('false'));
    await user.click(screen.getByLabelText('Include staging'));
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('staging=1'));
    await waitFor(() => expect(seen).toContain('true'));
  });

  it('renders platform hits with provider and unknown version', async () => {
    const platform = hit({
      component: 'platform',
      source: 'platform',
      version: null,
      version_known: false,
      image: 'AWS RDS',
      digest: '',
      commit_sha: '',
      package: 'PostgreSQL',
      purl: null,
      environment: 'staging',
      environment_kind: 'staging',
    });
    server.use(
      http.get('/api/sbom/search', () =>
        HttpResponse.json({ items: [platform], total: 1, truncated: false }),
      ),
    );
    renderWithProviders(<SbomSearch />, '/sbom?q=postgres');
    expect(await screen.findByText('PostgreSQL')).toBeInTheDocument();
    expect(screen.getByText('platform')).toBeInTheDocument();
    expect(screen.getByText('AWS RDS')).toBeInTheDocument();
    expect(screen.getByText('version unknown')).toBeInTheDocument();
    expect(screen.getByText('staging')).toBeInTheDocument();
  });
});

describe('SbomCoverage', () => {
  it('renders the staging column, with a dash when not applicable', async () => {
    const base = {
      github_repo: 'org/repo',
      repo_renamed_to: null,
      last_deploy_at: null,
      last_sbom_at: null,
      status: 'ok' as const,
      staging_last_deploy_at: null,
      staging_last_sbom_at: null,
      fidelity: null,
      open_findings: 0,
      policy_checked: true,
    };
    const rows: CoverageRow[] = [
      {
        ...base,
        project_id: 'a',
        project_name: 'Alpha',
        staging_status: 'missing',
      },
      { ...base, project_id: 'b', project_name: 'Beta', staging_status: null },
    ];
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    renderWithProviders(<SbomCoverage />, '/sbom/coverage');
    expect(await screen.findByRole('columnheader', { name: 'Staging' })).toBeInTheDocument();
    expect(screen.getByText('missing')).toBeInTheDocument();
    expect(screen.getByLabelText('No staging')).toHaveTextContent('—');
  });

  it('renders ok, missing and never statuses', async () => {
    const base = {
      github_repo: 'org/repo',
      repo_renamed_to: null,
      last_deploy_at: null,
      last_sbom_at: null,
      staging_status: null,
      staging_last_deploy_at: null,
      staging_last_sbom_at: null,
      fidelity: null,
      open_findings: 0,
      policy_checked: false,
    };
    const rows: CoverageRow[] = [
      { ...base, project_id: 'a', project_name: 'Alpha', status: 'ok' },
      {
        ...base,
        project_id: 'b',
        project_name: 'Beta',
        status: 'missing',
        repo_renamed_to: 'org/new',
      },
      { ...base, project_id: 'c', project_name: 'Gamma', status: 'never' },
    ];
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    renderWithProviders(<SbomCoverage />, '/sbom/coverage');
    expect(await screen.findByText('ok')).toBeInTheDocument();
    expect(screen.getByText('missing')).toBeInTheDocument();
    expect(screen.getByText('never')).toBeInTheDocument();
    expect(screen.getByText('renamed to org/new')).toBeInTheDocument();
  });

  it('renders the fidelity column', async () => {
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
      open_findings: 0,
      policy_checked: true,
    };
    const rows: CoverageRow[] = [
      { ...base, project_id: 'a', project_name: 'Alpha', fidelity: 'approximated' },
      { ...base, project_id: 'b', project_name: 'Beta', fidelity: null },
    ];
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    renderWithProviders(<SbomCoverage />, '/sbom/coverage');
    expect(await screen.findByRole('columnheader', { name: 'Fidelity' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Approximated' })).toBeInTheDocument();
  });
});

describe('SbomCoverage fidelity filter', () => {
  const base = {
    github_repo: 'org/repo',
    repo_renamed_to: null,
    last_deploy_at: null,
    last_sbom_at: null,
    status: 'ok' as const,
    staging_status: null,
    staging_last_deploy_at: null,
    staging_last_sbom_at: null,
    open_findings: 0,
      policy_checked: true,
  };
  const rows: CoverageRow[] = [
    { ...base, project_id: 'a', project_name: 'Alpha', fidelity: 'exact' },
    { ...base, project_id: 'b', project_name: 'Beta', fidelity: 'rebuilt' },
    { ...base, project_id: 'c', project_name: 'Gamma', fidelity: null },
  ];

  it('filters rows by fidelity and writes the choice to the URL', async () => {
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    function Probe(): JSX.Element {
      return <output data-testid="search">{useLocation().search}</output>;
    }
    const user = userEvent.setup();
    renderWithProviders(
      <>
        <SbomCoverage />
        <Probe />
      </>,
      '/sbom/coverage',
    );
    expect(await screen.findByText('Gamma')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Fidelity'), 'rebuilt');
    await waitFor(() => expect(screen.queryByText('Alpha')).not.toBeInTheDocument());
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(screen.queryByText('Gamma')).not.toBeInTheDocument();
    expect(screen.getByTestId('search')).toHaveTextContent('fidelity=rebuilt');
  });

  it('reads the filter from the URL', async () => {
    server.use(http.get('/api/sbom/coverage', () => HttpResponse.json(rows)));
    renderWithProviders(<SbomCoverage />, '/sbom/coverage?fidelity=exact');
    expect(await screen.findByText('Alpha')).toBeInTheDocument();
    expect(screen.queryByText('Beta')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Fidelity')).toHaveValue('exact');
  });
});

describe('AppSidebar SBOM link', () => {
  beforeAll(() => {
    window.matchMedia = ((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    })) as unknown as typeof window.matchMedia;
  });

  function renderSidebar(permissions: string[]): void {
    render(
      <AuthContext.Provider value={{ permissions } as never}>
        <MemoryRouter>
          <SidebarProvider>
            <AppSidebar />
          </SidebarProvider>
        </MemoryRouter>
      </AuthContext.Provider>,
    );
  }

  it('hides the link without sbom:view', async () => {
    renderSidebar([]);
    await waitFor(() => expect(screen.getByRole('link', { name: 'Playbook' })).toBeInTheDocument());
    expect(screen.queryByRole('link', { name: 'SBOM' })).not.toBeInTheDocument();
  });

  it('shows the link with sbom:view', () => {
    renderSidebar(['sbom:view']);
    expect(screen.getByRole('link', { name: 'SBOM' })).toBeInTheDocument();
  });
});
