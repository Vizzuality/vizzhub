import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { server } from '@/test/setup';
import { AuthContext } from '@/core/contexts/AuthContext';
import { ProjectProvider } from '@/core/contexts/ProjectContext';
import ProjectSbom from '../pages/ProjectSbom';
import SbomSearch from '../pages/SbomSearch';
import type { Project } from '@/core/types/project';
import type { DocumentSummary, SbomComponent } from '../types/sbom';

function doc(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  return {
    id: 'd1',
    component: 'api',
    environment: 'production',
    image: 'ghcr.io/org/api',
    digest: 'sha256:abc123',
    commit_sha: 'abcdef1234567',
    ref: 'refs/heads/main',
    workflow_run_url: 'https://github.com/org/repo/actions/runs/1',
    generator: 'syft 1.0',
    received_at: '2026-12-01T10:00:00Z',
    component_count: 2,
    counts_by_type: { npm: 1, pypi: 1 },
    licenses: [{ name: 'MIT', count: 2 }],
    is_current: true,
    ...overrides,
  };
}

const components: SbomComponent[] = [
  { name: 'lodash', version: '4.17.21', type: 'npm', purl: null, licenses: ['MIT'] },
  { name: 'requests', version: '2.0.0', type: 'pypi', purl: null, licenses: ['MIT'] },
];

const project = {
  id: 'p1',
  name: 'Alpha',
  code: 'ALP',
  client_name: 'Acme',
  status: 'live',
  github_repo: 'org/repo',
} as Project;

function LocationProbe(): JSX.Element {
  const { search } = useLocation();
  return <output data-testid="search">{search}</output>;
}

function renderPage(permissions: string[], p: Project = project, path = '/projects/p1/sbom'): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ permissions } as never}>
        <MemoryRouter initialEntries={[path]}>
          <ProjectProvider project={p}>
            <ProjectSbom />
          </ProjectProvider>
          <LocationProbe />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

function useDefaults(docs: DocumentSummary[] = [doc()]): void {
  server.use(
    http.get('/api/sbom/projects/p1', () => HttpResponse.json(docs)),
    http.get('/api/sbom/projects/p1/history', () => HttpResponse.json(docs)),
    http.get('/api/sbom/documents/:id/components', () =>
      HttpResponse.json({ items: components, total: 2, page: 1, page_size: 50 }),
    ),
  );
}

afterEach(() => vi.restoreAllMocks());

describe('ProjectSbom', () => {
  it('renders one summary card per document', async () => {
    useDefaults([doc(), doc({ id: 'd2', component: 'web', digest: 'sha256:def456' })]);
    renderPage(['sbom:view']);
    expect(await screen.findByRole('heading', { name: 'api' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'web' })).toBeInTheDocument();
    expect(screen.getAllByText('abcdef1')[0]).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'abcdef1' })[0]).toHaveAttribute(
      'href',
      'https://github.com/org/repo/actions/runs/1',
    );
    expect(screen.getAllByText('MIT (2)').length).toBeGreaterThan(0);
  });

  it('shows an empty state when there is no SBOM yet', async () => {
    useDefaults([]);
    renderPage(['sbom:view']);
    expect(await screen.findByText(/SBOMs arrive with production deploys/)).toBeInTheDocument();
  });

  it('shows error, not empty state, when project SBOM fails to load', async () => {
    server.use(
      http.get('/api/sbom/projects/p1', () => HttpResponse.json({ detail: 'boom' }, { status: 500 })),
    );
    renderPage(['sbom:view']);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load SBOM');
    expect(screen.queryByText(/SBOMs arrive with production deploys/)).not.toBeInTheDocument();
  });

  it('hides export controls without sbom:export', async () => {
    useDefaults();
    renderPage(['sbom:view']);
    await screen.findByRole('heading', { name: 'api' });
    expect(screen.queryByRole('button', { name: /CycloneDX/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Download PDF/ })).not.toBeInTheDocument();
  });

  it('shows export controls with sbom:export', async () => {
    useDefaults();
    renderPage(['sbom:view', 'sbom:export']);
    expect(await screen.findByRole('button', { name: /CycloneDX/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /SPDX/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /All images/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Download PDF/ })).toBeInTheDocument();
  });

  it('labels the SBOM of a finished project as the delivery SBOM', async () => {
    useDefaults();
    renderPage(['sbom:view'], { ...project, status: 'finished' } as Project);
    expect(await screen.findByText('Delivery SBOM')).toBeInTheDocument();
  });

  it('writes the component filters to the URL', async () => {
    useDefaults();
    const user = userEvent.setup();
    renderPage(['sbom:view']);
    await screen.findByText('lodash');
    await user.type(screen.getByLabelText('Search components'), 'lod');
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('q=lod'));
    await user.type(screen.getByLabelText('Filter by type'), 'npm');
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('type=npm'));
    await user.type(screen.getByLabelText('Filter by license'), 'MIT');
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('license=MIT'));
  });

  it('fetches every component page and prints the document', async () => {
    const pages: number[] = [];
    server.use(
      http.get('/api/sbom/projects/p1', () => HttpResponse.json([doc({ component_count: 3 })])),
      http.get('/api/sbom/projects/p1/history', () => HttpResponse.json([doc()])),
      http.get('/api/sbom/documents/:id/components', ({ request }) => {
        const url = new URL(request.url);
        const page = Number(url.searchParams.get('page') ?? '1');
        const pageSize = Number(url.searchParams.get('page_size') ?? '50');
        if (url.searchParams.get('page_size') === '200') pages.push(page);
        const all = [...components, { ...components[0], name: 'third' }];
        const items = pageSize === 200 ? all.slice((page - 1) * 2, page * 2) : all;
        return HttpResponse.json({ items, total: 3, page, page_size: pageSize === 200 ? 2 : 50 });
      }),
    );
    const print = vi.spyOn(globalThis, 'print').mockImplementation(() => {});
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:export']);
    await user.click(await screen.findByRole('button', { name: /Download PDF/ }));
    await waitFor(() => expect(print).toHaveBeenCalledTimes(1));
    expect(pages).toEqual([1, 2]);
    const printed = document.querySelector('[data-sbom-document]') as HTMLElement;
    expect(within(printed).getByText('third')).toBeInTheDocument();
    expect(within(printed).getByText(/Acme/)).toBeInTheDocument();
  });
});

describe('SbomSearch URL sync', () => {
  it('follows the URL when it changes outside the input', async () => {
    server.use(
      http.get('/api/sbom/search', () =>
        HttpResponse.json({ items: [], total: 0, truncated: false }),
      ),
    );
    function Jump(): JSX.Element {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => navigate('/sbom?q=express')}>
          jump
        </button>
      );
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/sbom?q=lodash']}>
          <SbomSearch />
          <Jump />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    expect(screen.getByLabelText('Search packages')).toHaveValue('lodash');
    await user.click(screen.getByRole('button', { name: 'jump' }));
    await waitFor(() => expect(screen.getByLabelText('Search packages')).toHaveValue('express'));
  });
});
