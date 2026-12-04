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
import type {
  CollectorComponent,
  DocumentSummary,
  EnvironmentName,
  PlatformService,
  SbomComponent,
} from '../types/sbom';

function doc(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  return {
    id: 'd1',
    component: 'api',
    environment: 'production',
    environment_kind: 'production',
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
    fidelity: 'exact',
    ...overrides,
  };
}

const components: SbomComponent[] = [
  {
    name: 'lodash',
    version: '4.17.21',
    type: 'npm',
    purl: null,
    licenses: ['MIT'],
  },
  {
    name: 'requests',
    version: '2.0.0',
    type: 'pypi',
    purl: null,
    licenses: ['MIT'],
  },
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
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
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

function service(overrides: Partial<PlatformService> = {}): PlatformService {
  return {
    id: 's1',
    project_id: 'p1',
    name: 'PostgreSQL',
    version: '16.2',
    provider: 'AWS RDS',
    notes: null,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
    ...overrides,
  };
}

function env(overrides: Partial<EnvironmentName> = {}): EnvironmentName {
  return {
    id: 'e1',
    name: 'production',
    target: 'production',
    mode: 'action',
    deploy_count: 4,
    first_seen_at: '2026-11-01T10:00:00Z',
    last_seen_at: '2026-12-01T10:00:00Z',
    ...overrides,
  };
}

function useEnvironments(
  envs: EnvironmentName[],
  components: CollectorComponent[] = [],
): void {
  server.use(
    http.get('/api/sbom/projects/p1/environments', () => HttpResponse.json(envs)),
    http.get('/api/sbom/projects/p1/collector-components', () => HttpResponse.json(components)),
  );
}

function useDefaults(docs: DocumentSummary[] = [doc()], services: PlatformService[] = []): void {
  useEnvironments([]);
  server.use(
    http.get('/api/sbom/projects/p1/platform', () => HttpResponse.json(services)),
    http.get('/api/sbom/projects/p1', () => HttpResponse.json(docs)),
    http.get('/api/sbom/projects/p1/history', () => HttpResponse.json(docs)),
    http.get('/api/sbom/documents/:id/components', () =>
      HttpResponse.json({
        items: components,
        total: 2,
        page: 1,
        page_size: 50,
      }),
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
      http.get('/api/sbom/projects/p1', () =>
        HttpResponse.json({ detail: 'boom' }, { status: 500 }),
      ),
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
        return HttpResponse.json({
          items,
          total: 3,
          page,
          page_size: pageSize === 200 ? 2 : 50,
        });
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

describe('ProjectSbom staging and platform', () => {
  const staging = doc({
    id: 'd2',
    component: 'api-stg',
    environment: 'staging',
    environment_kind: 'staging',
  });

  it('disables the PDF and ZIP downloads when there is no production document', async () => {
    useDefaults([staging]);
    renderPage(['sbom:view', 'sbom:export']);
    expect(await screen.findByRole('button', { name: /Download PDF/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /All images/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /CycloneDX/ })).toBeEnabled();
  });

  it('groups documents as Production then a collapsed Staging section', async () => {
    useDefaults([doc(), staging]);
    const user = userEvent.setup();
    renderPage(['sbom:view']);
    expect(await screen.findByRole('heading', { name: 'api' })).toBeVisible();
    expect(screen.getByText(/^Production/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'api-stg' })).not.toBeVisible();
    await user.click(screen.getByText(/^Staging/));
    expect(screen.getByRole('heading', { name: 'api-stg' })).toBeVisible();
  });

  it('hides platform write controls without sbom:manage', async () => {
    useDefaults([doc()], [service()]);
    renderPage(['sbom:view']);
    expect(await screen.findByText('PostgreSQL')).toBeInTheDocument();
    expect(screen.getByText('AWS RDS')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Add service/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Edit PostgreSQL/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Delete PostgreSQL/ })).not.toBeInTheDocument();
  });

  it('adds a service and shows the duplicate detail inline on 409', async () => {
    useDefaults([doc()], []);
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/projects/p1/platform', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(
          { detail: 'Platform service already declared for this project' },
          { status: 409 },
        );
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Add service/ }));
    await user.type(screen.getByLabelText('Name'), 'Redis');
    await user.type(screen.getByLabelText('Version'), '7.2');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already declared');
    expect(body).toEqual({
      name: 'Redis',
      version: '7.2',
      provider: null,
      notes: null,
    });
  });

  it('deletes a service after confirmation', async () => {
    useDefaults([doc()], [service()]);
    let deleted = false;
    server.use(
      http.delete('/api/sbom/platform/s1', () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Delete PostgreSQL/ }));
    expect(deleted).toBe(false);
    await user.click(await screen.findByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(deleted).toBe(true));
  });

  it('prints production documents only, plus platform services', async () => {
    useDefaults(
      [doc(), staging],
      [service(), service({ id: 's2', name: 'Redis', version: null, provider: null })],
    );
    vi.spyOn(globalThis, 'print').mockImplementation(() => {});
    const requested: string[] = [];
    server.use(
      http.get('/api/sbom/documents/:id/components', ({ params }) => {
        requested.push(String(params.id));
        return HttpResponse.json({
          items: components,
          total: 2,
          page: 1,
          page_size: 50,
        });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:export']);
    await user.click(await screen.findByRole('button', { name: /Download PDF/ }));
    await waitFor(() => expect(document.querySelector('[data-sbom-document]')).not.toBeNull());
    const printed = document.querySelector('[data-sbom-document]') as HTMLElement;
    expect(within(printed).queryByText(/api-stg/)).not.toBeInTheDocument();
    expect(requested).not.toContain('d2');
    const table = within(printed).getByRole('table', {
      name: 'Platform and managed services',
    });
    expect(within(table).getByText('PostgreSQL')).toBeInTheDocument();
    expect(within(table).getByText('unknown')).toBeInTheDocument();
  });
});

describe('ProjectSbom fidelity', () => {
  it('shows the fidelity of each summary card', async () => {
    useDefaults([doc({ fidelity: 'rebuilt' })]);
    renderPage(['sbom:view']);
    expect(await screen.findByText('Rebuilt')).toBeInTheDocument();
  });
});

describe('DeployEnvironmentsSection', () => {
  const unmapped = env({ id: 'e2', name: 'qa', target: null, deploy_count: 1 });
  const mapped = env();

  it('lists unmapped names first and collapses previews', async () => {
    useDefaults();
    useEnvironments([
      mapped,
      env({ id: 'e3', name: 'pr-42', target: null }),
      env({ id: 'e4', name: 'Preview-abc', target: 'ignored' }),
      unmapped,
    ]);
    const user = userEvent.setup();
    renderPage(['sbom:view']);
    const section = await screen.findByRole('region', { name: 'Deploy environments' });
    await within(section).findByText('qa');
    const names = within(section)
      .getAllByRole('row')
      .map((r) => r.textContent ?? '');
    expect(names[1]).toContain('qa');
    expect(names[2]).toContain('production');
    expect(within(section).getByText('Previews (2)')).toBeInTheDocument();
    expect(within(section).getByText('pr-42')).not.toBeVisible();
    await user.click(within(section).getByText('Previews (2)'));
    expect(within(section).getByText('pr-42')).toBeVisible();
  });

  it('shows plain text and no selects without sbom:manage', async () => {
    useDefaults();
    useEnvironments([mapped, unmapped]);
    renderPage(['sbom:view']);
    const section = await screen.findByRole('region', { name: 'Deploy environments' });
    await within(section).findByText('qa');
    expect(within(section).queryByRole('combobox')).not.toBeInTheDocument();
    expect(within(section).getByText('Unmapped')).toBeInTheDocument();
  });

  it('PATCHes target and mode when the target changes', async () => {
    useDefaults();
    useEnvironments([unmapped]);
    let body: unknown = null;
    server.use(
      http.patch('/api/sbom/environments/e2', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...unmapped, target: 'staging' });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.selectOptions(await screen.findByLabelText('Target for qa'), 'staging');
    await waitFor(() => expect(body).toEqual({ target: 'staging', mode: 'action' }));
  });

  it('PATCHes a null target when set back to unmapped', async () => {
    useDefaults();
    useEnvironments([mapped]);
    let body: unknown = null;
    server.use(
      http.patch('/api/sbom/environments/e1', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...mapped, target: null });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.selectOptions(await screen.findByLabelText('Target for production'), '');
    await waitFor(() => expect(body).toEqual({ target: null, mode: 'action' }));
  });

  it('PATCHes the mode keeping the target', async () => {
    useDefaults();
    useEnvironments([mapped]);
    let body: unknown = null;
    server.use(
      http.patch('/api/sbom/environments/e1', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...mapped, mode: 'collector' });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.selectOptions(await screen.findByLabelText('Mode for production'), 'collector');
    await waitFor(() => expect(body).toEqual({ target: 'production', mode: 'collector' }));
  });
});

describe('CollectorComponentsSection', () => {
  const component: CollectorComponent = {
    id: 'c1',
    name: 'api',
    context: '.',
    dockerfile: 'Dockerfile',
    target: null,
    source: 'rebuild',
  };

  it('is hidden when no environment uses the collector', async () => {
    useDefaults();
    useEnvironments([env()], [component]);
    renderPage(['sbom:view', 'sbom:manage']);
    await screen.findByRole('region', { name: 'Deploy environments' });
    await screen.findByText('production', { selector: 'td' });
    expect(screen.queryByRole('region', { name: 'Collector components' })).not.toBeInTheDocument();
  });

  it('lists components without write controls for viewers', async () => {
    useDefaults();
    useEnvironments([env({ mode: 'collector' })], [component]);
    renderPage(['sbom:view']);
    const section = await screen.findByRole('region', { name: 'Collector components' });
    expect(await within(section).findByText('Dockerfile')).toBeInTheDocument();
    expect(within(section).queryByRole('button')).not.toBeInTheDocument();
  });

  it('adds a component and shows the duplicate detail on 409', async () => {
    useDefaults();
    useEnvironments([env({ mode: 'collector' })]);
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/projects/p1/collector-components', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ detail: 'Component already declared' }, { status: 409 });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Add component/ }));
    await user.type(screen.getByLabelText('Name'), 'worker');
    await user.clear(screen.getByLabelText('Context'));
    await user.type(screen.getByLabelText('Context'), 'apps/worker');
    await user.clear(screen.getByLabelText('Dockerfile'));
    await user.type(screen.getByLabelText('Dockerfile'), 'apps/worker/Dockerfile');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already declared');
    expect(body).toEqual({
      name: 'worker',
      context: 'apps/worker',
      dockerfile: 'apps/worker/Dockerfile',
      target: null,
      source: 'rebuild',
    });
  });

  it('declares a lockfiles-only component without Dockerfile or target', async () => {
    useDefaults();
    useEnvironments([env({ mode: 'collector' })]);
    let body: unknown = null;
    server.use(
      http.post('/api/sbom/projects/p1/collector-components', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Add component/ }));
    await user.type(screen.getByLabelText('Name'), 'client');
    await user.clear(screen.getByLabelText('Context'));
    await user.type(screen.getByLabelText('Context'), 'client');
    await user.selectOptions(screen.getByLabelText('Source'), 'lockfiles');
    expect(screen.queryByLabelText('Dockerfile')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Build target')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(body).toEqual({
        name: 'client',
        context: 'client',
        dockerfile: 'Dockerfile',
        target: null,
        source: 'lockfiles',
      }),
    );
  });

  it('deletes a component after confirmation', async () => {
    useDefaults();
    useEnvironments([env({ mode: 'collector' })], [component]);
    let deleted = false;
    server.use(
      http.delete('/api/sbom/collector-components/c1', () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Delete api/ }));
    expect(deleted).toBe(false);
    await user.click(await screen.findByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(deleted).toBe(true));
  });
});

describe('CollectorComponentsSection dialogs', () => {
  it('clears a previous delete error when the dialog opens again', async () => {
    useDefaults();
    useEnvironments(
      [env({ mode: 'collector' })],
      [{ id: 'c1', name: 'api', context: '.', dockerfile: 'Dockerfile', target: null, source: 'rebuild' }],
    );
    server.use(
      http.delete('/api/sbom/collector-components/c1', () =>
        HttpResponse.json({ detail: 'nope' }, { status: 500 }),
      ),
    );
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Delete api/ }));
    await user.click(await screen.findByRole('button', { name: 'Delete' }));
    expect(await screen.findByText('Could not delete the component')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await user.click(await screen.findByRole('button', { name: /Delete api/ }));
    expect(screen.queryByText('Could not delete the component')).not.toBeInTheDocument();
  });

  it('limits name and target to 64 characters and paths to 255', async () => {
    useDefaults();
    useEnvironments([env({ mode: 'collector' })]);
    const user = userEvent.setup();
    renderPage(['sbom:view', 'sbom:manage']);
    await user.click(await screen.findByRole('button', { name: /Add component/ }));
    expect(screen.getByLabelText('Name')).toHaveAttribute('maxLength', '64');
    expect(screen.getByLabelText('Build target')).toHaveAttribute('maxLength', '64');
    expect(screen.getByLabelText('Context')).toHaveAttribute('maxLength', '255');
    expect(screen.getByLabelText('Dockerfile')).toHaveAttribute('maxLength', '255');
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
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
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
